#!/bin/sh
set -eu
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    printf 'Usage: %s OUTPUT_DIRECTORY [PORTABLE_RUNTIME_DIRECTORY]\n' "$0" >&2
    exit 2
fi

source_dir=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
root=$(CDPATH='' cd -- "$source_dir/../.." && pwd)
mkdir -p "$1"
output=$(CDPATH='' cd -- "$1" && pwd)
runtime=${2:-}
staging=$(mktemp -d)
trap 'rm -rf "$staging"' EXIT
if [ -z "$runtime" ]; then
    runtime="$staging/runtime"
    /bin/sh "$source_dir/prepare-runtime.sh" "$runtime"
fi
for tool in python3 yt-dlp ffmpeg ffprobe deno; do
    if [ ! -x "$runtime/bin/$tool" ]; then
        printf 'Missing executable: %s/bin/%s\n' "$runtime" "$tool" >&2
        exit 1
    fi
done

name="Install YouTube Music Downloader"
archive="$staging/archive"
install_app="$archive/$name.app"
uninstall_app="$archive/Uninstall YouTube Music Downloader.app"

create_bundle() {
    bundle=$1
    executable=$2
    identifier=$3
    bundle_name=$4
    mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources"
    cat > "$bundle/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key><string>$executable</string>
    <key>CFBundleIdentifier</key><string>com.heven1y.youtube-music-downloader.$identifier</string>
    <key>CFBundleName</key><string>$bundle_name</string>
    <key>CFBundlePackageType</key><string>APPL</string>
</dict>
</plist>
PLIST
}

create_bundle "$install_app" Installer installer "$name"
create_bundle "$uninstall_app" Uninstaller uninstaller "Uninstall YouTube Music Downloader"
/usr/bin/swiftc -module-cache-path "$staging/module-cache" "$source_dir/Installer.swift" -o "$install_app/Contents/MacOS/Installer"
/usr/bin/swiftc -module-cache-path "$staging/module-cache" "$source_dir/Uninstaller.swift" "$source_dir/InstalledFiles.swift" -o "$uninstall_app/Contents/MacOS/Uninstaller"
cp "$root/extension/manifest.json" "$uninstall_app/Contents/Resources/ExtensionManifest.json"
payload="$install_app/Contents/Resources/payload"
mkdir -p "$payload"
cp "$root/install.py" "$root/host.py" "$source_dir/setup.sh" "$payload/"
/usr/bin/rsync -r --exclude='.DS_Store' "$root/extension/" "$payload/extension/"
/usr/bin/ditto "$runtime" "$payload/runtime"
for app in "$install_app" "$uninstall_app"; do
    /usr/bin/codesign --force --sign - "$app"
    /usr/bin/codesign --verify --strict "$app"
done
/usr/bin/ditto -c -k "$archive" "$staging/$name.zip"
/bin/mv -f "$staging/$name.zip" "$output/$name.zip"
printf '%s\n' "$output/$name.zip"
