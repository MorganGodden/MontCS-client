"""Beat detection, the looks, and rendering the plan the server makes (remote.py). remap(), speeds() and
transition_start() are also in the server's planner: keep both the same."""
import json
import re
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import cv2
import numpy as np

import csdm
import moves

W, H, OUT_FPS, SRC_FPS, TICK, SR = 1920, 1080, 60, 120, 64, 48000
OVERRUN = 0.25  # half of the longest transition: how far a clip plays past its cuts
STEP = 1 / 240  # seconds between the points where the speed is worked out

# A preset's "repeat" is how often one video may use each of the transitions in moves.py.

# How time runs. All speeds are times real time.
#   speed: average to aim for between two kills, min and max: averages allowed there
#   kill: on the kill, held for `hold` seconds, then `ease` seconds to get to or from cruise
#   burst: how fast dead time is skipped, at: where in the gap (0 right after a kill, 1 right before the next)
#   lead: beats before the first kill, lead_speed: average there
# shortcut: clips are recorded at 120 fps, so kill speeds under 0.5 would stutter. Record at more to go slower.
TIMINGS = {
    "snap": {"speed": 1.2, "min": 0.5, "max": 2.2, "kill": 0.5, "hold": 0.07, "ease": 0.16, "cruise": 1.0,
             "burst": 4.5, "at": 0.42, "lead": 2, "lead_speed": 1.4},
    "glide": {"speed": 1.05, "min": 0.6, "max": 1.6, "kill": 0.65, "hold": 0.05, "ease": 0.45, "cruise": 1.05,
              "burst": 2.0, "at": 0.45, "lead": 3, "lead_speed": 1.05},
    "impact": {"speed": 0.9, "min": 0.5, "max": 1.6, "kill": 0.5, "hold": 0.22, "ease": 0.09, "cruise": 1.0,
               "burst": 3.0, "at": 0.5, "lead": 3, "lead_speed": 1.0},
    "rush": {"speed": 1.6, "min": 0.5, "max": 3.0, "kill": 0.5, "hold": 0.04, "ease": 0.12, "cruise": 1.15,
             "burst": 6.0, "at": 0.35, "lead": 2, "lead_speed": 1.7},
}


def grade(contrast, saturation, gamma=1.0):
    """ffmpeg's eq filter as lutyuv, value for value: eq is GPL-only and the app ships an LGPL ffmpeg.
    eq works in 12-bit fixed point, and through a float table only when there is a gamma."""
    def fixed(c):
        m = int(c * 4096)
        return f"clip(floor(val*{m}/4096)+{127 - m // 32},0,255)"
    v = f"({contrast}*(val/255-0.5)+0.5)"
    y = fixed(contrast) if gamma == 1 else \
        f"if(lte({v},0),0,if(gte(pow({v},{1 / gamma}),1),255,trunc(256*pow({v},{1 / gamma}))))"
    return f"lutyuv=y='{y}':u='{fixed(saturation)}':v='{fixed(saturation)}'"


PRESETS = {
    "velocity": {
        "timing": "snap", "shutter": 0.7,
        "zoom": 0.09, "flash": 0.22, "shake": 9,
        "transitions": [("smoothleft", 16), ("zoomin", 16), ("fadewhite", 10), ("hblur", 16), ("smoothup", 16)],
        "drop": ("fadewhite", 12), "repeat": 2, "shots": 0.55, "killfeed": 1, "guncam": ("switch", "rifle"),
        "color": grade(1.08, 1.25, 1.06), "grade": [1.08, 1.25, 1.06, 0, 0], "sharpen": "unsharp=5:5:0.5",
        "glow": 0, "shine": 0, "clarity": 0, "vignette": "vignette=PI/7"},
    "cinematic": {
        "timing": "glide", "shutter": 0.5,
        "zoom": 0.035, "flash": 0, "shake": 0,
        "transitions": [("fade", 2), ("fade", 2), ("fade", 24)],
        "drop": ("fade", 2), "repeat": 1, "shots": 0.4, "killfeed": 1, "guncam": ("replay", "rifle"),
        "color": f"{grade(1.05, 0.88)},colorbalance=bs=0.04:rh=0.03:bh=-0.03", "grade": [1.05, 0.88, 1.0, 1, 0],
        "sharpen": "unsharp=5:5:0.3", "glow": 0, "shine": 0, "clarity": 0, "vignette": "vignette=PI/6"},
}

# MontCS's two presets, as the page calls them and its editor sets them: the page copies one to start one of one's own.
# In here and on the server a preset is a look, because what the planner makes of one is a preset already (PRESETS,
# look_preset there). All a video is made with is in it, but its length, its formats and how CS2 records (game.py, capture.json).
# The server does not know moves (the transitions made from clips that it uses) and killfeed (on vertical): they reach it
# as effects switched off (look_off). zoom is a share of the picture, shake pixels, flash, tone, fade, glow, shine,
# clarity, blur (the shutter), sharpen, corners (of a quarter turn of vignette angle) and shots 0 to 1; cuts and drop are ORDINARY names, uses how
# many times a video may use each transition from clips, guncam a SHAPES name. A copy of Velocity looks as Velocity does.
# Their names are theirs alone: no look of one's own takes one (reserved()), and they cannot be deleted.
LOOKS = {
    "velocity": {"name": "Velocity", "speed": "snap", "zoom": 0.09, "shake": 9, "flash": 0.22,
                 "cuts": ["slide", "zoom", "white", "blur", "rise"], "drop": "white", "uses": 2, "guncam": "switch",
                 "contrast": 1.08, "saturation": 1.25, "gamma": 1.06, "tone": 0, "fade": 0, "glow": 0, "shine": 0,
                 "corners": 4 / 7, "clarity": 0, "sharpen": 0.5, "blur": 0.7, "shots": 0.55,
                 "moves": list(moves.MOVES), "killfeed": True},
    "cinematic": {"name": "Cinematic", "speed": "glide", "zoom": 0.035, "shake": 0, "flash": 0,
                  "cuts": ["cut", "dissolve"], "drop": "cut", "uses": 1, "guncam": "replay",
                  "contrast": 1.05, "saturation": 0.88, "gamma": 1.0, "tone": 1, "fade": 0, "glow": 0, "shine": 0,
                  "corners": 2 / 3, "clarity": 0, "sharpen": 0.3, "blur": 0.5, "shots": 0.4,
                  "moves": list(moves.MOVES), "killfeed": True},
}
LOOK_KEYS = {k for k in LOOKS["velocity"] if k != "name"}
CLIENT_KEYS = {"moves", "killfeed"}  # what the server does not know
# settings looks kept or shared before did not have yet
ADDED = {"gamma": 1.0, "fade": 0, "glow": 0, "shine": 0, "clarity": 0, **{k: LOOKS["velocity"][k] for k in CLIENT_KEYS}}


def reserved(name):
    """Whether a name is one of MontCS's own looks', in any case or spacing."""
    return " ".join(str(name).split()).lower() in {look["name"].lower() for look in LOOKS.values()}


# Effects that can be switched off. Each name is also the preset key it controls.
EFFECTS = {"speed": "Speed changes", "shutter": "Motion blur", "zoom": "Zoom on kills", "shake": "Shake on kills",
           "flash": "White flashes", "transitions": "Transitions", "color": "Colour grade", "glow": "Glow", "shine": "Shine",
           "vignette": "Dark corners", "clarity": "Clarity", "sharpen": "Sharpening", "shots": "Gunshot sounds",
           "killfeed": "Killfeed on vertical", "guncam": "Gun cam on the drop"}
# How a clip can use a free camera (guncam.py). A preset's "guncam" is what the drop clip gets, as (shape, angle).
SHAPES = {"pov": "First person", "whole": "Gun cam", "switch": "Gun cam from the kill", "replay": "Replay after"}
CUT = ("fade", 2)
# The ordinary transitions, by the name the timeline offers them under: ffmpeg's xfade name and frames.
ORDINARY = {"cut": CUT, "dissolve": ("fade", 24), "white": ("fadewhite", 10), "slide": ("smoothleft", 16),
            "rise": ("smoothup", 16), "zoom": ("zoomin", 16), "blur": ("hblur", 16)}
FORMATS = ("landscape", "vertical")
# What a look of one's own may hold: each number's range. The server checks the same (Look in its app.py).
LOOK_RANGES = {"zoom": (0, 0.15), "shake": (0, 20), "flash": (0, 0.5), "contrast": (0.8, 1.3), "saturation": (0.5, 1.5),
               "gamma": (0.8, 1.25), **dict.fromkeys(("tone", "fade", "glow", "shine", "corners", "clarity", "sharpen", "blur", "shots"), (0, 1))}
MOST_LOOKS = 100


def check_look(look):
    """A look of one's own, as kept or as someone shared it: every setting there and usable, and a name that is not
    one of MontCS's. Returns it with only what a look holds."""
    if not isinstance(look, dict) or not LOOK_KEYS - set(ADDED) <= set(look):
        raise ValueError("That is not a preset MontCS can read.")
    name = " ".join(str(look.get("name", "")).split())
    if not 0 < len(name) <= 40:
        raise ValueError("A preset needs a name of 40 characters at most.")
    if reserved(name):
        raise ValueError("Velocity and Cinematic are MontCS's own presets. Give yours another name.")
    look = {**ADDED, **look, "name": name}
    number = lambda v, lo, hi: type(v) in (int, float) and lo <= v <= hi
    some = lambda v, known: isinstance(v, list) and all(isinstance(x, str) and x in known for x in v) and len(set(v)) == len(v)
    if not (all(number(look[k], lo, hi) for k, (lo, hi) in LOOK_RANGES.items()) and look["speed"] in (*TIMINGS, "none")
            and some(look["cuts"], ORDINARY) and look["cuts"] and look["drop"] in ORDINARY and some(look["moves"], moves.MOVES)
            and isinstance(look["killfeed"], bool) and type(look["uses"]) is int and look["uses"] in (1, 2) and look["guncam"] in SHAPES):
        raise ValueError(f"{name} has a setting MontCS cannot use.")
    return {k: look[k] for k in ("name", *sorted(LOOK_KEYS))}


def look_off(look):
    """What a look of one's own leaves out, as the effects the server is asked to switch off."""
    return [m for m in moves.MOVES if m not in look["moves"]] + ([] if look["killfeed"] else ["killfeed"])


def check_looks(kept):
    """The person's own looks, by id, and the default look, as the page keeps them: {"looks", "default"}. No two
    share a name, in any case or spacing."""
    looks, default = (kept.get("looks"), kept.get("default")) if isinstance(kept, dict) else (None, None)
    if not isinstance(looks, dict) or len(looks) > MOST_LOOKS or not all(re.fullmatch(r"own-[a-z0-9]{1,24}", i) for i in looks):
        raise ValueError("Those are not presets MontCS can keep.")
    checked = {i: check_look(look) for i, look in looks.items()}
    seen = set()
    for look in checked.values():
        if (name := look["name"].lower()) in seen:
            raise ValueError(f"Two of your presets are called {look['name']}. Give one another name.")
        seen.add(name)
    if default not in (*LOOKS, *checked):
        raise ValueError("The default preset is not one of your presets.")
    return {"looks": checked, "default": default}
MIN_SECONDS, MAX_SECONDS = 61, 90  # a little over a minute, so rounding never drops an upload below it
# How long a video should be at least: what the page offers, and what the server accepts. MIN_SECONDS is the default.
LENGTHS, SHORTEST_VIDEO, LONGEST_VIDEO = (30, 45, MIN_SECONDS, 90, 120, 180), 15, 600


def longest(seconds):
    """How long a video planned for at least this long may get when its clips are picked by hand."""
    return round(seconds * MAX_SECONDS / MIN_SECONDS)


# Where CS2 draws the killfeed at 1080p: right edge, highest and lowest line, row distance, most rows to show.
# shortcut: measured with this machine's HUD settings, other HUD scales need other numbers
FEED_RIGHT, FEED_TOP, FEED_BOTTOM, FEED_STEP, FEED_ROWS = 1642, 172, 400, 34, 5
FEED_H = FEED_STEP * FEED_ROWS
# Where a long row can reach into the vertical crop, as (left, right, top, bottom) of the game picture: see for_preview().
REACH = (920, 1268, FEED_TOP, FEED_BOTTOM)
FEED_WIDTH, FEED_Y = 720, 250  # part of the row shown on vertical, and how far down (below TikTok's tabs)
# A clip's kill messages made big ("emphasis", for kills that are hard to see, through smoke or a wall): after each
# kill the player's killfeed rows pop up: on vertical below the crosshair for CALLOUT seconds, on landscape in the place
# of CS2's killfeed, for as long as that has them. Output pixels per killfeed pixel and
# the top of the rows, per format. On vertical they stay clear of what TikTok covers, and the clip goes without the small
# killfeed. On landscape CS2's own is hidden behind them, which would say the same twice (hide_feed()). preview.js draws the same.
CALLOUT, CALLOUT_SIZE, CALLOUT_TOP = 1.5, {"landscape": 2.0, "vertical": 1.8}, {"landscape": 176, "vertical": 1150}
CALLOUT_RIGHT = 1670  # on landscape: the top and right of what hide_feed() covers, so they lie over it
EMPHASIS_TAGS = ("wallbang", "smoke")  # clips with these kills are emphasised unless the person says otherwise


def preset_without(name, off=(), timing=None):
    """A preset with some effects switched off, and its own timing unless another is given."""
    timing = timing or PRESETS[name]["timing"]
    preset = {**PRESETS[name], **TIMINGS[timing], "timing": timing, **dict.fromkeys(off, 0)}
    preset["moves"] = [] if "transitions" in off else [m for m in moves.MOVES if m not in off]
    if "transitions" in off:
        preset.update(transitions=[CUT], drop=CUT)
    elif "flash" in off:
        preset["transitions"] = [t for t in preset["transitions"] if t[0] != "fadewhite"]
        if preset["drop"][0] == "fadewhite":
            preset["drop"] = preset["transitions"][0]
    return preset


# --- Music ---------------------------------------------------------------

def decode(path, rate, channels, start=0.0, duration=None):
    cut = ["-ss", f"{start:.4f}"] + (["-t", f"{duration:.4f}"] if duration else [])
    raw = subprocess.run([csdm.FFMPEG, "-v", "error", *cut, "-i", str(path), "-vn", "-f", "f32le",
                          "-ac", str(channels), "-ar", str(rate), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, channels)


def tidy_beats(beats, duration):
    """Fill gaps, drop extra beats, extend to both ends of the song, and smooth out the tracker's 20 ms steps."""
    period = float(np.median(np.diff(beats)))
    filled = [beats[0]]
    for b in beats[1:]:
        if b - filled[-1] < 0.75 * period:
            continue  # the tracker counts some parts in double time: clips planned on those beats would play twice as fast
        n = max(round((b - filled[-1]) / period), 1)
        filled.extend(np.linspace(filled[-1], b, n + 1)[1:])
    filled = np.array(filled)
    smooth = [np.polyval(np.polyfit(np.arange(lo, hi) - i, filled[lo:hi], 1), 0)
              for i in range(len(filled)) for lo, hi in [(max(i - 4, 0), min(i + 5, len(filled)))]]
    period = (smooth[-1] - smooth[0]) / (len(smooth) - 1)  # the median above is only good to 20 ms
    return np.concatenate([np.arange(smooth[0] - period, 0, -period)[::-1], smooth,
                           np.arange(smooth[-1] + period, duration, period)])


def analyse_music(path):
    """Beat times, which beats start a bar, and the drop (all as beat indexes)."""
    cache = Path(f"{path}.beats.json")
    if cache.exists():
        return json.loads(cache.read_text())
    from beat_this.inference import Audio2Beats  # slow import, only needed for new tracks
    sr = 22050
    y = decode(path, sr, 1)[:, 0]
    duration = len(y) / sr
    beats, downbeats = Audio2Beats(checkpoint_path=str(csdm.model("beat_this-final0.ckpt")), device="cpu", dbn=False)(y.copy(), sr)
    if len(beats) < 32 or len(downbeats) < 8:
        raise ValueError("No steady beat was found in this track, or it is too short")
    beats = tidy_beats(beats, duration)
    bars = sorted({int(np.abs(beats - d).argmin()) for d in downbeats})

    level = np.array([np.sqrt(np.mean(y[int(beats[a] * sr):int(beats[b] * sr)] ** 2)) for a, b in zip(bars, bars[1:])])
    jump = [level[i:i + 4].mean() - level[i - 4:i].mean() for i in range(4, len(level) - 4)]
    drop = bars[4 + int(np.argmax(jump))] if jump else bars[0]

    peaks = np.abs(y[:len(y) // 1200 * 1200]).reshape(1200, -1).max(axis=1)
    info = {"bpm": round(60 / float(np.median(np.diff(beats))), 1), "duration": duration, "bars": bars, "drop": drop,
            "beats": [round(float(b), 4) for b in beats],
            "peaks": [round(float(p), 3) for p in peaks / max(peaks.max(), 1e-6)]}
    cache.write_text(json.dumps(info))
    return info


# --- Planning ------------------------------------------------------------


def kind_of(transition):
    """The name the timeline shows a planned transition under."""
    name, frames = transition
    return name if name in moves.MOVES else "cut" if frames <= 2 else next(k for k, (n, _) in ORDINARY.items() if n == name and k != "cut")


def transition_start(shot):
    """The output frame at which the transition into this shot starts."""
    return round(shot["times"][0] * OUT_FPS) - shot["transition"][1] // 2


def speeds(a, b, distance, preset, at):
    """Speed at each moment of one stretch between two pinned points, covering `distance` source seconds.

    a, b: seconds since the kill before and until the kill after, infinite next to a cut. The footage runs at cruise
    speed and slows down at the kills. What is left over is made up in one burst, only as long as it has to be, with
    its middle `at` this far through the stretch.
    """
    t = np.arange(len(a)) * STEP
    ramps = preset["hold"] + preset["ease"]
    sides = int(np.isfinite(a[0])) + int(np.isfinite(b[-1]))  # kills next to this stretch, always 1 or 2
    squeeze = min(1, t[-1] / ramps / sides)  # shorter ramps where the kills are close together
    smooth = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
    away = smooth((np.minimum(a, b) / squeeze - preset["hold"]) / preset["ease"])  # 0 at a kill, 1 clear of it
    covered = lambda v: (v.sum() - (v[0] + v[-1]) / 2) * STEP
    crawl = np.full(len(a), preset["kill"])
    base = crawl + (preset["cruise"] - preset["kill"]) * away
    if distance <= covered(base):  # little footage for this much music: less speed between the kills
        if distance <= covered(crawl):
            return crawl * distance / covered(crawl)
        return crawl + (base - crawl) * (distance - covered(crawl)) / covered(base - crawl)
    burst = lambda half: (preset["burst"] - preset["cruise"]) * away * smooth((half - np.abs(t - at * t[-1])) / preset["ease"])
    # at least one step wide, so there is always something to scale; at `high` the burst fills the whole stretch
    low, high = STEP, t[-1] + preset["ease"]
    for _ in range(30):
        half = (low + high) / 2
        low, high = (half, high) if covered(base + burst(half)) < distance else (low, half)
    extra = burst(high)
    return base + extra * (distance - covered(base)) / covered(extra)


def remap(shot, preset, t):
    """Source seconds for music times t. Hits every pinned kill and cut exactly and never runs backwards."""
    times, source = shot["times"], shot["source"]
    grid, position, last = [], [], len(times) - 2
    for i, (start, end) in enumerate(zip(times, times[1:])):
        n = max(round((end - start) / STEP), 2)
        since = np.linspace(0, n * STEP, n + 1)
        distance, scale = source[i + 1] - source[i], (end - start) / (n * STEP)
        if preset["speed"]:
            never = np.full(n + 1, np.inf)
            at = 0 if i == 0 else 1 if i == last else preset["at"]  # fast in from a cut, and fast out into the next
            v = speeds(since if i else never, since[::-1] if i < last else never, distance / scale, preset, at)
        else:
            v = np.ones(n + 1)
        done = np.concatenate([[0], np.cumsum((v[1:] + v[:-1]) / 2)])
        grid.append(start + since * scale)
        position.append(source[i] + distance * done / done[-1])
    # Transitions run past the cuts: keep the speed, but no faster than the spare footage there allows.
    slope = lambda k: (position[k][1 if k == 0 else -1] - position[k][0 if k == 0 else -2]) / (grid[k][1] - grid[k][0])
    before = min(slope(0), source[0] / OVERRUN)
    after = min(slope(-1), max(shot["length"] - source[-1], 0) / OVERRUN)
    return (np.interp(t, np.concatenate(grid), np.concatenate(position))
            + np.minimum(t - times[0], 0) * before + np.maximum(t - times[-1], 0) * after)


def curve(shot, preset):
    """remap() once per output frame, starting OVERRUN before the cut, for the browser."""
    frames = int(np.ceil((shot["times"][-1] - shot["times"][0] + 2 * OVERRUN) * OUT_FPS))
    return remap(shot, preset, shot["times"][0] - OVERRUN + np.arange(frames + 1) / OUT_FPS).round(4).tolist()


# --- Rendering -----------------------------------------------------------

# NVENC: about twice as fast as x264 veryfast at the same quality, files ~30% bigger. Needs NVIDIA driver 610+.
COLOR = ["-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-color_range", "tv"]
ENCODE = ["-c:v", "h264_nvenc", "-tune", "hq", "-rc", "vbr", "-b:v", "0", *COLOR]


def motion(raw, shot, preset, t0, k):
    """Zoom punch, shake and flash after each kill, on frame k (from 0) of a part that starts t0 seconds into the
    video. Only the game picture moves, not the killfeed strips below it. Done here, not in ffmpeg, because its
    perspective and eq filters are GPL-only. ui/app/utils/preview.js draws the same from the same numbers."""
    hits = np.round([float(t) - t0 for t in [*shot.get("echo", []), *shot["times"][1:-1]]], 4)
    now = k / OUT_FPS
    pulse = lambda rate: float(np.exp(-rate * (now - hits[hits <= now])).sum())
    h = len(raw) * 2 // 3 // W
    if preset["zoom"] or preset["shake"]:
        hit = min(1.3, pulse(6))
        # shaking needs a little zoom, or the picture edge would show; the shake fades with it, so it never gets there
        zoom = (1 - 1 / (1 + max(preset["zoom"], 0.02 if preset["shake"] else 0) * hit)) / 2
        dx, dy = (preset["shake"] * hit * np.sin((k + 1) * f) for f in (2.1, 2.9))
        if max(W * zoom, abs(dx), abs(dy)) > 0.01:  # less would not move a pixel
            scale = 1 - 2 * zoom  # of the picture's part that fills the frame: an axis-aligned zoom, plus the shake
            raw = raw.copy()
            planes = [(raw[:H * W].reshape(H, W), 1), *((c, 2) for c in raw[h * W:].reshape(2, h // 2, W // 2)[:, :H // 2])]
            for plane, sub in planes:
                to = np.float32([[scale, 0, (W * zoom + dx) / sub], [0, scale, (H * zoom + dy) / sub]])
                plane[:] = cv2.warpAffine(plane, to, plane.shape[::-1], flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
                                          borderMode=cv2.BORDER_REPLICATE)
    if preset["flash"] and (bright := preset["flash"] * min(1, pulse(14))):
        raw = raw.copy()
        luma = raw[:H * W].reshape(H, W)
        # eq's own rounding: it keeps brightness as a 32-bit float, then works in whole steps of 1/200
        luma[:] = cv2.add(luma, int(100 * float(np.float32(bright)) + 100) * 511 // 200 - 256)
    return raw


def callout(shot, t, vertical):
    """How much the big kill messages show at music time t, from 0 to 1, and how much larger than at rest they are.
    They pop in at each kill, settle, and fade out at the end. On landscape they stay as long as CS2's own rows would:
    they lie over the place hide_feed() covers."""
    since = [t - k for k in shot["times"][1:-1] if k <= t] if shot.get("emphasis") else []
    if not since:
        return float(bool(shot.get("emphasis")) and not vertical), 1.0
    gone, smooth = min(since), lambda x: float(np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1)))
    return smooth(gone / 0.06) * (1 - smooth((gone - CALLOUT + 0.3) / 0.3)) if vertical else 1.0, 1 + 0.35 * (1 - smooth(gone / 0.2))


# What hide_feed() covers: left and right, softened over this many pixels outside them, and the top.
HIDE_LEFT, HIDE_RIGHT, HIDE_SOFT, HIDE_TOP = 1030, 1646, 24, 176


def feed_bottom(shot, at):
    """How far down CS2's killfeed reaches at a second of a clip with big kill messages, or 0 without any row."""
    rows = min(sum(start <= at < end for start, end in shot.get("feed", ())), FEED_ROWS)
    return HIDE_TOP + 10 + FEED_STEP * rows if rows else 0


def covered(plane, top, end, columns):
    """What to put over a part of a plane: the picture above and below it, mirrored into its place and blended."""
    size = end - top
    down = ((np.arange(size) + 0.5) / size)[:, None]
    above = plane[np.abs(np.arange(top - 1, top - 1 - size, -1)), columns]  # abs: mirrored again at the top of the picture
    below = plane[end:end + size, columns][::-1]
    return above + (below.astype(np.float32) - above) * (down * down * (3 - 2 * down))


def hide_feed(raw, bottom):
    """A raw frame without CS2's killfeed, covered()."""
    if not bottom:
        return raw
    raw, h = raw.copy(), len(raw) * 2 // 3 // W
    x0, x1 = HIDE_LEFT - HIDE_SOFT, HIDE_RIGHT + HIDE_SOFT
    for plane, sub in ((raw[:h * W].reshape(h, W), 1), *((c, 2) for c in raw[h * W:].reshape(2, h // 2, W // 2))):
        top, end, columns = HIDE_TOP // sub, bottom // sub, slice(x0 // sub, x1 // sub)
        part = plane[top:end, columns]
        x = (np.arange(part.shape[1]) + 0.5) * sub
        there = np.clip(np.minimum(x, x1 - x0 - x) / HIDE_SOFT, 0, 1)
        part[:] = np.round(part + (covered(plane, top, end, columns) - part) * there).astype(np.uint8)
    return raw


def with_callout(raw, shown, pop, vertical):
    """A raw frame with killfeed strips (with_killfeed()), with its killfeed rows drawn large into the game picture.
    The vertical video is the middle 608 columns, 1080 / 608 times as large: the rows go where they land right there.
    On landscape they go where CS2 has them, lined up on the right as there."""
    if shown <= 0:
        return raw
    kind = "vertical" if vertical else "landscape"
    zoom = 1080 / 608 if vertical else 1  # output pixels per game pixel
    size = CALLOUT_SIZE[kind] * pop / zoom  # game pixels per killfeed pixel
    width, height = 2 * round(FEED_WIDTH * size / 2), 2 * round(FEED_H * size / 2)
    left = 2 * round((W - width) / 4) if vertical else CALLOUT_RIGHT - width
    top = 2 * round(CALLOUT_TOP[kind] / zoom / 2)
    h = len(raw) * 2 // 3 // W
    raw = raw.copy()
    luma, chroma = raw[:h * W].reshape(h, W), raw[h * W:].reshape(2, h // 2, W // 2)
    side = (W - FEED_WIDTH) // 2
    strips = [luma[H:H + FEED_H, side:side + FEED_WIDTH], luma[H + FEED_H:H + 2 * FEED_H, side:side + FEED_WIDTH],
              *(plane[H // 2:(H + FEED_H) // 2, side // 2:(side + FEED_WIDTH) // 2] for plane in chroma)]
    if not strips[1].any():
        return raw
    if not vertical:  # the strips have each row in the middle
        strips = [strip.copy() for strip in strips]
        for y in range(0, FEED_H, FEED_STEP):
            if len(there := np.flatnonzero(strips[1][y + FEED_STEP // 2 - 1] > 127)):
                move = (FEED_WIDTH - 1 - there[-1]) // 2
                for strip, sub in zip(strips, (1, 1, 2, 2)):
                    band = strip[y // sub:(y + FEED_STEP) // sub]
                    band[:] = np.roll(band, 2 * move // sub, axis=1)
    mask = cv2.resize(strips[1], (width, height), interpolation=cv2.INTER_LINEAR)
    alpha = np.clip((mask.astype(np.float32) / 255 - 0.4) / 0.2, 0, 1)
    alpha = alpha * alpha * (3 - 2 * alpha) * shown
    # only the part inside the picture
    x0, x1, y1 = max(left, 0), min(left + width, W), min(top + height, H)
    if x1 <= x0 or y1 <= top:
        return raw
    parts = [(luma, 1, strips[0], alpha)]
    half = cv2.resize(alpha, (width // 2, height // 2), interpolation=cv2.INTER_AREA)
    parts += [(plane, 2, rows, half) for plane, rows in zip(chroma, strips[2:])]
    for plane, sub, rows, a in parts:
        big = cv2.resize(rows, (width // sub, height // sub), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        a, big = a[:(y1 - top) // sub, (x0 - left) // sub:(x1 - left) // sub], big[:(y1 - top) // sub, (x0 - left) // sub:(x1 - left) // sub]
        under = plane[top // sub:y1 // sub, x0 // sub:x1 // sub]
        under[:] = np.round(under + (big - under) * a).astype(np.uint8)
    return raw


def light(preset, vertical):
    """The filters of a look's glow, shine and clarity, from 0 to 1 each, or an empty string. ui/app/utils/light.js draws
    the same. Clarity and shine compare the picture's luma with a wide blur of it: clarity widens every difference, shine
    lights up what is brighter than around it, more the brighter it is, so glints gain and even skies and walls do not.
    Glow is what is brighter than 0.75, in its own colour, blurred and laid over the picture. Bright counts red most, then
    green: orange muzzle flashes glow, and Dust2's sand is not washed out (tuned by eye on both).
    The blurs are made at a quarter of the size, and the rest in YUV, where it costs a third of what it does in RGB."""
    glow, shine, clarity = (preset.get(k, 0) for k in ("glow", "shine", "clarity"))  # get: a server from before them
    if not (glow or shine or clarity):
        return ""
    w, h, near = (1080, 1920, 1080 / 608) if vertical else (W, H, 1)  # near: how much larger vertical shows the game
    soft = [name for name, on in (("[f1]", clarity), ("[f2]", shine)) if on]
    copies = ["[p]", "[s]", *(["[q]", "[r]"] if shine else [])]
    graph = [f"split={len(copies)}{''.join(copies)}",
             f"[s]scale={w // 4}:{h // 4}:flags=area{',split[g][f]' if glow and soft else '[g]' if glow else '[f]'}"]
    now = "[p]"
    if soft:
        graph.append(f"[f]gblur=sigma={15 * near:g}:steps=3:planes=1,scale={w}:{h}:flags=bilinear"
                     + (f",split{''.join(soft)}" if len(soft) > 1 else soft[0]))
    if clarity:
        graph.append(f"[p][f1]mix=inputs=2:weights='{1 + 0.8 * clarity:g} {-0.8 * clarity:g}':scale=1:planes=1[c]")
        now = "[c]"
    if shine:
        graph += [f"[q][f2]mix=inputs=2:weights='{5 * shine:g} {-5 * shine:g}':scale=1:planes=1[d]",
                  "[d][r]blend=c0_mode=multiply[e]", f"{now}[e]blend=c0_mode=screen[h]"]
        now = "[h]"
    if glow:
        weigh, lift = ":".join(f"{c}r=0.5:{c}g=0.4:{c}b=0.1" for c in "rgb"), "'max(val-0.75*maxval,0)*4'"
        chroma = f"'(val-128)*{2 * glow:g}+128'"
        graph += ["[g]format=gbrp,split[g1][g2]", f"[g2]colorchannelmixer={weigh},lutrgb=r={lift}:g={lift}:b={lift}[g3]",
                  f"[g1][g3]blend=all_mode=multiply,gblur=sigma={7 * near:g},scale={w}:{h}:flags=bilinear:out_color_matrix=bt709:out_range=tv,"
                  f"format=yuv420p,lutyuv=y='(val-16)*{2 * glow:g}':u={chroma}:v={chroma}[g4]",
                  f"{now}[g4]blend=c0_mode=screen:c1_mode=grainmerge:c2_mode=grainmerge[z]"]
        now = "[z]"
    return ";".join(graph).removesuffix(now)


def look(preset, vertical):
    return ",".join(f for f in (preset["color"], light(preset, vertical), preset["sharpen"], preset["vignette"]) if f) or "null"


def find_kills(red, before=()):
    """The player's own killfeed rows in a frame's red plane, as (top, bottom, left) with top and bottom inclusive.

    CS2 outlines the player's own kills in red, so a row is a pair of red lines of the same length, one plate height
    apart, with something less red in between. Rows slide when old ones expire, so they can be at any height.
    Rows found in the frame before are kept on red backgrounds, as long as their outline still stands out.
    """
    right, first = FEED_RIGHT // 2 - 1, FEED_TOP // 2
    area = red[first:FEED_BOTTOM // 2, :right - 4][:, ::-1] > 146  # the last 4 columns are the rounded corner
    length = np.where(area.all(axis=1), 9999, area.argmin(axis=1)) + 4
    lines = (length >= 60) & (length <= FEED_WIDTH // 2)
    found, y = [], 0
    while y < len(lines) - 14:
        ends = [e for e in range(y + 13, min(y + 18, len(lines))) if lines[e] and abs(length[e] - length[y]) <= 4]
        if lines[y] and ends:
            # How far the lines reach is no measure of the row: over some backgrounds they break off half way. Its left
            # and right sides are, red over more height than any letter.
            inner = red[first + y + 3:first + y + 12, :right + 2].astype(np.int16)
            side = (np.maximum(inner[:, 1:-2], inner[:, 2:-1]) - np.maximum(inner[:, :-3], inner[:, 3:])).min(axis=0)  # side[x - 1]: columns x, x + 1
            lefts = np.flatnonzero(side[right - FEED_WIDTH // 2:right - 60] > 8)
            if side[right - 2] > 8 and len(lefts):
                left = right - FEED_WIDTH // 2 + 1 + int(lefts[-1])
                found.append((first + y, first + ends[-1], left))
                y = ends[0] + 1  # the last of them can be the next row's top line already
                continue
        y += 1
    for top, bottom, left in before:
        if all(bottom < t + 3 or top > b - 3 for t, b, _ in found):  # rows next to each other can share a line or two
            inside = red[top + 5:top + 11, left + 3:right - 4].mean()
            if min(red[line, left + 3:right - 4].mean() for line in (top, bottom)) > inside + 8:
                found.append((top, bottom, left))
    return sorted(found)[-FEED_ROWS:]


def pokes(rows):
    """The parts of killfeed rows that reach into the vertical crop, in half-size pixels: (top, end, left, right).
    Rows right below each other are one part as far as both reach, so neither is mirrored into the other's place."""
    edge, found = (W + 608) // 4 + 1, []
    lefts = sorted({left - 1 for _, _, left in rows if left <= edge})
    for x, right in zip(lefts, lefts[1:] + [edge]):
        parts = []
        for top, bottom, left in sorted(rows):
            if left - 1 <= x:
                start = parts.pop()[0] if parts and top - 1 <= parts[-1][1] + 2 else top - 1
                parts.append((start, bottom + 2, x, right))
        found += parts
    return found


def with_killfeed(frame, rows, vertical):
    """A raw yuv420p frame with two strips added below it: the player's own killfeed rows, centred, and their mask.

    rows holds what was found in the frame before and is updated; start a clip with an empty list.
    vertical: a long row reaches into the vertical crop, where it would show a second time, cut off. Cover that bit
    with the picture around it, covered(). The landscape picture shows all of the row.
    """
    frame = frame.copy()
    planes = [frame[:W * H].reshape(H, W), *frame[W * H:].reshape(2, H // 2, W // 2)]
    strips = [np.zeros((FEED_H, W), np.uint8), *np.full((2, FEED_H // 2, W // 2), 128, np.uint8)]
    mask = np.zeros((FEED_H, W), np.uint8)
    right = FEED_RIGHT // 2
    rows[:] = find_kills(planes[2], rows)
    for n, (top, bottom, left) in enumerate(rows):
        width, height, out, y = right - left, bottom - top + 1, (W // 2 - right + left) // 2, n * FEED_STEP // 2
        height = min(height, FEED_STEP // 2)
        for strip, plane, scale in zip(strips, planes, (2, 1, 1)):
            strip[scale * y:scale * (y + height), scale * out:scale * (out + width)] = \
                plane[scale * top:scale * (top + height), scale * left:scale * right]
        # the outline can start on the second of the two picture lines that share a colour line
        mask[2 * y + 1:2 * (y + height) - 1, 2 * out:2 * (out + width)] = 255
    for top, end, left, right in pokes(rows) if vertical else ():
        for plane, scale in zip(planes, (2, 1, 1)):
            columns = slice(scale * left, scale * right)
            plane[scale * top:scale * end, columns] = np.round(covered(plane, scale * top, scale * end, columns))
    grey = np.full((FEED_H // 2, W // 2), 128, np.uint8)
    return np.concatenate([planes[0].ravel(), strips[0].ravel(), mask.ravel(), planes[1].ravel(), strips[1].ravel(),
                           grey.ravel(), planes[2].ravel(), strips[2].ravel(), grey.ravel()])


def for_preview(frame, rows):
    """with_killfeed() for a small copy, which the preview draws both formats from: the game picture is the landscape one,
    and where the vertical one covers long rows, its REACH is beside the killfeed rows, with its mask beside theirs. The
    strips are lower than REACH, so it is in two parts. game() in ui/app/utils/preview.js puts it back."""
    whole = with_killfeed(frame, rows, False)
    if not pokes(rows):
        return whole
    cropped, h = with_killfeed(frame, list(rows), True), H + 2 * FEED_H
    mask = np.zeros((H, W), np.uint8)
    for top, end, left, right in pokes(rows):
        mask[2 * top:2 * end, 2 * left:2 * right] = 255
    x0, x1, y0, y1 = REACH
    split = y0 + 168  # a multiple of 4, so colours stay in place at half the size
    for top, bottom, at in ((y0, split, 0), (split, y1, 1400)):
        box = np.s_[top:bottom, x0:x1]
        luma = whole[:h * W].reshape(h, W)
        luma[H:H + bottom - top, at:at + x1 - x0] = cropped[:h * W].reshape(h, W)[box]
        luma[H + FEED_H:H + FEED_H + bottom - top, at:at + x1 - x0] = mask[box]
        for to, plane in zip(*(f[h * W:].reshape(2, h // 2, W // 2) for f in (whole, cropped))):
            to[H // 2:(H + bottom - top) // 2, at // 2:(at + x1 - x0) // 2] = plane[top // 2:bottom // 2, x0 // 2:x1 // 2]
    return whole


def picture(preset, vertical, strips=False):
    """The filter graph from raw frames, already moved by motion(), to the finished look. strips: the frames have
    the killfeed strips below the game picture (with_killfeed())."""
    game = f"crop={W}:{H}:0:0," if strips else ""
    if not vertical:
        return game + look(preset, False)
    to_vertical = f"crop=608:1080,scale=1080:1920:flags=lanczos,setsar=1,{look(preset, True)}"
    if not preset["killfeed"]:
        return game + to_vertical
    return (f"split=3[game][feed][mask];[game]crop={W}:{H}:0:0,{to_vertical}[base];"
            f"[feed]crop={FEED_WIDTH}:{FEED_H}:{(W - FEED_WIDTH) // 2}:{H}[rows];"
            f"[mask]crop={FEED_WIDTH}:{FEED_H}:{(W - FEED_WIDTH) // 2}:{H + FEED_H},format=gray[alpha];"
            f"[rows][alpha]alphamerge,scale=1080:-2:flags=lanczos[plates];[base][plates]overlay=0:{FEED_Y}")


def source_frames(shot, preset, first, last, stop=None):
    """Raw yuv420p pictures for output frames first..last-1 (frame 0 is music time 0), time remapped and motion blurred.
    stop: the second of the clip at which it stands still, if before its end."""
    t = np.arange(first, last + 1) / OUT_FPS
    src = np.clip(remap(shot, preset, t), 0, stop or shot["length"]) * SRC_FPS
    begin = max(int(src[0]) - 1, 0)
    size = W * H * 3 // 2
    reader = subprocess.Popen([csdm.FFMPEG, "-v", "error", "-ss", f"{begin / SRC_FPS:.5f}", "-i", str(shot["clip"]),
                               "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], stdout=subprocess.PIPE)
    frames, read = deque(), begin  # frames[-1] is source frame read-1
    try:
        for i in range(last - first):
            lo = max(int(src[i]), begin)
            hi = max(int(src[i] + (src[i + 1] - src[i]) * preset["shutter"]), lo + 1)
            while read < hi:
                raw = reader.stdout.read(size)
                if len(raw) < size:
                    break  # end of the clip: hold the last frame
                frames.append(np.frombuffer(raw, np.uint8))
                read += 1
            if not frames:
                raise RuntimeError(f"Recorded clip has no usable frames: {Path(shot['clip']).name}")
            while len(frames) > 1 and read - len(frames) < lo:
                frames.popleft()
            pick = list(frames)[:hi - lo]
            if len(pick) == 1:
                yield pick[0]
            else:
                total = np.zeros(size, np.uint16)
                for f in pick:
                    total += f
                yield ((total + len(pick) // 2) // len(pick)).astype(np.uint8)
    finally:
        reader.kill()
        reader.wait()


def full_colour(raw):
    """The game picture of a raw yuv420p frame (with or without killfeed strips) as one H x W x 3 array."""
    h = len(raw) * 2 // 3 // W
    u, v = raw[h * W:].reshape(2, h // 2, W // 2)[:, :H // 2]
    return cv2.merge([raw[:H * W].reshape(H, W), *(cv2.resize(c, (W, H), interpolation=cv2.INTER_NEAREST) for c in (u, v))])  # put_back() undoes this exactly


def put_back(raw, image):
    """A copy of a raw frame with another game picture."""
    raw = raw.copy()
    h = len(raw) * 2 // 3 // W
    raw[:H * W] = image[:, :, 0].ravel()
    raw[h * W:].reshape(2, h // 2, W // 2)[:, :H // 2] = [cv2.resize(image[:, :, i], (W // 2, H // 2), interpolation=cv2.INTER_AREA) for i in (1, 2)]
    return raw


def render_shot(shot, preset, first, last, out, vertical, before=None):
    """Write output frames first..last-1. They begin with the transition out of the shot `before`, if one is given."""
    color = ["-colorspace", "bt709", "-color_range", "tv"]
    # the killfeed strips: for the killfeed on vertical, and for the big kill messages
    feed = bool(vertical and preset["killfeed"] or shot.get("emphasis") or before and before.get("emphasis"))
    kind, length = shot["transition"] if before else (None, 0)
    hold = shot.get("hold", 0) if before else 0  # frames of the old kill before the move starts
    if before:
        shot = {**shot, "echo": before["times"][1:-1]}  # its last kill still shakes the picture
        # These keep the picture in which the kill is shown, so the outline and the gun stay in place.
        stop = before["source"][-2] + moves.SHOWN if kind in moves.HOLD else None
        old = source_frames(before, preset, first, first + length, stop)
        art = moves.art(kind, before["art"], shot["radar"])
        if isinstance(art, str):
            art = cv2.imread(art, cv2.IMREAD_GRAYSCALE)
    writer = subprocess.Popen([csdm.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", *color,
                               "-s", f"{W}x{H + 2 * FEED_H if feed else H}", "-r", str(OUT_FPS), "-i", "-", "-vf",
                               picture(preset, vertical, feed), *ENCODE, "-preset", "p1", "-cq", "14", str(out)],
                              stdin=subprocess.PIPE)
    rows, old_rows, previous = [], [], None

    def prepared(image, shot, rows, k, stop=None):
        """A clip's picture for frame k, with the killfeed strips, and without CS2's killfeed while the big one lies over it."""
        image = with_killfeed(image, rows, vertical) if feed else image
        if vertical or not rows or not shot.get("feed"):  # no rows: no big one either
            return image
        at = remap(shot, preset, np.array([(first + k) / OUT_FPS]))[0]
        return hide_feed(image, feed_bottom(shot, min(at, stop or at)))
    try:
        for k, image in enumerate(source_frames(shot, preset, first, last)):
            image = prepared(image, shot, rows, k)
            showing = shot  # whose killfeed rows the frame has
            if k < length:
                if (fresh := next(old, None)) is not None:
                    previous = prepared(fresh, before, old_rows, k, stop)
                mixed = moves.blend(kind, shot["steps"], k, full_colour(previous), full_colour(image), art,
                                    (600, 1320) if vertical else (0, W), hold)  # the vertical crop, and some for zoom and shake
                if k - hold < (length - hold) / 2:
                    image, showing = previous, before
                image = put_back(image, mixed)
            frame = motion(image, shot, preset, first / OUT_FPS, k)
            if feed:
                frame = with_callout(frame, *callout(showing, (first + k) / OUT_FPS, vertical), vertical)
                if showing.get("emphasis"):  # no small killfeed on vertical: empty its mask
                    frame[(H + FEED_H) * W:(H + 2 * FEED_H) * W] = 0
            writer.stdin.write(frame)
    finally:
        writer.stdin.close()
        failed = writer.wait()
    if failed:
        raise RuntimeError("ffmpeg failed while rendering a clip")


def mix_audio(timeline, music_path, preset):
    """Music plus each kill's gunshot at its original speed."""
    start, seconds = timeline["start"], timeline["end"] - timeline["start"]
    mix = np.zeros((int(seconds * SR), 2), np.float32)
    song = decode(music_path, SR, 2, start, seconds)[:len(mix)]
    mix[:len(song)] = song * 0.85
    for shot in timeline["shots"]:
        for src, when in zip(shot["source"][1:-1], shot["times"][1:-1]):
            begin = max(src - 0.15, 0)
            sound = decode(shot["clip"], SR, 2, begin, 0.75).copy()
            ramp = np.minimum(np.linspace(0, len(sound) / SR / 0.05, len(sound)), 1)
            fade = np.minimum(np.linspace(len(sound) / SR / 0.4, 0, len(sound)), 1)
            at = int((when - (src - begin) - start) * SR)
            sound = sound[max(-at, 0):len(mix) - max(at, 0)]
            mix[max(at, 0):max(at, 0) + len(sound)] += sound * (ramp * fade)[-len(sound) or None:, None][:len(sound)] \
                * preset["shots"]
    return mix


def run_ffmpeg(args, seconds, report):
    """Run ffmpeg and report how far it is, from 0 to 1."""
    p = subprocess.Popen([csdm.FFMPEG, "-v", "error", "-y", "-progress", "pipe:1", *args], stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        key, _, value = line.strip().partition("=")
        if key == "out_time_us" and value.isdigit():
            report(min(int(value) / 1e6 / seconds, 1))
    if p.wait():
        raise RuntimeError("ffmpeg failed. The terminal shows why.")


def render(timeline, music_path, preset, formats, work, out, progress=lambda text, **_: None):
    """Make the video in each format. Each shot of the timeline needs its recorded "clip" and the path of its "art"."""
    shots = timeline["shots"]
    first, last = (round(timeline[k] * OUT_FPS) for k in ("start", "end"))
    seconds = (last - first) / OUT_FPS
    # Each part starts where its transition starts. Ours are drawn into the new part, so the old one can stop there.
    ours = [bool(s.get("steps")) for s in shots]
    starts = [first] + [transition_start(s) for s in shots[1:]]
    overlap = [0] + [0 if mine else s["transition"][1] for s, mine in zip(shots[1:], ours[1:])]
    ends = [start + both for start, both in zip(starts[1:], overlap[1:])] + [last]
    sound = work / "mix.f32"
    mix_audio(timeline, music_path, preset).tofile(sound)

    videos = []
    for n, kind in enumerate(f for f in FORMATS if f in formats):
        report = lambda text, part: progress(text, fraction=(n + part) / len(formats))
        parts = [work / f"{kind}{i}.mp4" for i in range(len(shots))]
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(render_shot, shot, preset, starts[i], ends[i], parts[i], kind == "vertical",
                                shots[i - 1] if ours[i] else None) for i, shot in enumerate(shots)]
            for done, job in enumerate(as_completed(jobs), 1):
                job.result()
                report("Adding effects", 0.5 * done / len(shots))

        graph, stream = [f"[{i}:v]settb=1/{OUT_FPS},setpts=N[v{i}]" for i in range(len(parts))], "v0"
        for i, shot in enumerate(shots[1:], 1):
            join = f"concat,settb=1/{OUT_FPS}" if ours[i] else (f"xfade={shot['transition'][0]}:duration={overlap[i] / OUT_FPS:.5f}"
                                                                f":offset={(starts[i] - first) / OUT_FPS:.5f}")
            graph.append(f"[{stream}][v{i}]{join}[x{i}]")
            stream = f"x{i}"
        graph += [f"[{stream}]fade=in:0:15,fade=out:st={seconds - 0.8:.3f}:d=0.8,format=yuv420p[v]",
                  f"[{len(parts)}:a]afade=in:d=0.25,afade=out:st={seconds - 1.2:.3f}:d=1.2,"
                  f"alimiter=limit=0.95:level=false:latency=true[a]"]
        inputs = [a for p in parts for a in ("-i", str(p))]
        videos.append(out.with_name(f"{out.name}-{kind}.mp4"))
        run_ffmpeg([*inputs, "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(sound), "-filter_complex",
                    ";".join(graph), "-map", "[v]", "-map", "[a]", *ENCODE, "-preset", "p5", "-cq", "23",
                    "-c:a", "aac", "-b:a", "256k", "-t", f"{seconds:.4f}", "-movflags", "+faststart", str(videos[-1])],
                   seconds, lambda part: report("Writing the video", 0.5 + 0.5 * part))
        for p in parts:
            p.unlink()
    return videos


# --- Preview -------------------------------------------------------------

def preview_index(path):
    """What the page needs to decode a preview file frame by frame (WebCodecs): the codec, its setup bytes (the file's
    avcC box) and every frame's byte offset, size and whether it is a keyframe, in decoding order."""
    found = subprocess.run([csdm.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pos,size,flags:stream=avg_frame_rate",
                            "-of", "json", str(path)], capture_output=True, text=True, check=True)
    probe = json.loads(found.stdout)
    data = Path(path).read_bytes()
    at = data.index(b"avcC")
    setup = data[at + 4:at - 4 + int.from_bytes(data[at - 4:at], "big")]
    rate = probe["streams"][0]["avg_frame_rate"].split("/")
    return {"codec": f"avc1.{setup[1:4].hex()}", "description": list(setup), "fps": int(rate[0]) / int(rate[1]),
            "frames": [[int(f["pos"]), int(f["size"]), "K" in f["flags"]] for f in probe["packets"]]}


def make_preview(clip, out):
    """Small copies of a recorded clip for the browser: video with the killfeed strips below, sound and a thumbnail."""
    size = W * H * 3 // 2
    reader = subprocess.Popen([csdm.FFMPEG, "-v", "error", "-i", str(clip), "-vf", "fps=60", "-f", "rawvideo", "-pix_fmt",
                               "yuv420p", "-"], stdout=subprocess.PIPE)
    small = Path(f"{out}.part.mp4")
    # a keyframe every 10 frames, so the browser can jump around quickly
    writer = subprocess.Popen([csdm.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s",
                               f"{W}x{H + 2 * FEED_H}", "-r", "60", "-i", "-", "-vf", "scale=960:-2", *ENCODE,
                               "-preset", "p4", "-cq", "28", "-g", "10", "-bf", "0", "-movflags", "+faststart",
                               str(small)], stdin=subprocess.PIPE)
    rows = []
    while len(raw := reader.stdout.read(size)) == size:
        writer.stdin.write(for_preview(np.frombuffer(raw, np.uint8), rows))
    writer.stdin.close()
    if reader.wait() or writer.wait():
        raise RuntimeError("Could not prepare the preview of a clip")
    subprocess.run([csdm.FFMPEG, "-v", "error", "-y", "-i", str(clip), "-vn", "-c:a", "copy", f"{out}.m4a"], check=True)
    subprocess.run([csdm.FFMPEG, "-v", "error", "-y", "-ss", "3", "-i", str(clip), "-frames:v", "1", "-vf",
                    "crop=1080:1080,scale=160:-2", f"{out}.jpg"], check=True)
    small.replace(f"{out}.mp4")  # last, so this file means everything is ready


# --- For the library -----------------------------------------------------

def media(path):
    """What a video file really is, read from the file itself."""
    found = json.loads(subprocess.run([csdm.FFPROBE, "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height,avg_frame_rate"
                                       ":format=duration,bit_rate", "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout)
    streams = {s["codec_type"]: s for s in found["streams"]}
    video, (frames, per) = streams["video"], map(int, streams["video"]["avg_frame_rate"].split("/"))
    return {"width": video["width"], "height": video["height"], "fps": round(frames / per, 2), "video": video["codec_name"],
            "audio": streams.get("audio", {}).get("codec_name"), "seconds": float(found["format"]["duration"]),
            "rate": int(found["format"]["bit_rate"])}


def thumbnail(video, at, out):
    """One picture of a video, `at` seconds in, 640 on its longest side."""
    part = out.with_name(f"{out.stem}.part.jpg")
    subprocess.run([csdm.FFMPEG, "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-vf",
                    "scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2", str(part)], check=True)
    part.replace(out)


# --- Smaller copies ------------------------------------------------------

def fit(megabytes, seconds):
    """Video and audio bitrate for a file size, and the largest picture that still looks fine at that bitrate."""
    total = megabytes * 8e6 * 0.97 / seconds  # 3% spare for the container and encoder drift
    audio = 160e3 if total > 3e6 else 96e3
    video = total - audio
    if video < 150e3:
        raise ValueError(f"This montage is too long for {megabytes} MB. Pick a larger size.")
    for short_side, fps in ((1080, 60), (720, 60), (720, 30), (540, 30), (360, 30)):
        if video >= 0.035 * short_side ** 2 * 16 / 9 * fps:
            break
    return video, audio, short_side, fps


def shrink(source, megabytes, work, progress=lambda text, **_: None):
    """A copy of a montage that is at most this many megabytes."""
    seconds = float(subprocess.run([csdm.FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(source)], capture_output=True, text=True, check=True).stdout)
    video, audio, short_side, fps = fit(megabytes, seconds)
    out = work / "small.mp4"
    scale = f"fps={fps},scale='if(gt(iw,ih),-2,{short_side})':'if(gt(iw,ih),{short_side},-2)':flags=lanczos"
    for attempt in range(3):
        # NVENC looks at each frame twice (multipass) to keep to the average bitrate; this loop catches an overshoot.
        # Not libx264 two-pass: x264 is GPL-only, and the app ships an LGPL ffmpeg.
        run_ffmpeg(["-i", str(source), "-vf", scale, "-c:v", "h264_nvenc", "-tune", "hq", "-preset", "p6", "-rc", "vbr",
                    "-multipass", "fullres", "-b:v", f"{video:.0f}", "-maxrate", f"{video * 1.5:.0f}",
                    "-bufsize", f"{video * 2:.0f}", *COLOR, "-c:a", "aac", "-b:a", f"{audio:.0f}",
                    "-movflags", "+faststart", str(out)], seconds, lambda part: progress("Making it smaller", fraction=part))
        size = out.stat().st_size / 1e6
        if size <= megabytes:
            return out
        video *= megabytes / size * 0.97
    raise RuntimeError(f"Could not get this montage under {megabytes} MB. Pick a larger size.")
