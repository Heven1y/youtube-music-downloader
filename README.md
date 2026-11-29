# YouTube Music Downloader

A local extension for Chrome, Edge, and Chromium. It adds a download button next to tracks in YouTube Music playlists and the play queue. Open the menu to see the available audio formats and save the track to your computer.

The extension supports **Windows, macOS, and Linux**. It runs a local downloader that uses `yt-dlp` to retrieve audio and FFmpeg to process the file. Load the extension from source in developer mode.

## Installation

Select **Code → Download ZIP** and extract the archive, or clone this repository. Run the installer from the folder that contains `install.py`.

### Windows

Install the dependencies in PowerShell with WinGet. [WinGet documentation](https://learn.microsoft.com/windows/package-manager/winget/)

```powershell
winget install --source winget --exact --id Python.Python.3.13 --scope user
winget install --source winget --exact --id yt-dlp.yt-dlp
winget install --source winget --exact --id Gyan.FFmpeg
winget install --source winget --exact --id DenoLand.Deno
```

If `Gyan.FFmpeg` is unavailable for your architecture, install `BtbN.FFmpeg.GPL.Shared` for FFmpeg and FFprobe on x64 or ARM64.

Reopen PowerShell, go to the project folder, and run the installer. The example uses Edge.

```powershell
py -3.13 .\install.py --browser edge
```

The installer checks that the local downloader starts and registers it for your Windows user account. If `py` is unavailable, run `python --version` to check your installation, then run `python .\install.py --browser edge`.

Files are saved to `%USERPROFILE%\Downloads\YouTube Music`.

### macOS

Install the dependencies with Homebrew and run the installer from the project folder. [Homebrew](https://brew.sh/)

```sh
brew install yt-dlp ffmpeg python
python3 install.py --browser edge
```

Files are saved to `~/Downloads/YouTube Music`.

### Linux

Install `python3`, a current version of `yt-dlp` with its EJS components, `deno`, `ffmpeg`, and `ffprobe`. Check that these commands are available in your terminal. [yt-dlp EJS setup guide](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

```sh
python3 install.py --browser chromium
```

The installer uses the default directories for stable browser releases. Files are saved to `~/Downloads/YouTube Music`.

### Load the extension in your browser

Pass the `--browser` value for the browser where you want to use the extension.

| Browser | Argument | Extensions page |
|---|---|---|
| Microsoft Edge | `edge` | `edge://extensions` |
| Google Chrome | `chrome` | `chrome://extensions` |
| Chromium | `chromium` | `chrome://extensions` |

1. Open the extensions page and enable **Developer mode**.
2. Click **Load unpacked** and select the project's `extension` folder.
3. Open or refresh the YouTube Music tab.

## Usage

Hover over a track in a playlist or the **Up next** queue and click the arrow next to the three-dot menu. On a track's own page, you can also open the extension popup and click **Choose format**.

| Format | What gets saved |
|---|---|
| Original audio | The best available audio stream in its original container |
| Opus (.opus) | An Opus stream in an Ogg container without re-encoding |
| M4A (AAC) | An AAC stream in an M4A container without re-encoding |
| High-quality MP3 | The best available stream converted to MP3 with the V0 variable bitrate preset |

Opus and M4A appear in the menu when YouTube provides a stream with the corresponding codec. Your last selected format is highlighted when available. The extension downloads one track at a time.

The extension adds the track title and artist when they are available. MP3, M4A, and Opus files can also include YouTube's artwork, cropped to a square at 600 × 600 pixels. If an original Opus stream is available in WebM, choose **Opus (.opus)** to embed the cover. Redownloading a track with a rectangular cover saves a separate copy with a square cover.

### Use a signed-in YouTube session

Enable **Use signed-in YouTube session** in the extension popup to let the local `yt-dlp` process read cookies from your browser profile. The setting is saved between sessions. If you have multiple profiles, find the folder name under **Profile Path** on `edge://version` or `chrome://version` and pass it to the installer with `--profile "Profile 2"`.

On macOS, if you grant one-time Keychain access, the system may prompt you twice, once when checking formats and again when downloading. On Windows, an open browser can block cookie access. If reading cookies fails, turn off the setting and reopen the format menu.

## Updating

1. Get the latest project files.
2. Run `install.py` again with the same browser and profile arguments.
3. If the browser uses a different copy of the `extension` folder, update the files there.
4. Click **Reload** on the extension card and refresh the YouTube Music tab.

## Troubleshooting

- **The local downloader exited without responding.** Run the installer again for your browser. If the issue persists, restart the browser and compare the extension ID on the extensions page with the ID printed by the installer.
- **The format list failed to load.** Check that the track opens in YouTube Music and update `yt-dlp` using the same method you used to install it.
- **Cookie access failed.** Check your profile name and YouTube Music sign-in. Turn off **Use signed-in YouTube session** to test downloads without signing in.

## Project structure

| Path | Purpose |
|---|---|
| `extension/` | Manifest V3 extension UI and messaging code |
| `install.py` | Registers the local downloader for the selected browser |
| `host.py` | Lists formats, downloads tracks, and processes audio |

The browser communicates with the local downloader through Native Messaging. [Chrome extension documentation](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging)
