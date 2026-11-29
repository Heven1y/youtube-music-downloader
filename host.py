"""Native messaging host for the YouTube Music Downloader extension."""

from __future__ import annotations

from base64 import b64encode
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory


MESSAGE_HEADER = struct.Struct("=I")
MAX_REQUEST_SIZE = 4096
NATIVE_FORMATS = {
    "opus": ("bestaudio[acodec=opus]", ".opus"),
    "m4a": ("bestaudio[acodec^=mp4a]/bestaudio[acodec^=aac]", ".m4a"),
}
COVER_FORMATS = {".mp3", ".m4a", ".opus"}
SOURCE_LOCALES = Path(__file__).resolve().parent / "extension" / "_locales"
SUPPORTED_LANGUAGES = ("en", "ru")
language = "en"


def installed_catalog_name(code):
    return "messages.json" if code == "en" else f"messages.{code}.json"


def set_language(locale_name):
    global language
    code = re.split(r"[-_]", locale_name.lower(), maxsplit=1)[0] if isinstance(locale_name, str) else ""
    if code == "russian":
        code = "ru"
    language = code if code in SUPPORTED_LANGUAGES else "en"


@lru_cache(maxsize=len(SUPPORTED_LANGUAGES))
def load_messages(code):
    source_catalog = SOURCE_LOCALES / code / "messages.json"
    catalog = source_catalog if source_catalog.is_file() else Path(__file__).resolve().with_name(
        installed_catalog_name(code)
    )
    if code != "en" and not catalog.is_file():
        return {}
    return json.loads(catalog.read_text(encoding="utf-8"))


def message(key, **values):
    entry = load_messages(language).get(key) or load_messages("en")[key]
    return entry["message"].format(**values)


def read_request():
    stream = sys.stdin.buffer
    header = stream.read(MESSAGE_HEADER.size)
    if not header:
        return None
    if len(header) != MESSAGE_HEADER.size:
        raise ValueError(message("host_incomplete_header"))

    size, = MESSAGE_HEADER.unpack(header)
    if not 0 < size <= MAX_REQUEST_SIZE:
        raise ValueError(message("host_invalid_size"))
    raw = stream.read(size)
    if len(raw) != size:
        raise ValueError(message("host_incomplete_message"))
    try:
        request = json.loads(raw)
    except (ValueError, UnicodeError) as error:
        raise ValueError(message("host_invalid_message")) from error
    if not isinstance(request, dict):
        raise ValueError(message("host_invalid_message"))
    return request


def send_result(result):
    body = json.dumps(result, ensure_ascii=False).encode("utf-8")
    stream = sys.stdout.buffer
    stream.write(MESSAGE_HEADER.pack(len(body)))
    stream.write(body)
    stream.flush()


def prepare_windows():
    if sys.platform != "win32":
        return

    import msvcrt

    msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
    msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    binary_dirs = json.loads(Path(__file__).with_name("windows-path.json").read_text(encoding="ascii"))
    os.environ["PATH"] = os.pathsep.join([*binary_dirs, os.environ.get("PATH", "")])


def track_command(video_id, use_session):
    if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError(message("invalid_track_id"))
    if not isinstance(use_session, bool):
        raise ValueError(message("invalid_download_options"))
    command = [
        "yt-dlp", "--ignore-config", "--no-plugin-dirs", "--no-playlist",
        "--no-progress", "--socket-timeout", "25", "--retries", "2",
    ]
    if use_session:
        cookie_source = sys.argv[1] if len(sys.argv) > 1 else ""
        if not re.fullmatch(r"(chrome|chromium|edge)(:(Default|Profile [0-9]+))?", cookie_source):
            raise RuntimeError(message("host_reinstall_browser"))
        command += ["--cookies-from-browser", cookie_source]
    return command, ["--", f"https://music.youtube.com/watch?v={video_id}"]


def run_tool(command, timeout, timeout_message):
    tool = command[0]
    if sys.platform == "win32" and tool == "yt-dlp":
        zipapp = Path(sys.executable).parent / "bin" / "yt-dlp.pyz"
        if zipapp.is_file():
            command = [sys.executable, "-I", "-X", "utf8", str(zipapp), *command[1:]]
    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except FileNotFoundError as error:
        raise RuntimeError(message("host_tool_missing", tool=tool)) from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(timeout_message) from error
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        errors = [line for line in lines if line.startswith("ERROR:")]
        detail = errors or lines
        raise RuntimeError(detail[-1][-600:] if detail else message("host_tool_failed", tool=tool))
    return result.stdout


def list_formats(video_id, use_session):
    command, url = track_command(video_id, use_session)
    response = run_tool(
        command + ["--simulate", "--dump-single-json", "--format", "bestaudio/best"] + url,
        70, message("host_formats_timeout"),
    )
    info = json.loads(response.strip().rsplit("\n", 1)[-1])
    formats = info.get("formats") or []
    audio_only = [
        item for item in formats
        if item.get("vcodec") == "none" and item.get("acodec") not in (None, "none")
        and item.get("has_drm") is not True
    ]
    choices = []
    if audio_only:
        # yt-dlp reports the selected audio format at the top level.
        codec = str(info.get("acodec") or "").split(".")[0]
        container = str(info.get("ext") or "")
        choices.append({
            "id": "original",
            "codec": "aac" if codec == "mp4a" else codec[:12],
            "container": container[:12],
        })
    if any(item["acodec"] == "opus" for item in audio_only):
        choices.append({"id": "opus"})
    if any(item["acodec"].startswith(("mp4a", "aac")) for item in audio_only):
        choices.append({"id": "m4a"})
    if any(item.get("acodec") not in (None, "none") and item.get("has_drm") is not True for item in formats):
        choices.append({"id": "mp3"})
    if not choices:
        raise RuntimeError(message("host_no_audio_streams"))
    return {"formats": choices}


def image_streams(path):
    response = run_tool(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_streams", "-of", "json", str(path)],
        15, message("host_cover_probe_timeout"),
    )
    return json.loads(response).get("streams", [])


def attach_cover(source, thumbnail):
    image = source.with_name("artwork.jpg")
    run_tool(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(thumbnail),
         "-vf", "crop='min(iw,ih)':'min(iw,ih)':exact=1,scale=600:600,setsar=1",
         "-frames:v", "1", "-q:v", "4", str(image)],
        25, message("host_cover_prepare_timeout"),
    )

    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(source)]
    if source.suffix == ".opus":
        # Ogg Opus stores cover art in a Vorbis comment containing a FLAC picture block.
        image_data = image.read_bytes()
        dimensions = image_streams(image)[0]
        mime = b"image/jpeg"
        picture = (
            struct.pack(">II", 3, len(mime)) + mime
            + struct.pack(">IIIIII", 0, dimensions["width"], dimensions["height"], 24, 0, len(image_data))
            + image_data
        )
        metadata = source.with_name("artwork.ffmeta")
        metadata.write_bytes(b";FFMETADATA1\nMETADATA_BLOCK_PICTURE=" + b64encode(picture) + b"\n")
        command += [
            "-f", "ffmetadata", "-i", str(metadata), "-map", "0:a:0", "-map_metadata", "0",
            "-map_metadata:s:a:0", "0:s:a:0", "-map_metadata:s:a:0", "1:g", "-c:a", "copy",
        ]
    else:
        command += [
            "-i", str(image), "-map", "0:a:0", "-map", "1:v:0", "-map_metadata", "0",
            "-c", "copy", "-disposition:v:0", "attached_pic",
            "-metadata:s:v:0", f"title={message('cover_title')}",
            # FFmpeg uses the exact comment to set the ID3 picture type.
            "-metadata:s:v:0", "comment=Cover (front)",
        ]
        if source.suffix == ".mp3":
            command += ["-id3v2_version", "3"]

    tagged = source.with_name("with-artwork" + source.suffix)
    run_tool(command + [str(tagged)], 40, message("host_cover_embed_timeout"))
    tagged.replace(source)


def cover_shape(path):
    try:
        for stream in image_streams(path):
            if stream.get("disposition", {}).get("attached_pic"):
                width, height = stream.get("width"), stream.get("height")
                if width and height:
                    return "square" if width == height else "rectangle"
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def save_download(source, destination):
    try:
        if sys.platform == "win32":
            source.rename(destination)
        else:
            os.link(source, destination)
    except FileExistsError as error:
        if destination.is_symlink() or not destination.is_file():
            raise RuntimeError(message("host_destination_in_use", filename=destination.name)) from error
        return True
    return False


def choose_download_folder():
    title = message("download_folder_label")
    environment = os.environ.copy()
    environment["YTMD_FOLDER_TITLE"] = title
    cancel_codes = ()
    if sys.platform == "darwin":
        command = ["osascript", "-e", """
on run argv
    try
        return POSIX path of (choose folder with prompt (item 1 of argv))
    on error number -128
        return ""
    end try
end run
""", title]
    elif sys.platform == "win32":
        command = ["powershell.exe", "-NoProfile", "-STA", "-Command", """
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = $env:YTMD_FOLDER_TITLE
try {
    if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        [Console]::WriteLine($dialog.SelectedPath)
    }
} finally {
    $dialog.Dispose()
}
"""]
    elif shutil.which("zenity"):
        command = ["zenity", "--file-selection", "--directory", "--title", title]
        cancel_codes = (1,)
    elif shutil.which("kdialog"):
        command = ["kdialog", "--title", title, "--getexistingdirectory", str(Path.home())]
        cancel_codes = (1,)
    else:
        raise RuntimeError(message("folder_picker_unavailable"))

    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            env=environment, timeout=300, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(message("folder_picker_failed")) from error
    if result.returncode in cancel_codes and not result.stderr.strip():
        return {}
    if result.returncode:
        raise RuntimeError(message("folder_picker_failed"))
    folder = result.stdout.removesuffix("\n")
    if not folder:
        return {}
    path = Path(folder)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError(message("invalid_download_folder"))
    return {"downloadFolder": str(path)}


def download_track(video_id, audio_format, use_session, legacy=False, *, download_folder=""):
    if audio_format not in ("mp3", "original", *NATIVE_FORMATS):
        raise ValueError(message("invalid_download_options"))
    command, url = track_command(video_id, use_session)

    selector, extension = NATIVE_FORMATS.get(audio_format, ("bestaudio", None))
    extra = " [%(format_id)s]" if use_session or audio_format != "mp3" else ""
    options = []
    if audio_format == "mp3":
        selector, extension = "bestaudio/best", ".mp3"
        options = ["--extract-audio", "--audio-format", "mp3", "--audio-quality", "192K" if legacy else "0"]
        if not legacy:
            extra += " [V0]"
    elif not legacy:
        extra = " [source-%(format_id)s]" if audio_format == "original" else " [%(format_id)s]"
    if not legacy or audio_format == "mp3":
        options.append("--embed-metadata")
    if not legacy:
        options += ["--write-thumbnail", "--output", "thumbnail:artwork/cover.%(ext)s"]

    if not isinstance(download_folder, str) or "\0" in download_folder:
        raise ValueError(message("invalid_download_folder"))
    if download_folder:
        output = Path(download_folder).expanduser()
        if not output.is_absolute():
            raise ValueError(message("invalid_download_folder"))
    else:
        output = Path.home() / "Downloads" / "YouTube Music"
    output.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix=".pending-", dir=output) as directory:
        staging = Path(directory).resolve()
        args = [
            "--no-simulate",
            "--fragment-retries", "2",
            "--format", selector,
            *options,
            "--paths", str(staging),
            "--output", f"%(title).150B [%(id)s]{extra}.%(ext)s",
            "--print", "after_move:%(filepath)j",
        ]
        response = run_tool(command + args + url, 600, message("host_download_timeout"))
        try:
            source = Path(json.loads(response.strip().rsplit("\n", 1)[-1])).resolve()
        except (ValueError, TypeError) as error:
            raise RuntimeError(message("host_missing_reported_path")) from error

        if source.parent != staging or not source.is_file():
            raise RuntimeError(message("host_missing_output_file"))
        if audio_format == "mp3" and source.suffix != ".mp3":
            raise RuntimeError(message("host_mp3_conversion_failed"))
        if extension is not None and source.suffix != extension:
            target = source.with_suffix(extension)
            run_tool(
                ["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-map", "0:a:0",
                 "-map_metadata", "0", "-c:a", "copy", str(target)],
                120, message("host_audio_prepare_timeout"),
            )
            source = target

        cover_embedded = False
        thumbnail = next((staging / "artwork").glob("cover.*"), None)
        if thumbnail and source.suffix in COVER_FORMATS:
            try:
                attach_cover(source, thumbnail)
                cover_embedded = True
            except (OSError, RuntimeError, ValueError, IndexError, KeyError):
                # An unavailable or unreadable thumbnail should not prevent saving the audio.
                pass

        destination = output / source.name
        exists = save_download(source, destination)
        if exists and cover_embedded:
            shape = cover_shape(destination)
            if shape is None:
                destination = destination.with_stem(destination.stem + message("cover_copy_suffix"))
                exists = save_download(source, destination)
                if exists:
                    shape = cover_shape(destination)
            if exists and shape != "square":
                destination = output / source.with_stem(source.stem + message("square_cover_copy_suffix")).name
                exists = save_download(source, destination)
                cover_embedded = not exists or cover_shape(destination) is not None

        result: dict[str, str | bool] = {"filename": destination.name}
        if exists:
            result["alreadyExists"] = True
        if cover_embedded:
            result["coverEmbedded"] = True
        return result


def main():
    protocol = 2
    try:
        prepare_windows()
        request = read_request()
        if request is not None:
            set_language(request.get("locale"))
            operation = request.get("operation")
            if operation is None:
                result = download_track(
                    request.get("trackId", request.get("videoId")),
                    request.get("audioFormat", "mp3"), request.get("useSession", False), legacy=True,
                )
            else:
                protocol = 3
                video_id, use_session = request.get("mediaId"), request.get("useSession")
                if operation == "formats":
                    result = list_formats(video_id, use_session)
                elif operation in ("download", "download-to-folder"):
                    result = download_track(
                        video_id, request.get("audioFormat"), use_session,
                        download_folder=request.get("downloadFolder", ""),
                    )
                elif operation == "choose-folder":
                    result = choose_download_folder()
                elif operation == "ping":
                    result = {}
                else:
                    raise ValueError(message("host_unknown_operation"))
            send_result({"protocol": protocol, "ok": True, **result})
    except (ValueError, OSError, RuntimeError) as error:
        send_result({"protocol": protocol, "ok": False, "error": str(error)[-600:]})


if __name__ == "__main__":
    main()
