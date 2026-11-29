"""Register the downloader for a locally loaded Chromium extension."""

import argparse
from base64 import b64decode
from hashlib import sha256
import json
import locale
import os
from pathlib import Path
import re
from shlex import quote
import shutil
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile

from host import SOURCE_LOCALES, SUPPORTED_LANGUAGES, installed_catalog_name, message, set_language


ROOT = Path(__file__).resolve().parent
HOST_NAME = "com.heven1y.youtube_music_downloader"
BROWSERS = {
    "chrome": ("Google/Chrome", "google-chrome"),
    "chromium": ("Chromium", "chromium"),
    "edge": ("Microsoft Edge", "microsoft-edge"),
}
WINDOWS_BROWSERS = {
    "chrome": r"Google\Chrome",
    "chromium": "Chromium",
    "edge": r"Microsoft\Edge",
}


def extension_id():
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    digest = sha256(b64decode(manifest["key"])).hexdigest()[:32]
    return digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))


def write_file(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        temporary_path.write_bytes(data)
        temporary_path.chmod(mode)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def browser_profile(value):
    if not re.fullmatch(r"Default|Profile [0-9]+", value):
        raise argparse.ArgumentTypeError(message("installer_invalid_profile"))
    return value


def windows_launcher(host_dir, browser, cookie_source, python):
    # Keep the batch file ASCII. cmd expands the install directory from its Unicode path.
    launcher = host_dir / f"launch-{browser}.bat"
    script = (
        "@echo off\r\n"
        "setlocal DisableDelayedExpansion\r\n"
        f'"%~dp0{python.relative_to(host_dir)}" -I -X utf8 "%~dp0host.py" "{cookie_source}"\r\n'
        "exit /b %errorlevel%\r\n"
    )
    write_file(launcher, script.encode("ascii"))
    return launcher


def check_windows_launcher(launcher):
    cmd = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
    # A length byte of 0x1a also checks that the host reads the pipe in binary mode.
    payload = b'{"operation":"ping"}'.ljust(26)
    frame = struct.pack("=I", len(payload)) + payload
    try:
        result = subprocess.run(
            [str(cmd), "/d", "/c", ".\\" + launcher.name],
            cwd=launcher.parent, input=frame, capture_output=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(message("installer_windows_start_failed", error=error)) from error
    if result.returncode == 0 and len(result.stdout) >= 4:
        size, = struct.unpack("=I", result.stdout[:4])
        reply = result.stdout[4:]
        try:
            if size == len(reply) and json.loads(reply) == {"protocol": 3, "ok": True}:
                return
        except ValueError:
            pass
    detail = result.stderr.decode("utf-8", errors="replace").strip()
    raise RuntimeError(message("installer_windows_check_failed", detail=detail[-350:]).rstrip())


def windows_registration_key(browser):
    return rf"Software\{WINDOWS_BROWSERS[browser]}\NativeMessagingHosts\{HOST_NAME}"


def windows_host_directory():
    local_data = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(local_data) / "YouTube Music Downloader"


def register_windows(browser, manifest_path):
    import winreg

    path = windows_registration_key(browser)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest_path))


def install(browser=None, cookie_profile=None, *, windows_runtime=None):
    home = Path.home()
    browsers = (browser,) if browser else BROWSERS
    if sys.platform == "darwin":
        support = home / "Library" / "Application Support"
        host_dir = support / "YouTube Music Downloader"
        profiles = {name: support / paths[0] for name, paths in BROWSERS.items()}
    elif sys.platform.startswith("linux"):
        config = os.environ.get("CHROME_CONFIG_HOME") or os.environ.get("XDG_CONFIG_HOME")
        support = Path(config or home / ".config")
        host_dir = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
        host_dir /= "youtube-music-downloader"
        profiles = {name: support / paths[1] for name, paths in BROWSERS.items()}
    elif sys.platform == "win32":
        host_dir = windows_host_directory()
        profiles = {name: host_dir / name for name in BROWSERS}
    else:
        raise RuntimeError(message("installer_supported_systems"))

    commands = {name: shutil.which(name) for name in ("yt-dlp", "ffmpeg", "ffprobe", "deno")}
    if sys.platform == "win32" and windows_runtime is not None:
        zipapp = windows_runtime / "bin" / "yt-dlp.pyz"
        commands["yt-dlp"] = str(zipapp) if zipapp.is_file() else None
    missing = [name for name, path in commands.items() if path is None]
    if missing:
        raise RuntimeError(message("installer_missing_commands", commands=", ".join(missing)))

    # Browsers can inherit a different PATH from the terminal used for installation.
    binary_dirs = list(dict.fromkeys(
        str(Path(path).absolute().parent) for path in commands.values() if path is not None
    ))
    host = host_dir / "host.py"
    for code in SUPPORTED_LANGUAGES:
        catalog = SOURCE_LOCALES / code / "messages.json"
        write_file(host_dir / installed_catalog_name(code), catalog.read_bytes())
    write_file(host, (ROOT / "host.py").read_bytes())
    if sys.platform == "win32":
        if windows_runtime is None:
            import venv

            runtime = host_dir / "runtime"
            venv.EnvBuilder(with_pip=False).create(runtime)
            windows_python = runtime / "Scripts" / "python.exe"
        else:
            windows_python = windows_runtime / "python.exe"
        write_file(host_dir / "windows-path.json", json.dumps(binary_dirs).encode("ascii"))

    identifier = extension_id()
    for browser in browsers:
        cookie_source = f"{browser}:{cookie_profile}" if cookie_profile else browser
        if sys.platform == "win32":
            launcher = windows_launcher(host_dir, browser, cookie_source, windows_python)
            check_windows_launcher(launcher)
        else:
            launcher = host_dir / f"launch-{browser}"
            runtime_path = os.pathsep.join(dict.fromkeys([*binary_dirs, "/usr/bin", "/bin"]))
            python = Path(shutil.which("python3") or sys.executable).absolute()
            script = (
                "#!/bin/sh\n"
                f"export PATH={quote(runtime_path)}\n"
                f"exec {quote(str(python))} -I -X utf8 {quote(str(host))} "
                f"{quote(cookie_source)} \"$@\"\n"
            )
            write_file(launcher, script.encode("utf-8"), mode=0o755)

        manifest = {
            "name": HOST_NAME,
            "description": message("extension_name"),
            "path": str(launcher),
            "type": "stdio",
            "allowed_origins": [f"chrome-extension://{identifier}/"],
        }
        manifest_path = profiles[browser] / "NativeMessagingHosts" / f"{HOST_NAME}.json"
        write_file(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
        if sys.platform == "win32":
            register_windows(browser, manifest_path)
            print(message("installer_windows_check_passed"))

        print(message("installer_installed", browser=browser))
    print(message("installer_load_extension", path=ROOT / "extension"))
    print(message("installer_extension_id", identifier=identifier))


if __name__ == "__main__":
    set_language(locale.getlocale()[0])
    parser = argparse.ArgumentParser(description=message("installer_description"))
    parser.add_argument("--browser", choices=BROWSERS)
    parser.add_argument("--profile", type=browser_profile)
    args = parser.parse_args()
    try:
        install(args.browser, args.profile)
    except (OSError, RuntimeError) as error:
        parser.exit(1, message("installer_failed", error=error) + "\n")
