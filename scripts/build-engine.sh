#!/bin/sh
# Builds the engine the app ships into src-tauri/engine/: app.py frozen by PyInstaller (one folder, not one file:
# a one-file build re-executes itself and leaves orphans), CS Demo Manager, ffmpeg and the licence notices.
# Needs ./setup.sh first. Then the installers: NO_STRIP=true npm --prefix ui exec -- tauri build
set -e
cd "$(dirname "$0")/.."
VENV=build/venv
ENGINE=src-tauri/engine

# A clean venv from the lock, made again whenever the lock changes: a release holds exactly what was locked.
LOCKED=$(sha256sum requirements.lock | cut -d' ' -f1)
if [ "$(cat $VENV/.locked 2>/dev/null)" != "$LOCKED" ]; then
  rm -rf $VENV && python3 -m venv $VENV
  $VENV/bin/python -m pip install -q --require-hashes -r requirements.lock
  echo "$LOCKED" > $VENV/.locked
fi

# The page first: the notices list the packages in its bundle.
(cd ui && npm run build)
$VENV/bin/python scripts/notices.py

SITE=$($VENV/bin/python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
# torchvision 0.29 calls its extensions _C_stable/image_stable, which PyInstaller's hook does not know yet.
$VENV/bin/python -m PyInstaller --noconfirm --clean --onedir --name montcs-engine --log-level WARN \
  --distpath build/dist --workpath build/work --specpath build --paths "$PWD" \
  --collect-submodules beat_this --collect-data beat_this --collect-submodules segment_anything \
  --collect-submodules yt_dlp --collect-all yt_dlp_ejs \
  --add-binary "$SITE/torchvision/_C_stable.so:torchvision" --add-binary "$SITE/torchvision/image_stable.so:torchvision" \
  --add-data "$PWD/fonts:fonts" \
  --add-binary "$SITE/torchvision.libs:torchvision.libs" \
  app.py

find $ENGINE -mindepth 1 ! -name .gitkeep -delete
rm -rf src-tauri/target/*/engine  # an old copy there would keep files this build no longer has
cp -a build/dist/montcs-engine/. $ENGINE/
# torch's own tests (165 MB): never run, and the AppImage tool fails on their missing test libraries
TORCH=$ENGINE/_internal/torch
find $TORCH/bin -mindepth 1 ! -name torch_shm_manager -delete
rm -rf $TORCH/test $TORCH/lib/libjitbackend_test.so $TORCH/lib/libtorchbind_test.so
mkdir -p $ENGINE/vendor/ffmpeg/bin
cp -a vendor/csdm vendor/clans $ENGINE/vendor/
cp -a vendor/ffmpeg/bin/ffmpeg vendor/ffmpeg/bin/ffprobe $ENGINE/vendor/ffmpeg/bin/  # not ffplay: never used
cp -a vendor/ffmpeg/LICENSE.txt vendor/ffmpeg/.build $ENGINE/vendor/ffmpeg/
cp THIRD_PARTY_NOTICES.txt $ENGINE/

# The frozen engine must start and answer, or the release would be broken
./$ENGINE/montcs-engine yt-dlp --version >/dev/null
echo "Built $ENGINE: $(du -sh $ENGINE | cut -f1)"
