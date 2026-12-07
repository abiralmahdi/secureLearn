(function () {
  'use strict';

  const host = document.getElementById('pdfViewer');
  if (!host) return;

  const dataUrl = host.dataset.url;
  const watermarkText = host.dataset.watermark || 'Protected';
  const workerUrl = host.dataset.worker;

  const errorBox = document.getElementById('pdfError');
  const errorText = document.getElementById('pdfErrorText');
  const pageNumInput = document.getElementById('pdfPageNum');
  const pageCountEl = document.getElementById('pdfPageCount');
  const prevBtn = document.getElementById('pdfPrev');
  const nextBtn = document.getElementById('pdfNext');
  const zoomInBtn = document.getElementById('pdfZoomIn');
  const zoomOutBtn = document.getElementById('pdfZoomOut');
  const zoomLabel = document.getElementById('pdfZoomLabel');
  const fitBtn = document.getElementById('pdfFit');

  const MIN_ZOOM = 0.5;
  const MAX_ZOOM = 2.5;
  const ZOOM_STEP = 0.15;

  let pdfDoc = null;
  let zoom = 1;
  let baseWidth = 900;
  let currentPage = 1;
  let observer = null;
  let resizeTimer = null;
  const states = [];
  const visibleStates = new Set();

  function showError(message) {
    if (errorText) errorText.textContent = message;
    if (errorBox) errorBox.classList.remove('d-none');
  }

  function timestamp() {
    return new Date().toLocaleString([], {
      day: '2-digit', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit',
    });
  }

  function makeWatermark() {
    const layer = document.createElement('div');
    layer.className = 'pdf-watermark';
    layer.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 6; i += 1) {
      const span = document.createElement('span');
      span.textContent = watermarkText + ' · ' + timestamp();
      layer.appendChild(span);
    }
    return layer;
  }

  function setToolbarEnabled(enabled) {
    [pageNumInput, prevBtn, nextBtn, zoomInBtn, zoomOutBtn, fitBtn].forEach(function (el) {
      if (el) el.disabled = !enabled;
    });
  }

  function updateZoomLabel() {
    if (zoomLabel) zoomLabel.textContent = Math.round(zoom * 100) + '%';
  }

  function cssWidthForZoom() {
    return Math.max(260, Math.round(baseWidth * zoom));
  }

  function recomputeBaseWidth() {
    const hostWidth = host.clientWidth || 900;
    baseWidth = Math.min(Math.max(hostWidth - 4, 300), 960);
  }

  function updateCurrentPageFromScroll() {
    if (!states.length) return;
    let page = 1;
    const offset = 150;
    for (let i = 0; i < states.length; i += 1) {
      const rect = states[i].wrapper.getBoundingClientRect();
      if (rect.top - offset <= 0) {
        page = states[i].pageNumber;
      } else {
        break;
      }
    }
    currentPage = page;
    if (pageNumInput && document.activeElement !== pageNumInput) {
      pageNumInput.value = String(page);
    }
    if (prevBtn) prevBtn.disabled = page <= 1;
    if (nextBtn) nextBtn.disabled = page >= states.length;
  }

  function scrollToPage(pageNumber, smooth) {
    if (!states.length) return;
    const clamped = Math.min(Math.max(1, pageNumber), states.length);
    const state = states[clamped - 1];
    if (!state) return;
    currentPage = clamped;
    if (pageNumInput) pageNumInput.value = String(clamped);
    state.wrapper.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' });
    if (prevBtn) prevBtn.disabled = clamped <= 1;
    if (nextBtn) nextBtn.disabled = clamped >= states.length;
  }

  function cancelRender(state) {
    if (state.task) {
      try { state.task.cancel(); } catch (error) { /* ignored */ }
      state.task = null;
    }
  }

  async function renderPage(state, force) {
    if (!pdfDoc) return;
    if (!force && state.rendered && state.renderedZoom === zoom) return;
    if (state.rendering) return;

    state.rendering = true;
    cancelRender(state);
    const cssWidth = cssWidthForZoom();
    state.wrapper.style.width = cssWidth + 'px';

    try {
      const page = state.page || (state.page = await pdfDoc.getPage(state.pageNumber));
      const baseViewport = page.getViewport({ scale: 1 });
      const ratio = baseViewport.height / baseViewport.width;
      state.wrapper.style.aspectRatio = '1 / ' + ratio.toFixed(5);

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const scale = (cssWidth / baseViewport.width) * dpr;
      const viewport = page.getViewport({ scale: scale });
      const canvas = state.canvas;
      const context = canvas.getContext('2d', { alpha: false });

      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      canvas.style.width = cssWidth + 'px';
      canvas.style.height = 'auto';

      state.task = page.render({ canvasContext: context, viewport: viewport });
      await state.task.promise;
      state.task = null;
      state.rendered = true;
      state.renderedZoom = zoom;
      if (state.loading) state.loading.style.display = 'none';
    } catch (error) {
      if (error && error.name === 'RenderingCancelledException') return;
      if (state.loading) {
        state.loading.innerHTML = '<div class="text-center text-muted small">Unable to render this page.</div>';
      }
    } finally {
      state.rendering = false;
    }
  }

  function refreshVisible() {
    visibleStates.forEach(function (state) {
      renderPage(state, true);
    });
    updateCurrentPageFromScroll();
  }

  function applyZoom(nextZoom) {
    zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(nextZoom * 100) / 100));
    updateZoomLabel();
    const width = cssWidthForZoom();
    states.forEach(function (state) {
      state.wrapper.style.width = width + 'px';
      state.rendered = false;
    });
    refreshVisible();
  }

  function setupObserver() {
    observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        const state = entry.target.__pdfState;
        if (!state) return;
        if (entry.isIntersecting) {
          visibleStates.add(state);
          renderPage(state, false);
        } else {
          visibleStates.delete(state);
        }
      });
      updateCurrentPageFromScroll();
    }, { root: null, rootMargin: '700px 0px', threshold: 0.01 });
  }

  function buildPages() {
    host.replaceChildren();
    states.length = 0;
    visibleStates.clear();
    recomputeBaseWidth();
    const width = cssWidthForZoom();

    for (let number = 1; number <= pdfDoc.numPages; number += 1) {
      const wrapper = document.createElement('div');
      wrapper.className = 'pdf-page';
      wrapper.style.width = width + 'px';
      wrapper.style.aspectRatio = '1 / 1.4142';
      wrapper.dataset.page = String(number);

      const loading = document.createElement('div');
      loading.className = 'page-loading';
      loading.innerHTML = '<div class="spinner-border spinner-border-sm text-secondary" role="status" aria-label="Loading page"></div>';

      const canvas = document.createElement('canvas');
      canvas.setAttribute('aria-label', 'Page ' + number);
      canvas.setAttribute('role', 'img');

      const pageBadge = document.createElement('span');
      pageBadge.className = 'page-num';
      pageBadge.textContent = number + ' / ' + pdfDoc.numPages;

      wrapper.appendChild(canvas);
      wrapper.appendChild(loading);
      wrapper.appendChild(makeWatermark());
      wrapper.appendChild(pageBadge);

      const state = {
        wrapper: wrapper,
        canvas: canvas,
        loading: loading,
        pageNumber: number,
        page: null,
        rendered: false,
        renderedZoom: 0,
        rendering: false,
        task: null,
      };
      wrapper.__pdfState = state;
      states.push(state);
      host.appendChild(wrapper);
      observer.observe(wrapper);
    }

    if (pageCountEl) pageCountEl.textContent = String(pdfDoc.numPages);
    setToolbarEnabled(true);
    updateZoomLabel();
    updateCurrentPageFromScroll();
  }

  function setupEvents() {
    if (prevBtn) prevBtn.addEventListener('click', function () { scrollToPage(currentPage - 1, true); });
    if (nextBtn) nextBtn.addEventListener('click', function () { scrollToPage(currentPage + 1, true); });
    if (pageNumInput) {
      pageNumInput.addEventListener('change', function () {
        const value = parseInt(pageNumInput.value, 10);
        if (!Number.isNaN(value)) scrollToPage(value, true);
      });
      pageNumInput.addEventListener('keydown', function (event) {
        if (event.key === 'Enter') {
          event.preventDefault();
          pageNumInput.blur();
          const value = parseInt(pageNumInput.value, 10);
          if (!Number.isNaN(value)) scrollToPage(value, true);
        }
      });
    }
    if (zoomInBtn) zoomInBtn.addEventListener('click', function () { applyZoom(zoom + ZOOM_STEP); });
    if (zoomOutBtn) zoomOutBtn.addEventListener('click', function () { applyZoom(zoom - ZOOM_STEP); });
    if (fitBtn) fitBtn.addEventListener('click', function () { applyZoom(1); });

    let ticking = false;
    window.addEventListener('scroll', function () {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(function () {
        updateCurrentPageFromScroll();
        ticking = false;
      });
    }, { passive: true });

    window.addEventListener('resize', function () {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(function () {
        const previous = baseWidth;
        recomputeBaseWidth();
        if (baseWidth !== previous) {
          const width = cssWidthForZoom();
          states.forEach(function (state) {
            state.wrapper.style.width = width + 'px';
            state.rendered = false;
          });
          refreshVisible();
        }
      }, 200);
    });
  }

  async function loadDocument() {
    if (!window.pdfjsLib) {
      showError('The document viewer library could not be loaded. Refresh the page and try again.');
      return;
    }
    if (!dataUrl) {
      showError('This document is not available.');
      return;
    }

    pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl;

    try {
      pdfDoc = await pdfjsLib.getDocument({
        url: dataUrl,
        withCredentials: true,
        disableAutoFetch: false,
        disableStream: false,
      }).promise;

      setupObserver();
      buildPages();
      setupEvents();
    } catch (error) {
      const name = error && error.name ? error.name : '';
      if (name === 'PasswordException') {
        showError('This PDF is password-protected and cannot be opened in the viewer.');
      } else {
        showError('The document could not be opened. Your viewing link may have expired — return to the content page and open it again.');
      }
      const placeholders = host.querySelectorAll('.pdf-page');
      placeholders.forEach(function (el) { el.remove(); });
    }
  }

  // Clear page-loading chrome that would otherwise remain behind errors.
  setToolbarEnabled(false);
  updateZoomLabel();
  loadDocument();
})();
