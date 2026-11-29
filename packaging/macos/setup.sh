#!/bin/sh
set -eu

payload=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
destination="$HOME/Library/Application Support/YouTube Music Downloader"
extension="${1:?Desktop path is required}/YouTube Music Downloader Extension"
for tool in python3 yt-dlp ffmpeg ffprobe deno; do
    if [ ! -x "$payload/runtime/bin/$tool" ]; then
        printf 'The installer ZIP is missing %s. Extract a complete copy of the ZIP and try again.\n' "$tool" >&2
        exit 1
    fi
done
mkdir -p "$destination/runtime"
/usr/bin/ditto "$payload/runtime" "$destination/runtime"
export PATH="$destination/runtime/bin:/usr/bin:/bin"

if [ -e "$extension" ] || [ -L "$extension" ]; then
    if ! python3 -B - "$payload/extension" "$extension" <<'PY'
import json
from pathlib import Path
import sys

source, target = map(Path, sys.argv[1:])
if target.is_symlink():
    sys.exit(1)
try:
    expected = json.loads((source / "manifest.json").read_text(encoding="utf-8"))["key"]
    installed = json.loads((target / "manifest.json").read_text(encoding="utf-8"))["key"]
except (OSError, ValueError, KeyError, TypeError):
    sys.exit(1)
sys.exit(expected != installed)
PY
    then
        printf 'A different item already exists at %s. Move it before installing.\n' "$extension" >&2
        exit 1
    fi
fi

python3 -B "$payload/install.py" >&2
/usr/bin/ditto "$payload/extension" "$extension"
# Browsers that loaded the original location still read their files there.
if [ -f "$destination/extension/manifest.json" ] && [ ! -L "$destination/extension" ]; then
    /usr/bin/ditto "$payload/extension" "$destination/extension"
fi
printf '%s\n' "$extension"
