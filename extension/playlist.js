(() => {
  const ROW = [
    "ytmusic-player-queue-item",
    "ytmusic-playlist-shelf-renderer ytmusic-responsive-list-item-renderer",
  ].join(", ");
  const MENU = "ytmusic-menu-renderer, #menu";
  const MENU_TRIGGER = "#button-shape > button, .dropdown-trigger, [aria-haspopup], #menu-button";
  const pendingRows = new Set();
  const requests = new Map();
  const resetTimers = new WeakMap();
  let batchPending = false;
  let errorNotice;
  let hideError;

  function showError(message) {
    if (!errorNotice) {
      errorNotice = document.createElement("div");
      errorNotice.className = "ytmd-download-notice";
      errorNotice.setAttribute("role", "status");
      document.body.append(errorNotice);
    }
    errorNotice.hidden = false;
    errorNotice.textContent = message;
    clearTimeout(hideError);
    hideError = setTimeout(() => { errorNotice.hidden = true; }, 5500);
  }

  function paint(button, state, label, detail = "") {
    button.dataset.state = state;
    button.title = detail ? chrome.i18n.getMessage("track_status_detail", [label, detail]) : label;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-busy", String(state === "running"));
    button.setAttribute("aria-disabled", String(state === "running"));
    button.textContent = { idle: "↓", running: "", done: "✓", error: "!" }[state];
  }

  function finish(requestId, job) {
    const button = requests.get(requestId);
    if (!button) return;
    requests.delete(requestId);
    delete button.dataset.ytmdRequest;
    paint(button, job.phase, job.label, job.detail);
    if (job.phase === "error") showError(button.title);
    const timer = setTimeout(() => paint(button, "idle", chrome.i18n.getMessage("download_track")), 5000);
    resetTimers.set(button, timer);
  }

  async function download(button, requestId, { track, useSession }, audioFormat) {
    if (!button.isConnected || button.dataset.state === "running") return;
    clearTimeout(resetTimers.get(button));
    requests.set(requestId, button);
    paint(button, "running", chrome.i18n.getMessage("downloading_row"));
    try {
      const response = await chrome.runtime.sendMessage({
        type: "download-row", requestId, ...track, audioFormat, useSession,
      });
      if (!response?.accepted) {
        finish(requestId, { phase: "error", label: chrome.i18n.getMessage("download_start_failed"), detail: response?.detail });
      }
    } catch (error) {
      finish(requestId, {
        phase: "error",
        label: chrome.i18n.getMessage("download_start_failed"),
        detail: /context invalidated/i.test(error.message)
          ? chrome.i18n.getMessage("refresh_tab_after_update")
          : error.message,
      });
    }
  }

  function chooseFormat(button) {
    if (button.dataset.state === "running") return;
    const requestId = crypto.randomUUID();
    void ytmdFormatMenu.open(button, {
      async load() {
        button.dataset.ytmdRequest = requestId;
        try {
          return await chrome.runtime.sendMessage({ type: "row-formats", requestId });
        } finally {
          if (button.dataset.ytmdRequest === requestId) delete button.dataset.ytmdRequest;
        }
      },
      choose(result, format) {
        return download(button, requestId, result, format);
      },
    });
  }

  function align(row, button) {
    const menu = row.querySelector(MENU);
    const trigger = menu?.querySelector(MENU_TRIGGER) ?? menu?.querySelector("#button") ?? menu;
    const controlRect = trigger?.getBoundingClientRect();
    if (!controlRect?.width || !controlRect.height) {
      button.style.removeProperty("--ytmd-right");
      button.style.removeProperty("--ytmd-top");
      return;
    }
    const rowRect = row.getBoundingClientRect();
    // Some playlist rows also show like/dislike controls to the left of the menu.
    const neighboringControls = [...menu.querySelectorAll("button")]
      .map((anchor) => anchor.getBoundingClientRect())
      .filter((rect) => rect.width && rect.height && rect.right <= controlRect.left + 2 &&
        rect.top < controlRect.bottom && rect.bottom > controlRect.top);
    const left = Math.min(controlRect.left, ...neighboringControls.map((rect) => rect.left));
    button.style.setProperty("--ytmd-right", `${Math.max(0, rowRect.right - left + 4)}px`);
    button.style.setProperty("--ytmd-top", `${controlRect.top - rowRect.top + controlRect.height / 2}px`);
  }

  function enableRow(row) {
    if (!row.isConnected || !row.querySelector(MENU) ||
        row.querySelector(":scope > .ytmd-download-track")) {
      return;
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "ytmd-download-track";
    button.setAttribute("aria-expanded", "false");
    paint(button, "idle", chrome.i18n.getMessage("download_track"));

    for (const type of ["pointerdown", "mousedown", "keydown", "keyup", "dblclick"]) {
      button.addEventListener(type, (event) => event.stopPropagation());
    }
    button.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (event.isTrusted) chooseFormat(button);
    });
    row.addEventListener("pointerenter", () => align(row, button));
    button.addEventListener("focus", () => align(row, button));

    row.classList.add("ytmd-track-row");
    row.append(button);
    if (row.matches(":hover")) align(row, button);
  }

  function collect(node) {
    if (!(node instanceof Element)) return;
    const enclosingRow = node.closest(ROW);
    if (enclosingRow) pendingRows.add(enclosingRow);
    else node.querySelectorAll(ROW).forEach((row) => pendingRows.add(row));
  }

  function schedule() {
    if (batchPending || pendingRows.size === 0) return;
    batchPending = true;
    requestAnimationFrame(() => {
      batchPending = false;
      pendingRows.forEach(enableRow);
      pendingRows.clear();
    });
  }

  chrome.runtime.onMessage.addListener((message) => {
    if (message?.type === "row-job") finish(message.requestId, message.job);
  });

  collect(document.body);
  schedule();
  new MutationObserver((changes) => {
    for (const change of changes) {
      const row = change.target.closest?.(ROW);
      if (row) pendingRows.add(row);
      change.addedNodes.forEach(collect);
    }
    schedule();
  }).observe(document.body, { childList: true, subtree: true });
})();
