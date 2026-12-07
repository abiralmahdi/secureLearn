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
})();
