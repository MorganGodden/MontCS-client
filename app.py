"""The engine behind the MontCS window: a local HTTP API the page talks to. The Tauri shell (src-tauri) starts it.

It answers only on 127.0.0.1, on a port the system picks, and only with the token it prints at start-up:
{"ready": true, "port": N, "token": T} on stdout. It stops when its stdin closes, that is when the shell is gone.
After that line, stdout also carries events for the shell: {"event": "cs2-closed"} when the player has closed CS2, and
{"event": "busy", "doing": "Making your video"} when a job starts that quitting would cancel, with null when it is over.
Subcommands, for the frozen build where there is no python -m: inject (see csdm.inject), yt-dlp ARGS."""
import hashlib
import importlib.util
import itertools
import json
import os
import queue
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from contextlib import suppress
from datetime import datetime
from functools import lru_cache
from math import ceil
from pathlib import Path

import csdm

if __name__ == "__main__" and sys.argv[1:2] == ["inject"]:  # before the slow imports: CS2 is waiting to start
    csdm.inject()
    sys.exit()
if __name__ == "__main__" and sys.argv[1:2] == ["yt-dlp"]:
    import yt_dlp
    yt_dlp.main(sys.argv[2:])

from flask import Flask, abort, jsonify, request, send_from_directory  # noqa: E402
from werkzeug.serving import WSGIRequestHandler, make_server  # noqa: E402

import edit  # noqa: E402
import flight  # noqa: E402
import folders  # noqa: E402
import game  # noqa: E402
import guncam  # noqa: E402
import killfeed  # noqa: E402
import moves  # noqa: E402
import remote  # noqa: E402

PORT = None  # set at start-up
TOKEN = secrets.token_urlsafe(32)
# The shell's page, and in development the Nuxt dev server it shows instead. The token is the real guard.
ORIGINS = {"tauri://localhost", "http://tauri.localhost", *([] if csdm.FROZEN else ["http://localhost:3000"])}
DATA = csdm.DATA
DEMOS, MUSIC, OUT, PREVIEW = DATA / "demos", DATA / "music", DATA / "out", DATA / "preview"
THUMBS = DATA / "thumbs"  # the library's pictures of recordings and finished videos, made when first asked for
EXAMPLES = Path(killfeed.__file__).parent / "examples"  # the setup window's example loops, which come with the app (ui/app/utils/examples.ts names them)
LOOKS = DATA / "looks.json"  # the person's own presets and the default one (looks in here, see edit.LOOKS), with the rest of their library
CAPTURE = DATA / "capture.json"  # which kinds of clips to record, as the setup window sets it
NEVER = DATA / "never.json"  # the ids of clips the person never wants in a video
SIZES = (10, 25, 50, 100)  # MB
AUDIO_TYPES = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".webm", ".aac"}
# Song search and links: yt-dlp needs a JavaScript runtime to read YouTube. Without both, only files can be added.
# shortcut: kept for the Linux release only; needs a legal check and the payment provider's OK before a wider launch.
JS = next((name for name in ("node", "deno") if shutil.which(name)), None)
LINKS = bool(JS) and importlib.util.find_spec("yt_dlp") is not None
YTDLP = [*csdm.ENGINE, "yt-dlp", "--js-runtimes", str(JS), "--no-playlist", "--no-progress", "--no-warnings",
         "--ffmpeg-location", shutil.which(csdm.FFMPEG) or csdm.FFMPEG]  # it converts songs, and only looks on the PATH

app = Flask(__name__)
work = queue.Queue()
jobs = []  # the last 50, newest last: {"id", "kind", "label", "state": waiting|running|done|failed|cancelled, "text", ...}
job_ids = itertools.count()
turn = threading.Lock()  # held while a job starts or is cancelled, so a cancel never ends the next one
stopping = threading.Event()  # set when the app closes: no other job starts
BLOCKS = {"start", "again", "export", "move"}  # the page lets the person do nothing else meanwhile: it would be lost, or break it
BACKGROUND = {"preview", "camera"}  # nobody asked for these: they make way for the ones above, and start again by themselves
# (clip id, camera angle or None for first person): why that footage cannot be shown. It keeps its place in the video and
# says so: nothing else is ever played or exported for it. Forgotten when the next recording tries again.
broken = {}
SWITCH_EARLY = 0.15  # seconds before the last kill a "switch" clip goes from first person to the free camera


# --- Background work -----------------------------------------------------

def submit(kind, label, task, undo=None, adds=None, **extra):
    """undo: for a cancelled job, takes back what was there before it began, such as an uploaded file. adds: the song or
    demo a job adds. Asked for twice it is one job: cancelling the second would take away what the first added."""
    if adds and (same := next((j for j in jobs if j["adds"] == adds and j["state"] in ("waiting", "running")), None)):
        return same
    job = {"id": next(job_ids), "kind": kind, "label": label, "state": "waiting", "text": "", "at": None,
           "blocks": kind in BLOCKS, "stops": kind not in BACKGROUND, "cancelling": False, "undo": undo, "adds": adds, **extra}
    if kind in BLOCKS:
        for other in [j for j in jobs if j["kind"] in BACKGROUND]:
            cancel(other)
    jobs.append(job)
    del jobs[:-50]  # the page shows the last 12; the queue keeps its own reference to a waiting job
    work.put((job, task))
    return job


def cancel(job):
    """Ends a job: at once while it waits, else as soon as that leaves nothing half done (csdm.go_on)."""
    with turn:
        if job["state"] == "waiting":
            job["state"] = "cancelled"
            job["undo"] and job["undo"]()
        elif job["state"] == "running":
            job["cancelling"] = True
            csdm.cancelled.set()


def tell_shell(**event):
    """A line for the shell (watch_engine in main.rs). One write: other threads print too."""
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def run_job(job, task):
    def progress(text, fraction=None, expect=None, later=0, at=None):
        """How far the job is. expect: the seconds this step takes. fraction: how much of it is done; once that says
        something, its own pace counts instead. later: the seconds the steps after it take. at: the clip it is at, and
        its number among those the job records (whole)."""
        csdm.go_on()
        now = time.monotonic()
        if fraction is None or job.get("fraction") is None or fraction < job["fraction"]:
            job["since"] = now  # another step
        job["fraction"] = fraction
        if fraction and fraction > 0.1:
            expect = (now - job["since"]) / fraction
        left = expect and expect * (1 - (fraction or 0))
        job.update(text=text, at=at, later=later, ends=left and now + left)

    with turn:
        if job["state"] == "cancelled" or stopping.is_set():
            return
        csdm.cancelled.clear()
        job.update(state="running", began=time.monotonic(), since=time.monotonic(), share=None)
    if job["stops"]:
        tell_shell(event="busy", doing=job["label"])
    try:
        job.update(text=task(progress) or "", state="done")
    except csdm.Cancelled:
        job.update(state="cancelled", text="")
        job["undo"] and job["undo"]()
    except Exception as error:
        traceback.print_exc()
        job.update(state="failed", text=str(error))
    if job["stops"]:
        tell_shell(event="busy", doing=None)


def worker():
    """One job at a time: recording and rendering both want the whole machine."""
    settings_ok = False
    while True:
        try:
            item = work.get(timeout=2)
        except queue.Empty:
            try:
                # A recording cut short by a crash is cleaned up here, as soon as CS2 is closed.
                with suppress(RuntimeError):  # no Steam or CS2 yet: the page or the job that needs it says so
                    settings_ok = settings_ok or csdm.restore_settings() and not csdm.HIDDEN.exists()  # that waits for Steam
                if not folders.why_missing() and (todo := [c for c in library() if needs_preview(c)]):
                    submit("preview", "Preparing the preview", lambda progress: prepare_previews(todo, progress))
            except Exception:  # must not end the worker: no job would ever run again
                traceback.print_exc()
            continue
        if item is None:
            return
        run_job(*item)


def watch_cs2():
    """Tell the shell when the player closes CS2 after playing; it then offers to record their highlights."""
    watch = csdm.Cs2Watch()
    while True:
        try:
            if watch.look():
                tell_shell(event="cs2-closed")
        except Exception:  # a look that fails must not end the watching
            traceback.print_exc()
        time.sleep(3)


def job_view(job):
    """A job for the page. How far all of it is goes by time: what has passed next to what is left, and never back.
    fraction and left are None while nobody knows how long it takes."""
    view = {k: v for k, v in job.items() if k not in ("since", "began", "ends", "later", "share", "undo", "adds")} | {"fraction": None, "left": None}
    if job["state"] == "running" and job.get("ends"):
        now = time.monotonic()
        left, passed = max(job["ends"] - now, 0) + job["later"], now - job["began"]
        job["share"] = max(job["share"] or 0, min(passed / max(passed + left, 1e-3), 0.99))
        view.update(fraction=job["share"], left=left)
    return view


@app.post("/jobs/<int:job_id>/cancel")
def cancel_job(job_id):
    job = next((j for j in jobs if j["id"] == job_id), None) or abort(404)
    if not job["stops"]:
        raise ValueError("MontCS does this by itself, when nothing else is running")
    cancel(job)
    return jsonify(ok=True)


# --- Library -------------------------------------------------------------

@lru_cache(maxsize=512)
def match_clips(demo, _modified, me):
    m = json.loads((DATA / f"analysis/{demo}.json").read_text())
    clips = [{**c, "id": f"{demo}_{c['start']}_{c['end']}", "demo": demo, "map": m["mapName"], "date": m["date"],
              "order": (m["date"], c["start"])} for c in csdm.find_clips(m, me)]
    mine = next((p["teamName"] for p in m["players"] if p["steamId"] == me), None)
    teams = sorted((m["teamA"], m["teamB"]), key=lambda team: team["name"] != mine)  # the player's own first
    return {"id": demo, "map": m["mapName"], "date": m["date"], "clips": clips, "mode": m["gameMode"], "seconds": m["duration"],
            "score": [team["score"] for team in teams] if mine else None, "code": m["shareCode"]}


def why_no_steam():
    """What to tell the person when Steam is not there or nobody has signed in to it, or an empty string."""
    try:
        csdm.steam_id()
    except RuntimeError as error:
        return str(error)
    return ""


def matches():
    if why_no_steam():
        return []
    me = csdm.steam_id()
    files = [f for f in (DATA / "analysis").glob("*.json") if (DEMOS / f"{f.stem}.dem").exists()]
    return sorted((match_clips(f.stem, f.stat().st_mtime, me) for f in files), key=lambda m: m["date"], reverse=True)


def videos():
    """Finished videos, newest first. A video's json file lists its clips, whether it is published and how it was made."""
    found = {}
    for kind in edit.FORMATS:
        for f in OUT.glob(f"*-{kind}.mp4"):
            found.setdefault(f.name.removesuffix(f"-{kind}.mp4"), {})
    for f in OUT.glob("*"):  # not iterdir: a folder the person picked can be missing
        for name, files in found.items():
            if f.suffix == ".mp4" and f.name.startswith(f"{name}-"):
                files[f.name] = f.stat().st_size
    result = []
    for name in sorted(found, reverse=True):
        note = OUT / f"{name}.json"
        result.append({"clips": [], "published": False, **(json.loads(note.read_text()) if note.exists() else {}),
                       "name": name, "files": found[name]})
    return result


def clip_file(clip):
    return csdm.clip_path(clip["demo"], csdm.steam_id(), clip)


@lru_cache(maxsize=1024)
def read_offers(path, _modified):
    return json.loads(path.read_text())


def offers(clip_id):
    """What moves.study found in a clip. Empty when it still has to be looked at, None when that failed."""
    path = PREVIEW / f"{clip_id}.json"
    found = read_offers(path, path.stat().st_mtime) if path.exists() else {}
    return found if not found or found.get("version") == moves.VERSION else {}


def capture():
    """Which kinds of clips to record: until the person says otherwise all of them, but 2ks only with headshots."""
    return json.loads(CAPTURE.read_text()) if CAPTURE.exists() else dict.fromkeys(csdm.CAPTURE_KINDS, "all") | {"2k": "headshots"}


def never_used():
    return set(json.loads(NEVER.read_text())) if NEVER.exists() else set()


def recordings(clip):
    """The recordings CS2 made of a clip: {camera angle, or None for first person: file}."""
    files = {angle: clip_file({**clip, "cam": angle}) for angle in (None, *guncam.ANGLES)}
    return {angle: path for angle, path in files.items() if path.exists()}


def outdated(clip):
    """The camera angles of a clip's recordings that would look better made again."""
    return [angle for angle, path in recordings(clip).items() if older(path, angle)]


def older(path, angle):
    """Whether a recording was made with other game settings than the person wants now, or has CS2's own killfeed in it,
    which has to be hidden behind mirrored scenery where edit.py draws another."""
    return csdm.baked(path) or game.outdated(csdm.recorded_with(path), csdm.game_settings(), angle)


def fresh(made, *sources):
    """Whether something made from these recordings is there, and not from before one of them was recorded again."""
    return made.exists() and all(made.stat().st_mtime >= s.stat().st_mtime for s in sources if s.exists())


def library():
    """Every clip new videos may use (captured: of a kind the person wants, and not one to never use), and the others that
    are recorded, in a video or never to be used: they only stay in the library. Published videos use their clips up, clips in unpublished ones can be
    used again."""
    finished = videos()
    used = {i for v in finished if v["published"] for i in v["clips"]}
    reused = {i for v in finished for i in v["clips"]} - used
    wanted, never = capture(), never_used()
    return [{**c, "clip": clip_file(c), "used": c["id"] in used, "reused": c["id"] in reused,
             "captured": csdm.captured(c, wanted) and c["id"] not in never, "never": c["id"] in never,
             "offers": offers(c["id"])} for m in matches() for c in m["clips"]
            if csdm.captured(c, wanted) or c["id"] in used | reused | never or clip_file(c).exists()]


def songs():
    uses = [v.get("song") for v in videos()]
    found = [f for f in MUSIC.glob("*") if f.suffix in AUDIO_TYPES and Path(f"{f}.beats.json").exists()]
    found.sort(key=lambda f: -f.stat().st_mtime)
    return [{"id": f.stem, "name": (MUSIC / f"{f.stem}.name").read_text(), "file": f.name, "uses": uses.count(f.stem)}
            for f in found]


def find_song(song):
    found = next((f for f in MUSIC.glob("*") if f.stem == song and f.suffix in AUDIO_TYPES), None)
    return found or abort(404)


@lru_cache(maxsize=256)
def preview_index(path, _modified):
    return edit.preview_index(path)


@lru_cache(maxsize=64)
def read_beats(path):
    return edit.analyse_music(path)


PLAN_FIELDS = ("id", "score", "order", "start", "end", "kills", "reused", "map", "offers")  # what the planner reads
ORDINARY_NAMES = {"cut": "Hard cut", "dissolve": "Dissolve", "white": "White flash", "slide": "Slide", "rise": "Slide up",
                  "blur": "Blur"}

# --- Choosing a video ----------------------------------------------------

def emphasised(clip, chosen):
    """Whether a clip shows its kill messages big: as the person chose, otherwise for smoke kills and wallbangs."""
    return chosen.get(clip["id"], any(tag.split()[-1] in edit.EMPHASIS_TAGS for tag in clip["tags"]))


def unscopes(clip):
    """The seconds of a planned clip at which a scope comes off after a kill seen in first person."""
    cam, found = clip.get("camera"), [off for off in (clip["offers"] or {}).get("unscopes", []) if off is not None]
    if not cam:
        return found
    switched = csdm.seconds(clip, clip["kills"][-1]) - SWITCH_EARLY
    return [off for off in found if off < switched] if cam["shape"] == "switch" else []


def length_words(seconds):
    """How long a video is, before the word "video": one-minute, 45-second, 2-minute."""
    if seconds == edit.MIN_SECONDS:
        return "one-minute"
    return f"{seconds // 60}-minute" if seconds % 60 == 0 else f"{seconds}-second"


def choose(body):
    """Turn the person's choices into one video. Anything they left open (None) is decided here."""
    style, song, drop, off = body.get("style"), body.get("song"), body.get("drop"), []
    if drop is not None and not isinstance(drop, int):
        raise ValueError("The drop has to be the start of a bar")
    seconds = body.get("seconds")  # how long the video should be at least; None: the planner's own minute
    if seconds is not None and (type(seconds) is not int or not edit.SHORTEST_VIDEO <= seconds <= edit.LONGEST_VIDEO):
        raise ValueError(f"A video can last {edit.SHORTEST_VIDEO} to {edit.LONGEST_VIDEO} seconds")
    if style not in (None, *edit.PRESETS):
        raise ValueError("Unknown preset")
    # a preset of the person's own, as the page's editor sets it; the server checks what it gets of it
    look = body.get("look")
    settings = {k: edit.LOOKS[style or "velocity"][k] for k in ("others", "clans", "zoom_headshot", "shake_headshot", "headshot", "base")}  # which the server does not know
    if look is not None:
        if style:
            raise ValueError("Ask for one of MontCS's presets or one of your own, not both")
        look = edit.check_look(look)
        off = edit.look_off(look)
        settings = {k: look[k] for k in settings}
        look = {k: v for k, v in look.items() if k not in {"name", *edit.CLIENT_KEYS}}
    if song:
        find_song(song)
    all_songs = {s["id"]: s for s in songs()}
    if not all_songs:
        raise ValueError("Add a song first")
    left_out = set(body.get("without") or [])
    cuts = body.get("cuts") or {}
    if not isinstance(cuts, dict) or not set(cuts.values()) <= {*edit.ORDINARY, *moves.MOVES}:
        raise ValueError("Unknown transition")
    cams = body.get("cams") or {}
    if not isinstance(cams, dict) or not all(isinstance(c, dict) and c.get("shape") in edit.SHAPES and
                                             (c["shape"] == "pov" or c.get("angle") in guncam.PICKS) for c in cams.values()):
        raise ValueError("Unknown camera")
    emphasis = body.get("emphasis") or {}  # by clip id; only the rendering reads it, so the server does not get it
    if not isinstance(emphasis, dict) or not all(isinstance(on, bool) for on in emphasis.values()):
        raise ValueError("Unknown kill message choice")
    usable = [c for c in library() if c["captured"] and not c["used"] and c["id"] not in left_out]
    # The planner is on the server: it gets what it reads of each clip (no files), the songs' beats and the choices.
    best = remote.plan({
        # The scope is an effect here, so the planner may never use it as a transition, as it once did: always "off" there.
        "choice": {"song": song, "style": style, "timing": None, "off": sorted({*off, "scope"}), "drop": drop, "order": body.get("order"),
                   "cuts": cuts, "cams": cams, **({"seconds": seconds} if seconds else {}), **({"look": look} if look else {})},
        "clips": [{k: c[k] for k in PLAN_FIELDS} for c in usable],
        "songs": [{"id": s, "uses": all_songs[s]["uses"], "music": {k: read_beats(find_song(s))[k] for k in ("beats", "bars", "drop", "peaks", "duration")}}
                  for s in ([song] if song else all_songs)]})
    best["usable"] = {c["id"]: c for c in usable}
    best["minimum"] = seconds or edit.MIN_SECONDS
    best["maximum"] = edit.longest(best["minimum"])
    # one per shot: a replay is its clip again, with the camera it is filmed from
    best["clips"] = [{**best["usable"][s["parent"] or s["id"]], "camera": s["camera"], "parent": s["parent"]}
                     for s in best["line"]["shots"]] if best["line"] else []
    best["preset"].update(settings, scope=int("scope" not in off))
    shots = best["line"]["shots"] if best["line"] else []
    edit.replace_zoom(shots)
    for shot, clip, after in zip(shots, best["clips"], [*shots[1:], None]):
        # not in the intro and outro: they show a kill too briefly, or from a free camera
        shot["scopes"] = edit.scopes(shot, best["preset"], unscopes(clip), after) if best["preset"]["scope"] and not shot.get("part") else []
        shot["hits"] = edit.hits(shot["source"], [csdm.seconds(clip, t) for t in clip["headshots"]])
        shot["emphasis"] = not shot.get("part") and emphasised(clip, emphasis)
        # the flight into the player's head is a frozen moment, before any kill
        angle = shot["camera"] and shot["camera"]["angle"]
        try:
            shot["feed"], shot["feed_art"] = ([], "") if angle == "fly" else feed(clip, best["preset"]["clans"])
        except RuntimeError as error:
            raise ValueError(str(error)) from error
        shot["baked"] = any(csdm.baked(p) for p in (filmed(clip) if angle else [clip["clip"]]))
        if shot.get("part") and shot["camera"]:  # its recording starts later than the clip the server planned with
            later = (guncam.film(clip, shot["camera"]["angle"])[0] - clip["start"]) / csdm.TICK
            shot.update(source=[t - later for t in shot["source"]], length=shot["length"] - later,
                        feed=[{**r, "from": r["from"] - later, "to": r["to"] - later} for r in shot["feed"]])
    best["problem"] = problem(body, best, usable, all_songs)
    return best


def feed(clip, clans):
    """A clip's killfeed rows, with the players' clan tags or without, and where their pictures are (killfeed.prepare())."""
    out = PREVIEW / f"{clip['id']}{'-clans' if clans else ''}"
    with feeds:
        return killfeed.prepare(clip, csdm.steam_id(), out, csdm.clans(clip["demo"]) if clans else {}), str(out)


def problem(body, best, usable, all_songs):
    """Why this can't be a video yet, or an empty string."""
    seconds, want = best["seconds"], best["minimum"]
    if seconds > best["maximum"] and body.get("order"):
        return f"That is over {best['maximum']} seconds. Remove a clip."
    if seconds >= want:
        return ""
    if not usable:
        return "You have no unused clips of the kinds you capture."
    if not best["line"]:
        return "The song is too short around the drop. Move the drop or pick another song."
    if len({c["id"] for c in best["clips"]}) < len(usable):
        return f"This song has no room for a {length_words(want)} video around the drop. Move the drop or pick another song."
    text = f"You are {ceil(want - seconds)} seconds of clips short of a {length_words(want)} video."
    if body.get("song") or body.get("style") or body.get("look"):
        other = choose({**body, "song": None, "style": None, "look": None, "drop": None, "order": None})
        if not other["problem"]:
            text += f" You have enough with {all_songs[other['song']]['name']} in {edit.LOOKS[other['style']]['name']}."
    return text


def is_recorded(clip):
    """Whether a clip's first-person recording is there."""
    return clip["clip"].exists()


def footage(clip):
    """The recording a planned clip plays and the name of its small copies. clip["camera"] is what edit.with_cameras
    gave it. The files may not be there (yet): never other footage instead."""
    cam = clip.get("camera")
    if not cam:
        return clip["clip"], clip["id"]
    filmed = clip_file({**clip, "cam": cam["angle"]})
    if cam["shape"] == "switch":
        return filmed.with_name(f"{filmed.stem}_switch.mp4"), f"{clip['id']}-{cam['angle']}-switch"
    return filmed, f"{clip['id']}-{cam['angle']}"


def why_broken(clip):
    """Why a planned clip cannot be shown, or an empty string."""
    cam = clip.get("camera")
    return broken.get((clip["id"], None)) or (broken.get((clip["id"], cam["angle"])) if cam else None) or ""


def to_record(clips):
    """The recordings these planned clips still need: first person, and the free camera where one is wanted."""
    need = {}
    for c in clips:
        if why_broken(c):
            continue
        if not is_recorded(c):
            need[c["id"]] = c
        if cam := c.get("camera"):
            filmed = {**c, "camera": None, "cam": cam["angle"]}
            if not clip_file(filmed).exists():
                need[c["id"], cam["angle"]] = filmed
    return list(need.values())


def looks_old(clip):
    """Whether what a planned clip shows was recorded with other game settings than the person wants now. Not while it
    still has to be recorded: then that is what there is to say about it."""
    cam = clip.get("camera")
    shown = {None} if not cam else {cam["angle"], None} if cam["shape"] == "switch" else {cam["angle"]}
    return not why_broken(clip) and not to_record([clip]) and bool(shown & set(outdated(clip)))


# --- Pages and state -----------------------------------------------------

@app.before_request
def local_only():
    if request.method == "OPTIONS":  # a CORS preflight carries no token; cors() answers it
        return "", 204
    # The Host check stops other websites from reaching this through a domain that points at 127.0.0.1;
    # the token stops everything else on this machine.
    if request.host != f"127.0.0.1:{PORT}" or not secrets.compare_digest(request.args.get("t", ""), TOKEN):
        abort(403)


# What works with the demos, clips, exports and songs, and which of it changes files outside a job.
CHANGES_FILES = {"add_demo", "remove_demo", "add_music_file", "remove_song", "set_published", "delete_video"}
USES_FOLDERS = CHANGES_FILES | {"show_draft", "download_music", "start", "record_again", "export", "shrink"}


@app.before_request
def folders_there():
    if request.method == "OPTIONS":
        return
    if request.endpoint in USES_FOLDERS and (why := folders.why_missing()):
        raise ValueError(why)
    # shortcut: an upload that began before the move can fail; count the running ones if that ever happens
    if request.endpoint in CHANGES_FILES and moving():
        raise ValueError("MontCS is moving your files. Wait until that is done.")


@app.after_request
def cors(response):
    if (origin := request.headers.get("Origin")) in ORIGINS:  # errors too, or the page only sees "Load failed"
        response.headers.update({"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Content-Type",
                                 "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE"})
    response.vary.add("Origin")
    return response


@app.errorhandler(ValueError)
def bad_request(error):
    return jsonify(error=str(error)), 400


def copies():
    """When each video and picture the preview plays was made, so an open page drops the ones that are made again."""
    found = {}
    for f in PREVIEW.iterdir():
        if f.suffix in (".mp4", ".png") and not f.name.endswith(".part.mp4"):
            with suppress(FileNotFoundError):  # it can go at any moment
                found[f.name] = f.stat().st_mtime
    return found


@app.get("/state")
def state():
    clips = [{k: c[k] for k in ("id", "demo", "map", "date", "round", "kills", "weapons", "tags", "score", "used", "reused", "captured", "never")}
             | {"kills": len(c["kills"]), "seconds": (c["end"] - c["start"]) / csdm.TICK, "recorded": is_recorded(c), "file": c["clip"].name,
                "made": c["clip"].stat().st_mtime if is_recorded(c) else None, "outdated": bool(outdated(c)),
                "ready": fresh(PREVIEW / f"{c['id']}.mp4", c["clip"]), "failed": (c["id"], None) in broken} for c in library()]
    return jsonify(clips=clips, copies=copies(), matches=[{k: m[k] for k in m if k != "clips"} for m in matches()], songs=songs(),
                   videos=[{k: v[k] for k in v if k != "made"} for v in videos()], jobs=[job_view(j) for j in jobs[-12:]], sizes=SIZES, effects=edit.EFFECTS, moves=moves.MOVES, ordinary=ORDINARY_NAMES,
                   folders=folders.view(), steam=why_no_steam(), shapes=edit.SHAPES, angles=guncam.NAMES, links=LINKS, licensed=remote.licensed(),
                   minimum=edit.MIN_SECONDS, maximum=edit.MAX_SECONDS, lengths=edit.LENGTHS, looks=edit.LOOKS, timings=edit.TIMINGS, capture=capture(), game=csdm.game_settings(),
                   styles={name: [e for e in edit.EFFECTS if edit.preset_without(name)[e]] for name in edit.PRESETS})


def write_whole(path, value):
    """Writes a setting's file whole or not at all."""
    part = path.with_suffix(".json.part")
    part.write_text(json.dumps(value))
    part.replace(path)


@app.get("/looks")
def own_looks():
    """The person's own looks and the default look. kept: whether they were ever kept (before, the page had them)."""
    if not LOOKS.exists():
        return jsonify(looks={}, default=None, kept=False)
    kept = json.loads(LOOKS.read_text())
    # checked: with settings added since. formats: presets had them for a while, and the page keeps them for all now
    return jsonify(**edit.check_looks(kept), formats=kept["looks"].get(kept["default"], {}).get("formats"), kept=True)


@app.put("/looks")
def keep_looks():
    """Keeps the person's own looks and the default look, all of them at once, once they are all usable."""
    kept = edit.check_looks(request.get_json(silent=True))
    write_whole(LOOKS, kept)
    return jsonify(**kept, kept=True)


@app.post("/capture")
def keep_capture():
    """Keeps which kinds of clips to record, for the next recordings."""
    wanted = request.get_json()
    if not isinstance(wanted, dict) or set(wanted) != set(csdm.CAPTURE_KINDS) or not all(how in csdm.CAPTURES for how in wanted.values()):
        raise ValueError("Unknown clips to capture")
    if set(wanted.values()) == {"off"}:
        raise ValueError("Pick at least one kind of clip")
    write_whole(CAPTURE, wanted)
    return jsonify(ok=True)


@app.post("/game")
def keep_game():
    """Keeps how CS2 looks in the next recordings. Clips that are recorded already stay as they are (see /again)."""
    write_whole(csdm.GAME, game.check(request.get_json()))
    return jsonify(ok=True)


def moving():
    return any(j["kind"] == "move" and j["state"] in ("waiting", "running") for j in jobs)


@app.post("/folders")
def move_folder():
    """Moves the demos, clips, exports or songs to another folder and keeps them there from then on. path: None for MontCS's own."""
    asked = request.get_json()
    if moving():
        raise ValueError("MontCS is moving your files. Wait until that is done.")
    kind, target = asked.get("kind"), folders.check(asked.get("kind"), asked.get("path"))
    return submit("move", f"Moving your {folders.NAMES[kind]}", lambda progress: folders.move(kind, target, progress), folder=kind)


@app.post("/clips/<clip_id>/never")
def set_never(clip_id):
    """Whether a clip stays out of every new video. It keeps its recording and its place in the library."""
    if not any(c["id"] == clip_id for c in library()):
        abort(404)
    never = never_used() - {clip_id} | ({clip_id} if request.get_json()["never"] is True else set())
    write_whole(NEVER, sorted(never))
    return jsonify(ok=True)


@app.get("/license")
def license_state():
    """Whether this PC is signed in, and if the server stopped taking its key, what it said. For the sign-in window."""
    return jsonify(licensed=remote.licensed(), why=remote.why_forgotten)


@app.post("/license")
def add_license():
    remote.activate(str(request.get_json().get("key") or ""))
    remote.answers.clear()
    return jsonify(ok=True)


@app.delete("/license")
def remove_license():
    remote.sign_out()
    return jsonify(ok=True)


@app.get("/song/<song>")
def song_info(song):
    return jsonify(read_beats(find_song(song)))


@app.get("/files/<kind>/<name>")
def files(kind, name):
    folder = {"music": MUSIC, "out": OUT, "clips": DATA / "clips", "preview": PREVIEW, "radar": DATA / "radar", "examples": EXAMPLES}.get(kind) or abort(404)
    if kind == "preview" and name.endswith(".index.json"):  # how to decode a preview file frame by frame
        video = PREVIEW / f"{name.removesuffix('.index.json')}.mp4"
        if video.parent != PREVIEW or not video.is_file():
            abort(404)
        return jsonify(preview_index(video, video.stat().st_mtime))
    if kind == "radar" and Path(name).stem in flight.RADARS:
        flight.relief(Path(name).stem)  # made the first time it is needed
    return send_from_directory(folder, name, as_attachment="download" in request.args)


@lru_cache(maxsize=1024)
def read_media(path, _modified):
    return edit.media(path)


def file_facts(path):
    """What the library says about a recording or a finished video's file."""
    found = path.stat()
    facts = {"file": path.name, "size": found.st_size, "made": found.st_mtime}
    try:
        return facts | read_media(path, found.st_mtime)
    except (subprocess.CalledProcessError, KeyError, ValueError, ZeroDivisionError):
        return facts | {"failed": "The file is there, but MontCS could not read it."}


@app.get("/clips/<clip_id>")
def clip_details(clip_id):
    """How a clip was recorded: where in the demo it is, and every recording of it."""
    clip = next((c for c in library() if c["id"] == clip_id), None) or abort(404)
    found = []
    for angle in (None, *guncam.ANGLES):
        filmed = clip_file({**clip, "cam": angle})
        for shape, path in (("whole" if angle else "pov", filmed), ("switch", filmed.with_name(f"{filmed.stem}_switch.mp4"))):
            if path.exists():
                made = csdm.recorded_with(filmed)
                found.append({"shape": shape, "angle": angle, "game": made, "outdated": older(filmed, angle), **file_facts(path)})
    name = DEMOS / f"{clip['demo']}.name"
    return jsonify(demo=name.read_text() if name.exists() else None, start=clip["start"], end=clip["end"], tick=csdm.TICK,
                   kills=[csdm.seconds(clip, t) for t in clip["kills"]], recordings=found,
                   failed=[{"angle": angle, "why": why} for (i, angle), why in broken.items() if i == clip_id])


@app.get("/videos/<name>")
def video_details(name):
    """How a finished video was made. made: None for one from before MontCS kept that."""
    video = find_video(name)
    return jsonify(files=[file_facts(OUT / f) for f in sorted(video["files"])], made=video.get("made"))


thumbs = threading.Lock()  # one at a time: a page of them at once would take the whole machine
feeds = threading.Lock()  # the page can ask for the same killfeed twice at once


@app.get("/thumb/<kind>/<name>")
def thumb(kind, name):
    folder = {"clips": DATA / "clips", "out": OUT}.get(kind) or abort(404)
    video = folder / name
    if video.parent != folder or video.suffix != ".mp4" or not video.is_file():
        abort(404)
    size = 1600 if "large" in request.args else 640  # large: behind the page's title card
    picture = THUMBS / f"{video.stem}{'.large' if size > 640 else ''}.jpg"
    with thumbs:
        if not picture.exists() or picture.stat().st_mtime < video.stat().st_mtime:
            # a clip at its first kill; a finished video half way
            edit.thumbnail(video, csdm.LEAD / csdm.TICK if kind == "clips" else read_media(video, video.stat().st_mtime)["seconds"] / 2, picture, size)
    return send_from_directory(THUMBS, picture.name)


@app.post("/draft")
def show_draft():
    """What the video would be right now, with everything the preview needs to play it."""
    best = choose(request.get_json())
    missing = to_record(best["clips"])
    # a recorded gun cam used in another way (whole, from the kill) needs other small copies, but not CS2
    if unprepared(best["clips"]) and not any(j["kind"] == "camera" and j["state"] in ("waiting", "running") for j in jobs):
        submit("camera", "Preparing the gun cam", lambda progress: prepare_cameras(best["clips"], progress))
    # video: the small copies to play, none until they are made. failed: why they never will be
    shots = [{k: s[k] for k in ("id", "times", "source", "length", "drop", "transition", "camera", "parent")}
             | {"part": s.get("part"), "black": s.get("black"), "curve": edit.curve(s, best["preset"]), "steps": s.get("steps"), "radar": s.get("radar"), "hold": s.get("hold", 0),
                "emphasis": s["emphasis"], "feed": s["feed"], "scopes": s["scopes"], "baked": s["baked"], "feedArt": f"/files/preview/{Path(s['feed_art']).name}-feed.png", "hits": s["hits"], "unrecorded": bool(to_record([c])), "failed": why_broken(c), "outdated": looks_old(c),
                "video": stem if not why_broken(c) and not (c["camera"] and unprepared([c]))
                         and fresh(PREVIEW / f"{(stem := footage(c)[1])}.mp4", footage(c)[0]) else None}
             for s, c in zip(best["line"]["shots"], best["clips"])] if best["line"] else []
    for i, shot in enumerate(shots[1:], 1):
        # what the timeline can offer for the cut into this shot: the server's transitions from clips, and the ordinary ones
        shot.update(kind=edit.kind_of(shot["transition"]), fits=best["fits"][i] + list(edit.ORDINARY))
    return jsonify(song=best["song"], style=best["style"], seconds=best["seconds"], problem=best["problem"],
                   minimum=best["minimum"], maximum=best["maximum"],
                   shots=shots, spare=[i for i in best["usable"] if i not in {s["id"] for s in shots}],
                   missing=len(missing), record_seconds=csdm.record_seconds(missing),
                   preset={k: v for k, v in best["preset"].items() if k not in ("transitions", "drop", "moves")}, hold=moves.HOLD)


# --- Adding demos --------------------------------------------------------

def receive(folder, suffix, check=None):
    """Stream an upload to disk, named by its hash."""
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".part") as tmp:
        while chunk := request.stream.read(1 << 20):
            if check and tmp.tell() == 0 and not chunk.startswith(check):
                raise ValueError("That is not a CS2 demo file. Unpack .bz2 or .zst downloads first.")
            digest.update(chunk)
            tmp.write(chunk)
        if not tmp.tell():
            raise ValueError("That file is empty")
        tmp.flush()
        target = folder / f"{digest.hexdigest()}{suffix}"
        if not target.exists():
            shutil.copyfile(tmp.name, f"{target}.copy")
            Path(f"{target}.copy").rename(target)
    (folder / f"{target.stem}.name").write_text(Path(request.args.get("name", "")).name or "Unnamed")
    return target


@app.put("/demos")
def add_demo():
    demo = receive(DEMOS, ".dem", check=b"PBDEMS2\0")
    if modified := request.args.get("modified", type=float):
        os.utime(demo, (modified, modified))  # csdm takes the match date from the file
    new = not (DATA / f"analysis/{demo.stem}.json").exists()

    def task(progress):
        if new:
            progress("Reading the demo", expect=10)
            csdm.analyse(demo)

    def undo():
        if new:
            demo.unlink(missing_ok=True)
            demo.with_suffix(".name").unlink(missing_ok=True)
    return job_view(submit("demo", f"Adding {request.args.get('name', 'a demo')}", task, undo, demo.stem))


def fetch_matches(progress):
    """Download and read the matches Steam lists as recent. Returns a sentence about the result."""
    progress("Getting your latest matches from Steam")
    # Names are kept when a demo is removed, so removed matches stay away.
    known = {f.read_text() for f in DEMOS.glob("*.name")}
    added = broken = 0
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        found, failed = csdm.download_latest(Path(tmp), {n for n in known if n.endswith(".dem")})
        for i, source in enumerate(found, 1):
            progress(f"Reading match {i} of {len(found)}")
            with source.open("rb") as f:
                demo = DEMOS / f"{hashlib.file_digest(f, 'sha256').hexdigest()}.dem"
            if not demo.exists():
                folders.bring(source, demo)
                folders.bring(Path(f"{source}.info"), Path(f"{demo}.info"))  # csdm reads the match date from it
                try:
                    csdm.analyse(demo)
                except (RuntimeError, OSError, csdm.Cancelled) as error:
                    demo.unlink()
                    Path(f"{demo}.info").unlink()
                    if isinstance(error, csdm.Cancelled):  # the matches before it stay
                        raise
                    traceback.print_exc()
                    broken += 1
                    continue
                added += 1
            (DEMOS / f"{demo.stem}.name").write_text(source.name)
    notes = [f"Added {added} new {'match' if added == 1 else 'matches'}." if added else "No new matches."]
    if failed:
        notes.append(f"{failed} could not be downloaded. Valve deletes older demos.")
    if broken:
        notes.append(f"{broken} could not be read.")
    return " ".join(notes)


@app.delete("/demos/<demo>")
def remove_demo(demo):
    if demo not in {f.stem for f in DEMOS.glob("*.dem")}:
        abort(404)
    for f in (DEMOS / f"{demo}.dem", DEMOS / f"{demo}.dem.info", DEMOS / f"{demo}.clans", DATA / f"analysis/{demo}.json"):
        f.unlink(missing_ok=True)
    return jsonify(ok=True)


# --- Adding music --------------------------------------------------------

def add_song(label, song, task):
    """The job that adds a song. Cancelled, nothing of it stays, unless it was there before."""
    new = not any(MUSIC.glob(f"{song}.*.beats.json"))

    def undo():
        for f in MUSIC.glob(f"{song}*") if new else ():  # also what yt-dlp was still writing
            f.unlink()
    return submit("music", label, task, undo, song)


def prepare_song(path, progress):
    progress("Finding the beat", expect=10)
    try:
        edit.analyse_music(path)
        csdm.go_on()
    except (ValueError, subprocess.CalledProcessError) as error:
        path.unlink()
        raise ValueError(str(error) if isinstance(error, ValueError) else "This file has no readable audio") from error


@app.put("/music")
def add_music_file():
    suffix = Path(request.args.get("name", "")).suffix.lower()
    if suffix not in AUDIO_TYPES:
        raise ValueError("Use an audio file: " + ", ".join(sorted(s[1:] for s in AUDIO_TYPES)))
    path = receive(MUSIC, suffix)
    return job_view(add_song(f"Adding {request.args['name']}", path.stem, lambda progress: prepare_song(path, progress)))


@app.delete("/music/<song>")
def remove_song(song):
    """Forgets a song. Finished videos made with it are kept."""
    path = next((MUSIC / s["file"] for s in songs() if s["id"] == song), None) or abort(404)
    if any(j["kind"] == "export" and j["state"] in ("waiting", "running") for j in jobs):
        raise ValueError("Wait until the video being made is finished")
    for f in (path, Path(f"{path}.beats.json"), MUSIC / f"{song}.name"):
        f.unlink(missing_ok=True)
    return jsonify(ok=True)


NO_LINKS = "Song search is not available here. Add a file instead."
BROKEN_LINKS = "Song search isn't working right now. Add a file instead."


def is_link(text):
    return text.startswith(("https://", "http://"))


@app.post("/music/search")
def search_music():
    text = request.get_json()["text"].strip()
    if not LINKS:
        raise ValueError(NO_LINKS)
    if not text or is_link(text):
        raise ValueError("Type a song or artist to search for")
    found = subprocess.run([*YTDLP, "--flat-playlist", "-J", "--", f"ytsearch5:{text}"], capture_output=True, text=True)
    if found.returncode:
        print(found.stderr, file=sys.stderr)
        raise ValueError(BROKEN_LINKS)
    return jsonify([{"url": e["url"], "title": e["title"], "by": e.get("channel") or "", "seconds": e.get("duration")}
                    for e in json.loads(found.stdout)["entries"]])


@app.post("/music/download")
def download_music():
    url = request.get_json()["url"].strip()
    if not LINKS:
        raise ValueError(NO_LINKS)
    if not is_link(url):
        raise ValueError("That is not a link")
    song = hashlib.sha256(url.encode()).hexdigest()

    def task(progress):
        progress("Downloading the song", expect=20, later=10)
        got = csdm.run([*YTDLP, "-f", "bestaudio", "-x", "--audio-format", "m4a", "--match-filters",
                        "duration<1200 & !is_live", "--print", "title", "--no-simulate",
                        "-o", str(MUSIC / f"{song}.%(ext)s"), "--", url])
        path = MUSIC / f"{song}.m4a"
        if got.returncode or not path.exists():
            print(got.stderr, file=sys.stderr)
            # yt-dlp skips a track the duration filter rejects without an error
            raise ValueError(BROKEN_LINKS if got.stderr.strip() else "Only tracks under 20 minutes work")
        (MUSIC / f"{song}.name").write_text(got.stdout.strip().splitlines()[0])
        prepare_song(path, progress)
    return job_view(add_song("Adding your song", song, task))


# --- Making a video ------------------------------------------------------

def needs_preview(clip):
    return (is_recorded(clip) and not clip["used"] and (clip["id"], None) not in broken
            and (not fresh(PREVIEW / f"{clip['id']}.mp4", clip["clip"]) or offers(clip["id"]) == {}))


LOOK, COPY = 10, 3  # seconds, measured: finding a clip's transitions, and making its small copies


def find_offers(demo, clips, progress, later=0):
    """Look for what the transitions can use in these clips of one demo."""
    progress("Looking for transitions", expect=20 + LOOK * len(clips), later=later)
    try:
        for c, states in zip(clips, csdm.positions(demo, clips)):
            csdm.go_on()
            moves.study(c, states, csdm.steam_id(), PREVIEW / c["id"])
    except Exception:  # no internet for the outline model, a demo that is too old: ordinary transitions still work
        traceback.print_exc()
        for c in clips:
            if not offers(c["id"]):
                (PREVIEW / f"{c['id']}.json").write_text("null")


def prepare_previews(clips, progress, later=0):
    """later: the seconds of work that comes after this, for the progress."""
    todo = list({c["id"]: c for c in clips if needs_preview(c)}.values())
    # The copies first, also of clips that only have to be looked at again: what they show is from the same version.
    # If this is interrupted, the clips still need looking at, so it starts over.
    looks = lambda clips: sum(20 + LOOK * n for n in Counter(c["demo"] for c in clips).values())
    for n, c in enumerate(todo):
        progress("Making small copies of your clips", fraction=n / len(todo), expect=COPY * len(todo), later=looks(todo) + later)
        try:
            (PREVIEW / f"{c['id']}.json").unlink(missing_ok=True)  # what another recording showed: looked for again below
            edit.make_preview(c["clip"], PREVIEW / c["id"])
            for old in PREVIEW.glob(f"{c['id']}-*.mp4"):  # of its gun cam: prepare_cameras() makes them when they are needed
                old.unlink()
        except (RuntimeError, OSError, subprocess.CalledProcessError):
            traceback.print_exc()
            broken[c["id"], None] = "Its recording is there, but MontCS could not read it."
    todo = [c for c in todo if not offers(c["id"])]
    for demo in dict.fromkeys(c["demo"] for c in todo):
        here, todo = [c for c in todo if c["demo"] == demo], [c for c in todo if c["demo"] != demo]
        find_offers(demo, here, progress, looks(todo) + later)


def filmed(clip):
    """The recordings CS2 made that a clip with a free camera is put together from."""
    camera = clip_file({**clip, "cam": clip["camera"]["angle"]})
    return (clip["clip"], camera) if clip["camera"]["shape"] == "switch" else (camera,)


def unprepared(clips):
    """The free-camera shots that are recorded but still miss their joined recording or small copy."""
    found = [(c, *footage(c)) for c in clips if c.get("camera") and not why_broken(c) and not to_record([c])]
    return [c for c, path, stem in found if not (fresh(path, *filmed(c)) and fresh(PREVIEW / f"{stem}.mp4", path))]


def prepare_cameras(clips, progress, later=0):
    """The joined recordings and small copies the free-camera shots need, once their recordings are there."""
    todo = unprepared(clips)
    for n, c in enumerate(todo):
        progress("Making small copies of the gun cam shots", fraction=n / len(todo), expect=2 * COPY * len(todo), later=later)
        path, stem = footage(c)
        try:
            if c["camera"]["shape"] == "switch" and not fresh(path, *filmed(c)):
                guncam.join(*filmed(c), csdm.seconds(c, c["kills"][-1]) - SWITCH_EARLY, path)
            edit.make_preview(path, PREVIEW / stem)
        except (RuntimeError, OSError, subprocess.CalledProcessError):
            traceback.print_exc()
            broken[c["id"], c["camera"]["angle"]] = "Its gun cam recording is there, but MontCS could not read it."


def whole(progress, done, count, after):
    """csdm.record's progress on one match, as part of all the clips a job records: done before it, count in all, and
    after: the seconds the rest takes."""
    return lambda text, later=0, number=0, shot=None, **how: progress(text, later=later + after, at={
        "number": done + number, "count": count, "clip": shot and shot["id"], "cam": bool(shot and shot.get("cam"))}, **how)


def more_clips(more, known):
    """Clips to record that the video may not need: "all" there are, or the "new" ones, of matches not in known."""
    return [c for c in library() if c["captured"] and not c["used"] and (more == "all" or more == "new" and c["demo"] not in known)]


@app.post("/start")
def start():
    """Everything up to the preview: get new matches, choose clips, record what is missing. With "more" also clips the
    video does not need (more_clips), so a full video does not stop new ones from being recorded, and nor does one that is too short."""
    body = request.get_json()
    more = body.get("more")
    if more not in (None, "new", "all"):
        raise ValueError("Unknown clips to record")
    if csdm.cs2_running():
        raise ValueError("CS2 is running. Close it first, this would force-close your game.")
    if not songs():
        raise ValueError("Add a song first")

    def task(progress):
        notes, known = [], {m["id"] for m in matches()}
        if body.get("fetch"):
            try:
                notes.append(fetch_matches(progress))
            except csdm.Blocked:
                raise
            except RuntimeError as error:
                notes.append(str(error))
        broken.clear()  # try those again
        done = 0
        while True:
            csdm.go_on()
            best, extra = choose(body), more_clips(more, known)
            clips = best["clips"] + extra  # the video's own first
            record = extra if best["problem"] else clips  # CS2 does not open for a video that cannot be made yet
            later = csdm.record_seconds(to_record(record))
            prepare_previews(clips, progress, later)
            prepare_cameras(best["clips"], progress, later)
            missing = to_record(record)
            if not missing:
                break
            # One match at a time. A clip that fails stays in the video, which then says so.
            group = [c for c in missing if c["demo"] == missing[0]["demo"]]
            others = [c for c in missing if c["demo"] != missing[0]["demo"]]
            try:
                csdm.record(group[0]["demo"], csdm.steam_id(), group, whole(
                    progress, done, done + len(missing), csdm.record_seconds(others) + 20 + (COPY + LOOK) * len(missing)))
            except csdm.Blocked:
                raise
            except (RuntimeError, OSError) as error:
                traceback.print_exc()
                notes.append(str(error))
            done += len(group)
            for c in group:
                if not clip_file(c).exists():
                    broken[c["id"], c.get("cam")] = ("CS2 could not record its gun cam." if c.get("cam") else "CS2 could not play it "
                                                     "back, which can happen with demos from before a game update.")
        return " ".join(notes)
    return submit("start", "Getting your clips ready", task)


@app.post("/again")
def record_again():
    """Records these clips again with the game settings of now: those of their recordings that were made with others."""
    asked = set(request.get_json()["ids"])
    clips = [c for c in library() if c["id"] in asked and outdated(c)]
    if not clips:
        raise ValueError("These recordings are already as you want them")
    if csdm.cs2_running():
        raise ValueError("CS2 is running. Close it first, this would force-close your game.")

    def task(progress):
        notes, failed, done = [], 0, 0
        todo = [{**c, "cam": angle} for c in clips for angle in outdated(c)]
        for demo in dict.fromkeys(s["demo"] for s in todo):
            group, began = [s for s in todo if s["demo"] == demo], time.time()
            others = [s for s in todo[done:] if s["demo"] != demo]
            try:
                csdm.record(demo, csdm.steam_id(), group, whole(
                    progress, done, len(todo), csdm.record_seconds(others) + 20 + (COPY + LOOK) * len(todo)), again=True)
            except csdm.Blocked:
                raise
            except (RuntimeError, OSError) as error:
                traceback.print_exc()
                notes.append(str(error))
            done += len(group)
            failed += len({s["id"] for s in group if clip_file(s).stat().st_mtime < began})
        prepare_previews([c for c in library() if c["id"] in asked], progress)
        if failed:  # the old recording stays, and stays marked
            raise RuntimeError(" ".join([f"CS2 could not record {failed} {'clip' if failed == 1 else 'clips'} again. The old recordings are still there.", *notes]))
    return submit("again", "Recording clips again", task)


RENDER = 2.5  # seconds an export takes for each second of video, in each format (measured)


@app.post("/export")
def export():
    body = request.get_json()
    formats = body["formats"]
    if not formats or not set(formats) <= set(edit.FORMATS):
        raise ValueError("Pick vertical, landscape or both")

    def checked():
        best = choose(body)
        if best["problem"]:
            raise ValueError(best["problem"])
        for n, c in enumerate(best["clips"], 1):
            if why := why_broken(c):
                raise ValueError(f"Clip {n} cannot be shown. {why} Remove it or try again.")
        if to_record(best["clips"]):
            raise ValueError("Some of these clips are not recorded yet")
        return best
    checked()

    def task(progress):
        best = checked()
        takes = RENDER * best["seconds"] * len(formats)
        prepare_cameras(best["clips"], progress, takes)
        best = checked()  # again: these clips may have been published in the meantime, or their gun cam may be damaged
        line = best["line"]
        for shot, clip in zip(line["shots"], best["clips"]):
            shot.update(clip=footage(clip)[0], art=PREVIEW / clip["id"])
        name = f"{datetime.now():%Y-%m-%d %H.%M.%S} {best['style'] or look_name(body)}"
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:
            made = edit.render(line, find_song(best["song"]), best["preset"], formats, Path(tmp), Path(tmp) / name,
                               lambda text, shot, **how: progress(text, expect=takes, at={"clip": best["clips"][shot]["id"]}, **how))
            csdm.go_on()
            note = {"clips": list(dict.fromkeys(c["id"] for c in best["clips"])), "song": best["song"], "style": best["style"],
                    "seconds": line["seconds"], **({} if best["style"] else {"look": look_name(body)}), "made": recipe(best, body)}
            (OUT / f"{name}.json").write_text(json.dumps(note))
            for video in made:
                folders.bring(video, OUT / video.name)
    return submit("export", "Making your video", task)


def recipe(best, body):
    """How a video is made, for the library. With facts of its own about the song and clips: those can be removed later."""
    line, song = best["line"], find_song(best["song"])
    start = line["start"]
    return {
        "look": edit.LOOKS[best["style"]] if best["style"] else edit.check_look(body["look"]),
        "timing": best["preset"]["timing"], "minimum": best["minimum"],
        "song": {"name": (MUSIC / f"{song.stem}.name").read_text(), "start": start, "end": line["end"], "bpm": read_beats(song)["bpm"],
                 "drop": next((s["times"][1] for s in line["shots"] if s["drop"]), None)},  # its clip's first kill is on it
        "shots": [{"id": c["id"], "replay": bool(s["parent"]) and not s.get("part"), "part": s.get("part"), "at": max(s["times"][0] - start, 0), "seconds": s["times"][-1] - s["times"][0],
                   "source": [s["source"][0], s["source"][-1]], "transition": edit.kind_of(s["transition"]) if s["transition"] else None,
                   "camera": s["camera"], "drop": s["drop"], "emphasis": s["emphasis"], "kills": len(c["kills"]),
                   **{k: c[k] for k in ("demo", "map", "date", "round", "weapons", "tags")}} for s, c in zip(line["shots"], best["clips"])
                  if not (s.get("part") and not s["camera"])]}  # the montage is in the look, not a line for each kill


def look_name(body):
    """A look of the person's own by its name, as a video's file name can hold it."""
    name = (body.get("look") or {}).get("name") if isinstance(body.get("look"), dict) else None
    return " ".join(re.sub(r"[^\w ()&'+-]", "", str(name or "")).split())[:40] or "Your own preset"


def find_video(name):
    return next((v for v in videos() if v["name"] == name), None) or abort(404)


@app.post("/videos/<name>/published")
def set_published(name):
    find_video(name)
    note = OUT / f"{name}.json"
    if not note.exists():
        raise ValueError("This video was made before the app kept track of clips")
    published = request.get_json()["published"] is True
    changed = OUT / f"{name}.json.copy"
    changed.write_text(json.dumps({**json.loads(note.read_text()), "published": published}))
    changed.replace(note)
    return jsonify(ok=True)


@app.delete("/videos/<name>")
def delete_video(name):
    """Deletes the files and puts the clips back in store."""
    for f in find_video(name)["files"]:
        (OUT / f).unlink()
        (THUMBS / f"{Path(f).stem}.jpg").unlink(missing_ok=True)
    (OUT / f"{name}.json").unlink(missing_ok=True)
    return jsonify(ok=True)


@app.post("/shrink")
def shrink():
    body = request.get_json()
    source, size = OUT / body["file"], body["size"]
    if source not in {f for kind in edit.FORMATS for f in OUT.glob(f"*-{kind}.mp4")}:
        abort(404)
    if size not in SIZES:
        raise ValueError("Unknown file size")
    target = OUT / f"{source.stem}-{size}MB.mp4"

    def task(progress):
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=DATA) as tmp:
                folders.bring(edit.shrink(source, size, Path(tmp), progress), target)
    return submit("shrink", f"Making the {size} MB version", task, file=target.name)


class Requests(WSGIRequestHandler):
    """Logs only the requests that fail: the shell's log is small, and the others push the errors out of it."""
    def log_request(self, code="-", size="-"):
        if not str(int(code) if code != "-" else code).startswith(("2", "3")):
            super().log_request(code, size)


if __name__ == "__main__":
    for folder in ("analysis", "preview", "thumbs"):
        (DATA / folder).mkdir(parents=True, exist_ok=True)
    lock = csdm.lock_data()
    folders.prepare()
    for leftover in [*DATA.glob("tmp*"), *folders.leftovers(), *(DATA / "models").glob("*.part")]:
        shutil.rmtree(leftover) if leftover.is_dir() else leftover.unlink()

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=Requests)
    PORT = server.server_port
    print(json.dumps({"ready": True, "port": PORT, "token": TOKEN}), flush=True)

    def lifeline():
        for _ in sys.stdin:  # shortcut: lines are ignored until the shell has something to send (the account token)
            pass
        os.kill(os.getpid(), signal.SIGTERM)  # stdin closed: the shell is gone, even if it was killed
    threading.Thread(target=lifeline, daemon=True).start()
    threading.Thread(target=watch_cs2, daemon=True).start()
    thread = threading.Thread(target=worker)
    thread.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        with turn:
            stopping.set()
            csdm.cancelled.set()
        if any(j["state"] == "running" for j in jobs):
            print("Stopping the current job, and putting your CS2 settings back...")
        while not work.empty():
            work.get_nowait()
        work.put(None)
        thread.join()
