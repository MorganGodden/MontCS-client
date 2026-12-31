#!/bin/sh
# Builds the installers as they are released: with the server's address baked in and, given the updater's public key, auto-updates.
#   MONTCS_SERVER       the server, e.g. https://api.example.com (required)
#   VERSION             its version number, in place of tauri.conf.json's
#   UPDATER_PUBKEY      public half of the updater key (tauri signer generate); without it the build has no updater
# The installers end up in src-tauri/target/release/bundle/. They are signed apart from this, by the release workflow: the
# private key must not be where hundreds of packages run.
set -e
cd "$(dirname "$0")/.."
: "${MONTCS_SERVER:?Set MONTCS_SERVER to the server address, e.g. https://api.example.com}"
export MONTCS_SERVER NO_STRIP=true  # the AppImage tool's strip is too old for current libraries; cargo strips already
CONFIG=$(python3 -c 'import json, os
server, key, version = os.environ["MONTCS_SERVER"].rstrip("/"), os.environ.get("UPDATER_PUBKEY"), os.environ.get("VERSION")
print(json.dumps(({"version": version} if version else {}) | ({"plugins": {"updater": {
    "pubkey": key, "endpoints": [server + "/v1/update/{{target}}/{{arch}}/{{current_version}}"],
    **({"dangerousInsecureTransportProtocol": True} if server.startswith("http://127.0.0.1") else {})}}} if key else {})))')
# WebKit plays songs and clips with GStreamer's plugins, and its page crashes without them, so the AppImage brings them
# (bundleMediaFramework). Only those it needs: some of the others bring libraries that break the system's own programs.
GST=/usr/lib/$(uname -m)-linux-gnu/gstreamer-1.0
[ -d "$GST" ] || GST=/usr/lib/gstreamer-1.0
export GSTREAMER_PLUGINS_DIR="$PWD/src-tauri/target/gstreamer-plugins"
rm -rf "$GSTREAMER_PLUGINS_DIR"
mkdir -p "$GSTREAMER_PLUGINS_DIR"
for plugin in coreelements app playback typefindfunctions gio autodetect audioconvert audioresample audiomixer audioparsers \
  audiofx volume interleave videoconvert videoscale videorate videoparsersbad isomp4 matroska ogg opus opusparse vorbis flac \
  mpg123 id3demux wavparse libav opengl pulseaudio alsa; do
  cp "$GST/libgst$plugin.so" "$GSTREAMER_PLUGINS_DIR"
done
# The AppImage tools, and the small program every AppImage starts with (runtime): left alone, Tauri and its tools fetch the
# newest of each, unchecked. The links are of numbered releases, which stay.
export XDG_CACHE_HOME="$PWD/build/cache"  # where Tauri looks for them
TOOLS=$XDG_CACHE_HOME/tauri
export LDAI_RUNTIME_FILE="$XDG_CACHE_HOME/runtime-x86_64"
tool() {  # file, sha256, link
  if ! echo "$2  $1" | sha256sum -c --status 2>/dev/null; then
    mkdir -p "$(dirname "$1")"
    curl -fsSLo "$1" "https://github.com/$3"
    echo "$2  $1" | sha256sum -c -
  fi
  chmod +x "$1"
}
rm -rf "$TOOLS"
tool "$TOOLS/AppRun-x86_64" f30140a43a0a59e46db21bdefdf749b9e9f2c6946e92afabbacf98b8ae73fb4f \
  tauri-apps/binary-releases/releases/download/apprun-old/AppRun-x86_64
tool "$TOOLS/linuxdeploy-07333c6-x86_64/linuxdeploy-07333c6-x86_64.AppImage" 36a2d7e274d12e1050d0e9ecfe11d339ed54720b2bec464c286d53f8b07f5c62 \
  tauri-apps/binary-releases/releases/download/linuxdeploy-07333c6/linuxdeploy-x86_64.AppImage
tool "$TOOLS/linuxdeploy-plugin-appimage-x86_64/linuxdeploy-plugin-appimage.AppImage" 992d502a248e14ab185448ddf6f6e7d25558cb84d4623c354c3af350c25fccb3 \
  linuxdeploy/linuxdeploy-plugin-appimage/releases/download/1-alpha-20250213-1/linuxdeploy-plugin-appimage-x86_64.AppImage
tool "$LDAI_RUNTIME_FILE" 2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d \
  AppImage/type2-runtime/releases/download/20251108/runtime-x86_64

./scripts/build-engine.sh
npm --prefix ui exec -- tauri build --config "$CONFIG" -- --locked
FOUND=$(find "$TOOLS" -type f ! -path "*/gstreamer-1.0/*")  # that folder's plugin is not fetched: it comes in Tauri's own package
[ "$(echo "$FOUND" | wc -l)" = 3 ] || { printf 'Tauri fetched other tools than those above. Pin them here:\n%s\n' "$FOUND" >&2; exit 1; }
