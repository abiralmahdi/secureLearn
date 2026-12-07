(function () {
  'use strict';

  const modalEl = document.getElementById('shareModal');
  if (!modalEl) return;

  const searchUrl = modalEl.dataset.searchUrl;
  const contentId = modalEl.dataset.contentId;
  const searchInput = document.getElementById('shareStudentSearch');
  const resultsEl = document.getElementById('shareSearchResults');
  const selectedCountEl = document.getElementById('shareSelectedCount');
  const reviewBtn = document.getElementById('shareReviewBtn');
  const backBtn = document.getElementById('shareBackBtn');
  const confirmBtn = document.getElementById('shareConfirmBtn');
  const stepSearch = document.getElementById('shareStepSearch');
  const stepConfirm = document.getElementById('shareStepConfirm');
  const previewList = document.getElementById('sharePreviewList');
  const hiddenInputs = document.getElementById('shareHiddenInputs');
  const clearBtn = document.getElementById('shareClearSelection');
  const shareForm = document.getElementById('shareForm');

  const selected = new Map();
  let debounceTimer = null;
  let activeRequest = null;

  function updateCounts() {
    selectedCountEl.textContent = String(selected.size);
    reviewBtn.disabled = selected.size === 0;
  }

  function setResultsHint(text, spinner) {
    resultsEl.replaceChildren();
    const div = document.createElement('div');
    div.className = 'search-hint';
    if (spinner) {
      const icon = document.createElement('span');
      icon.className = 'spinner-border spinner-border-sm me-2';
      icon.setAttribute('aria-hidden', 'true');
      div.appendChild(icon);
    }
    div.appendChild(document.createTextNode(text));
    resultsEl.appendChild(div);
  }

  function makeStudentRow(student) {
    const label = document.createElement('label');
    label.className = 'share-student';
    label.style.cursor = student.already_shared ? 'default' : 'pointer';

    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.className = 'form-check-input mt-0';
    checkbox.value = String(student.id);
    checkbox.disabled = Boolean(student.already_shared);
    checkbox.checked = selected.has(String(student.id));
    if (!checkbox.disabled) {
      checkbox.addEventListener('change', function () {
        if (checkbox.checked) {
          selected.set(String(student.id), student);
        } else {
          selected.delete(String(student.id));
        }
        updateCounts();
      });
    }

    const avatar = document.createElement('span');
    avatar.className = 'avatar';
    avatar.style.width = '34px';
    avatar.style.height = '34px';
    avatar.style.fontSize = '0.75rem';
    const name = student.full_name || student.username || '?';
    avatar.textContent = name.trim().charAt(0).toUpperCase();

    const info = document.createElement('span');
    info.className = 'flex-grow-1 min-w-0';
    const nameDiv = document.createElement('span');
    nameDiv.className = 's-name d-block text-truncate';
    nameDiv.textContent = student.full_name || student.username;
    const subDiv = document.createElement('span');
    subDiv.className = 's-sub d-block text-truncate';
    subDiv.textContent = '@' + student.username + ' · ' + student.email +
      (student.contact_number ? ' · ' + student.contact_number : '');
    info.appendChild(nameDiv);
    info.appendChild(subDiv);

    label.appendChild(checkbox);
    label.appendChild(avatar);
    label.appendChild(info);

    if (student.already_shared) {
      const badge = document.createElement('span');
      badge.className = 'badge badge-soft-success ms-2';
      badge.textContent = 'Has access';
      label.appendChild(badge);
    }
    return label;
  }

  function performSearch(query) {
    if (activeRequest) activeRequest.abort();
    activeRequest = new AbortController();
    setResultsHint('Searching…', true);

    const url = new URL(searchUrl, window.location.origin);
    url.searchParams.set('q', query);
    url.searchParams.set('content', contentId);

    fetch(url.toString(), {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
      signal: activeRequest.signal,
    })
      .then(function (response) {
        if (!response.ok) throw new Error('Search failed');
        return response.json();
      })
      .then(function (data) {
        resultsEl.replaceChildren();
        if (!data.results || data.results.length === 0) {
          setResultsHint('No active students matched “' + query + '”.');
          return;
        }
        data.results.forEach(function (student) {
          resultsEl.appendChild(makeStudentRow(student));
        });
      })
      .catch(function (error) {
        if (error.name === 'AbortError') return;
        setResultsHint('Could not search students. Please try again.');
      });
  }

  if (searchInput) {
    searchInput.addEventListener('input', function () {
      const query = searchInput.value.trim();
      window.clearTimeout(debounceTimer);
      if (query.length < 1) {
        setResultsHint('Start typing to search registered students.');
        return;
      }
      debounceTimer = window.setTimeout(function () {
        performSearch(query);
      }, 250);
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener('click', function () {
      selected.clear();
      updateCounts();
      if (searchInput && searchInput.value.trim()) {
        performSearch(searchInput.value.trim());
      }
    });
  }

  if (reviewBtn) {
    reviewBtn.addEventListener('click', function () {
      if (selected.size === 0) return;
      previewList.replaceChildren();
      hiddenInputs.replaceChildren();
      Array.from(selected.values())
        .sort(function (a, b) { return (a.full_name || '').localeCompare(b.full_name || ''); })
        .forEach(function (student) {
          const li = document.createElement('li');
          const left = document.createElement('span');
          left.textContent = (student.full_name || student.username) + ' (@' + student.username + ')';
          const right = document.createElement('span');
          right.className = 'text-muted';
          right.textContent = student.email;
          li.appendChild(left);
          li.appendChild(right);
          previewList.appendChild(li);

          const input = document.createElement('input');
          input.type = 'hidden';
          input.name = 'student_ids';
          input.value = String(student.id);
          hiddenInputs.appendChild(input);
        });
      stepSearch.hidden = true;
      stepConfirm.hidden = false;
      reviewBtn.hidden = true;
      backBtn.hidden = false;
      confirmBtn.hidden = false;
    });
  }

  if (backBtn) {
    backBtn.addEventListener('click', function () {
      stepConfirm.hidden = true;
      stepSearch.hidden = false;
      reviewBtn.hidden = false;
      backBtn.hidden = true;
      confirmBtn.hidden = true;
    });
  }

  if (shareForm) {
    shareForm.addEventListener('submit', function (event) {
      if (selected.size === 0) {
        event.preventDefault();
        return;
      }
      confirmBtn.disabled = true;
      confirmBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Sharing…';
    });
  }

  modalEl.addEventListener('hidden.bs.modal', function () {
    selected.clear();
    updateCounts();
    stepSearch.hidden = false;
    stepConfirm.hidden = true;
    reviewBtn.hidden = false;
    backBtn.hidden = true;
    confirmBtn.hidden = true;
    confirmBtn.disabled = false;
    confirmBtn.innerHTML = '<i class="bi bi-share me-1"></i> Confirm &amp; share';
    if (searchInput) searchInput.value = '';
    setResultsHint('Start typing to search registered students.');
  });

  // ---------------------------------------------------------------------
  // Shared-student table: live filter and select-all for revocation
  // ---------------------------------------------------------------------
  const listSearch = document.getElementById('sharedListSearch');
  const table = document.getElementById('sharedStudentsTable');
  if (listSearch && table) {
    listSearch.addEventListener('input', function () {
      const term = listSearch.value.trim().toLowerCase();
      table.querySelectorAll('tbody tr').forEach(function (row) {
        row.hidden = term.length > 0 && !row.textContent.toLowerCase().includes(term);
      });
    });
  }

  const selectAll = document.getElementById('revokeSelectAll');
  const revokeBoxes = function () {
    return Array.from(document.querySelectorAll('.revoke-checkbox'));
  };
  if (selectAll) {
    selectAll.addEventListener('change', function () {
      revokeBoxes().forEach(function (box) {
        if (!box.closest('tr').hidden) box.checked = selectAll.checked;
      });
    });
  }
  document.querySelectorAll('.revoke-checkbox').forEach(function (box) {
    box.addEventListener('change', function () {
      if (!selectAll) return;
      const boxes = revokeBoxes();
      const checked = boxes.filter(function (x) { return x.checked; }).length;
      selectAll.checked = checked === boxes.length && boxes.length > 0;
      selectAll.indeterminate = checked > 0 && checked < boxes.length;
    });
  });
})();
