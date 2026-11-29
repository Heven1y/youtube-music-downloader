const HOST = "com.heven1y.youtube_music_downloader";
const POPUP_URL = chrome.runtime.getURL("popup.html");
const MUSIC_ORIGIN = "https://music.youtube.com";
const SETTINGS = { audioFormat: "mp3", useSession: false };

const FORMATS = ["original", "opus", "m4a", "mp3"];
const UPDATE_HOST = chrome.i18n.getMessage("update_host");
let busy = false;
let choosingFolder = false;

async function chooseFolder() {
  if (choosingFolder) return { accepted: false };
  choosingFolder = true;
  try {
    await chrome.storage.session.set({ folderPicker: { pending: true } });
    const result = await callHost({ operation: "choose-folder" });
    if (result.downloadFolder) {
      await chrome.storage.local.set({ downloadFolder: result.downloadFolder });
    }
    await chrome.storage.session.remove("folderPicker");
    return { accepted: true };
  } catch (error) {
    await chrome.storage.session.set({ folderPicker: { error: error.message } });
    return { accepted: false };
  } finally {
    choosingFolder = false;
  }
}

function validVideoId(value) {
  return typeof value === "string" && /^[\w-]{11}$/.test(value);
}

function callHost(request) {
  return new Promise((resolve, reject) => {
    const port = chrome.runtime.connectNative(HOST);
    port.onMessage.addListener((reply) => {
      if (reply?.protocol !== 3) reject(new Error(UPDATE_HOST));
      else if (!reply.ok) reject(new Error(reply.error || chrome.i18n.getMessage("unexpected_download_error")));
      else resolve(reply);
      port.disconnect();
    });
    port.onDisconnect.addListener(() => {
      const error = chrome.runtime.lastError?.message;
      reject(new Error(error?.includes("native messaging host")
        ? chrome.i18n.getMessage("host_update_error", [UPDATE_HOST, error])
        : error ?? chrome.i18n.getMessage("host_no_response")));
    });
    try {
      port.postMessage({ ...request, locale: chrome.i18n.getUILanguage() });
    } catch (error) {
      reject(error);
      port.disconnect();
    }
  });
}

async function inspectTrack(track) {
  if (!validVideoId(track?.videoId)) {
    return { accepted: false, detail: chrome.i18n.getMessage("track_id_missing") };
  }
  const settings = await chrome.storage.local.get(SETTINGS);
  const useSession = settings.useSession === true;
  const reply = await callHost({ operation: "formats", mediaId: track.videoId, useSession });
  return { accepted: true, track, formats: reply.formats, preferred: settings.audioFormat, useSession };
}

async function completeDownload(request, notify) {
  let job;
  try {
    const reply = await callHost(request);
    job = {
      phase: "done",
      label: chrome.i18n.getMessage(reply.alreadyExists ? "file_exists" : "file_saved"),
      detail: reply.coverEmbedded ? chrome.i18n.getMessage("file_with_cover", reply.filename) : reply.filename,
    };
  } catch (error) {
    job = { phase: "error", label: chrome.i18n.getMessage("download_failed"), detail: error.message };
  }
  try {
    await chrome.storage.session.set({ job });
  } finally {
    busy = false;
    notify?.(job);
  }
}

async function download({ videoId, title, audioFormat, useSession }, notify) {
  if (!validVideoId(videoId) || !FORMATS.includes(audioFormat) || typeof useSession !== "boolean") {
    return { accepted: false, detail: chrome.i18n.getMessage("invalid_download_options") };
  }
  if (busy) return { accepted: false, detail: chrome.i18n.getMessage("download_busy") };

  busy = true;
  const label = chrome.i18n.getMessage(audioFormat === "mp3" ? "downloading_mp3" : "downloading_audio");
  let downloadFolder;
  try {
    ({ downloadFolder } = await chrome.storage.local.get({ downloadFolder: "" }));
    await chrome.storage.local.set({ audioFormat });
    await chrome.storage.session.set({ job: { phase: "running", label, detail: String(title ?? "").slice(0, 250) } });
  } catch (error) {
    busy = false;
    return { accepted: false, detail: error.message };
  }

  const operation = downloadFolder ? "download-to-folder" : "download";
  void completeDownload({ operation, mediaId: videoId, audioFormat, useSession, downloadFolder }, notify);
  return { accepted: true };
}

// This function runs in YouTube Music's page world to read the selected Polymer component.
function readTrackRow(requestId) {
  const button = document.querySelector(`[data-ytmd-request="${requestId}"]`);
  const row = button?.closest("ytmusic-player-queue-item, ytmusic-responsive-list-item-renderer");
  if (!row) return null;

  const data = row.data ?? row.__data?.data;
  const playButton = row.querySelector("ytmusic-play-button-renderer");
  const playData = playButton?.data ?? playButton?.__data?.data;
  const renderers = [
    data,
    data?.playlistPanelVideoRenderer,
    data?.primaryRenderer?.playlistPanelVideoRenderer,
    data?.playlistPanelVideoWrapperRenderer?.primaryRenderer?.playlistPanelVideoRenderer,
    data?.musicResponsiveListItemRenderer,
  ].filter(Boolean);
  const candidates = renderers.flatMap((item) => [
    item.videoId,
    item.playlistItemData?.videoId,
    item.navigationEndpoint?.watchEndpoint?.videoId,
    item.overlay?.musicItemThumbnailOverlayRenderer?.content?.musicPlayButtonRenderer
      ?.playNavigationEndpoint?.watchEndpoint?.videoId,
    item.flexColumns?.[0]?.musicResponsiveListItemFlexColumnRenderer?.text?.runs?.[0]
      ?.navigationEndpoint?.watchEndpoint?.videoId,
  ]);
  candidates.push(
    playData?.playNavigationEndpoint?.watchEndpoint?.videoId,
    row.getAttribute("video-id"),
  );
  const titleLink = row.querySelector(".song-title a[href], .title a[href]");
  if (titleLink) {
    const url = new URL(titleLink.href, location.href);
    if (url.origin === location.origin && url.pathname === "/watch") candidates.push(url.searchParams.get("v"));
  }

  const videoId = candidates.find((value) => typeof value === "string" && /^[\w-]{11}$/.test(value));
  if (!videoId) return null;
  const title = row.querySelector(".song-title, .title, .flex-columns yt-formatted-string")
    ?.textContent.trim();
  return { videoId, title };
}

async function inspectRow(requestId, sender) {
  const [injection] = await chrome.scripting.executeScript({
    target: { tabId: sender.tab.id, frameIds: [0] },
    world: "MAIN",
    func: readTrackRow,
    args: [requestId],
  });
  const track = injection?.result;
  if (track && !track.title) track.title = chrome.i18n.getMessage("track_fallback");
  return inspectTrack(track);
}

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  let operation;
  if (sender.url === POPUP_URL && message?.type === "formats") {
    operation = inspectTrack({ videoId: message.videoId, title: message.title });
  } else if (sender.url === POPUP_URL && message?.type === "choose-folder") {
    operation = chooseFolder();
  } else if (sender.url === POPUP_URL && message?.type === "download") {
    operation = download(message);
  } else if (sender.frameId === 0 && sender.origin === MUSIC_ORIGIN &&
      Number.isInteger(sender.tab?.id) && typeof message?.requestId === "string" &&
      /^[\da-f-]{36}$/.test(message.requestId)) {
    const { requestId } = message;
    if (message.type === "row-formats") {
      operation = inspectRow(requestId, sender);
    } else if (message.type === "download-row") {
      const target = sender.documentId ? { documentId: sender.documentId } : { frameId: 0 };
      operation = download(message, (job) => {
        // The tab can be closed during a download. The toolbar popup still shows the result.
        void chrome.tabs.sendMessage(sender.tab.id, { type: "row-job", requestId, job }, target).catch(() => {});
      });
    }
  }
  if (!operation) return false;
  operation.then(respond, (error) => {
    respond({ accepted: false, detail: error.message });
  });
  return true;
});
