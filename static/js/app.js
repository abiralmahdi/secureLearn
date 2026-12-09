(function () {
  'use strict';

  // Confirmation prompts for destructive forms.
  document.addEventListener('submit', function (event) {
    const form = event.target.closest('form[data-confirm]');
    if (!form) return;
    if (!window.confirm(form.dataset.confirm || 'Are you sure?')) {
      event.preventDefault();
    }
  });

  // Content-protection niceties. These deter casual copying only; the real
  // protection lives in the Django permission checks and signed media tokens.
  const viewer = document.body.classList.contains('is-viewer');
  if (viewer) {
    document.addEventListener('contextmenu', function (event) {
      if (event.target.closest('.protected-media, .pdf-pages')) {
        event.preventDefault();
      }
    });
    document.addEventListener('keydown', function (event) {
      const key = (event.key || '').toLowerCase();
      if ((event.ctrlKey || event.metaKey) && ['s', 'p'].includes(key)) {
        event.preventDefault();
      }
    });
    document.addEventListener('dragstart', function (event) {
      if (event.target.closest('.protected-media, .pdf-pages')) {
        event.preventDefault();
      }
    });
  }

  // Bootstrap tooltips (used sparingly).
  if (window.bootstrap && window.bootstrap.Tooltip) {
    document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
      new window.bootstrap.Tooltip(el);
    });
  }

  // Buttons that simply reload the current page (kept out of inline handlers
  // because the CSP forbids inline scripts).
  document.addEventListener('click', function (event) {
    if (event.target.closest('[data-reload]')) {
      window.location.reload();
    }
  });

  // Copy-to-clipboard for masked links. The value copied is only ever the
  // masked URL supplied by the page, never a hidden destination.
  document.addEventListener('click', function (event) {
    const button = event.target.closest('[data-copy-target]');
    if (!button) return;
    const source = document.getElementById(button.dataset.copyTarget);
    const text = (button.dataset.copyValue || (source && (source.value || source.textContent)) || '').trim();
    if (!text) return;

    const done = function () {
      const label = button.querySelector('span');
      const original = button.dataset.copyLabel || (label ? label.textContent : 'Copy');
      if (label) label.textContent = 'Copied';
      window.setTimeout(function () {
        if (label) label.textContent = original;
      }, 1600);
    };

    const fallback = function () {
      if (!source) return;
      try {
        source.focus({ preventScroll: true });
        source.select();
        if (source.setSelectionRange) source.setSelectionRange(0, text.length);
        if (document.execCommand('copy')) done();
      } catch (error) {
        /* Clipboard is unavailable in this browser. */
      }
    };

    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done).catch(fallback);
    } else {
      fallback();
    }
  });
})();
