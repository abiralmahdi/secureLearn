"""Package uploaded videos into encrypted HLS for secure playback.

Run synchronously from a shell or cron/queue worker:

    python manage.py build_hls --pending
    python manage.py build_hls --failed --force
    python manage.py build_hls --file <content-file-uuid>
    python manage.py build_hls --all
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.contents.models import ContentFile
from apps.streaming.hls import build_hls_for_file


class Command(BaseCommand):
    help = "Build encrypted HLS artifacts for pending/failed videos."

    def add_arguments(self, parser):
        parser.add_argument("--file", help="ContentFile UUID to build")
        parser.add_argument("--all", action="store_true", help="Rebuild every video")
        parser.add_argument("--failed", action="store_true", help="Retry failed builds")
        parser.add_argument("--pending", action="store_true", help="Build pending videos")
        parser.add_argument(
            "--force",
            action="store_true",
            help="Rebuild even if a video is already marked ready",
        )

    def handle(self, *args, **options):
        videos = ContentFile.objects.filter(file_type=ContentFile.FileType.VIDEO)

        if options["file"]:
            videos = videos.filter(uuid=options["file"])
            if not videos.exists():
                raise CommandError("No video matches that UUID.")
        elif options["all"]:
            pass
        else:
            statuses = []
            if options["failed"]:
                statuses.append(ContentFile.HlsStatus.FAILED)
            if options["pending"] or not statuses:
                statuses.extend(
                    [ContentFile.HlsStatus.PENDING, ContentFile.HlsStatus.PROCESSING]
                )
            videos = videos.filter(hls_status__in=set(statuses))

        total = videos.count()
        if total == 0:
            self.stdout.write("No videos to build.")
            return

        self.stdout.write(f"Building HLS for {total} video(s)...")
        succeeded = 0
        failed = 0
        for video in videos.select_related("content").order_by("pk"):
            self.stdout.write(f"  -> {video.original_filename} ({video.uuid})")
            ok = build_hls_for_file(video.pk, force=options["force"])
            if ok:
                succeeded += 1
            else:
                failed += 1
                video.refresh_from_db(fields=["hls_error"])
                self.stderr.write(
                    self.style.WARNING(
                        f"    failed: {(video.hls_error or 'unknown error')[:300]}"
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(f"Done: {succeeded} ready, {failed} failed.")
        )
