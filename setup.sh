#!/bin/sh
# One-time setup: Python packages, CS Demo Manager, ffmpeg and the web page. Safe to run again.
set -e
cd "$(dirname "$0")"
CSDM_VERSION=3.21.1
CSDM_SHA256=7c8c14e70990ab230c6484979709231f2ed9df80bef9b0f8a45560b827333ce3
# An LGPL build with NVENC: the app ships this one, so nothing may need a GPL-only part of ffmpeg.
# shortcut: BtbN deletes old autobuilds; mirror the tarball (and FFmpeg's source at its commit) on our own storage.
FFMPEG_BUILD=autobuild-2026-12-14-12-45/ffmpeg-n9.1-34-g0cad0744d7-linux64-lgpl-9.1.tar.xz
FFMPEG_SHA256=cc9bfe301e66c8b6c62ac5c0a97fa972a0ac705ba20b81a3cb14bc17ca2c7177

for tool in python3 node npm curl cargo; do
  command -v "$tool" >/dev/null || { echo "Missing: $tool. Install it, then run this again." >&2; exit 1; }
done
pkg-config --exists webkit2gtk-4.1 || { echo "Missing: WebKitGTK 4.1 (webkit2gtk-4.1). Install it, then run this again." >&2; exit 1; }

[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

mkdir -p vendor
if [ ! -x vendor/csdm/csdm ]; then
  cd vendor
  curl -fLo csdm.AppImage "https://github.com/akiver/cs-demo-manager/releases/download/v$CSDM_VERSION/CS-Demo-Manager-$CSDM_VERSION.AppImage"
  echo "$CSDM_SHA256  csdm.AppImage" | sha256sum -c -
  chmod +x csdm.AppImage && ./csdm.AppImage --appimage-extract >/dev/null
  rm -rf csdm && mv squashfs-root csdm && chmod +x csdm/csdm && rm csdm.AppImage
  cd ..
fi

if [ "$(cat vendor/ffmpeg/.build 2>/dev/null)" != "$FFMPEG_BUILD" ]; then
  rm -rf vendor/ffmpeg && mkdir -p vendor/ffmpeg
  curl -fLo vendor/ffmpeg.tar.xz "https://github.com/BtbN/FFmpeg-Builds/releases/download/$FFMPEG_BUILD"
  echo "$FFMPEG_SHA256  vendor/ffmpeg.tar.xz" | sha256sum -c -
  tar xf vendor/ffmpeg.tar.xz -C vendor/ffmpeg --strip-components=1 && rm vendor/ffmpeg.tar.xz
  echo "$FFMPEG_BUILD" > vendor/ffmpeg/.build
fi

# reads the players' clan tags from a demo
cargo build --release --locked --manifest-path clans/Cargo.toml --target-dir build/clans
mkdir -p vendor/clans && cp build/clans/release/montcs-clans vendor/clans/

(cd ui && npm ci && npm run build)
echo "Done. Start with: npm --prefix ui exec -- tauri dev"
