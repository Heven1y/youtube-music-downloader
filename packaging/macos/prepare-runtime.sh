#!/bin/sh
set -eu

runtime=${1:?Runtime destination is required}
if [ "$(/usr/bin/uname -m)" != arm64 ]; then
    printf 'Automatic runtime packaging currently supports Apple Silicon Macs.\n' >&2
    exit 1
fi

downloads=$(mktemp -d)
trap 'rm -rf "$downloads"' EXIT

download() {
    url=$1
    hash=$2
    archive=$3
    /usr/bin/curl -fLSs --retry 2 --max-time 180 "$url" -o "$downloads/$archive"
    printf '%s  %s\n' "$hash" "$downloads/$archive" | /usr/bin/shasum -a 256 -c - >&2
}

download 'https://github.com/astral-sh/python-build-standalone/releases/download/20261124/cpython-3.13.18%2B20261124-aarch64-apple-darwin-install_only_stripped.tar.gz' \
    296f0903cccda15a5c9d3d8393cd2204718aeffd9b095a00f812d75c7b1c0967 python.tar.gz
# Use the included Python instead of extracting a second runtime on every download.
download 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.23/yt-dlp' \
    e8665ed64d6b9172773e812f891fb707a0cb1ee8d9ef4fc1acb00cabee4c5256 yt-dlp
download 'https://github.com/denoland/deno/releases/download/v2.9.8/deno-aarch64-apple-darwin.zip' \
    9f0bf660393da2eaff044cdc7444cb08c73f235849b61d224d825a194ce7c98e deno.zip
download 'https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz' \
    8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e ffmpeg.tar.xz
download 'https://deb.debian.org/debian/pool/main/l/lame/lame_3.100.orig.tar.gz' \
    ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e lame.tar.gz

mkdir -p "$runtime"
/usr/bin/tar -xzf "$downloads/python.tar.gz" -C "$runtime" --strip-components 1
/usr/bin/unzip -p "$downloads/deno.zip" deno > "$downloads/deno"
/usr/bin/install -m 755 "$downloads/deno" "$downloads/yt-dlp" "$runtime/bin/"
source_dir=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
/bin/sh "$source_dir/build-media-tools.sh" "$downloads/ffmpeg.tar.xz" "$downloads/lame.tar.gz" "$runtime"
