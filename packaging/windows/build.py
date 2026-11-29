"""Build the portable Windows x64 ZIP on a machine with Python."""

import argparse
from hashlib import sha256
from pathlib import Path, PurePosixPath
import shutil
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
ASSETS = {
    "python.tar.gz": (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261124/"
        "cpython-3.13.18%2B20261124-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
        "a455077dd29dd8637b3ab6d745fc0a210d3504a0dd6bd31195ce1e11a81ec9ae",
    ),
    "yt-dlp.pyz": (
        "https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.23/yt-dlp",
        "e8665ed64d6b9172773e812f891fb707a0cb1ee8d9ef4fc1acb00cabee4c5256",
    ),
    "deno.zip": (
        "https://github.com/denoland/deno/releases/download/v2.9.8/deno-x86_64-pc-windows-msvc.zip",
        "cba84b26e0df5ae7f74fc66b86a95b866872a86292ebd84fa1e959927edd93bf",
    ),
    "ffmpeg.zip": (
        "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
        "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
    ),
}


def checked_asset(directory, name):
    url, expected = ASSETS[name]
    path = directory / name
    if not path.is_file():
        print(f"Downloading {name}", flush=True)
        with urlopen(url, timeout=60) as source, path.open("wb") as dest:
            shutil.copyfileobj(source, dest)

    digest = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"Incorrect SHA-256 for {path}")
    return path


def copy_member(package, name, destination):
    with package.open(name) as source, destination.open("wb") as target:
        shutil.copyfileobj(source, target)


def build(output, assets=None):
    output.mkdir(parents=True, exist_ok=True)
    filename = "YouTube Music Downloader Windows x64.zip"
    with TemporaryDirectory(dir=output) as staging:
        staging = Path(staging)
        source = (assets or staging / "assets").resolve()
        source.mkdir(parents=True, exist_ok=True)
        paths = {name: checked_asset(source, name) for name in ASSETS}

        extracted = staging / "extracted"
        with tarfile.open(paths["python.tar.gz"]) as package:
            for member in package.getmembers():
                path = PurePosixPath(member.name)
                if path.parts[:1] != ("python",) or ".." in path.parts or not (member.isfile() or member.isdir()):
                    raise ValueError(f"Unexpected entry in Python archive: {member.name}")
                package.extract(member, extracted)

        contents = staging / "zip-content"
        payload = contents / "payload"
        payload.mkdir(parents=True)
        runtime = payload / "runtime"
        (extracted / "python").replace(runtime)
        tools = runtime / "bin"
        tools.mkdir(exist_ok=True)
        shutil.copy2(paths["yt-dlp.pyz"], tools)
        with ZipFile(paths["deno.zip"]) as package:
            copy_member(package, "deno.exe", tools / "deno.exe")
        with ZipFile(paths["ffmpeg.zip"]) as package:
            prefix = "ffmpeg-9.1-essentials_build"
            for name in ("ffmpeg.exe", "ffprobe.exe"):
                copy_member(package, f"{prefix}/bin/{name}", tools / name)
            copy_member(package, f"{prefix}/LICENSE", tools / "FFmpeg-LICENSE.txt")
            copy_member(package, f"{prefix}/README.txt", tools / "FFmpeg-README.txt")

        for path in (ROOT / "host.py", ROOT / "install.py", HERE / "setup.py"):
            shutil.copy2(path, payload)
        for name in ("Install.cmd", "Uninstall.cmd"):
            script = (HERE / name).read_text(encoding="ascii").replace("\n", "\r\n")
            (contents / name).write_bytes(script.encode("ascii"))
        shutil.copytree(ROOT / "extension", payload / "extension", ignore=shutil.ignore_patterns(".DS_Store"))

        archive = staging / filename
        print(f"Creating {output / filename}", flush=True)
        with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=3) as package:
            for path in sorted(contents.rglob("*")):
                if path.is_file():
                    package.write(path, path.relative_to(contents))
        archive.replace(output / filename)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--assets", type=Path)
    args = parser.parse_args()
    build(args.output, args.assets)
