#!/bin/sh
# Opens a finished AppImage as someone who has never used MontCS, on a screen nobody sees, and fails unless its engine
# runs and its first window (Sign in) has something in it. A page that crashed leaves the window dark.
#   scripts/try.sh MontCS.AppImage window.png     needs xvfb and imagemagick
set -e
app=$(realpath "$1") shot=$(realpath -m "$2") home=$(mktemp -d)
chmod +x "$app"
env -i PATH="$PATH" HOME="$home" LANG=C.UTF-8 APPIMAGE_EXTRACT_AND_RUN=1 TMPDIR="$home" APP="$app" SHOT="$shot" \
  xvfb-run -a -s "-screen 0 1280x800x24" timeout -k 10 180 sh -c '
  "$APP" > "$HOME/log" 2>&1 &
  for _ in $(seq 40); do
    sleep 3
    import -window root "$SHOT" 2>/dev/null || continue
    light=$(convert "$SHOT" -colorspace Gray -threshold 60% -format "%[fx:int(mean*w*h)]" info:)
    pgrep -f usr/share/montcs/engine/montcs-engine >/dev/null && [ "$light" -gt 1500 ] && { echo "It opens ($light light pixels)."; kill $!; exit 0; }
  done
  echo "MontCS did not open (${light:-no} light pixels):"; cat "$HOME/log"; exit 1' && ok=0 || ok=$?
pkill -f "$home" || true
rm -rf "$home" || true
exit $ok
