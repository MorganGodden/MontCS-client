"""A stand-in for the engine (app.py), for the axe check: serves the built page and answers like the engine, in one
of a few states (scenarios) that the check switches between with POST /scenario. No CS2, Steam, server or GPU.

Run: python ui/a11y/engine.py ui/.output/public 8765
"""
import io
import json
import math
import struct
import sys
import wave
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(sys.argv[1])
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
PLANS = json.loads((Path(__file__).parents[2] / "testdata/plans.json").read_text())
EXAMPLES = Path(__file__).parents[2] / "examples"  # the real ones: they come with the app

MAPS = ["de_dust2", "de_mirage", "de_inferno", "de_ancient", "de_nuke", "de_anubis"]
WEAPONS = ["AK-47", "M4A1-S", "AWP", "Desert Eagle", "Galil AR", "USP-S"]
KINDS = ["cut", "burn", "dissolve", "gun", "cut", "portal", "white", "cut"]
SHOTS = []
for i, s in enumerate(PLANS["preview"][0]["shots"][:8]):
    kind = KINDS[i]
    SHOTS.append({"id": f"c{i}", "times": s["times"], "source": s["source"], "length": s["length"], "drop": i == 1,
                  "transition": None if kind in ("cut", "dissolve", "white") else [kind, 24], "camera": None, "parent": None,
                  "curve": [0, 0], "steps": [[0, 0]] * 4 if kind in ("burn", "gun", "portal") else None, "radar": None,
                  "video": f"c{i}", "kind": kind, "fits": ["cut", "dissolve", "white", "slide"] + ([kind] if kind not in ("cut", "dissolve", "white") else []),
                  "emphasis": i == 3, "hold": 0, "unrecorded": False, "failed": "", "outdated": i in (1, 3)})
def clips(ready=True, used=()):
    out = [{"id": f"c{i}", "demo": "m1", "map": MAPS[i % 6], "date": "2026-12-10", "round": 3 + i * 2, "kills": 2 + i % 3,
            "weapons": [WEAPONS[i % 6]], "tags": ["2x headshot"] if i == 3 else ["headshot"] if i % 2 else [], "score": 10 - i, "used": f"c{i}" in used, "file": f"c{i}.mp4",
            "reused": False, "seconds": 8, "captured": True, "never": False, "recorded": True, "made": 1797000000, "outdated": i in (1, 3), "ready": ready, "failed": False} for i in range(len(SHOTS))]
    out += [{"id": f"s{i}", "demo": "m1", "map": MAPS[(i + 2) % 6], "date": "2026-12-10", "round": 20 + i, "kills": 1 if i == 0 else 3,
             "weapons": ["AWP" if i == 0 else "AK-47"], "tags": ["wallbang"] if i == 0 else ["2x headshot"], "score": 4 - i,
             "used": i == 2, "file": f"s{i}.mp4", "reused": i == 1, "seconds": 6, "captured": False, "never": i == 1, "recorded": i != 1, "made": 1797000000, "outdated": False, "ready": False, "failed": False} for i in range(3)]
    return out
REST = {"moves": ["portal", "dive", "radar", "flick", "gun", "burn"], "scope": True, "killfeed": True, "others": True, "clans": True, "zoom_headshot": 1.5, "shake_headshot": 1.5, "headshot": 1.2, "base": 0.3, "intro": "none", "outro": "none"}  # of every preset
GAME = {"graphics": "mine", "gun": "mine", "dof": "off"}  # DEFAULT in game.py
BASE = {
    "matches": [{"id": "m1", "map": "de_dust2", "date": "2026-12-10", "mode": "premier", "score": [13, 9], "seconds": 1900, "code": "CSGO-aaaaa"}], "songs": [{"id": "s1", "name": "Night Drive", "file": "s1.wav", "uses": 2},
                                                                             {"id": "s2", "name": "Low Light (Official Video)", "file": "s2.wav", "uses": 0}],
    "videos": [{"name": "2026-12-09 21.14.05 velocity", "song": "s1", "seconds": 64, "published": False, "clips": ["c0", "gone_1_2"],
                "files": {"2026-12-09 21.14.05 velocity-vertical.mp4": 61_000_000}},
               {"name": "2026-12-08 20.00 cinematic", "published": False, "clips": [], "files": {"2026-12-08 20.00 cinematic-landscape.mp4": 90_000_000}}],
    "capture": dict.fromkeys(("2k", "3k", "4k", "5k", "smoke", "wallbang"), "all") | {"2k": "headshots"},
    "game": GAME,
    "folders": [{"kind": k, "path": f"/home/you/.local/share/app.montcs.desktop/library/{k}", "picked": False, "missing": False} for k in ("demos", "clips", "out", "music")],
    "jobs": [], "sizes": [10, 25, 50], "links": True, "licensed": True, "steam": "", "minimum": 61, "maximum": 90, "lengths": [30, 45, 61, 90, 120, 180],
    "effects": {"speed": "Speed changes", "shutter": "Motion blur", "zoom": "Zoom on kills", "shake": "Shake on kills", "flash": "White flashes",
                "scope": "Scope on kills", "transitions": "Transitions", "color": "Colour grade", "glow": "Glow", "shine": "Shine", "clarity": "Clarity", "vignette": "Dark corners", "sharpen": "Sharpening", "shots": "Gunshot sounds", "killfeed": "Killfeed on vertical", "guncam": "Gun cam on the drop"},
    "moves": {"portal": "Victim portal", "dive": "Target dive", "gun": "Gun stays", "burn": "Muzzle burn"},
    "ordinary": {"cut": "Hard cut", "dissolve": "Dissolve", "white": "White flash", "slide": "Slide"},
    "shapes": {"pov": "First person", "whole": "Gun cam"}, "angles": {"rifle": "Behind the gun", "face": "Facing the player"},
    "styles": {"velocity": ["speed", "shutter", "zoom", "shake", "flash", "scope", "transitions", "color", "shots"], "cinematic": ["speed", "shutter", "scope", "transitions", "color", "vignette"]},
    # edit.py's LOOKS and TIMINGS
    "looks": {"velocity": {"name": "Velocity", "speed": "snap", "zoom": 0.09, "shake": 9, "flash": 0.22, "cuts": ["slide", "white", "blur", "rise"],
                           "drop": "white", "uses": 2, "guncam": "switch", "contrast": 1.08, "saturation": 1.25, "gamma": 1.06, "tone": 0, "fade": 0, "glow": 0, "shine": 0, "clarity": 0, "blur": 0.7,
                           "sharpen": 0.5, "corners": 4 / 7, "shots": 0.55, **REST},
              "cinematic": {"name": "Cinematic", "speed": "glide", "zoom": 0.035, "shake": 0, "flash": 0, "cuts": ["cut", "dissolve"], "drop": "cut",
                            "uses": 1, "guncam": "replay", "contrast": 1.05, "saturation": 0.88, "gamma": 1.0, "tone": 1, "fade": 0, "glow": 0, "shine": 0, "clarity": 0, "blur": 0.5, "sharpen": 0.3,
                            "corners": 2 / 3, "shots": 0.4, **REST}},
    "timings": {"snap": {"speed": 1.2, "min": 0.5, "max": 2.2, "kill": 0.5, "hold": 0.07, "ease": 0.16, "cruise": 1.0, "burst": 4.5, "at": 0.42, "lead": 2, "lead_speed": 1.4},
                "glide": {"speed": 1.05, "min": 0.6, "max": 1.6, "kill": 0.65, "hold": 0.05, "ease": 0.45, "cruise": 1.05, "burst": 2.0, "at": 0.45, "lead": 3, "lead_speed": 1.05},
                "impact": {"speed": 0.9, "min": 0.5, "max": 1.6, "kill": 0.5, "hold": 0.22, "ease": 0.09, "cruise": 1.0, "burst": 3.0, "at": 0.5, "lead": 3, "lead_speed": 1.0},
                "rush": {"speed": 1.6, "min": 0.5, "max": 3.0, "kill": 0.5, "hold": 0.04, "ease": 0.12, "cruise": 1.15, "burst": 6.0, "at": 0.35, "lead": 2, "lead_speed": 1.7}},
}
FACTS = {"file": "a-recording.mp4", "size": 61_000_000, "made": 1797000000, "width": 1920, "height": 1080, "fps": 120, "video": "h264", "audio": "aac",
         "seconds": 8, "rate": 61_000_000}
def clip_details(i):
    """What the library says about a clip: c1 and c3 have other game settings than the ones of now, s1 is not recorded, c0 has a gun cam, c1 a recording that cannot be read."""
    gun = [{"shape": s, "angle": "rifle", **FACTS, "file": f"{i}_{s}.mp4"} for s in ("whole", "switch")] if i == "c0" else []
    first = {"shape": "pov", "angle": None, **(FACTS if i != "c1" else {"file": "c1.mp4", "size": 9, "made": 1797000000, "failed": "The file is there, but MontCS could not read it."})}
    for r in (first, *gun):
        r.update(game=GAME | ({"graphics": "max", "dof": "soft"} if i in ("c1", "c3") else {}), outdated=i in ("c1", "c3"))
    return {"demo": "match730_1.dem", "start": 6400, "end": 6912, "tick": 64, "kills": [2.9, 4.2], "recordings": [] if i == "s1" else [first, *gun],
            "failed": [{"angle": None, "why": "CS2 could not play it back."}] if i == "s1" else []}
def video_details(name):
    """How a finished video was made; the cinematic one is from before MontCS kept that."""
    made = {"look": BASE["looks"]["velocity"], "timing": "snap", "off": ["shake"], "minimum": 61, "song": {"name": "Night Drive", "start": 40, "end": 104, "bpm": 124, "drop": 60},
            "shots": [{"id": i, "replay": False, "at": n * 8, "seconds": 8, "source": [0.5, 7], "transition": "white" if n else None, "camera": {"shape": "whole", "angle": "rifle"} if n else None,
                       "drop": n == 1, "emphasis": n == 1, "kills": 2, "demo": d, "map": "de_nuke", "date": "2026-12-10", "round": 3, "weapons": ["AK-47"], "tags": []}
                      for n, (i, d) in enumerate((("c0", "m1"), ("gone_1_2", "gone")))]}
    return {"files": [FACTS], "made": made if "velocity" in name else None}
PICTURE = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9"><rect width="16" height="9" fill="#4a3b2c"/></svg>'

start, end = SHOTS[0]["times"][0], SHOTS[-1]["times"][-1]
DRAFT = {"song": "s1", "style": "velocity", "seconds": round(end - start, 2), "minimum": 61, "maximum": 90, "problem": "", "shots": SHOTS,
         "spare": ["s0", "s1"], "missing": 0, "record_seconds": 0, "hold": ["gun", "portal", "burn"],
         "preset": {"timing": "snap", "shots": 0, "zoom_headshot": 1.5, "shake_headshot": 1.5, "headshot": 1.2, "base": 0, "zoom": 0, "shake": 0, "flash": 0, "color": "", "vignette": "", "killfeed": True}}
def job(kind, label, text, **more):  # as job_view in app.py gives one
    return {"id": 7, "kind": kind, "label": label, "state": "running", "text": text, "at": None, "fraction": 0.42, "left": 190,
            "blocks": kind in ("start", "again", "export", "move"), "stops": kind not in ("preview", "camera"), "cancelling": False, **more}
RECORDING = job("start", "Getting your clips ready", "Recording in CS2", at={"clip": "c3", "number": 3, "count": 7, "cam": False})
SONG_JOB = job("music", "Adding your song", "Finding the beat", fraction=0.68, left=10)
SCENARIOS = {
    "first-run": dict(BASE, songs=[], matches=[], videos=[], clips=[]),
    "matches": dict(BASE, matches=[], videos=[], clips=[]),
    "recording": dict(BASE, clips=clips(ready=False), jobs=[RECORDING]),
    "cancelling": dict(BASE, clips=clips(ready=False), jobs=[RECORDING | {"cancelling": True}]),
    "fetching": dict(BASE, clips=clips(), jobs=[RECORDING | {"at": None, "text": "Reading match 2 of 5", "fraction": None, "left": None}]),
    "exporting": dict(BASE, clips=clips(), jobs=[job("export", "Making your video", "Adding effects: 9 of 12 clips are done", at={"clip": "c4"}, left=40)]),
    "song": dict(BASE, clips=clips(), jobs=[SONG_JOB]),
    "waiting": dict(BASE, clips=clips(), jobs=[SONG_JOB, RECORDING | {"id": 8, "state": "waiting", "text": "", "at": None, "fraction": None, "left": None}]),
    "first-song": dict(BASE, songs=[], matches=[], videos=[], clips=[], jobs=[SONG_JOB]),
    "preparing": dict(BASE, clips=clips(ready=False), jobs=[job("preview", "Preparing the preview", "Making small copies of your clips")]),
    "short": dict(BASE, clips=clips()),
    "ready": dict(BASE, clips=clips()),
    "unrecorded": dict(BASE, clips=[c | {"recorded": c["id"] != "c2", "ready": c["id"] != "c2"} if c["id"][0] == "c" else c for c in clips()]),
    "failed": dict(BASE, clips=clips()),
    "bookends": dict(BASE, clips=clips()),
    "folders": dict(BASE, songs=[], clips=[], folders=[{"kind": "demos", "path": "/mnt/games/demos", "picked": True, "missing": False}, {"kind": "clips", "path": "/mnt/games/clips", "picked": True, "missing": True}, *BASE["folders"][2:]],
                    jobs=[{"id": 5, "kind": "move", "folder": "out", "label": "Moving your exports", "state": "failed", "text": "That folder has other files with the same names.", "fraction": None}]),
    "steam": dict(BASE, songs=[], clips=[], matches=[], steam="Install Steam and sign in to it, then MontCS goes on by itself. It does not work with the Flatpak or Snap version of Steam."),
    "signed-out": dict(BASE, licensed=False, clips=[]),
}
scenario = "ready"
LOOKS = {"looks": {}, "default": None, "kept": False}  # the person's own presets, kept until the scenario changes

SONG = {"beats": [i * 0.5 for i in range(400)], "bars": list(range(0, 400, 4)), "duration": 200, "drop": 120,
        "peaks": [abs(math.sin(i / 7)) * 0.8 + 0.1 for i in range(1000)]}
def wav():
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h", int(2000 * math.sin(i / 8))) for i in range(8000 * 30)))
    return out.getvalue()
WAV = wav()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def log_message(self, *a):
        pass

    def answer(self, body, kind="application/json", status=200):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/state":
            return self.answer(SCENARIOS[scenario])
        if path == "/license":
            return self.answer({"licensed": SCENARIOS[scenario]["licensed"], "why": ""})
        if path == "/looks":
            return self.answer(LOOKS)
        if path.startswith("/song/"):
            return self.answer(SONG)
        if path.startswith("/clips/"):
            return self.answer(clip_details(path.rsplit("/", 1)[-1]))
        if path.startswith("/videos/"):
            return self.answer(video_details(path))
        if path.startswith("/thumb/"):
            return self.answer(PICTURE, "image/svg+xml") if "c2" not in path else self.answer({"error": "not here"}, status=404)
        if path.startswith("/files/music/"):
            return self.answer(WAV, "audio/wav")
        if path.startswith("/files/examples/") and (example := EXAMPLES / Path(path).name).is_file():
            return self.answer(example.read_bytes(), self.guess_type(example.name))
        if path.startswith("/files/"):
            return self.answer({"error": "not here"}, status=404)
        if "." not in path.rsplit("/", 1)[-1]:  # the page is one file: every route is index.html
            self.path = "/index.html"
        return super().do_GET()

    def do_PUT(self):
        global LOOKS
        n = int(self.headers.get("Content-Length") or 0)
        if self.path.split("?")[0] == "/looks":
            LOOKS = {**json.loads(self.rfile.read(n) or b"{}"), "kept": True}
            return self.answer(LOOKS)
        return self.answer({"error": "not here"}, status=404)

    def do_POST(self):
        global scenario, LOOKS
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        path = self.path.split("?")[0]
        if path == "/scenario":
            scenario = body["name"]
            LOOKS = {"looks": {}, "default": None, "kept": False}
            return self.answer({"ok": True})
        if path.startswith("/jobs/"):
            scenario = {"recording": "cancelling", "waiting": "song"}.get(scenario, "ready")
            return self.answer({"ok": True})
        if path == "/draft":
            s = SCENARIOS[scenario]
            if not s["songs"]:
                return self.answer({"error": "Add a song first"}, status=400)
            if not s["clips"]:
                return self.answer({"error": "You have no unused clips."}, status=400)
            want = body.get("seconds") or 61
            draft = dict(DRAFT, minimum=want, maximum=round(want * 90 / 61), style=None if body.get("look") else body.get("style") or "velocity")
            if scenario == "short":
                draft["problem"] = f"You are {round(want - draft['seconds'])} seconds of clips short of a one-minute video."
            if scenario == "unrecorded":  # the first clip's gun cam, and the third clip altogether
                draft["shots"] = [s | ({"camera": {"shape": "whole", "angle": "rifle"}} if i == 0 else {}) | ({"unrecorded": True, "video": None, "outdated": False} if i in (0, 2) else {})
                                  for i, s in enumerate(SHOTS)]
                draft.update(missing=2, record_seconds=110)
            if scenario == "failed":
                draft["shots"] = [SHOTS[0] | {"camera": {"shape": "whole", "angle": "rifle"}, "video": None, "failed": "CS2 could not record its gun cam."}, *SHOTS[1:]]
            if scenario == "bookends":  # the montage before the video, and an outro that is not recorded yet
                part = lambda s, name, kind, a, b, **more: {**s, "id": f"{s['id']}~{name}", "parent": s["id"], "part": kind, "drop": False, "times": [a, (a + b) / 2, b], "camera": None, **more}
                draft["shots"] = [*(part(s, "flash", "intro", start - 2 + i * 0.25, start - 1.75 + i * 0.25) for i, s in enumerate(SHOTS[:3])),
                                  part(SHOTS[3], "flash", "intro", start - 1.25, start, black=start - 1), *SHOTS,
                                  part(SHOTS[-1], "outro", "outro", end, end + 4, camera={"shape": "whole", "angle": "away"}, video=None, unrecorded=True)]
            return self.answer(draft)
        return self.answer({"ok": True})


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
