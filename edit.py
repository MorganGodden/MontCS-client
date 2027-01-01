"""Beat detection, the looks, and rendering the plan the server makes (remote.py). remap(), speeds() and
transition_start() are also in the server's planner: keep both the same."""
import json
import re
import subprocess
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from functools import partial
from pathlib import Path

import cv2
import numpy as np

import csdm
import killfeed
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
        "zoom": 0.09, "flash": 0.22, "shake": 9, "scope": 1,
        "transitions": [("smoothleft", 16), ("fadewhite", 10), ("hblur", 16), ("smoothup", 16)],
        "drop": ("fadewhite", 12), "repeat": 2, "shots": 0.55, "zoom_headshot": 1.5, "shake_headshot": 1.5, "headshot": 1.2, "base": 0.3, "killfeed": 1, "others": 1, "clans": 1, "guncam": ("switch", "rifle"),
        "color": grade(1.08, 1.25, 1.06), "grade": [1.08, 1.25, 1.06, 0, 0], "sharpen": "unsharp=5:5:0.5",
        "glow": 0, "shine": 0, "clarity": 0, "vignette": "vignette=PI/7"},
    "cinematic": {
        "timing": "glide", "shutter": 0.5,
        "zoom": 0.035, "flash": 0, "shake": 0, "scope": 1,
        "transitions": [("fade", 2), ("fade", 2), ("fade", 24)],
        "drop": ("fade", 2), "repeat": 1, "shots": 0.4, "zoom_headshot": 1.5, "shake_headshot": 1.5, "headshot": 1.2, "base": 0.3, "killfeed": 1, "others": 1, "clans": 1, "guncam": ("replay", "rifle"),
        "color": f"{grade(1.05, 0.88)},colorbalance=bs=0.04:rh=0.03:bh=-0.03", "grade": [1.05, 0.88, 1.0, 1, 0],
        "sharpen": "unsharp=5:5:0.3", "glow": 0, "shine": 0, "clarity": 0, "vignette": "vignette=PI/6"},
}

# MontCS's two presets, as the page calls them and its editor sets them: the page copies one to start one of one's own.
# In here and on the server a preset is a look, because what the planner makes of one is a preset already (PRESETS,
# look_preset there). All a video is made with is in it, but its length, its formats and how CS2 records (game.py, capture.json).
# The server does not know moves (the transitions made from clips that it uses), scope and killfeed (on vertical): they reach it
# as effects switched off (look_off). Nor others (whether the killfeed has other people's kills) and clans (the clan tags in it): it is not told; nor
# zoom_headshot, shake_headshot and headshot (how many times as strong the zoom, the shake and the gunshot of a headshot are) and base (the least a clip's own sound is heard, 0 to 1). zoom is a share of the picture, shake pixels, flash, tone, fade, glow, shine,
# clarity, blur (the shutter), sharpen, corners (of a quarter turn of vignette angle) and shots 0 to 1; cuts and drop are ORDINARY names, uses how
# many times a video may use each transition from clips, guncam a SHAPES name. A copy of Velocity looks as Velocity does.
# Their names are theirs alone: no look of one's own takes one (reserved()), and they cannot be deleted.
LOOKS = {
    "velocity": {"name": "Velocity", "speed": "snap", "zoom": 0.09, "shake": 9, "flash": 0.22,
                 "cuts": ["slide", "white", "blur", "rise"], "drop": "white", "uses": 2, "guncam": "switch",
                 "contrast": 1.08, "saturation": 1.25, "gamma": 1.06, "tone": 0, "fade": 0, "glow": 0, "shine": 0,
                 "corners": 4 / 7, "clarity": 0, "sharpen": 0.5, "blur": 0.7, "shots": 0.55, "zoom_headshot": 1.5, "shake_headshot": 1.5, "headshot": 1.2, "base": 0.3,
                 "moves": list(moves.MOVES), "scope": True, "killfeed": True, "others": True, "clans": True, "intro": "none", "outro": "none"},
    "cinematic": {"name": "Cinematic", "speed": "glide", "zoom": 0.035, "shake": 0, "flash": 0,
                  "cuts": ["cut", "dissolve"], "drop": "cut", "uses": 1, "guncam": "replay",
                  "contrast": 1.05, "saturation": 0.88, "gamma": 1.0, "tone": 1, "fade": 0, "glow": 0, "shine": 0,
                  "corners": 2 / 3, "clarity": 0, "sharpen": 0.3, "blur": 0.5, "shots": 0.4, "zoom_headshot": 1.5, "shake_headshot": 1.5, "headshot": 1.2, "base": 0.3,
                  "moves": list(moves.MOVES), "scope": True, "killfeed": True, "others": True, "clans": True, "intro": "none", "outro": "none"},
}
LOOK_KEYS = {k for k in LOOKS["velocity"] if k != "name"}
CLIENT_KEYS = {"moves", "scope", "killfeed", "others", "clans", "zoom_headshot", "shake_headshot", "headshot", "base"}  # what the server does not know
# settings looks kept or shared before did not have yet
ADDED = {"gamma": 1.0, "fade": 0, "glow": 0, "shine": 0, "clarity": 0, "intro": "none", "outro": "none", **{k: LOOKS["velocity"][k] for k in CLIENT_KEYS}}


def reserved(name):
    """Whether a name is one of MontCS's own looks', in any case or spacing."""
    return " ".join(str(name).split()).lower() in {look["name"].lower() for look in LOOKS.values()}


# Effects that can be switched off. Each name is also the preset key it controls.
EFFECTS = {"speed": "Speed changes", "shutter": "Motion blur", "zoom": "Zoom on kills", "shake": "Shake on kills",
           "flash": "White flashes", "scope": "Scope on kills", "transitions": "Transitions", "color": "Colour grade", "glow": "Glow", "shine": "Shine",
           "vignette": "Dark corners", "clarity": "Clarity", "sharpen": "Sharpening", "shots": "Gunshot sounds",
           "killfeed": "Killfeed on vertical", "guncam": "Gun cam on the drop"}
# How a clip can use a free camera (guncam.py). A preset's "guncam" is what the drop clip gets, as (shape, angle).
SHAPES = {"pov": "First person", "whole": "Gun cam", "switch": "Gun cam from the kill", "replay": "Replay after"}
CUT = ("fade", 2)
INTROS, OUTROS = ("none", "montage", "slow", "frozen"), ("none", "you", "victim")  # what a look can put around the clips
# The ordinary transitions, by the name the timeline offers them under: ffmpeg's xfade name and frames.
ORDINARY = {"cut": CUT, "dissolve": ("fade", 24), "white": ("fadewhite", 10), "slide": ("smoothleft", 16),
            "rise": ("smoothup", 16), "blur": ("hblur", 16)}
FORMATS = ("landscape", "vertical")
# What a look of one's own may hold: each number's range. The server checks the same (Look in its app.py).
LOOK_RANGES = {"zoom": (0, 0.15), "shake": (0, 20), "flash": (0, 0.5), "contrast": (0.8, 1.3), "saturation": (0.5, 1.5),
               "gamma": (0.8, 1.25), **dict.fromkeys(("zoom_headshot", "shake_headshot", "headshot"), (1, 2)), **dict.fromkeys(("tone", "fade", "glow", "shine", "corners", "clarity", "sharpen", "blur", "shots", "base"), (0, 1))}
MOST_LOOKS = 100


def without_removed(look):
    """A look from before the Zoom transition went (it only enlarged the crosshair): sliding up takes its place, where
    the look has nothing else. Through the scope went too: it is an effect now. Anything that is not a look comes back as it is."""
    if not isinstance(look, dict):
        return look
    cuts = look.get("cuts")
    if isinstance(cuts, list) and "zoom" in cuts:
        look = {**look, "cuts": [c for c in cuts if c != "zoom"] or ["rise"]}
    if isinstance(look.get("moves"), list):
        look = {**look, "moves": [m for m in look["moves"] if m != "scope"]}
    return {**look, "drop": "rise"} if look.get("drop") == "zoom" else look


def check_look(look):
    """A look of one's own, as kept or as someone shared it: every setting there and usable, and a name that is not
    one of MontCS's. Returns it with only what a look holds."""
    look = without_removed(look)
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
            and all(isinstance(look[k], bool) for k in ("scope", "killfeed", "others", "clans")) and type(look["uses"]) is int and look["uses"] in (1, 2) and look["guncam"] in SHAPES
            and look["intro"] in INTROS and look["outro"] in OUTROS):
        raise ValueError(f"{name} has a setting MontCS cannot use.")
    return {k: look[k] for k in ("name", *sorted(LOOK_KEYS))}


def look_off(look):
    """What a look of one's own leaves out, as the effects the server is asked to switch off."""
    return [m for m in moves.MOVES if m not in look["moves"]] + [k for k in ("scope", "killfeed") if not look[k]]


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


# The killfeed is drawn over the finished picture (killfeed.py has its rows). On landscape it is everyone's, where CS2 has
# it at 1080p: right edge and top. On vertical it is the player's own rows in the middle, 1.5 times as large, below TikTok's tabs.
FEED_RIGHT, FEED_TOP, FEED_ROWS, FEED_FADE = 1642, 175, 5, 0.25
FEED_SIZE, FEED_Y = 1.5, 250
# A clip's kill messages made big ("emphasis", for kills that are hard to see, through smoke or a wall): after each
# kill the player's own rows pop up: on vertical below the crosshair for CALLOUT seconds, on landscape in the place of the
# killfeed, for as long as CS2 would show them. Output pixels per killfeed pixel, the top of the rows and the most they may
# take of the width, per format. On vertical they stay clear of what TikTok covers, and the clip goes without the small killfeed.
CALLOUT, CALLOUT_SIZE, CALLOUT_TOP = 1.5, {"landscape": 2.0, "vertical": 1.8}, {"landscape": 176, "vertical": 1150}
CALLOUT_RIGHT, FEED_MOST = 1670, {"landscape": 1640, "vertical": 1040}
POP = 0.35  # how much larger than at rest they pop in
# Recordings from before CS2 was told to leave its killfeed out have it in the picture ("baked"): hide_feed().
BAKED_ROWS_REACH = FEED_RIGHT - (W + 608) // 2  # rows longer than this reach into the vertical crop
# The kill effect for a kill through a sniper's scope: CS2 takes the scope off right after the shot, and from then on the
# picture comes out of it: SCOPE_ZOOM times as large in a lens of the scope's radius, down to all of it as the lens opens.
# It lasts SCOPE seconds, less when a transition moves the picture sooner, and is left out under SCOPE_LEAST.
SCOPE, SCOPE_LEAST, SCOPE_ZOOM = 0.4, 0.2, 2.2
LENS, LENS_OPEN = 432, 1130  # pixels at 1080p: the radius of CS2's scope picture, and one that is past the corners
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

def decode(path, rate, channels, start=0.0, duration=None, effect=()):
    cut = ["-ss", f"{start:.4f}"] + (["-t", f"{duration:.4f}"] if duration else [])
    raw = subprocess.run([csdm.FFMPEG, "-v", "error", *cut, "-i", str(path), "-vn", *effect, "-f", "f32le",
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


def replace_zoom(shots):
    """Slides up, for as long, where the plan has the Zoom transition: it is gone, but the planner's Velocity can have it."""
    for shot in shots:
        if shot["transition"] and shot["transition"][0] == "zoomin":
            shot["transition"] = [ORDINARY["rise"][0], shot["transition"][1]]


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
        if preset["speed"] and last:  # without a kill there is nothing to slow down for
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


def hits(source, headshots):
    """Whether each kill of a shot is a headshot. source: the shot's, headshots: of its clip, both in seconds."""
    kills = source[1:-1]  # one too close to the kill before it has no place of its own, and counts for that one
    return [any(k - 0.01 <= h < after - 0.01 for h in headshots) for k, after in zip(kills, [*kills[1:], np.inf])]


def kill_hits(shot):
    """[(when, whether a headshot)] for each kill of a shot."""
    kills = shot["times"][1:-1]
    return list(zip(kills, shot.get("hits") or [False] * len(kills)))


# The zoom and shake of a preset are for one kill, at this many times what it stores (the page shows them like that, so
# presets from before they were made stronger get stronger too). A headshot has zoom_headshot and shake_headshot times as much.
PUNCH = 2
MOST = 1.3  # kills close together add up to this many headshots, of at least 1.5 times


def motion(raw, shot, preset, t0, k):
    """Zoom punch, shake and flash after each kill, on frame k (from 0) of a part that starts t0 seconds into the
    video. Done here, not in ffmpeg, because its
    perspective and eq filters are GPL-only. ui/app/utils/preview.js draws the same from the same numbers."""
    kills = [*shot.get("echo", []), *kill_hits(shot)]
    hits, heads = np.round([float(t) - t0 for t, _ in kills], 4), np.array([h for _, h in kills], bool)
    now = k / OUT_FPS
    pulse = lambda rate, hard=np.ones(len(hits)): float((hard * np.exp(-rate * (now - hits)))[hits <= now].sum())
    if preset["zoom"] or preset["shake"]:
        punch, shake = (PUNCH * preset[k] * min(MOST * max(preset[f"{k}_headshot"], 1.5), pulse(6, np.where(heads, preset[f"{k}_headshot"], 1)))
                        for k in ("zoom", "shake"))
        # shaking needs a little zoom, or the picture edge would show; the shake fades with it, so it never gets there
        zoom = (1 - 1 / (1 + max(punch, 2.4 * shake / H))) / 2
        dx, dy = (shake * np.sin((k + 1) * f) for f in (2.1, 2.9))
        if max(W * zoom, abs(dx), abs(dy)) > 0.01:  # less would not move a pixel
            scale = 1 - 2 * zoom  # of the picture's part that fills the frame: an axis-aligned zoom, plus the shake
            raw = raw.copy()
            planes = [(raw[:H * W].reshape(H, W), 1), *((c, 2) for c in raw[H * W:].reshape(2, H // 2, W // 2))]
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
    They pop in at each kill, settle, and fade out at the end. On landscape they stay as long as CS2's own rows would."""
    since = [t - k for k in shot["times"][1:-1] if k <= t] if shot.get("emphasis") else []
    if not since:
        return float(bool(shot.get("emphasis")) and not vertical), 1.0
    gone, smooth = min(since), lambda x: float(np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1)))
    return smooth(gone / 0.06) * (1 - smooth((gone - CALLOUT + 0.3) / 0.3)) if vertical else 1.0, 1 + POP * (1 - smooth(gone / 0.2))


def feed_rows(shot, at, t, vertical, small=True, others=True):
    """Which killfeed rows to draw at a second of a clip and music time t: [(row, x, y, output pixels per killfeed pixel,
    how much it shows)]. small: whether vertical has the small killfeed.
    others: whether it has other people's kills; the big one never does. ui/app/utils/preview.js draws the same."""
    rows = [(i, r) for i, r in enumerate(shot.get("feed", ())) if r["from"] <= at < r["to"]]
    own, kind = [(i, r) for i, r in rows if r["own"]], "vertical" if vertical else "landscape"
    big = bool(shot.get("emphasis") and own)
    if big or not others:
        rows = own
    if big:
        shown, pop = callout(shot, t, vertical)
        size, top = CALLOUT_SIZE[kind] * pop, CALLOUT_TOP[kind]
    else:  # a baked one is there already
        shown, size, top = float(small if vertical else not shot.get("baked")), FEED_SIZE if vertical else 1.0, FEED_Y if vertical else FEED_TOP
    if not rows or not shown:
        return []
    size = min(size, FEED_MOST[kind] / max(r["width"] for r in shot["feed"] if r["own"] or others and not big))
    found, y = [], float(top)
    for i, r in rows[-FEED_ROWS:]:
        there = min(1.0, (r["to"] - at) / FEED_FADE)  # one that goes makes room for those below it
        x = (1080 - r["width"] * size) / 2 if vertical else (CALLOUT_RIGHT if big else FEED_RIGHT) - r["width"] * size
        found.append((i, x, y, size, shown * there))
        y += killfeed.STEP * size * there
    return found


def scopes(shot, preset, unscopes, after=None):
    """When the scope effect runs in a planned shot, as [[from, to, unscope]], from and to in music time. unscopes: the seconds of the clip at
    which a scope comes off after a kill (moves.facts()). after: the next shot, whose transition it is over before."""
    t = np.arange(shot["times"][0], shot["times"][-1], STEP)
    at, end, still, found = remap(shot, preset, t), shot["times"][-1], np.inf, []
    if after:
        end = transition_start(after) / OUT_FPS + after.get("hold", 0) / OUT_FPS
        if after["transition"][0] in moves.HOLD:  # the clip stands still there: a scope that is still up stays up
            still = shot["source"][-2] + moves.SHOWN
    for off in unscopes:
        if at[0] <= off < min(at[-1], still):
            start = float(np.interp(off, at, t))
            if (stop := min(start + SCOPE, end)) - start >= SCOPE_LEAST:
                found.append([float(np.ceil(start * 1e4) / 1e4), round(stop, 4), off])  # never a frame early
    return found


def scope(shot, t):
    """How much larger than usual a shot's picture is at music time t, and the radius of the lens it is seen through (0:
    all of it is seen)."""
    now = next(((t - start) / (stop - start) for start, stop, _ in shot.get("scopes", ()) if start <= t < stop), None)
    if now is None:
        return 1.0, 0
    left = (1 - now) ** 3
    return 1 + (SCOPE_ZOOM - 1) * left, LENS_OPEN - (LENS_OPEN - LENS) * left


# What hide_feed() covers: left and right, softened over this many pixels outside them, and the top.
HIDE_LEFT, HIDE_RIGHT, HIDE_SOFT, HIDE_TOP = 1030, 1646, 24, 176


def feed_bottom(shot, at, vertical):
    """How far down the killfeed in a recording's own picture has to be hidden at a second of it, or 0: on landscape
    while the big one replaces it, on vertical while a row reaches into the crop, where it would be cut off."""
    rows = [r for r in shot.get("feed", ()) if r["from"] <= at < r["to"]] if shot.get("baked") else []
    if not any(r["width"] > BAKED_ROWS_REACH if vertical else shot.get("emphasis") and r["own"] for r in rows):
        return 0
    return HIDE_TOP + 10 + killfeed.STEP * min(len(rows), FEED_ROWS)


def covered(plane, top, end, columns):
    """What to put over a part of a plane: the picture above and below it, mirrored into its place and blended."""
    size = end - top
    down = ((np.arange(size) + 0.5) / size)[:, None]
    above = plane[np.abs(np.arange(top - 1, top - 1 - size, -1)), columns]  # abs: mirrored again at the top of the picture
    below = plane[end:end + size, columns][::-1]
    return above + (below.astype(np.float32) - above) * (down * down * (3 - 2 * down))


def hide_feed(raw, bottom):
    """A raw frame without the killfeed CS2 drew into it, covered()."""
    if not bottom:
        return raw
    raw = raw.copy()
    x0, x1 = HIDE_LEFT - HIDE_SOFT, HIDE_RIGHT + HIDE_SOFT
    for plane, sub in ((raw[:H * W].reshape(H, W), 1), *((c, 2) for c in raw[H * W:].reshape(2, H // 2, W // 2))):
        top, end, columns = HIDE_TOP // sub, bottom // sub, slice(x0 // sub, x1 // sub)
        part = plane[top:end, columns]
        x = (np.arange(part.shape[1]) + 0.5) * sub
        there = np.clip(np.minimum(x, x1 - x0 - x) / HIDE_SOFT, 0, 1)
        part[:] = np.round(part + (covered(plane, top, end, columns) - part) * there).astype(np.uint8)
    return raw


def feed_box(big, vertical):
    """The top and the height of the part of the output the killfeed can be in: five rows at their largest."""
    size = (1 + POP) * CALLOUT_SIZE["vertical" if vertical else "landscape"] if big else FEED_SIZE if vertical else 1
    top = CALLOUT_TOP["vertical" if vertical else "landscape"] if big else FEED_Y if vertical else FEED_TOP
    return top // 2 * 2, 2 * int(np.ceil((killfeed.STEP * FEED_ROWS * size + 2) / 2))


def with_feed(raw, art, rows, top, height):
    """A raw yuv420p frame with two strips added below it: these feed_rows() as they go over the output from `top` on, and
    their mask. picture() lays them over the finished picture."""
    planes = [np.full((height, W), 16, np.float32), *np.full((2, height, W), 128, np.float32), np.zeros((height, W), np.float32)]
    for i, x, y, size, shown in rows:
        x, y = round(x), round(y) - top  # whole pixels, so a row stands still
        wide, high = min(W - x, round(size * killfeed.WIDEST)), round(size * killfeed.HEIGHT)
        *colours, alpha = (cv2.resize(plane[:, :round(wide / size * killfeed.SCALE)], (wide, high), interpolation=cv2.INTER_AREA)
                           [max(-y, 0):height - y] for plane in art[i])
        into = np.s_[max(y, 0):max(y, 0) + len(alpha), x:x + wide]
        for plane, colour in zip(planes, colours):
            np.copyto(plane[into], colour, where=alpha > 0)
        planes[3][into] = np.maximum(planes[3][into], alpha * shown)
    luma, blue, red, mask = planes
    blue, red = (cv2.resize(c, (W // 2, height // 2), interpolation=cv2.INTER_AREA) for c in (blue, red))
    grey, bytes_ = np.full(height // 2 * W // 2, 128, np.uint8), lambda plane: np.round(plane).astype(np.uint8).ravel()
    chroma = raw[H * W:].reshape(2, -1)
    return np.concatenate([raw[:H * W], bytes_(luma), bytes_(mask), chroma[0], bytes_(blue), grey, chroma[1], bytes_(red), grey])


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
    # a tone (colorbalance) hands over RGB, in which the blends below would take red and blue for colour planes: a green picture
    graph = [f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,split={len(copies)}{''.join(copies)}",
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


def picture(preset, vertical, box=None):
    """The filter graph from raw frames, already moved by motion(), to the finished look. box: the top of the killfeed's
    strips in the output, as ffmpeg counts it for each frame, and their height, if the frames have them (with_feed())."""
    done = ("crop=608:1080,scale=1080:1920:flags=lanczos,setsar=1," if vertical else "") + look(preset, vertical)
    if not box:
        return done
    (top, height), wide = box, 1080 if vertical else W
    return (f"split=3[game][feed][mask];[game]crop={W}:{H}:0:0,{done}[base];[feed]crop={wide}:{height}:0:{H}[rows];"
            f"[mask]crop={wide}:{height}:0:{H + height},extractplanes=y[alpha];[rows][alpha]alphamerge[plates];[base][plates]overlay=0:{top}")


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
    """A raw yuv420p frame as one H x W x 3 array."""
    u, v = raw[H * W:].reshape(2, H // 2, W // 2)
    return cv2.merge([raw[:H * W].reshape(H, W), *(cv2.resize(c, (W, H), interpolation=cv2.INTER_NEAREST) for c in (u, v))])  # put_back() undoes this exactly


def put_back(image):
    """The raw frame of such an array."""
    raw = np.empty(H * W * 3 // 2, np.uint8)
    raw[:H * W] = image[:, :, 0].ravel()
    raw[H * W:].reshape(2, H // 2, W // 2)[:] = [cv2.resize(image[:, :, i], (W // 2, H // 2), interpolation=cv2.INTER_AREA) for i in (1, 2)]
    return raw


def render_shot(shot, preset, first, last, out, vertical, before=None, drew=lambda frames: None):
    """Write output frames first..last-1. They begin with the transition out of the shot `before`, if one is given.
    drew is told how many there are so far."""
    color = ["-colorspace", "bt709", "-color_range", "tv"]
    kind, length = shot["transition"] if before else (None, 0)
    hold = shot.get("hold", 0) if before else 0  # frames of the old kill before the move starts
    swap = hold + int(np.ceil((length - hold) / 2))  # the first frame with the new clip's killfeed
    feeds = [s for s in (before, shot) if s and s.get("feed")]
    old_top, top = (feed_box(bool(s and s.get("emphasis")), vertical)[0] for s in (before, shot))
    height = max((feed_box(bool(s.get("emphasis")), vertical)[1] for s in feeds), default=0)
    art_of = {s["feed_art"]: killfeed.pictures(s["feed_art"], Path(f"{s['feed_art']}-feed.png").stat().st_mtime) for s in feeds}
    if before:
        shot = {**shot, "echo": kill_hits(before)}  # its last kill still shakes the picture
        # These keep the picture in which the kill is shown, so the outline and the gun stay in place.
        stop = before["source"][-2] + moves.SHOWN if kind in moves.HOLD else None
        old = source_frames(before, preset, first, first + length, stop)
        art = moves.art(kind, before["art"], shot["radar"])
        if isinstance(art, str):
            art = cv2.imread(art, cv2.IMREAD_GRAYSCALE)
    writer = subprocess.Popen([csdm.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", *color,
                               "-s", f"{W}x{H + 2 * height}", "-r", str(OUT_FPS), "-i", "-", "-vf",
                               picture(preset, vertical, height and (f"'if(lt(n,{swap}),{old_top},{top})'" if before else top, height)),
                               *ENCODE, "-preset", "p1", "-cq", "14", str(out)], stdin=subprocess.PIPE)
    previous = None

    def moment(shot, k, stop=None):
        """The second of a clip that frame k shows."""
        at = float(np.clip(remap(shot, preset, np.array([(first + k) / OUT_FPS]))[0], 0, shot["length"]))
        return min(at, stop or at)

    def clean(image, shot, k, stop=None):
        """A clip's picture for frame k, without the killfeed a recording can have in it, and coming out of the scope after
        a kill through one."""
        if shot.get("baked"):
            image = hide_feed(image, feed_bottom(shot, moment(shot, k, stop), vertical))
        now, then = (scope(shot, (first + k + ahead) / OUT_FPS) for ahead in (0, 1))
        return put_back(moves.through_scope(full_colour(image), now, then)) if now[1] else image
    try:
        for k, image in enumerate(source_frames(shot, preset, first, last)):
            csdm.go_on()
            drew(k)
            image = clean(image, shot, k)
            if k < length:
                if (fresh := next(old, None)) is not None:
                    previous = clean(fresh, before, k, stop)
                image = put_back(moves.blend(kind, shot["steps"], k, full_colour(previous), full_colour(image), art,
                                             (600, 1320) if vertical else (0, W), hold))  # the vertical crop, and some for zoom and shake
            frame = motion(image, shot, preset, first / OUT_FPS, k)
            if height:
                showing, *when = (before, k, stop) if k < swap and before else (shot, k)  # whose killfeed the frame has
                rows = feed_rows(showing, moment(showing, *when), (first + k) / OUT_FPS, vertical, bool(preset["killfeed"]), bool(preset["others"]))
                frame = with_feed(frame, art_of.get(showing.get("feed_art")), rows, old_top if showing is before else top, height)
            writer.stdin.write(frame)
    finally:
        writer.stdin.close()
        failed = writer.wait()
    if failed:
        raise RuntimeError("ffmpeg failed while rendering a clip")


FADE_IN, FADE_OUT = 1, 2  # seconds the music comes in, and everything goes out; as in ui/app/utils/preview.js
# seconds the picture comes up from black, at the start and after the montage, and the montage's gunshots; and the level of its
# gunshots next to the others. They overlap, so together they are
# about half as loud as one of those; as there
CUTS_IN, CUTS_LEVEL = 0.3, 0.35
MUFFLE = 400  # an intro with a camera: the music starts with only what is below this many Hz, and comes in and opens up until the first clip. An outro ends that way; as there


def clear_from(timeline):
    """The song time until which picture and music come in, in an intro with a camera: where the first clip starts. None for the others."""
    shots = timeline["shots"]
    if shots[0].get("part") == "intro" and not any(s.get("black") for s in shots):
        return next(s["times"][0] for s in shots if s.get("part") != "intro")


def base_sound(shot, preset, start, length):
    """A clip's own sound at the preset's "base" level, as fast as its picture runs, and where it starts in the video, in
    samples. It makes way for the gunshots, which play at their original speed. preview.js does the same."""
    first, last = (int((t - start) * SR) for t in (shot["times"][0], shot["times"][-1]))
    first, last = max(first, 0), min(last, length)
    t = start + np.arange(first, last) / SR
    at = np.clip(remap(shot, preset, t), 0, shot["length"]) if len(t) else t
    if not len(at) or not len(sound := decode(shot["clip"], SR, 2, at[0], at[-1] - at[0] + 0.1)):
        return first, np.zeros((0, 2), np.float32)
    level = np.minimum(np.minimum(t - t[0], t[-1] - t) / 0.02, 1)  # no clicks at the cuts
    for src, when in zip(shot["source"][1:-1], shot["times"][1:-1]):
        since = t - when + min(src, 0.15)
        level *= 1 - np.clip(np.minimum(since / 0.05, (0.75 - since) / 0.4), 0, 1)
    where = (at - at[0]) * SR
    return first, (np.stack([np.interp(where, np.arange(len(sound)), c) for c in sound.T], 1) * (level * preset["base"])[:, None]).astype(np.float32)


def mix_audio(timeline, music_path, preset):
    """Music, which fades in, plus each kill's gunshot at its original speed, and the clips' own sound under it, but for the intro and outro. The montage before a video has only its gunshots until it is black, and
    the music of the other intros comes in muffled and opens up until the first clip. In an outro it gets muffled again, and its gunshots are muffled from the start."""
    start, seconds = timeline["start"], timeline["end"] - timeline["start"]
    begin = next((s["black"] for s in timeline["shots"] if s.get("black")), start)
    mix = np.zeros((int(seconds * SR), 2), np.float32)
    song = decode(music_path, SR, 2, max(start, 0), seconds)[:len(mix)]  # the first beat can be found just before the song starts
    rise = FADE_IN
    if (until := clear_from(timeline)) is not None:
        rise = until - start
    leave = next((s["times"][0] for s in timeline["shots"] if s.get("part") == "outro"), None)
    if until is not None or leave is not None:
        dull = decode(music_path, SR, 2, max(start, 0), seconds, ("-af", f"lowpass=f={MUFFLE}"))[:len(song)]
        at = start + np.arange(len(song)) / SR
        opened = np.ones(len(song)) if until is None else np.clip((at - start) / rise, 0, 1)
        if leave is not None:
            opened *= np.clip((timeline["end"] - at) / (timeline["end"] - leave), 0, 1)
        opened = opened[:, None] ** 3  # evenly, it would sound open almost all the time
        song = dull * (1 - opened) + song * opened
    mix[:len(song)] = song * 0.85 * np.clip((np.arange(len(song)) / SR - (begin - start)) / rise, 0, 1)[:, None]
    cuts = np.zeros_like(mix)
    for shot in timeline["shots"]:
        if preset["base"] and not shot.get("part") and not shot.get("black"):
            at, sound = base_sound(shot, preset, start, len(mix))
            mix[at:at + len(sound)] += sound
        for src, (when, head) in zip(shot["source"][1:-1], kill_hits(shot)):
            cut = max(src - 0.15, 0)
            sound = decode(shot["clip"], SR, 2, cut, 0.75, ("-af", f"lowpass=f={MUFFLE}") if shot.get("part") == "outro" else ()).copy()
            ramp = np.minimum(np.linspace(0, len(sound) / SR / 0.05, len(sound)), 1)
            fade = np.minimum(np.linspace(len(sound) / SR / 0.4, 0, len(sound)), 1)
            at = int((when - (src - cut) - start) * SR)
            sound = sound[max(-at, 0):len(mix) - max(at, 0)]
            (cuts if when < begin else mix)[max(at, 0):max(at, 0) + len(sound)] += sound * (ramp * fade)[-len(sound) or None:, None][:len(sound)] \
                * max(preset["shots"] * (preset["headshot"] if head else 1), preset["base"])
    mix += cuts * CUTS_LEVEL * np.minimum(np.arange(len(mix)) / SR / CUTS_IN, 1)[:, None]
    return mix  # still float32, as render() hands it to ffmpeg


def run_ffmpeg(args, seconds, report):
    """Run ffmpeg and report how far it is, from 0 to 1."""
    p = subprocess.Popen([csdm.FFMPEG, "-v", "error", "-y", "-progress", "pipe:1", *args], stdout=subprocess.PIPE, text=True)
    try:
        for line in p.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and value.isdigit():
                report(min(int(value) / 1e6 / seconds, 1))
    except BaseException:  # cancelled
        p.kill()
        p.wait()
        raise
    if p.wait():
        raise RuntimeError("ffmpeg failed. The terminal shows why.")


DRAWING = 0.9  # measured: how much of the time an export takes goes to drawing the clips; joining them is the rest


def render(timeline, music_path, preset, formats, work, out, progress=lambda text, **_: None):
    """Make the video in each format. Each shot of the timeline needs its recorded "clip" and the path of its "art".
    progress also gets the number of the shot it is at."""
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
        report = lambda text, part, shot: progress(text, fraction=(n + part) / len(formats), shot=min(int(shot), len(shots) - 1))
        parts = [work / f"{kind}{i}.mp4" for i in range(len(shots))]
        drawn = [0] * len(shots)  # frames
        with ThreadPoolExecutor(4) as pool:
            going = {pool.submit(render_shot, shot, preset, starts[i], ends[i], parts[i], kind == "vertical",
                                 shots[i - 1] if ours[i] else None, partial(drawn.__setitem__, i)) for i, shot in enumerate(shots)}
            while going:
                over, going = wait(going, timeout=0.5, return_when=FIRST_COMPLETED)
                for job in over:
                    job.result()
                done = len(shots) - len(going)
                report(f"Adding effects: {done} of {len(shots)} clips are done", DRAWING * min(sum(drawn) / (sum(ends) - sum(starts)), 1), done)

        # the montage before a video ends in black, over whatever the preset does to a picture
        dark = lambda i: f",fade=out:{round(shots[i]['black'] * OUT_FPS) - starts[i]}:1" if shots[i].get("black") else ""
        rise = f"fade=in:0:{round(CUTS_IN * OUT_FPS)}"
        until = clear_from(timeline)
        opening = rise if until is None else f"fade=in:0:{round(until * OUT_FPS) - first}"  # an intro with a camera takes all of it
        dawn = lambda i: f",{rise}" if i and shots[i - 1].get("black") else ""  # and the first clip comes up from it
        graph, stream = [f"[{i}:v]settb=1/{OUT_FPS},setpts=N{dawn(i)}{dark(i)}[v{i}]" for i in range(len(parts))], "v0"
        for i, shot in enumerate(shots[1:], 1):
            join = f"concat,settb=1/{OUT_FPS}" if ours[i] else (f"xfade={shot['transition'][0]}:duration={overlap[i] / OUT_FPS:.5f}"
                                                                f":offset={(starts[i] - first) / OUT_FPS:.5f}")
            graph.append(f"[{stream}][v{i}]{join}[x{i}]")
            stream = f"x{i}"
        # an outro goes to black slowly
        leave = 2 if shots[-1].get("part") else 0.8
        graph += [f"[{stream}]{opening},fade=out:st={seconds - leave:.3f}:d={leave},format=yuv420p[v]",
                  f"[{len(parts)}:a]afade=out:st={seconds - FADE_OUT:.3f}:d={FADE_OUT},"
                  f"alimiter=limit=0.95:level=false:latency=true[a]"]
        inputs = [a for p in parts for a in ("-i", str(p))]
        videos.append(out.with_name(f"{out.name}-{kind}.mp4"))
        run_ffmpeg([*inputs, "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(sound), "-filter_complex",
                    ";".join(graph), "-map", "[v]", "-map", "[a]", *ENCODE, "-preset", "p5", "-cq", "23",
                    "-c:a", "aac", "-b:a", "256k", "-t", f"{seconds:.4f}", "-movflags", "+faststart", str(videos[-1])],
                   seconds, lambda part: report("Writing the video", DRAWING + (1 - DRAWING) * part, part * len(shots)))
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
    """Small copies of a recorded clip for the browser: video, sound and a thumbnail."""
    small = Path(f"{out}.part.mp4")
    # a keyframe every 10 frames, so the browser can jump around quickly
    if subprocess.run([csdm.FFMPEG, "-v", "error", "-y", "-i", str(clip), "-an", "-vf", "fps=60,scale=960:-2", *ENCODE, "-preset", "p4",
                       "-cq", "28", "-g", "10", "-bf", "0", "-movflags", "+faststart", str(small)]).returncode:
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


def thumbnail(video, at, out, size=640):
    """One picture of a video, `at` seconds in, `size` on its longest side."""
    part = out.with_name(f"{out.stem}.part.jpg")
    subprocess.run([csdm.FFMPEG, "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-vf",
                    f"scale={size}:{size}:force_original_aspect_ratio=decrease:force_divisible_by=2", str(part)], check=True)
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
                    "-movflags", "+faststart", str(out)], seconds, lambda part: progress("Making it smaller", fraction=part, expect=seconds / 4))
        size = out.stat().st_size / 1e6
        if size <= megabytes:
            return out
        video *= megabytes / size * 0.97
    raise RuntimeError(f"Could not get this montage under {megabytes} MB. Pick a larger size.")
