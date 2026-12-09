(function () {
  'use strict';

  const stage = document.getElementById('videoStage');
  if (!stage) return;

  const video = document.getElementById('videoPlayer');
  const errorBox = document.getElementById('playerError');
  const errorText = document.getElementById('playerErrorText');
  const source = stage.dataset.source;
  const kind = stage.dataset.kind;
  const sessionEndUrl = stage.dataset.sessionEndUrl;
  const watermarkText = stage.dataset.watermark || 'Protected';
  const csrfTokenEl = document.getElementById('viewerCsrfToken');
  const csrfToken = csrfTokenEl ? csrfTokenEl.textContent.trim() : '';

  const playPauseBtn = document.getElementById('playPauseBtn');
  const playPauseIcon = document.getElementById('playPauseIcon');
  const bigPlayBtn = document.getElementById('bigPlayBtn');
  const seekBar = document.getElementById('seekBar');
  const timeDisplay = document.getElementById('timeDisplay');
  const rewindBtn = document.getElementById('rewindBtn');
  const forwardBtn = document.getElementById('forwardBtn');
  const muteBtn = document.getElementById('muteBtn');
  const muteIcon = document.getElementById('muteIcon');
  const volumeBar = document.getElementById('volumeBar');
  const rateBtn = document.getElementById('rateBtn');
  const fullscreenBtn = document.getElementById('fullscreenBtn');
  const fullscreenIcon = document.getElementById('fullscreenIcon');

  const SEEK_MAX = 1000;
  const SEEK_STEP = 10;
  const SPEEDS = [1, 1.25, 1.5, 2, 0.75];
  let speedIndex = 0;
  let player = null;
  let ended = false;
  let scrubbing = false;

  function showError(message) {
    if (!errorBox) return;
    if (errorText) errorText.textContent = message;
    errorBox.classList.add('show');
    stage.classList.remove('is-playing');
    if (bigPlayBtn) bigPlayBtn.classList.add('is-hidden');
  }

  function endSession() {
    if (ended || !sessionEndUrl) return;
    ended = true;
    try {
      const data = new URLSearchParams();
      if (csrfToken) data.set('csrfmiddlewaretoken', csrfToken);
      navigator.sendBeacon(sessionEndUrl, data);
    } catch (error) {
      /* best-effort only */
    }
  }

  window.addEventListener('pagehide', endSession);
  window.addEventListener('beforeunload', endSession);

  function formatTime(value) {
    if (!isFinite(value) || value < 0) return '0:00';
    const total = Math.floor(value);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const seconds = total % 60;
    const pad = function (n) { return n < 10 ? '0' + n : String(n); };
    if (hours > 0) return hours + ':' + pad(minutes) + ':' + pad(seconds);
    return minutes + ':' + pad(seconds);
  }

  function duration() {
    return isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
  }

  function updatePlayState() {
    const paused = video.paused || video.ended;
    if (playPauseIcon) {
      playPauseIcon.className = paused ? 'bi bi-play-fill' : 'bi bi-pause-fill';
    }
    if (playPauseBtn) {
      playPauseBtn.setAttribute('aria-label', paused ? 'Play' : 'Pause');
      playPauseBtn.title = paused ? 'Play' : 'Pause';
    }
    stage.classList.toggle('is-playing', !paused);
    if (bigPlayBtn) bigPlayBtn.classList.toggle('is-hidden', !paused);
  }

  function updateBuffered() {
    const total = duration();
    if (!total || !seekBar || !video.buffered || !video.buffered.length) return;
    let end = 0;
    for (let i = 0; i < video.buffered.length; i += 1) {
      if (video.buffered.start(i) <= video.currentTime) {
        end = Math.max(end, video.buffered.end(i));
      }
    }
    seekBar.style.setProperty('--buffered', Math.min(100, (end / total) * 100) + '%');
  }

  function updateSeek() {
    const total = duration();
    if (seekBar) {
      if (total) {
        if (!scrubbing) {
          seekBar.value = String(Math.round((video.currentTime / total) * SEEK_MAX));
        }
        seekBar.style.setProperty('--progress', (Number(seekBar.value) / SEEK_MAX) * 100 + '%');
        seekBar.setAttribute(
          'aria-valuetext',
          formatTime(video.currentTime) + ' of ' + formatTime(total)
        );
      } else {
        seekBar.value = '0';
        seekBar.style.setProperty('--progress', '0%');
      }
    }
    if (timeDisplay) {
      timeDisplay.textContent = formatTime(video.currentTime) + ' / ' + formatTime(total);
    }
  }

  function updateVolume() {
    const muted = video.muted || video.volume === 0;
    if (muteIcon) {
      muteIcon.className = muted
        ? 'bi bi-volume-mute-fill'
        : (video.volume < 0.5 ? 'bi bi-volume-down-fill' : 'bi bi-volume-up-fill');
    }
    if (muteBtn) {
      muteBtn.setAttribute('aria-label', muted ? 'Unmute' : 'Mute');
      muteBtn.title = muted ? 'Unmute' : 'Mute';
    }
    if (volumeBar) {
      volumeBar.value = String(muted ? 0 : video.volume);
      volumeBar.style.setProperty('--volume', (muted ? 0 : video.volume * 100) + '%');
    }
  }

  function togglePlay() {
    if (video.paused || video.ended) {
      const promise = video.play();
      if (promise && typeof promise.catch === 'function') {
        promise.catch(function () { /* autoplay policy or aborted play */ });
      }
    } else {
      video.pause();
    }
  }

  function seekBy(seconds) {
    const total = duration();
    if (!total) return;
    video.currentTime = Math.min(Math.max(0, video.currentTime + seconds), total);
    updateSeek();
  }

  function isFullscreen() {
    return (
      document.fullscreenElement === stage ||
      document.webkitFullscreenElement === stage
    );
  }

  function updateFullscreenUi() {
    if (fullscreenIcon) {
      fullscreenIcon.className = isFullscreen()
        ? 'bi bi-fullscreen-exit'
        : 'bi bi-arrows-fullscreen';
    }
    if (fullscreenBtn) {
      fullscreenBtn.setAttribute('aria-label', isFullscreen() ? 'Exit fullscreen' : 'Enter fullscreen');
      fullscreenBtn.title = isFullscreen() ? 'Exit fullscreen' : 'Fullscreen';
    }
  }

  function toggleFullscreen() {
    try {
      if (isFullscreen()) {
        const exit = document.exitFullscreen || document.webkitExitFullscreen;
        if (exit) exit.call(document);
      } else {
        const enter = stage.requestFullscreen || stage.webkitRequestFullscreen;
        if (enter) {
          const promise = enter.call(stage);
          if (promise && typeof promise.catch === 'function') promise.catch(function () {});
        }
      }
    } catch (error) {
      /* fullscreen is best-effort */
    }
  }

  function buildWatermark() {
    const layer = stage.querySelector('.watermark-layer');
    if (!layer) return;
    layer.querySelectorAll('.watermark-tile').forEach(function (span) {
      span.textContent = watermarkText;
    });
  }

  if (playPauseBtn) playPauseBtn.addEventListener('click', togglePlay);
  if (bigPlayBtn) bigPlayBtn.addEventListener('click', togglePlay);
  video.addEventListener('click', togglePlay);
  if (rewindBtn) rewindBtn.addEventListener('click', function () { seekBy(-SEEK_STEP); });
  if (forwardBtn) forwardBtn.addEventListener('click', function () { seekBy(SEEK_STEP); });

  if (seekBar) {
    seekBar.addEventListener('input', function () {
      scrubbing = true;
      const total = duration();
      if (total) video.currentTime = (Number(seekBar.value) / SEEK_MAX) * total;
      updateSeek();
    });
    seekBar.addEventListener('change', function () {
      scrubbing = false;
      updateSeek();
    });
    seekBar.addEventListener('pointerup', function () {
      scrubbing = false;
      updateSeek();
    });
  }

  if (muteBtn) {
    muteBtn.addEventListener('click', function () {
      if (video.muted || video.volume === 0) {
        video.muted = false;
        if (video.volume === 0) video.volume = 0.6;
      } else {
        video.muted = true;
      }
      updateVolume();
    });
  }

  if (volumeBar) {
    volumeBar.addEventListener('input', function () {
      const value = Number(volumeBar.value);
      video.volume = value;
      video.muted = value === 0;
      updateVolume();
    });
  }

  if (rateBtn) {
    rateBtn.addEventListener('click', function () {
      speedIndex = (speedIndex + 1) % SPEEDS.length;
      const rate = SPEEDS[speedIndex];
      video.playbackRate = rate;
      rateBtn.textContent = (rate === 1 ? '1' : String(rate)) + '×';
    });
  }

  if (fullscreenBtn) fullscreenBtn.addEventListener('click', toggleFullscreen);
  stage.addEventListener('dblclick', function (event) {
    if (event.target.closest('.player-controls')) return;
    toggleFullscreen();
  });

  document.addEventListener('fullscreenchange', updateFullscreenUi);
  document.addEventListener('webkitfullscreenchange', updateFullscreenUi);

  video.addEventListener('play', updatePlayState);
  video.addEventListener('pause', updatePlayState);
  video.addEventListener('ended', updatePlayState);
  video.addEventListener('timeupdate', updateSeek);
  video.addEventListener('durationchange', function () { updateSeek(); updateBuffered(); });
  video.addEventListener('loadedmetadata', function () { updateSeek(); updateBuffered(); });
  video.addEventListener('progress', updateBuffered);
  video.addEventListener('seeked', function () { updateBuffered(); updateSeek(); });
  video.addEventListener('volumechange', updateVolume);

  document.addEventListener('keydown', function (event) {
    const tag = (event.target && event.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    if (event.code === 'Space' || event.key === 'k') {
      event.preventDefault();
      togglePlay();
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      seekBy(-5);
    } else if (event.key === 'ArrowRight') {
      event.preventDefault();
      seekBy(5);
    } else if (event.key === 'm') {
      muteBtn && muteBtn.click();
    } else if (event.key === 'f') {
      toggleFullscreen();
    }
  });

  // Rapid clicks on the seek bar should not select page text.
  stage.addEventListener('selectstart', function (event) {
    event.preventDefault();
  });

  async function init() {
    if (!window.shaka || !shaka.Player) {
      showError('The secure player could not be loaded. Please refresh the page.');
      return;
    }
    shaka.polyfill.installAll();
    if (!shaka.Player.isBrowserSupported()) {
      showError('This browser does not support the secure player. Try a recent version of Chrome, Edge, Firefox or Safari.');
      return;
    }

    updatePlayState();
    updateSeek();
    updateVolume();
    updateFullscreenUi();
    buildWatermark();

    try {
      player = new shaka.Player();
      await player.attach(video);
      player.addEventListener('error', function (event) {
        const detail = event && event.detail ? event.detail : null;
        const code = detail && detail.code ? detail.code : null;
        if (code === 1002 || code === 1001) {
          showError('Playback authorisation expired or was revoked. Reload this page to request a new session.');
        } else {
          showError('Playback stopped unexpectedly. Reload the page to try again.');
        }
      });
      await player.load(source);
      updateSeek();
    } catch (error) {
      const message = String(error && error.message ? error.message : error);
      if (message.indexOf('403') !== -1 || message.toLowerCase().indexOf('forbidden') !== -1) {
        showError('Your playback authorisation is no longer valid. Reload the page to continue.');
      } else {
        showError('This video could not be played. Reload the page to try again.');
      }
    }
  }

  init();

  // Expose a tiny debug handle without leaking tokens into logs.
  window.__securePlayer = {
    kind: kind,
    reload: function () { window.location.reload(); },
  };
})();
