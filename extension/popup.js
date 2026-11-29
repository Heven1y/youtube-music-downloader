const trackLabel = document.querySelector("#track");
const downloadButton = document.querySelector("#download");
const formats = document.querySelector("#formats");
const useSession = document.querySelector("#use-session");
const jobPanel = document.querySelector("#job");
const statusLabel = document.querySelector("#status");
const detailLabel = document.querySelector("#detail");

let track;
let job;
let submitting = false;
let settingsReady = false;
let pendingSettings = Promise.resolve();

function trackFromTab(tab) {
  if (!tab?.url) return null;

  const url = new URL(tab.url);
  const videoId = url.searchParams.get("v");
  if (url.origin !== "https://music.youtube.com" ||
      url.pathname !== "/watch" ||
      !/^[\w-]{11}$/.test(videoId ?? "")) {
    return null;
  }

  const title = tab.title?.replace(/\s+-\s+YouTube Music$/i, "").trim();
  return { videoId, title: title && title !== "YouTube Music" ? title : "Открытый трек" };
}

function render() {
  trackLabel.textContent = track?.title ?? "В плейлисте используйте кнопку рядом с троеточием.";
  const running = job?.phase === "running";
  downloadButton.disabled = !track || !settingsReady || submitting || running;
  useSession.disabled = !settingsReady;
  downloadButton.textContent = running ? "Скачивается…" : "Выбрать формат ↓";

  jobPanel.hidden = !job;
  if (!job) return;

  jobPanel.dataset.phase = job.phase;
  statusLabel.textContent = job.label;
  detailLabel.textContent = job.detail ?? "";
  detailLabel.hidden = !job.detail;
}

function saveSettings(update) {
  pendingSettings = chrome.storage.local.set(update);
  void pendingSettings.catch((error) => {
    job = { phase: "error", label: "Не удалось сохранить настройки", detail: error.message };
    render();
  });
}

useSession.addEventListener("change", () => {
  ytmdFormatMenu.close();
  saveSettings({ useSession: useSession.checked });
});

downloadButton.addEventListener("click", () => {
  if (downloadButton.disabled) return;

  void ytmdFormatMenu.open(downloadButton, {
    mount: formats,
    async load() {
      await pendingSettings;
      return chrome.runtime.sendMessage({ type: "formats", ...track });
    },
    choose: startDownload,
  });
});

async function startDownload({ track, useSession }, audioFormat) {
  submitting = true;
  render();
  try {
    const result = await chrome.runtime.sendMessage({ type: "download", ...track, audioFormat, useSession });
    if (!result?.accepted) {
      job = { phase: "error", label: "Не удалось начать", detail: result?.detail };
    }
  } catch (error) {
    job = { phase: "error", label: "Не удалось начать", detail: error.message };
  } finally {
    submitting = false;
    render();
  }
}

let receivedJobUpdate = false;
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && changes.job) {
    receivedJobUpdate = true;
    job = changes.job.newValue;
    render();
  }
});

render();
try {
  const [tabs, saved, settings] = await Promise.all([
    chrome.tabs.query({ active: true, currentWindow: true }),
    chrome.storage.session.get("job"),
    chrome.storage.local.get({ useSession: false }),
  ]);
  track = trackFromTab(tabs[0]);
  useSession.checked = settings.useSession === true;
  settingsReady = true;
  if (!receivedJobUpdate) job = saved.job;
} catch (error) {
  job = { phase: "error", label: "Не удалось открыть расширение", detail: error.message };
}
render();
