"""The killfeed's rows, drawn from what the demo says instead of cut out of the recording: sharp at any size. They look as
CS2 draws them (its panorama/styles/hud/huddeathnotice.css), with the icons of the player's own CS2. Its font is encrypted
there, so the letters are Chakra Petch, which is close to it."""
import io
import json
import struct
import subprocess
import tempfile
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import csdm

VERSION = 1  # of the pictures and what is kept with them: raise it when either changes, and they are made again
SCALE = 4  # picture pixels per killfeed pixel, which is one at 1080p; the largest a video shows them is 2.7
HEIGHT, STEP, WIDEST = 31, 34, 1024  # of a row, from one to the next, and the most a picture has room for
SIDES = {2: (234, 190, 84), 3: (111, 156, 230)}
FADED = (136, 136, 136)
# csdm's weapon names whose icon is not called the same
ICONS = {"m4a1": "m4a1_silencer", "m4a4": "m4a1", "usps": "usp_silencer", "deserteagle": "deagle", "glock18": "glock", "dualberettas": "elite",
         "p2000": "hkp2000", "sg553": "sg556", "r8revolver": "revolver", "ppbizon": "bizon", "zeusx27": "taser",
         "cz75auto": "cz75a", "molotov": "inferno", "incendiarygrenade": "inferno", "decoygrenade": "decoy", "c4": "planted_c4"}


@lru_cache(maxsize=1)
def _pack():
    """CS2's pak01: {path without its _c: (first bytes, archive, offset, length)}, only the icons."""
    path = csdm.game_dir() / "pak01_dir.vpk"
    data = path.read_bytes()
    signature, version, tree = struct.unpack_from("<III", data)
    if signature != 0x55AA1234 or version != 2:
        raise RuntimeError("CS2's files have changed, so its killfeed icons cannot be read")
    at, found = 28, {}

    def text():
        nonlocal at
        end = data.index(b"\0", at)
        word, at = data[at:end].decode(errors="replace"), end + 1
        return word
    while kind := text():
        while folder := text():
            while name := text():
                _, first, archive, offset, length, _ = struct.unpack_from("<IHHIIH", data, at)
                at += 18
                if kind == "vsvg_c":
                    if archive == 0x7FFF:  # in this very file, after the tree
                        offset += 28 + tree
                    found[f"{folder}/{name}"] = data[at:at + first], archive, offset, length
                at += first
    return path, found


@lru_cache(maxsize=128)
def icon(name):
    """One of CS2's icons as a picture, or None if it has none by that name."""
    path, files = _pack()
    if f"panorama/images/{name}" not in files:
        return None
    first, archive, offset, length = files[f"panorama/images/{name}"]
    with open(path if archive == 0x7FFF else path.with_name(f"pak01_{archive:03d}.vpk"), "rb") as f:
        f.seek(offset)
        data = first + f.read(length)
    svg = data[data.index(b"<svg"):data.rindex(b"</svg>") + 6]
    with tempfile.NamedTemporaryFile(suffix=".svg") as whole:  # through a pipe, ffmpeg takes a long one for several
        whole.write(svg)
        whole.flush()
        png = subprocess.run([csdm.FFMPEG, "-v", "error", "-height", str(24 * SCALE), "-keep_ar", "1", "-i", whole.name,
                              "-pix_fmt", "rgba", "-c:v", "png", "-f", "image2pipe", "-"], capture_output=True, check=True).stdout
    red, green, blue, alpha = Image.open(io.BytesIO(png)).convert("RGBA").split()
    light = [round(255 * (c / 255) ** 0.2) for c in range(256)]  # CS2 shows the greys in them, as the smoke's, lighter
    return Image.merge("RGBA", [*(c.point(light) for c in (red, green, blue)), alpha])


@lru_cache(maxsize=1)
def _fonts():
    """Chakra Petch, and for the letters it does not have the ones CS2 comes with."""
    files = [Path(__file__).parent / "fonts/ChakraPetch-Bold.ttf",
             *(csdm.game_dir() / f"panorama/fonts/notosans{n}.ttf" for n in ("-bold", "jp-bold", "kr-bold", "sc-bold", "thai-bold", "symbols-regular"))]
    return [ImageFont.truetype(f, 15 * SCALE) for f in files if f.exists()]


@lru_cache(maxsize=4096)
def _font_of(letter):
    """Which of the fonts has a letter, or None."""
    if letter == " ":
        return 0
    for n, font in enumerate(_fonts()):
        mask, missing = font.getmask(letter), font.getmask("\uffff")
        if mask.getbbox() and (mask.size, bytes(mask)) != (missing.size, bytes(missing)):
            return n
    return None


def _runs(text):
    """A text in pieces of one font each: [(font, piece)]. Letters none has are written plainly (𝕂 as K) or left out."""
    runs = []
    for letter in text:
        for c in letter if _font_of(letter) is not None else unicodedata.normalize("NFKC", letter):
            if (n := _font_of(c)) is None:
                continue
            if runs and runs[-1][0] == n:
                runs[-1][1] += c
            else:
                runs.append([n, c])
    return [(_fonts()[n], piece) for n, piece in runs]


def label(text, colour, most=160):
    """A name as a picture as high as a row, with "..." where it gets longer than CS2 lets it."""
    length = lambda text: sum(font.getlength(piece) for font, piece in _runs(text))
    if length(text) > most * SCALE:
        while text and length(text + "...") > most * SCALE:
            text = text[:-1]
        text = text.rstrip() + "..."
    picture = Image.new("RGBA", (int(length(text)) + 2 * SCALE, HEIGHT * SCALE), (*colour, 0))
    draw = ImageDraw.Draw(picture)
    for shift, fill in ((SCALE, (0, 0, 0, 255)), (0, (*colour, 255))):
        x = shift
        for font, piece in _runs(text):
            draw.text((x, 21 * SCALE + shift), piece, font=font, fill=fill, anchor="ls")
            x += font.getlength(piece)
    return picture


def row(kill, me, clans):
    """One row as a picture. clans: the clan tags to put before the names, by Steam ID."""
    parts = []

    def name(who):
        colour, most = SIDES.get(kill[f"{who}Side"], FADED), 160
        if clan := clans.get(kill[f"{who}SteamId"]):  # as CS2 has it: narrow and fainter, in the room the name has
            tag = label(f"[{clan}]", colour)
            tag = tag.resize((round(tag.width * 0.55), tag.height), Image.Resampling.LANCZOS)
            tag.putalpha(tag.getchannel("A").point(lambda a: a * 7 // 10))
            parts.append(tag)
            most = max(most - tag.width / SCALE - 4, 60)
        parts.append(label(kill[f"{who}Name"], colour, most))

    def sign(there, path):
        if there and (picture := icon(path)):
            parts.append(picture)
    alone = kill["killerSteamId"] in ("0", kill["victimSteamId"])  # the bomb, a fall, their own grenade
    weapon = "".join(c for c in kill["weaponName"].lower() if c.isalnum())
    sign(kill.get("isKillerBlinded"), "hud/deathnotice/blind_kill")
    if not alone:
        name("killer")
    if kill.get("assisterName"):
        parts.append(label("+", FADED))
        sign(kill.get("isAssistedFlash"), "icons/equipment/flashbang_assist")
        name("assister")
    sign(kill.get("isKillerAirborne"), "hud/deathnotice/inairkill")
    sign(weapon != "world", f"icons/equipment/{ICONS.get(weapon, weapon)}")
    sign(kill.get("isNoScope"), "hud/deathnotice/noscope")
    sign(kill.get("isThroughSmoke"), "hud/deathnotice/smoke_kill")
    sign(kill.get("penetratedObjects"), "hud/deathnotice/penetrate")
    sign(kill.get("isHeadshot"), "hud/deathnotice/icon_headshot")
    sign(weapon == "world", "hud/deathnotice/icon_suicide")
    name("victim")

    gap, x = 4 * SCALE, 10 * SCALE
    width = min(2 * x + sum(p.width for p in parts) + gap * (len(parts) - 1), WIDEST * SCALE)
    size = (width, HEIGHT * SCALE)
    mine = me in (kill["killerSteamId"], kill.get("assisterSteamId"))
    back = (99, 6, 6, 210) if me == kill["victimSteamId"] else (0, 0, 0, 231) if mine else (0, 0, 0, 150)
    picture = Image.new("RGBA", size, (*back[:3], 0))
    # drawn without an alpha of its own, so the outline does not mix with what is behind it
    ImageDraw.Draw(picture).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), 3 * SCALE, back, (225, 0, 0, 255) if mine else None, 2 * SCALE if mine else 0)
    for part in parts:
        picture.alpha_composite(part.crop((0, 0, min(part.width, max(width - x, 1)), part.height)), (min(x, width - 1), (size[1] - part.height) // 2))
        x += part.width + gap
    return picture


def prepare(clip, me, out, clans={}):
    """The rows of a clip's recording: [{"from", "to", "own", "width"}], in seconds and killfeed pixels. Their pictures are
    in {out}-feed.png, one below the other. Made the first time they are needed."""
    kept, sheet = Path(f"{out}-feed.json"), Path(f"{out}-feed.png")
    if kept.exists() and sheet.exists() and (found := json.loads(kept.read_text()))["version"] == VERSION:
        return found["rows"]
    try:
        pictures = [row(k, me, clans) for k in clip["feed"]]
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("The killfeed needs CS2's icons, and they could not be read. Is the drive CS2 is on there?") from error
    rows = []
    # both sides powers of two: WebGL makes smaller copies only of those, and without them the small rows would flicker
    high = 1 << (max(len(pictures), 1) * HEIGHT * SCALE - 1).bit_length()
    whole = Image.new("RGBA", (WIDEST * SCALE, high))
    for n, (k, picture) in enumerate(zip(clip["feed"], pictures)):
        whole.paste(picture, (0, n * HEIGHT * SCALE))
        start = csdm.seconds(clip, k["tick"])
        lasts = csdm.OWN_FEED_LASTS if me in (k["killerSteamId"], k["victimSteamId"], k.get("assisterSteamId")) else csdm.FEED_LASTS
        rows.append({"from": start, "to": start + lasts, "own": me in (k["killerSteamId"], k.get("assisterSteamId")), "width": picture.width / SCALE})
    for path, write in ((sheet, lambda f: whole.save(f, "PNG")), (kept, lambda f: f.write_text(json.dumps({"version": VERSION, "rows": rows})))):
        part = path.with_suffix(f"{path.suffix}.part")
        write(part)
        part.replace(path)  # the page may be asking for it right now
    return rows


@lru_cache(maxsize=8)
def pictures(out, _modified):
    """The rows of {out}-feed.png for rendering: [(luma, colour, colour, alpha)] as bt709 video has them."""
    sheet = np.asarray(Image.open(f"{out}-feed.png"), np.float32)
    rgb, alpha = sheet[..., :3] / 255, sheet[..., 3]
    luma = rgb @ np.float32([0.2126, 0.7152, 0.0722])
    planes = 16 + 219 * luma, 128 + 224 * (rgb[..., 2] - luma) / 1.8556, 128 + 224 * (rgb[..., 0] - luma) / 1.5748, alpha
    high = HEIGHT * SCALE
    return [tuple(p[y:y + high] for p in planes) for y in range(0, len(sheet) - high + 1, high)]
