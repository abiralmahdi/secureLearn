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

  let player = null;
  let ended = false;

  function showError(message) {
    if (!errorBox) return;
    if (errorText) errorText.textContent = message;
    errorBox.classList.add('show');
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

  function buildWatermark(container) {
    if (!container) return;
    container.querySelectorAll('.shaka-watermark').forEach(function (el) {
      el.remove();
    });
    const layer = document.createElement('div');
    layer.className = 'shaka-watermark';
    layer.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 4; i += 1) {
      const span = document.createElement('span');
      span.className = 'watermark-tile';
      layer.appendChild(span);
    }
    container.appendChild(layer);

    function paint() {
      const stamp = new Date().toLocaleString([], {
        day: '2-digit', month: 'short', year: 'numeric',
        hour: '2-digit', minute: '2-digit',
      });
      layer.querySelectorAll('.watermark-tile').forEach(function (span) {
        span.textContent = watermarkText + ' · ' + stamp;
      });
    }
    paint();
    window.setInterval(paint, 30000);
  }

  function attachUi() {
    if (!window.shaka || !shaka.ui || !shaka.ui.Overlay) {
      buildWatermark(stage);
      return;
    }
    try {
      const ui = new shaka.ui.Overlay(player, stage, video);
      const controls = ui.getControls();
      controls.configure({
        addSeekBar: true,
        controlPanelElements: [
          'play_pause',
          'time_and_duration',
          'spacer',
          'mute',
          'volume',
          'playback_rate',
          'fullscreen',
          'overflow_menu',
        ],
      });
      window.setTimeout(function () {
        const container = stage.querySelector('.shaka-video-container') || stage;
        buildWatermark(container);
      }, 50);
    } catch (error) {
      buildWatermark(stage);
    }
  }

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
      attachUi();
      await player.load(source);
    } catch (error) {
      const message = String(error && error.message ? error.message : error);
      if (message.indexOf('403') !== -1 || message.toLowerCase().indexOf('forbidden') !== -1) {
        showError('Your playback authorisation is no longer valid. Reload the page to continue.');
      } else {
        showError('This video could not be played. Reload the page to try again.');
      }
    }
  }

  // Rapid clicks on the seek bar should not select page text.
  stage.addEventListener('selectstart', function (event) {
    event.preventDefault();
  });

  init();

  // Expose a tiny debug handle without leaking tokens into logs.
  window.__securePlayer = {
    kind: kind,
    reload: function () { window.location.reload(); },
  };
})();
