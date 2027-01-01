"""Makes the example loops the setup window and the look editor play (ui/app/utils/examples.ts) from one clip: the best
recorded one in the library. Needs the server's repo beside this one, for its planner, and a graphics card MontCS can encode with (encoder.py).
Run: .venv/bin/python scripts/examples.py [name ...]   (no names: all but the game- ones)
The game- ones show CS2 itself with each game setting, so CS2 opens and records a moment for each one named, or for all
of them with "game": about a minute each. Not while MontCS records.

A transition that clip does not offer comes out of, or between, the next best clips that do; it says which. What none
can show is left out and said: the page has a card for it.
They come with the app, so the killfeed in them has made-up names: the other players never agreed to be in it."""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT.parent / "server")]
import app  # noqa: E402
import csdm  # noqa: E402
import edit  # noqa: E402
import encoder  # noqa: E402
import game  # noqa: E402
import killfeed  # noqa: E402
import moves  # noqa: E402
from montcs_server.planner import edit as planner  # noqa: E402

BEAT, START = 0.5, 2.0  # seconds: 120 BPM, as ui/app/utils/speed.ts draws it, and where in the "song" a loop starts
BEFORE, AFTER = 0.25, 1.2  # seconds rendered around a loop and cut off again: edit.render() fades a video in and out
MUSIC = {"beats": [i * BEAT for i in range(240)]}

# the best first, but after all others those with CS2's own killfeed in the picture: it has the real names
CLIPS = sorted((c for c in app.library() if app.is_recorded(c) and c["offers"]), key=lambda c: (csdm.baked(c["clip"]), -c["score"]))
CLIP = CLIPS[0]
KILLS = [csdm.seconds(CLIP, t) for t in CLIP["kills"]]
END, LENGTH = KILLS[-1] + BEAT, (CLIP["end"] - CLIP["start"]) / csdm.TICK


FEEDS, drawing = tempfile.TemporaryDirectory(dir=app.DATA), threading.Lock()
MATES, FOES = ("Marble", "Copper", "Willow", "Pepper"), ("Domino", "Cactus", "Pickle", "Waffle", "Turnip")


def made_up(clip, clans):
    """app.feed() with made-up names and clan tags in the places of the real ones."""
    me, out = csdm.steam_id(), f"{FEEDS.name}/{clip['id']}{'-clans' if clans else ''}"
    there = [(k, who) for k in clip["feed"] for who in ("killer", "victim", "assister") if k.get(f"{who}Name")]
    sides = {k[f"{who}SteamId"]: k[f"{who}Side"] for k, who in there}
    mine = {player: side == sides[me] for player, side in sides.items()}
    left = {True: iter(MATES), False: iter(FOES)}
    names = {player: "You" if player == me else next(left[mine[player]]) for player in sides}
    kills = [{**k, **{f"{who}Name": names[k[f"{who}SteamId"]] for of, who in there if of is k}} for k in clip["feed"]]
    tags = {player: "MONT" if mine[player] else "RIVAL" for player in csdm.clans(clip["demo"]) if player in mine} if clans else {}
    with drawing:  # two loops of one clip can be made at once
        return killfeed.prepare({**clip, "feed": kills}, me, out, tags), out


app.feed = made_up


def names_bottom(shot, at, vertical):
    """edit.feed_bottom() for these loops: CS2's own killfeed is hidden all the time, and a little before and after."""
    rows = sum(r["from"] - 0.3 <= at < r["to"] + 1 for r in shot["feed"]) if shot["baked"] else 0
    return rows and edit.HIDE_TOP + 10 + killfeed.STEP * min(rows, edit.FEED_ROWS)


edit.feed_bottom = names_bottom


def alone(preset):
    """The clip by itself, cut as speed.ts's curve() and realTime() cut it: the curve is drawn for this."""
    if preset["speed"]:
        music, source = [0, preset["lead"] * BEAT], [KILLS[0] - preset["lead"] * BEAT * preset["lead_speed"], KILLS[0]]
        for a, b in zip(KILLS, KILLS[1:]):
            beats = max(1, int((b - a) / preset["speed"] / BEAT + 0.5))
            while (b - a) / (beats * BEAT) > preset["max"]:
                beats += 1
            while beats > 1 and (b - a) / (beats * BEAT) < preset["min"]:
                beats -= 1
            music.append(music[-1] + beats * BEAT)
            source.append(b)
        music, source = [*music, music[-1] + BEAT], [*source, END]
    else:
        source = [KILLS[0] - 1.5, *KILLS, END]
        music = [s - source[0] for s in source]
    times = [START + m for m in music]
    return [{"times": times, "source": source, "length": LENGTH, "transition": None, "camera": None, "of": CLIP}], times[0], times[-1]


def planned(preset, *cuts, clips=None):
    """The clip as the planner cuts it, and again after each of these transitions, or these clips. With any transition,
    only what is around them."""
    clips = clips or [CLIP] * (len(cuts) + 1)
    ids = "abc"[:len(clips)]
    asked = [{**c, "id": i, "score": 3 - n, "order": n} for n, (c, i) in enumerate(zip(clips, ids))]
    preset = {**preset, "cuts": {f"{a}>{b}": cut for a, b, cut in zip(ids, ids[1:], cuts)},
              "moves": [m for m in preset["moves"] if m in moves.MOVES]}  # the planner still knows the scope as one
    shots = planner.draft(asked, MUSIC, preset, 40, list(ids), 1)["shots"]
    edit.replace_zoom(shots)
    if any(edit.kind_of(s["transition"]) != cut for s, cut in zip(shots[1:], cuts)):
        return None  # these clips do not offer it
    for s in shots:
        s["of"] = clips[ids.index(s["parent"] or s["id"])]
    if cuts:
        return shots, shots[0]["times"][-2] - 1, shots[-1]["times"][1] + 0.5
    return shots, shots[0]["times"][0], shots[-1]["times"][-1]


def move(preset, name):
    """A transition made from clips: in the best clip, or else out of the best one that offers it."""
    return next((found for c in CLIPS for clips in ([c, CLIP], [c, c]) if (found := planned(preset, name, clips=clips))), None)


def loops():
    """name: (preset, what to show, format). Each differs from its neighbours in one thing."""
    velocity = lambda *off, **own: planner.preset_without("velocity", off, **own)
    plain = {**velocity(), "guncam": 0}
    made = {name: (preset, planned(preset), "landscape") for name, preset in (
        ("look-velocity", velocity()), ("look-cinematic", planner.preset_without("cinematic")))}
    made |= {f"speed-{t}": (velocity(timing=t), alone(velocity(timing=t)), "landscape") for t in edit.TIMINGS}
    made["speed-none"] = (velocity("speed"), alone(velocity("speed")), "landscape")
    for effect in ("shutter", "zoom", "shake", "flash", "sharpen", "shots"):
        made[f"effect-{effect}-on"] = (velocity(), alone(velocity()), "landscape")
    # the before of those, and of the look- ones: the clip with nothing done to it, but the speed for the first
    none = velocity(*[e for e in edit.EFFECTS if e != "speed"]), velocity(*edit.EFFECTS)
    made |= {"effect-none": (none[0], alone(none[0]), "landscape"), "look-none": (none[1], planned(none[1]), "landscape")}
    made["transitions-on"] = (plain, planned(plain, "portal", "slide"), "landscape")
    made |= {f"move-{m}": (plain, move(plain, m), "landscape") for m in moves.MOVES}
    made |= {f"cut-{c}": (plain, planned(plain, c), "landscape") for c in edit.ORDINARY}
    for shape in edit.SHAPES:
        preset = {**plain, "guncam": 0 if shape == "pov" else (shape, "rifle")}
        made[f"guncam-{shape}"] = (preset, planned(preset), "landscape")
    return made


def rendered(preset, shown, kind, silence, tmp):
    """The loop as an export renders it, and where it starts in that file. An error says what is not recorded."""
    shots, start, end = shown
    preset = {"others": 1, "clans": 1, "zoom_headshot": 1.5, "shake_headshot": 1.5, "headshot": 1, "base": 0, **preset}  # the planner's presets do not know these
    for s, after in zip(shots, [*shots[1:], None]):
        if preset.get("scope", 1):  # the planner's presets do not know this effect
            s["scopes"] = edit.scopes(s, preset, app.unscopes({**s["of"], "camera": s["camera"]}), after)
        s["clip"], s["art"] = app.footage({**s["of"], "camera": s["camera"]})[0], app.PREVIEW / s["of"]["id"]
        s["feed"], s["feed_art"] = app.feed(s["of"], preset["clans"])
        s.update(baked=any(csdm.baked(p) for p in (app.filmed({**s["of"], "camera": s["camera"]}) if s["camera"] else [s["clip"]])))
        if not s["clip"].exists():
            raise FileNotFoundError(f"{s['clip'].name} is not recorded")
    tmp.mkdir()
    # at least as long as the sound takes to fade out
    first = shots[0]["times"][0] - BEFORE  # all of it, cut later: mix_audio() needs every gunshot inside the video
    video, = edit.render({"shots": shots, "start": first, "end": max(shots[-1]["times"][-1] + AFTER, first + edit.FADE_OUT)}, silence, preset, [kind], tmp, tmp / "video")
    return video, f"{start - first:.4f}", f"{end - start:.4f}"


def ffmpeg(*args):
    subprocess.run([csdm.FFMPEG, "-v", "error", "-y", *map(str, args)], check=True)


# WRITE: what an image is made from. SMALL: the loops themselves, which every download of MontCS has in it
WRITE, SMALL = ([*encoder.args(quality, 6), "-movflags", "+faststart"] for quality in (23, 30))


def sheet(source, name, height, length):
    """A loop as one still image with all its pictures, 10 a row and 20 a second: the pages with many at once draw these
    (ExampleLoop.vue, which counts on these numbers). A video player for each takes seconds to start and 200 MB, and
    WebKitGTK plays animated images at the wrong speed."""
    rows = int(np.ceil(length * 20 / 10 - 1e-6))  # the last picture is held to fill the last row
    ffmpeg("-i", source, "-an", "-vf", f"fps=20,scale=384:{height}:flags=lanczos,tpad=stop_mode=clone:stop_duration=1,tile=10x{rows}",
           "-frames:v", 1, "-c:v", "libwebp", "-quality", 80, f"{source}.webp")
    shutil.move(f"{source}.webp", app.EXAMPLES / f"{name}.webp")


def make(name, preset, shown, kind, silence):
    if not shown:
        return f"{name}: left out, no clip offers it"
    with tempfile.TemporaryDirectory(dir=app.DATA) as tmp:
        try:
            video, at, length = rendered(preset, shown, kind, silence, Path(tmp) / "on")
        except FileNotFoundError as error:
            return f"{name}: left out, {error}"
        loop = Path(tmp) / "loop.mp4"
        ffmpeg("-ss", at, "-i", video, "-t", length, "-vf", f"scale=-2:720:flags=lanczos{encoder.upload()}", *(WRITE if name.startswith("move-") else SMALL), "-c:a", "aac", loop)
        if name.startswith("move-"):
            sheet(loop, name, 216, float(length))
        else:
            ffmpeg("-i", loop, "-frames:v", 1, "-q:v", 4, f"{tmp}/first.jpg")  # shown until the video plays
            shutil.move(f"{tmp}/first.jpg", app.EXAMPLES / f"{name}.jpg")
            shutil.move(loop, app.EXAMPLES / f"{name}.mp4")
    others = {s["of"]["id"]: f"{s['of']['map']}, {', '.join(s['of']['weapons'])}" for s in shown[0] if s["of"] is not CLIP}
    return f"{name}: {length} s" + (f", with another clip ({'; '.join(others.values())})" if others else "")


# --- Before and after ----------------------------------------------------
# Most effects last a moment, or change every pixel a little: in a clip at full speed, under all the others, nobody sees
# them. Each is shown alone, on the clip without any effect, in the way that brings it out. The effect itself is always
# as strong as in an export of Velocity, or at half strength where Velocity has none.
FLASH = KILLS[-1] + 0.06  # a moment with a muzzle flash, its light on the gun, sky and deep shadows

def held(moment, seconds, hit, rate=0):
    """The clip standing still at this moment (or running at `rate` times real time), with a "kill" after `hit` seconds."""
    times = [START, START + hit, START + seconds]
    return [{"times": times, "source": [moment + rate * (t - START) for t in times], "length": LENGTH, "transition": None, "camera": None,
             "of": CLIP, "held": True}], times[0], times[-1]


def unscoping():
    """The best clip with a kill through a sniper's scope, around the moment the scope comes off, or None."""
    for c in CLIPS:
        if found := app.unscopes({**c, "camera": None}):
            times = [START, START + 0.4, START + 1]
            return [{"times": times, "source": [found[0] - 0.4, found[0], found[0] + 0.6], "length": (c["end"] - c["start"]) / csdm.TICK,
                     "transition": None, "camera": None, "of": c, "held": True}], times[0], times[-1]


SHARP = "crop=48:54:1152:712,scale=672:756:flags=neighbor,"  # the sticker on the gun, much larger: it changes single pixels
GOLD = "0xdcb866"
ZOOMED = 1 + planner.preset_without("velocity")["zoom"]
# lines that stay put over a still, to see the picture move against: the part a zoom fills the picture with, and a cross
FRAME = f",drawbox=x=iw*{(1 - 1 / ZOOMED) / 2:.4f}:y=ih*{(1 - 1 / ZOOMED) / 2:.4f}:w=iw/{ZOOMED}:h=ih/{ZOOMED}:color={GOLD}:t=3"
CROSS = f",drawbox=x=319:y=0:w=2:h=360:color=white:t=fill,drawbox=x=0:y=179:w=640:h=2:color=white:t=fill"


def pairs():
    """name: (what to show, format, how many times slower, the part of the picture, the way to show it, lines over it)."""
    settled = KILLS[1] + 0.13  # the second kill, once its muzzle flash is gone and before the next shot
    whole = alone(planner.preset_without("velocity"))
    return {
        "zoom": (held(settled, 0.55, 0.06), "landscape", 5, "", stacked, FRAME),
        "shake": (held(0.02, 0.55, 0.06), "landscape", 5, "crop=320:180:1058:41,", stacked, CROSS),
        "flash": (held(settled, 0.3, 0.05), "landscape", 8, "", stacked, ""),
        "scope": (unscoping(), "landscape", 3, "", stacked, ""),
        # a fast turn, as fast as Velocity skips dead time: its few frames, one after another
        "shutter": (held(0.22, 4 / 60, 2 / 60, rate=4.5), "landscape", 30, "", stacked, ""),
        "color": (held(0.02, 4, 2), "landscape", 1, "crop=960:1080:960:0,", wiped, ""),
        **{e: (held(FLASH, 4, 2), "landscape", 1, "crop=960:1080:480:0,", wiped, "") for e in ("glow", "shine", "clarity")},
        "sharpen": (held(0.02, 4, 2), "landscape", 1, SHARP, wiped, ""),
        "shots": (whole, "landscape", 1, "", heard, ""),
        "vignette": (whole, "landscape", 1, "", stacked, ""),
        "killfeed": (whole, "vertical", 1, "crop=1080:608:0:150,", stacked, ""),
    }


def stacked(part, slow, length, tmp, lines):
    """Off above on."""
    each = f"{part}scale=640:360:flags=lanczos,setpts={slow}*PTS,fps=60{lines}"
    return ["-filter_complex", f"[0:v]{each}[a];[1:v]{each}[b];[a][b]vstack[v]", "-map", "[v]"]


def wiped(part, slow, length, tmp, _):
    """One picture, off on the left and on on the right, with the line between them moving: each spot changes as it passes."""
    each = f"{part}scale=640:720:flags=lanczos,setpts={slow}*PTS,fps=60,format=yuv420p"
    line = f"(0.5+0.28*sin(2*PI*T/{length * slow}))*W"
    luma = f"if(lt(abs(X-{line}),1.5),235,if(lt(X,{line}),A,B))"
    chroma = f"if(lt(abs(X-{line}),1),128,if(lt(X,{line}),A,B))"
    return ["-filter_complex", f"[0:v]{each}[a];[1:v]{each}[b];[a][b]blend=c0_expr='{luma}':c1_expr='{chroma}':c2_expr='{chroma}'[v]", "-map", "[v]"]


def heard(part, slow, length, tmp, _):
    """Off above on, with the sound of each drawn over it and a line where it is now. The loop has the sound of on."""
    for k in range(2):  # as loud as it is: both are drawn to the same scale
        ffmpeg("-ss", BEFORE, "-t", length, "-i", tmp / f"{k}.mp4", "-filter_complex",
               f"aformat=channel_layouts=mono,showwavespic=s=640x170:colors={GOLD}:draw=full:scale=sqrt", "-frames:v", 1, tmp / f"{k}.png")
    graph = ";".join(f"[{k}:v]scale=640:360:flags=lanczos,fps=60,drawbox=y=180:h=180:color=black@0.72:t=fill,"
                     f"drawbox=y=269:h=2:color={GOLD}:t=fill[p{k}];[p{k}][{k + 2}:v]overlay=0:185[w{k}];"
                     f"color=0xf2eee6:s=3x180:r=60[l{k}];[w{k}][l{k}]overlay=x='t/{length}*640':y=180:shortest=1[h{k}]" for k in range(2))
    return ["-i", tmp / "0.png", "-i", tmp / "1.png", "-filter_complex", f"{graph};[h0][h1]vstack[v]", "-map", "[v]", "-map", "1:a", "-c:a", "aac"]


def still():
    """What the preset editor draws a preset on (PresetStill.vue): a picture, and the killfeed's rows at that moment, with
    clan tags and without."""
    source = app.footage({**CLIP, "camera": None})[0]
    ffmpeg("-ss", FLASH, "-i", source, "-frames:v", 1, "-q:v", 2, app.EXAMPLES / "still.jpg")
    if csdm.baked(source):  # rows over CS2's own would show both
        (app.EXAMPLES / "still.json").unlink(missing_ok=True)
        return print("still: without the killfeed settings, record this clip again for them", flush=True)
    rows = {}
    for name, clans in (("plain", False), ("clans", True)):
        rows[name], art = app.feed(CLIP, clans)
        shutil.copyfile(f"{art}-feed.png", app.EXAMPLES / f"still-{name}.png")
    (app.EXAMPLES / "still.json").write_text(json.dumps({"at": FLASH, **rows}))
    print("still", flush=True)


def pair(effect, shown, kind, slow, part, way, lines, silence):
    if not shown:
        return f"pair-{effect}: left out, no clip offers it"
    velocity = planner.preset_without("velocity")
    keep = () if shown[0][0].get("held") else ("speed",)  # held() sets its own speed
    off = planner.preset_without("velocity", [e for e in edit.EFFECTS if e not in keep])
    with tempfile.TemporaryDirectory(dir=app.DATA) as tmp:
        tmp = Path(tmp)
        for k, preset in enumerate((off, {**off, effect: velocity.get(effect, 1) or 0.5})):
            video, at, length = rendered(preset, shown, kind, silence, tmp / f"r{k}")
            video.rename(tmp / f"{k}.mp4")
        length = float(length)
        cut = lambda k: ("-ss", at, "-t", length, "-i", tmp / f"{k}.mp4")
        ffmpeg(*cut(0), *cut(1), *way(part, slow, length, tmp, lines), "-t", length * slow, *WRITE, tmp / "pair.mp4")
        sheet(tmp / "pair.mp4", f"pair-{effect}", 432, length * slow)
        if way is heard:  # an image has no sound: this plays when it is asked for
            shutil.move(tmp / "pair.mp4", app.EXAMPLES / f"pair-{effect}.mp4")
    of = shown[0][0]["of"]
    return f"pair-{effect}: {length * slow:.1f} s" + (f", with another clip ({of['map']}, {', '.join(of['weapons'])})" if of is not CLIP else "")


# --- CS2 itself, recorded with each game setting (game.py) ----------------

GAMES = {"plain": {}, "max": {"graphics": "max"}, "further": {"gun": "further"}, "furthest": {"gun": "furthest"}, "hidden": {"gun": "hidden"},
         "soft": {"dof": "soft"}, "strong": {"dof": "strong"}}


def film(names):
    """The same three seconds around a kill with each of these settings, and nothing else changed."""
    clip, me = next(c for c in CLIPS if not any("blind" in t for t in c["tags"])), csdm.steam_id()
    kill = clip["kills"][0]
    shot = {"start": kill - 96, "end": kill + 96, "kills": [kill], "victims": clip["victims"][:1]}
    states, = csdm.positions(clip["demo"], [shot])
    csdm.open_steam()
    for name in names:
        settings = game.DEFAULT | GAMES[name]
        csdm._record_batch(clip["demo"], me, [shot], {id(shot): game.actions(settings, shot, states, me)}, settings=settings)
        made = csdm.clip_path(clip["demo"], me, shot)
        if not made.exists():
            print(f"game-{name}: left out, CS2 did not record it", flush=True)
            continue
        with tempfile.TemporaryDirectory(dir=app.DATA) as tmp:
            ffmpeg("-i", made, "-an", "-vf", f"fps=60,scale=-2:720:flags=lanczos{encoder.upload()}", *SMALL, f"{tmp}/loop.mp4")
            ffmpeg("-i", f"{tmp}/loop.mp4", "-frames:v", 1, "-q:v", 4, f"{tmp}/first.jpg")
            shutil.move(f"{tmp}/first.jpg", app.EXAMPLES / f"game-{name}.jpg")
            shutil.move(f"{tmp}/loop.mp4", app.EXAMPLES / f"game-{name}.mp4")
        made.unlink()
        made.with_suffix(".json").unlink()
        print(f"game-{name}: {clip['map']}, {clip['weapons'][0]}", flush=True)


if __name__ == "__main__":
    app.EXAMPLES.mkdir(exist_ok=True)
    print(f"From {CLIP['id']} ({CLIP['map']}, {', '.join(CLIP['weapons'])}, score {CLIP['score']})")
    print(f"ui/app/utils/speed.ts draws its curve for KILLS = {np.round(KILLS, 3).tolist()}, END = {END:g}", flush=True)
    if games := [n for n in GAMES if f"game-{n}" in sys.argv[1:] or "game" in sys.argv[1:]]:
        film(games)
    if not sys.argv[1:] or "still" in sys.argv[1:]:
        still()
    wanted = {n: loop for n, loop in loops().items() if not sys.argv[1:] or n in sys.argv[1:]}
    with tempfile.TemporaryDirectory(dir=app.DATA) as tmp, ThreadPoolExecutor(2) as pool:
        silence = Path(tmp) / "silence.wav"  # no song: only the gunshots are heard
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "-", str(silence)],
                       input=np.zeros((48000 * 60, 2), np.float32).tobytes(), check=True)
        for said in pool.map(lambda item: make(item[0], *item[1], silence), wanted.items()):
            print(said, flush=True)
        both = {e: how for e, how in pairs().items() if not sys.argv[1:] or f"pair-{e}" in sys.argv[1:]}
        for said in pool.map(lambda item: pair(item[0], *item[1], silence), both.items()):
            print(said, flush=True)
