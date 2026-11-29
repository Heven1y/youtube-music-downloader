#!/bin/sh
set -eu

ffmpeg_source=${1:?FFmpeg archive is required}
lame_source=${2:?LAME archive is required}
runtime=${3:?Runtime destination is required}
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"
jobs=$(/usr/sbin/sysctl -n hw.logicalcpu 2>/dev/null || printf 8)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

/usr/bin/tar -xf "$lame_source" -C "$work"
/usr/bin/tar -xf "$ffmpeg_source" -C "$work"
(
    cd "$work/lame-3.100"
    ./configure --prefix="$work/lame" --disable-shared --enable-static --disable-frontend
    /usr/bin/make -s -j "$jobs" install
) >&2
(
    cd "$work/ffmpeg-9.0.2"
    ./configure --enable-libmp3lame --disable-autodetect --disable-debug \
        --disable-doc --disable-ffplay --disable-network --disable-avdevice \
        --extra-cflags="-I$work/lame/include" --extra-ldflags="-L$work/lame/lib"
    /usr/bin/make -s -j "$jobs" ffmpeg ffprobe
) >&2
/usr/bin/install -m 755 "$work/ffmpeg-9.0.2/ffmpeg" "$work/ffmpeg-9.0.2/ffprobe" "$runtime/bin/"
/bin/mkdir -p "$runtime/licenses"
/usr/bin/install -m 644 "$work/ffmpeg-9.0.2/COPYING.LGPLv2.1" "$runtime/licenses/FFmpeg.LGPL"
/usr/bin/install -m 644 "$work/lame-3.100/COPYING" "$runtime/licenses/LAME.LGPL"
