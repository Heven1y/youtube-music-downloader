"""Register the downloader for a locally loaded Chromium extension."""

import argparse
from base64 import b64decode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from shlex import quote
import shutil
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile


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
        raise argparse.ArgumentTypeError('Укажите "Default" или имя вида "Profile 2".')
    return value


def windows_launcher(host_dir, browser, cookie_source, binary_dirs):
    import venv

    runtime = host_dir / "runtime"
    venv.EnvBuilder(with_pip=False).create(runtime)
    write_file(host_dir / "windows-path.json", json.dumps(binary_dirs).encode("ascii"))

    # Keep the batch file ASCII. cmd expands the install directory from its Unicode path.
    launcher = host_dir / f"launch-{browser}.bat"
    script = (
        "@echo off\r\n"
        "setlocal DisableDelayedExpansion\r\n"
        f'"%~dp0runtime\\Scripts\\python.exe" -I -X utf8 "%~dp0host.py" "{cookie_source}" %*\r\n'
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
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"Не удалось запустить локальную программу в Windows. {error}") from error
    if result.returncode == 0 and len(result.stdout) >= 4:
        size, = struct.unpack("=I", result.stdout[:4])
        reply = result.stdout[4:]
        try:
            if size == len(reply) and json.loads(reply) == {"protocol": 3, "ok": True}:
                return
        except ValueError:
            pass
    detail = result.stderr.decode("utf-8", errors="replace").strip()
    raise RuntimeError(f"Проверка локальной программы в Windows не прошла. {detail[-350:]}".rstrip())


def register_windows(browser, manifest_path):
    import winreg

    path = rf"Software\{WINDOWS_BROWSERS[browser]}\NativeMessagingHosts\{HOST_NAME}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest_path))


def install(browser, cookie_profile=None):
    home = Path.home()
    mac_profile, linux_profile = BROWSERS[browser]
    if sys.platform == "darwin":
        support = home / "Library" / "Application Support"
        profile = support / mac_profile
        host_dir = support / "YouTube Music Downloader"
    elif sys.platform.startswith("linux"):
        config = os.environ.get("CHROME_CONFIG_HOME") or os.environ.get("XDG_CONFIG_HOME")
        profile = Path(config or home / ".config") / linux_profile
        host_dir = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
        host_dir /= "youtube-music-downloader"
    elif sys.platform == "win32":
        local_data = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        host_dir = local_data / "YouTube Music Downloader"
        profile = host_dir / browser
    else:
        raise RuntimeError("Установщик поддерживает Windows, macOS и Linux.")

    commands = {name: shutil.which(name) for name in ("yt-dlp", "ffmpeg", "ffprobe", "deno")}
    missing = [name for name, path in commands.items() if path is None]
    if missing:
        raise RuntimeError("В PATH отсутствуют программы: " + ", ".join(missing))

    # Browsers can inherit a different PATH from the terminal used for installation.
    binary_dirs = list(dict.fromkeys(str(Path(path).absolute().parent) for path in commands.values()))
    host = host_dir / "host.py"
    cookie_source = f"{browser}:{cookie_profile}" if cookie_profile else browser
    write_file(host, (ROOT / "host.py").read_bytes())
    if sys.platform == "win32":
        launcher = windows_launcher(host_dir, browser, cookie_source, binary_dirs)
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

    identifier = extension_id()
    manifest = {
        "name": HOST_NAME,
        "description": "YouTube Music Downloader",
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{identifier}/"],
    }
    manifest_path = profile / "NativeMessagingHosts" / f"{HOST_NAME}.json"
    write_file(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    if sys.platform == "win32":
        register_windows(browser, manifest_path)
        print("Проверка локальной программы в Windows прошла.")

    print(f"Локальная программа установлена для {browser}.")
    print(f"Загрузите распакованное расширение из папки: {ROOT / 'extension'}")
    print(f"ID расширения: {identifier}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=BROWSERS, default="chrome")
    parser.add_argument("--profile", type=browser_profile)
    args = parser.parse_args()
    try:
        install(args.browser, args.profile)
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"Ошибка установки: {error}\n")
