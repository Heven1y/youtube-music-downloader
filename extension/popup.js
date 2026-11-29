const trackLabel = document.querySelector("#track");
const downloadButton = document.querySelector("#download");
const formats = document.querySelector("#formats");
const useSession = document.querySelector("#use-session");
const downloadFolder = document.querySelector("#download-folder");
const chooseFolderButton = document.querySelector("#choose-folder");
const resetFolderButton = document.querySelector("#reset-folder");
const folderPickerError = document.querySelector("#folder-picker-error");
const jobPanel = document.querySelector("#job");
const statusLabel = document.querySelector("#status");
const detailLabel = document.querySelector("#detail");

document.documentElement.lang = chrome.i18n.getMessage("interface_language");
for (const element of document.querySelectorAll("[data-i18n]")) {
  element.textContent = chrome.i18n.getMessage(element.dataset.i18n);
}

let track;
let job;
let submitting = false;
let settingsReady = false;
let pendingSettings = Promise.resolve();
let folder = "";
let folderPicker;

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
  return { videoId, title: title && title !== "YouTube Music" ? title : chrome.i18n.getMessage("current_track") };
}

function render() {
  trackLabel.textContent = track?.title ?? chrome.i18n.getMessage("playlist_hint");
  const running = job?.phase === "running";
  downloadButton.disabled = !track || !settingsReady || submitting || running;
  useSession.disabled = !settingsReady;
  downloadFolder.textContent = folder || chrome.i18n.getMessage("download_folder");
  chooseFolderButton.disabled = !settingsReady || !!folderPicker?.pending;
  resetFolderButton.disabled = chooseFolderButton.disabled || !folder;
  folderPickerError.textContent = folderPicker?.error ?? "";
  folderPickerError.hidden = !folderPicker?.error;
  downloadButton.textContent = chrome.i18n.getMessage(running ? "downloading" : "choose_format");

  jobPanel.hidden = !job;
  if (!job) return;

  jobPanel.dataset.phase = job.phase;
  statusLabel.textContent = job.label;
  detailLabel.textContent = job.detail ?? "";
  detailLabel.hidden = !job.detail;
}

function saveSettings(update) {
  pendingSettings = pendingSettings.catch(() => {}).then(() => chrome.storage.local.set(update));
  void pendingSettings.catch((error) => {
    job = { phase: "error", label: chrome.i18n.getMessage("settings_save_failed"), detail: error.message };
    render();
  });
}

useSession.addEventListener("change", () => {
  ytmdFormatMenu.close();
  saveSettings({ useSession: useSession.checked });
});

chooseFolderButton.addEventListener("click", async () => {
  try {
    await chrome.runtime.sendMessage({ type: "choose-folder" });
  } catch (error) {
    folderPicker = { error: error.message };
    render();
  }
});
resetFolderButton.addEventListener("click", () => {
  saveSettings({ downloadFolder: "" });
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
    await pendingSettings;
    const result = await chrome.runtime.sendMessage({ type: "download", ...track, audioFormat, useSession });
    if (!result?.accepted) {
      job = { phase: "error", label: chrome.i18n.getMessage("download_start_failed"), detail: result?.detail };
    }
  } catch (error) {
    job = { phase: "error", label: chrome.i18n.getMessage("download_start_failed"), detail: error.message };
  } finally {
    submitting = false;
    render();
  }
}

let receivedJobUpdate = false;
let receivedFolderUpdate = false;
let receivedPickerUpdate = false;
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && changes.job) {
    receivedJobUpdate = true;
    job = changes.job.newValue;
    render();
  }
  if (area === "local" && changes.downloadFolder) {
    receivedFolderUpdate = true;
    folder = changes.downloadFolder.newValue ?? "";
    render();
  }
  if (area === "session" && changes.folderPicker) {
    receivedPickerUpdate = true;
    folderPicker = changes.folderPicker.newValue;
    render();
  }
});

render();
try {
  const [tabs, saved, settings] = await Promise.all([
    chrome.tabs.query({ active: true, currentWindow: true }),
    chrome.storage.session.get(["job", "folderPicker"]),
    chrome.storage.local.get({ useSession: false, downloadFolder: "" }),
  ]);
  track = trackFromTab(tabs[0]);
  useSession.checked = settings.useSession === true;
  if (!receivedFolderUpdate) folder = settings.downloadFolder;
  if (!receivedPickerUpdate) folderPicker = saved.folderPicker;
  settingsReady = true;
  if (!receivedJobUpdate) job = saved.job;
} catch (error) {
  job = { phase: "error", label: chrome.i18n.getMessage("popup_open_failed"), detail: error.message };
}
render();
