"""Install or remove the bundled downloader for the current Windows user."""

from contextlib import redirect_stdout
import ctypes
from ctypes import wintypes
import io
import json
import locale
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import UUID
import winreg

from host import SUPPORTED_LANGUAGES, installed_catalog_name, message, set_language
from install import BROWSERS, HOST_NAME, ROOT, install, windows_host_directory, windows_registration_key


def alert(key, flags=0, **values):
    return ctypes.windll.user32.MessageBoxW(None, message(key, **values), message("extension_name"), flags)


def desktop_directory():
    # FOLDERID_Desktop also works when Windows redirects the Desktop to OneDrive.
    identifier = (ctypes.c_ubyte * 16).from_buffer_copy(UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le)
    shell = ctypes.windll.shell32
    ole = ctypes.windll.ole32
    initialized = ole.CoInitializeEx(None, 2) >= 0
    path = ctypes.c_wchar_p()
    try:
        result = shell.SHGetKnownFolderPath(ctypes.byref(identifier), 0, None, ctypes.byref(path))
        if result != 0 or not path.value:
            raise OSError(message("windows_desktop_missing"))
        return Path(path.value)
    finally:
        ole.CoTaskMemFree(path)
        if initialized:
            ole.CoUninitialize()


def owns_extension(folder):
    try:
        return (
            not folder.is_symlink()
            and not folder.is_junction()
            and json.loads((folder / "manifest.json").read_bytes())["key"]
            == json.loads((ROOT / "extension" / "manifest.json").read_bytes())["key"]
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def open_browser_extensions():
    browsers = {
        "chrome.exe": ("Google/Chrome/Application", "chrome://extensions"),
        "msedge.exe": ("Microsoft/Edge/Application", "edge://extensions"),
        "chromium.exe": ("Chromium/Application", "chrome://extensions"),
    }
    preferred = None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as key:
            program, _ = winreg.QueryValueEx(key, "ProgId")
        preferred = {"ChromeHTML": "chrome.exe", "MSEdgeHTM": "msedge.exe", "ChromiumHTM": "chromium.exe"}.get(program)
    except OSError:
        pass

    roots = [Path(os.environ[var]) for var in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)") if var in os.environ]
    order = (preferred, *browsers) if preferred else browsers
    for executable in dict.fromkeys(order):
        location, url = browsers[executable]
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{executable}") as key:
                    path, _ = winreg.QueryValueEx(key, "")
                subprocess.Popen([os.path.expandvars(path.strip('"')), url])
                return True
            except OSError:
                pass
        for root in roots:
            path = root / location / executable
            if path.is_file():
                subprocess.Popen([str(path), url])
                return True
    return False


def install_package(folder):
    if (folder.exists() or folder.is_symlink()) and not owns_extension(folder):
        raise OSError(message("windows_extension_folder_conflict", path=folder))
    runtime = windows_host_directory() / "portable-runtime"
    shutil.copytree(ROOT / "runtime", runtime, dirs_exist_ok=True)
    os.environ["PATH"] = os.pathsep.join([str(runtime / "bin"), os.environ.get("PATH", "")])
    with redirect_stdout(io.StringIO()):
        install(windows_runtime=runtime)
    shutil.copytree(ROOT / "extension", folder, dirs_exist_ok=True)

    if alert("windows_setup_ready", 0x24, path=folder) == 6 and not open_browser_extensions():
        alert("windows_open_extensions_manually", 0x40, path=folder)


def recycle(paths):
    class ShellFileOperation(ctypes.Structure):
        _fields_ = [
            ("window", wintypes.HWND), ("operation", wintypes.UINT),
            ("source", wintypes.LPCWSTR), ("destination", wintypes.LPCWSTR),
            ("flags", wintypes.WORD), ("aborted", wintypes.BOOL),
            ("mappings", wintypes.LPVOID), ("title", wintypes.LPCWSTR),
        ]

    selected = [str(path) for path in paths if path.exists() or path.is_symlink()]
    if selected:
        buffer = ctypes.create_unicode_buffer("\0".join(selected) + "\0")
        operation = ShellFileOperation(
            operation=3, source=ctypes.cast(buffer, wintypes.LPCWSTR), flags=0x40 | 0x10,
        )
        if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation)) or operation.aborted:
            raise OSError(message("windows_recycle_failed"))


def uninstall_package(folder):
    if alert("windows_uninstall_prompt", 0x124) != 6:
        return
    host = windows_host_directory()
    paths = [
        host / name for name in (
            "host.py", "windows-path.json", "runtime", "portable-runtime",
            *(installed_catalog_name(code) for code in SUPPORTED_LANGUAGES),
        )
    ]
    for browser in BROWSERS:
        manifest = host / browser / "NativeMessagingHosts" / f"{HOST_NAME}.json"
        key_path = windows_registration_key(browser)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                registered, _ = winreg.QueryValueEx(key, "")
            if Path(registered) == manifest:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
        except FileNotFoundError:
            pass
        paths += [manifest, host / f"launch-{browser}.bat"]

    if owns_extension(folder):
        paths.append(folder)
    recycle(paths)
    alert("windows_uninstall_done", 0x40)


if __name__ == "__main__":
    set_language(locale.getlocale()[0])
    uninstalling = sys.argv[1:] == ["--uninstall"]
    try:
        desktop_folder = desktop_directory() / "YouTube Music Downloader Extension"
        if uninstalling:
            uninstall_package(desktop_folder)
        else:
            install_package(desktop_folder)
    except (OSError, RuntimeError, ValueError) as error:
        alert("windows_uninstall_failed" if uninstalling else "installer_failed", 0x10, error=error)
