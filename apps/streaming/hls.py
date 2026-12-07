"""HLS packaging and at-rest encryption.

Originals never leave private storage directly. Each video is transcoded or
remuxed into HLS with AES-128 segment encryption. The key is stored outside the
web root and only handed to a player that presents a valid, live playback token.

DRM note: AES-128 HLS is not Widevine/PlayReady/FairPlay. It raises the bar and
is deployable on ordinary hosting, but determined users can still capture content
displayed in a browser. See README for the DRM upgrade path.
"""
from __future__ import annotations

import logging
import secrets
import shutil
import subprocess
import threading
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from apps.contents.models import ContentFile

logger = logging.getLogger("apps.streaming.hls")


def hls_dir_for(file_obj: ContentFile) -> Path:
    return Path(settings.HLS_ROOT) / str(file_obj.uuid)


def playlist_path_for(file_obj: ContentFile) -> Path:
    return hls_dir_for(file_obj) / "index.m3u8"


def key_path_for(file_obj: ContentFile) -> Path:
    return hls_dir_for(file_obj) / "key.bin"


def _update(file_id: int, **fields) -> None:
    ContentFile.objects.filter(pk=file_id).update(**fields)


def _probe_duration(input_path: Path) -> float | None:
    try:
        result = subprocess.run(
            [
                settings.FFPROBE_BINARY,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(input_path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode == 0:
            return round(float(result.stdout.strip()), 2)
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    return None


def _reset_generated_files(destination: Path) -> None:
    for item in destination.iterdir():
        if item.name in {"key.bin", "key_info.txt"}:
            continue
        try:
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
        except OSError:
            pass


def _run_ffmpeg(command: list[str], cwd: Path) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=settings.HLS_FFMPEG_TIMEOUT,
        )
    except FileNotFoundError:
        return False, f"FFmpeg binary not found: {settings.FFMPEG_BINARY}"
    except subprocess.TimeoutExpired:
        return False, "FFmpeg timed out while packaging the video."
    except OSError as exc:
        return False, f"FFmpeg could not be started: {exc}"

    if result.returncode == 0:
        return True, ""
    tail = (result.stderr or result.stdout or "").strip()[-1500:]
    return False, tail or f"FFmpeg exited with code {result.returncode}."


def build_hls_for_file(file_id: int, *, force: bool = False) -> bool:
    """Synchronously package one video. Safe to call from a worker thread/CLI."""
    file_obj = (
        ContentFile.objects.select_related("content")
        .filter(pk=file_id, file_type=ContentFile.FileType.VIDEO)
        .first()
    )
    if file_obj is None:
        return False
    if file_obj.hls_status == ContentFile.HlsStatus.READY and not force:
        return True
    if file_obj.hls_status == ContentFile.HlsStatus.PROCESSING and not force:
        # A worker that died mid-build can leave a video stuck in "processing".
        # Only treat it as active while it is within the staleness window.
        stale_cutoff = timezone.now() - timedelta(minutes=settings.HLS_STALE_MINUTES)
        if file_obj.hls_started_at and file_obj.hls_started_at > stale_cutoff:
            return False
    if not file_obj.file:
        _update(file_id, hls_status=ContentFile.HlsStatus.FAILED, hls_error="Missing file.")
        return False

    try:
        input_path = Path(file_obj.file.path)
    except (ValueError, NotImplementedError) as exc:
        _update(
            file_id,
            hls_status=ContentFile.HlsStatus.FAILED,
            hls_error=f"Storage does not expose a local path: {exc}",
        )
        return False

    if not input_path.exists():
        _update(
            file_id,
            hls_status=ContentFile.HlsStatus.FAILED,
            hls_error="Original video file not found on disk.",
        )
        return False

    _update(
        file_id,
        hls_status=ContentFile.HlsStatus.PROCESSING,
        hls_error="",
        hls_started_at=timezone.now(),
    )

    destination = hls_dir_for(file_obj)
    try:
        destination.mkdir(parents=True, exist_ok=True)
        _reset_generated_files(destination)

        key = secrets.token_bytes(16)
        iv = secrets.token_bytes(16)
        key_path = destination / "key.bin"
        key_path.write_bytes(key)
        key_info_path = destination / "key_info.txt"
        key_info_path.write_text(
            f"key.bin\n{key_path.resolve()}\n{iv.hex()}\n",
            encoding="utf-8",
        )

        segment_seconds = str(max(2, settings.HLS_SEGMENT_SECONDS))
        copy_cmd = [
            settings.FFMPEG_BINARY,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(input_path),
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-hls_time",
            segment_seconds,
            "-hls_playlist_type",
            "vod",
            "-hls_key_info_file",
            str(key_info_path),
            "-hls_segment_filename",
            "seg_%05d.ts",
            "index.m3u8",
        ]
        transcode_cmd = [
            settings.FFMPEG_BINARY,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-profile:v",
            "high",
            "-vf",
            "scale='min(1920,iw)':-2",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ac",
            "2",
            "-hls_time",
            segment_seconds,
            "-hls_playlist_type",
            "vod",
            "-hls_key_info_file",
            str(key_info_path),
            "-hls_segment_filename",
            "seg_%05d.ts",
            "index.m3u8",
        ]

        success = False
        last_error = ""
        for command in (copy_cmd, transcode_cmd):
            _reset_generated_files(destination)
            success, last_error = _run_ffmpeg(command, destination)
            playlist = destination / "index.m3u8"
            if success and playlist.exists() and playlist.stat().st_size > 0:
                break
            success = False
            if not last_error:
                last_error = "FFmpeg finished but did not produce a playlist."

        if not success:
            try:
                key_info_path.unlink(missing_ok=True)
            except OSError:
                pass
            shutil.rmtree(destination, ignore_errors=True)
            _update(
                file_id,
                hls_status=ContentFile.HlsStatus.FAILED,
                hls_error=(last_error or "HLS packaging failed.")[:2000],
            )
            logger.warning("HLS build failed for file %s: %s", file_id, last_error[:300])
            return False

        try:
            key_info_path.unlink(missing_ok=True)
        except OSError:
            pass

        duration = _probe_duration(input_path)
        _update(
            file_id,
            hls_status=ContentFile.HlsStatus.READY,
            hls_error="",
            duration_seconds=duration,
        )
        logger.info("HLS ready for file %s", file_id)
        return True
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Unexpected HLS packaging error for file %s", file_id)
        shutil.rmtree(destination, ignore_errors=True)
        _update(
            file_id,
            hls_status=ContentFile.HlsStatus.FAILED,
            hls_error=str(exc)[:2000],
        )
        return False


def _worker(file_id: int) -> None:
    close_old_connections()
    try:
        build_hls_for_file(file_id)
    finally:
        close_old_connections()


def enqueue_hls_build(file_id: int) -> None:
    if not settings.HLS_AUTO_BUILD:
        return
    thread = threading.Thread(
        target=_worker, args=(file_id,), name=f"hls-build-{file_id}", daemon=True
    )
    thread.start()
