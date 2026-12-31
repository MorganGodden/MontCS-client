#!/bin/sh
# Builds the installers as they are released: with the server's address baked in and, given the updater key, auto-updates.
#   MONTCS_SERVER       the server, e.g. https://api.example.com (required)
#   VERSION             its version number, in place of tauri.conf.json's
#   UPDATER_PUBKEY      public half of the updater key (tauri signer generate); without it the build has no updater
#   TAURI_SIGNING_PRIVATE_KEY, TAURI_SIGNING_PRIVATE_KEY_PASSWORD   its private half, to sign the update files
# The installers end up in src-tauri/target/release/bundle/, the .sig files next to them (for the server's latest.json).
set -e
cd "$(dirname "$0")/.."
: "${MONTCS_SERVER:?Set MONTCS_SERVER to the server address, e.g. https://api.example.com}"
export MONTCS_SERVER NO_STRIP=true  # the AppImage tool's strip is too old for current libraries; cargo strips already
CONFIG=$(python3 -c 'import json, os
server, key, version = os.environ["MONTCS_SERVER"].rstrip("/"), os.environ.get("UPDATER_PUBKEY"), os.environ.get("VERSION")
print(json.dumps(({"version": version} if version else {}) | ({"bundle": {"createUpdaterArtifacts": True}, "plugins": {"updater": {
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
./scripts/build-engine.sh
npm --prefix ui exec -- tauri build --config "$CONFIG"
