"""Writes THIRD_PARTY_NOTICES.txt: the licences of everything the app ships. MIT, Apache and LGPL all ask for this.
Run after ./setup.sh (it needs the page built and ffmpeg downloaded): .venv/bin/python scripts/notices.py"""
import importlib.metadata
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import csdm  # noqa: E402

NOT_SHIPPED = {"pip", "setuptools", "wheel", "pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "py-spy"}
LICENCE_FILE = ("licen", "copying", "notice")
RULE = "\n" + "=" * 100 + "\n"


def need(path):
    if not path.exists():
        sys.exit(f"Missing {path.relative_to(ROOT)}: run ./setup.sh first")
    return path.read_text(errors="replace").strip()


def python_packages():
    parts = []
    for dist in sorted(importlib.metadata.distributions(), key=lambda d: d.metadata["Name"].lower()):
        meta, name = dist.metadata, dist.metadata["Name"]
        if name.lower() in NOT_SHIPPED:
            continue
        licence = meta.get("License-Expression") or ", ".join(
            c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::"))
        texts = [f.locate().read_text(errors="replace").strip() for f in dist.files or []
                 if any(w in f.name.lower() for w in LICENCE_FILE) and f.suffix in ("", ".txt", ".md", ".rst")]
        parts.append(f"{name} {dist.version} ({licence or 'see below'})\n\n" + "\n\n".join(texts))
    return parts


def fonts():
    """The engine's font (fonts/), the page's, bundled by @nuxt/fonts, and Kristi, outlined into the signature (ui/app/utils/signature.ts)."""
    names = {"geist": "Geist", "geistmono": "Geist Mono", "instrumentserif": "Instrument Serif",
             "kristi": "Kristi (its letters, outlined into the MontCS signature)",
             "chakrapetch": "Chakra Petch (the killfeed in videos)"}
    return [f"{name}, SIL Open Font License 1.1\n\n" + need(ROOT / f"licenses/fonts/{file}.txt") for file, name in names.items()]


def main():
    version = subprocess.run([csdm.FFMPEG, "-version"], capture_output=True, text=True, check=True).stdout.split()[2]
    commit = re.search(r"-g([0-9a-f]+)", version)[1]  # n9.1-34-g0cad0744d7-20261214: the build's FFmpeg commit
    sections = [
        "MontCS includes the third-party software below, each under its own licence.",
        f"FFmpeg {version}, LGPL-2.1-or-later, run as a separate program from vendor/ffmpeg, which you may replace.\n"
        f"Source: https://github.com/FFmpeg/FFmpeg/tree/{commit}\n"
        f"Build: https://github.com/BtbN/FFmpeg-Builds\n\n" + need(ROOT / "vendor/ffmpeg/LICENSE.txt"),
        "CS Demo Manager (vendor/csdm), MIT\n\n" + need(ROOT / "licenses/cs-demo-manager.txt"),
        "CS Demo Analyzer (vendor/csdm/resources/static/csda), MIT\n\n" + need(ROOT / "licenses/cs-demo-analyzer.txt"),
        "source2-demo (in vendor/clans), MIT\n\n" + need(ROOT / "licenses/source2-demo.txt"),
        "CS Demo Manager is built on Electron and Chromium; their licences ship with it in "
        "vendor/csdm/LICENSE.electron.txt and vendor/csdm/LICENSES.chromium.html.",
        "Model weights, downloaded on first use:\n"
        "- Segment Anything ViT-B (sam_vit_b_01ec64.pth), Meta, Apache-2.0: see segment-anything below.\n"
        "- Beat This! final0 (beat_this-final0.ckpt), CP JKU, MIT: see beat-this below.\n"
        "- Mask R-CNN ResNet-50 FPN v2 COCO (maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth), torchvision, BSD-3-Clause; "
        "trained on COCO, no separate weights licence stated.",
        "The page (JavaScript packages bundled by Vite)\n\n" + need(ROOT / "ui/.nuxt/licenses.md"),
        *fonts(),
        *python_packages(),
    ]
    (ROOT / "THIRD_PARTY_NOTICES.txt").write_text(RULE.join(sections) + "\n")
    print(f"Wrote THIRD_PARTY_NOTICES.txt ({len(sections)} sections)")


if __name__ == "__main__":
    main()
