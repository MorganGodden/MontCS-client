"""Run: python test_edit.py"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http import HTTPStatus
from pathlib import Path

import numpy as np

import csdm
import edit
import encoder
import moves

ME, MATE, FOE = "1", "2", "3"
# Plans the server's planner made (captured before it moved there): what rendering and the preview are tested with.
PLANS = json.loads((Path(__file__).parent / "testdata/plans.json").read_text())


def kill(tick, rnd=1, killer=ME, victim=FOE, sides=(2, 3), **extra):
    flags = dict.fromkeys(["isKillerControllingBot", "isHeadshot", "isNoScope", "isThroughSmoke", "isKillerAirborne",
                           "isKillerBlinded", "penetratedObjects"], 0)
    return {"tick": tick, "roundNumber": rnd, "killerSteamId": killer, "victimSteamId": victim,
            "killerSide": sides[0], "victimSide": sides[1], "weaponName": "AK-47", **flags, **extra}


def clip(i, ticks, end=None):
    return {"id": str(i), "score": i, "order": i, "start": ticks[0] - 192, "end": end or ticks[-1] + 128, "kills": ticks}


def test_clips():
    clips = csdm.find_clips({"clutches": [], "kills": [
        kill(1000), kill(1100), kill(1100 + 7 * 64),                 # the third is far away, so it is a single
        kill(5000, 2, victim=MATE, sides=(2, 2)), kill(5050, 2),     # a team kill does not make it a double
        kill(6000, 3, isKillerControllingBot=1), kill(6050, 3),      # nor does a bot takeover
        kill(7000, 4, isHeadshot=1, isNoScope=1),                    # single, however fancy
        kill(8000, 5, isThroughSmoke=1), kill(9000, 6, penetratedObjects=1),
        kill(9500, 7), kill(9550, 7), kill(9580, 7, killer=FOE, victim=ME)]}, ME)  # dies right after
    assert [(c["round"], len(c["kills"])) for c in clips] == [(1, 2), (5, 1), (6, 1), (7, 2)]
    assert clips[-1]["end"] == 9598 and clips[0]["victims"] == [FOE, FOE]
    assert [len(b) for b in csdm.batches([{"start": i, "end": i + 640} for i in range(5)], 25)] == [2, 2, 1]


def test_captured():
    found = csdm.find_clips({"clutches": [], "kills": [
        kill(1000, isHeadshot=1), kill(1050, isHeadshot=1), kill(2000, 2, isHeadshot=1), kill(2050, 2),
        kill(3000, 3, isThroughSmoke=1), kill(4000, 4, isHeadshot=1, penetratedObjects=1), kill(5000, 5), kill(5050, 5, penetratedObjects=1),
        *(kill(6000 + 50 * i, 6, isHeadshot=1) for i in range(6))]}, ME)
    rounds = lambda **wanted: [c["round"] for c in found if csdm.captured(c, {k.strip("_"): how for k, how in wanted.items()})]
    assert rounds(**dict.fromkeys(csdm.CAPTURE_KINDS, "all")) == [1, 2, 3, 4, 5, 6]
    assert rounds(_2k="all") == [1, 2, 5] and rounds(_2k="headshots") == [1] and rounds(_2k="off") == []
    assert rounds(smoke="all") == [3] and rounds(smoke="headshots") == []
    assert rounds(wallbang="all") == [4, 5] and rounds(wallbang="headshots") == [4]  # also with more kills around it
    assert rounds(_5k="headshots") == [6]  # six count as five


def test_speeds():
    """Between kills: slow on both, real time around them, and the dead time skipped in one short burst."""
    for name in edit.TIMINGS:
        preset = edit.preset_without("velocity", timing=name)
        shot = {"times": [0, 1, 4, 5], "source": [1, 2, 2 + 3 * 1.3, 8], "length": 9}
        t = np.arange(1, 4, 1 / 240)
        speed = np.diff(edit.remap(shot, preset, t)) * 240
        assert np.allclose(speed[[0, -1]], preset["kill"], atol=0.02)
        fast = np.flatnonzero(speed > preset["cruise"] + 0.05)
        assert (np.diff(fast) == 1).all(), "more than one burst"
        assert speed.max() <= preset["burst"] + 0.01
        # too little footage: only the part between the kills gets slower, until there is not even enough for that
        for average in (0.75, 0.3):
            shot["source"] = [1, 2, 2 + 3 * average, 8]
            speed = np.diff(edit.remap(shot, preset, t)) * 240
            assert speed.max() <= preset["cruise"] + 0.01 and np.isclose(speed[0], min(preset["kill"], average), atol=0.02)
        # a transition never runs out of footage
        assert edit.remap({**shot, "source": [0.1, 2, 5, 8.9]}, preset, np.array([-0.2, 5.2])).round(6).tolist()[0] >= 0
        assert edit.remap({**shot, "source": [0.1, 2, 5, 8.9]}, preset, np.array([5.2]))[0] <= 9 + 1e-6


def test_blend():
    """Every transition starts as the old picture and ends as the new one."""
    rng = np.random.default_rng(4)
    raw = [np.repeat(rng.integers(40, 200, (edit.H * 3 // 2 // 20, edit.W // 20), np.uint8), 20, 0).repeat(20, 1).ravel() for _ in "ab"]
    a, b = map(edit.full_colour, raw)
    assert np.abs(edit.put_back(a).astype(int) - raw[0]).mean() < 1
    mask = np.zeros((edit.H, edit.W), np.uint8)
    mask[470:530, 870:930] = 255
    for kind in moves.MOVES:
        n, steps = 40, PLANS["blend"][kind]  # as the server works them out (frames()) for two clips
        picture = moves.art(kind, "", "de_dust2") if kind == "radar" else mask
        for k, want in ((0, a), (n - 1, b)):
            got = moves.blend(kind, steps, k, a, b, picture)
            other, middle = b if want is a else a, np.s_[300:780, 720:1200]
            away = lambda image: np.abs(got[middle].astype(int) - image[middle]).mean()
            assert got.shape == a.shape and away(want) < 0.6 * away(other), (kind, k)
        # held on the kill first: the old picture as it is, then the same move
        held = steps[:1] * 12 + steps
        assert all(moves.blend(kind, held, k, a, b, picture, hold=12) is a for k in range(12))
        for k in (0, n // 2, n - 1):
            assert np.array_equal(moves.blend(kind, held, 12 + k, a, b, picture, hold=12), moves.blend(kind, steps, k, a, b, picture)), (kind, k)


def test_callout():
    """Big kill messages: they pop in at each kill; on vertical they fade out, on landscape they stay."""
    shot = {"times": [0, 1, 1.5, 5], "emphasis": True}
    shown = lambda t: edit.callout(shot, t, True)
    assert shown(0.9) == (0, 1) and edit.callout({**shot, "emphasis": False}, 1.2, True) == (0, 1)
    assert edit.callout(shot, 0.5, False) == (1, 1) and edit.callout({**shot, "emphasis": False}, 0.5, False) == (0, 1)
    assert edit.callout(shot, 1, False)[0] == 1 and edit.callout(shot, 4.9, False) == (1, 1)
    assert shown(1)[0] == 0 and np.isclose(shown(1)[1], 1.35) and shown(1.3) == (1, 1)
    assert shown(1.55)[1] > 1.2 and shown(1.5 + edit.CALLOUT - 0.2)[0] < 1 and shown(1.5 + edit.CALLOUT)[0] == 0
    # the preview's numbers are the same
    t = np.arange(0, 4, 0.01).tolist()
    script = (f"import {{callout}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};"
              f"console.log(JSON.stringify({json.dumps(t)}.flatMap(t => [true, false].map(v => callout({json.dumps(shot)}, t, v)))))")
    got = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert np.allclose(got, [edit.callout(shot, x, v) for x in t for v in (True, False)])


def feed_shot(**more):
    """A clip with a kill of the player's at 1 s between two of others, and a second one, long, at 3 s."""
    row = lambda at, own, width: {"from": at, "to": at + (8.2 if own else 5.7), "own": own, "width": width}
    return {"times": [0, 1, 3, 12], "source": [0, 1, 3, 12], "length": 12, "emphasis": False, "baked": False,
            "feed": [row(0.5, False, 300), row(1, True, 250), row(1.5, False, 320), row(3, True, 700)], **more}


def test_feed_rows():
    """Which killfeed rows show, where and how large, and the page's the same."""
    shot, big = feed_shot(), feed_shot(emphasis=True)
    shown = lambda *a: [i for i, *_ in edit.feed_rows(*a)]
    assert [shown(shot, t, t, False) for t in (0.2, 0.6, 2, 3.5)] == [[], [0], [0, 1, 2], [0, 1, 2, 3]]
    assert shown(shot, 3.5, 3.5, True) == [0, 1, 2, 3] and not edit.feed_rows(shot, 3.5, 3.5, True, False)
    assert all(shown(shot, 3.5, 3.5, v, True, False) == [1, 3] for v in (True, False))  # without other people's kills
    assert shown(big, 0.6, 0.6, False) == [0] and shown(big, 2, 2, False) == [1]  # the big one takes over at the first kill
    assert shown(big, 2, 2, True) == [1] and not shown(big, 2.8, 2.8, True) and shown(big, 2, 2, True, False) == [1]
    baked = {**shot, "baked": True}
    assert not shown(baked, 2, 2, False) and shown(baked, 2, 2, True) == [0, 1, 2] and shown({**big, "baked": True}, 2, 2, False) == [1]
    for vertical, kind, wide in ((True, "vertical", 1080), (False, "landscape", 1920)):
        for t in np.arange(0, 11.5, 0.05):
            top, height = edit.feed_box(True, vertical)
            for shot_, (top, height) in ((shot, edit.feed_box(False, vertical)), (big, edit.feed_box(True, vertical))):
                rows = edit.feed_rows(shot_, t, t, vertical)
                if shot_ is big and rows and not shot_["feed"][rows[0][0]]["own"]:
                    top, height = edit.feed_box(False, vertical)
                for (i, x, y, size, alpha), after in zip(rows, rows[1:] + [None]):
                    assert 0 <= x and x + shot_["feed"][i]["width"] * size <= wide and 0 < alpha <= 1, (kind, t)
                    assert top <= y and y + edit.killfeed.HEIGHT * size <= top + height, (kind, t, y)
                    assert after is None or alpha < 1 or after[2] >= y + edit.killfeed.HEIGHT * size  # none over another
    times = [round(t, 3) for t in np.arange(0, 11.5, 0.07)]
    shots = [feed_shot(emphasis=e, baked=b) for e in (False, True) for b in (False, True)]
    script = (f"import {{feedRows, feedBottom}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};"
              f"const shots = {json.dumps(shots)}, times = {json.dumps(times)};"
              "console.log(JSON.stringify(shots.flatMap(s => [true, false].flatMap(v => times.map(t => [feedRows(s, t, t, v), feedRows(s, t, t, v, false), feedRows(s, t, t, v, true, false), feedBottom(s, t, v)])))))")
    got = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    want = [(edit.feed_rows(s, t, t, v), edit.feed_rows(s, t, t, v, False), edit.feed_rows(s, t, t, v, True, False), edit.feed_bottom(s, t, v)) for s in shots for v in (True, False) for t in times]
    for (*a, bottom), (*b, low) in zip(got, want, strict=True):
        assert bottom == low and all(len(x) == len(y) and np.allclose(x or 0, y or 0) for x, y in zip(a, b))


def test_hide_feed():
    """What a recording's own killfeed is hidden behind: all of its rows go, while they have to, and nothing around them."""
    bottoms = lambda shot, vertical: [edit.feed_bottom(shot, t, vertical) for t in (0.2, 0.6, 2, 3.5)]
    assert bottoms(feed_shot(baked=True, emphasis=True), False) == [0, 0, 288, 322]  # from the first kill on
    assert bottoms(feed_shot(baked=True), False) == [0] * 4 and bottoms(feed_shot(emphasis=True), False) == [0] * 4
    assert bottoms(feed_shot(baked=True), True) == [0, 0, 0, 322]  # once a row reaches into the vertical crop
    raw = np.full(edit.W * edit.H * 3 // 2, 90, np.uint8)
    luma = raw[:edit.W * edit.H].reshape(edit.H, edit.W)
    luma[184:216, 1090:1642] = luma[218:250, 1200:1642] = 20
    assert edit.hide_feed(raw, 0) is raw and (edit.hide_feed(raw, 254) == 90).all()
    luma[:170] = luma[260:] = np.arange(edit.W) % 200
    changed = np.argwhere(edit.hide_feed(raw, 254)[:edit.W * edit.H].reshape(edit.H, edit.W) != luma)
    assert changed[:, 0].min() >= 176 and changed[:, 0].max() < 254 and changed[:, 1].min() >= 1006 and changed[:, 1].max() < 1670


def test_open_steam():
    """A closed Steam is opened once and waited for; one that does not sign in is said."""
    names = ("steam_running", "STEAM", "subprocess", "time")
    keep, opened, clock = {n: getattr(csdm, n) for n in names}, [], [0]
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "logs/connection_log.txt"
        log.parent.mkdir()
        log.write_text("[Logged On, 4, 3] last time\n")
        signs_in = True

        class Clock:
            monotonic = staticmethod(lambda: clock[0])

            @staticmethod
            def sleep(seconds):
                clock[0] += seconds
                if signs_in and clock[0] == 5:
                    log.write_text(log.read_text() + "[Logged On, 4, 3] now\n")

        class Processes:
            DEVNULL = None
            Popen = staticmethod(lambda args, **_: opened.append(args))
        try:
            csdm.STEAM, csdm.subprocess, csdm.time = Path(tmp), Processes, Clock
            csdm.steam_running = lambda: True
            csdm.open_steam()
            assert not opened
            csdm.steam_running = lambda: bool(opened) and clock[0] >= 3
            csdm.open_steam()
            assert opened == [["steam", "-silent"]] and clock[0] == 5  # not on what the log had from last time
            signs_in = False
            opened.clear()
            try:
                csdm.open_steam(wait=10)
                raise AssertionError("nobody was told")
            except csdm.Blocked:
                pass
        finally:
            for n, value in keep.items():
                setattr(csdm, n, value)


def test_clans():
    """A demo's clan tags are read once and kept; when they cannot be, that is said, and nothing is kept."""
    keep = csdm.DATA, csdm.CLANS
    with tempfile.TemporaryDirectory() as tmp:
        csdm.DATA, csdm.CLANS = Path(tmp), Path(tmp) / "reader"
        (csdm.DATA / "demos").mkdir()
        try:
            try:
                csdm.clans("d")
                raise AssertionError("nobody was told")
            except RuntimeError as error:
                assert "Switch Clan tags off" in str(error)
            csdm.CLANS.write_text("#!/bin/sh\nprintf '1\\t｢VT｣\\n2\\ta b\\n'\n")
            csdm.CLANS.chmod(0o755)
            assert csdm.clans("d") == {"1": "｢VT｣", "2": "a b"}
            csdm.CLANS.unlink()
            assert csdm.clans("d")["1"] == "｢VT｣"
        finally:
            csdm.DATA, csdm.CLANS = keep


def test_killfeed():
    """The rows are drawn from the demo, kept, and land in the finished video where feed_rows() says, in both formats."""
    icons, name, square = edit.killfeed.icon, edit.killfeed._fonts, edit.killfeed.Image.new("RGBA", (96, 96), "white")
    here = edit.killfeed.ImageFont.truetype(Path(__file__).parent / "fonts/ChakraPetch-Bold.ttf", 60)
    asked, frames = [], edit.source_frames
    names = {"killerName": "Me", "victimName": "A very long name that never ends", "assisterName": ""}
    kills = [kill(1000, **names), kill(1010, killer=MATE, **names), kill(1100, isHeadshot=1, isThroughSmoke=1, **names)]
    found = csdm.find_clips({"clutches": [], "kills": [kill(700, killer=MATE), *kills, kill(4000, killer=MATE)]}, ME)
    assert [k["tick"] for k in found[0]["feed"]] == [1000, 1010, 1100]  # not those from just before and after the recording
    try:
        edit.killfeed.icon = lambda path: asked.append(path) or square  # without CS2
        edit.killfeed._fonts = lambda: [here]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "c"
            rows = edit.killfeed.prepare(found[0], ME, out)
            assert asked == ["icons/equipment/ak47"] * 2 + ["icons/equipment/ak47", "hud/deathnotice/smoke_kill", "hud/deathnotice/icon_headshot"]
            assert [r["own"] for r in rows] == [True, False, True] and rows[2]["width"] > rows[0]["width"] == rows[1]["width"]
            assert np.isclose(rows[0]["from"], csdm.seconds(found[0], 1000)) and rows[0]["to"] - rows[0]["from"] > rows[1]["to"] - rows[1]["from"]
            assert edit.killfeed.prepare(found[0], ME, out) == rows and len(asked) == 5  # kept
            tagged = edit.killfeed.prepare(found[0], ME, Path(tmp) / "c-clans", {MATE: "Tag"})  # only the player who has one
            assert tagged[1]["width"] > rows[1]["width"] and tagged[0]["width"] == rows[0]["width"]
            art = edit.killfeed.pictures(str(out), 0)
            assert art[0][3][62, 20] == 231 and art[1][3][62, 20] == 150 and art[0][3][62, round(rows[0]["width"] * 4) + 8] == 0

            grey = np.concatenate([np.full(edit.W * edit.H, 120, np.uint8), np.full(edit.W * edit.H // 2, 128, np.uint8)])
            edit.source_frames = lambda shot, preset, first, last, stop=None: (grey for _ in range(last - first))
            plain = {**edit.preset_without("velocity", ["zoom", "shake", "flash"]), "color": "", "vignette": "", "sharpen": "", "glow": 0, "shine": 0, "clarity": 0}
            for emphasis in (False, True):
                shot = {"times": [0, 3, 5], "source": [0, 3, 5], "length": 5, "emphasis": emphasis, "baked": False, "feed": rows, "feed_art": str(out)}
                for vertical in (False, True):
                    first, video = round(3.5 * edit.OUT_FPS), Path(tmp) / "shot.mp4"
                    edit.render_shot(shot, plain, first, first + 6, video, vertical)
                    wide, high = (1080, 1920) if vertical else (1920, 1080)
                    raw = subprocess.run([csdm.FFMPEG, "-v", "error", "-i", str(video), "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
                    ys, xs = np.nonzero(np.abs(np.frombuffer(raw, np.uint8).reshape(high, wide).astype(int) - np.frombuffer(raw, np.uint8)[0]) > 12)
                    at = float(edit.remap(shot, plain, np.array([3.5]))[0])
                    drawn = edit.feed_rows(shot, at, 3.5, vertical)
                    assert len(drawn) == (1 if emphasis else 2)
                    box = [min(x for _, x, *_ in drawn), drawn[0][2], max(x + rows[i]["width"] * z for i, x, _, z, _ in drawn), drawn[-1][2] + 31 * drawn[-1][3]]
                    assert np.abs(np.array([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1]) - box).max() <= 2.5, (emphasis, vertical, box)
    finally:
        edit.killfeed.icon, edit.killfeed._fonts, edit.source_frames = icons, name, frames


def test_gun_in_hand():
    """Gun stays needs the gun in the picture the transition holds, not only at the kill."""
    c = {**clip(0, [1000]), "victims": [FOE]}
    def gun(switch, dies=9999):
        return moves.facts(c, {ME: {t: {"x": 0, "y": 0, "z": 0, "yaw": 0, "pitch": 0, "is alive": t < dies, "is ducking": 0, "is scoping": 0,
                                        "weapon": "AK-47" if t < switch else "Flashbang"} for t in range(808, 1129)}}, ME)["gun"]
    held = 1000 + moves.SHOWN * csdm.TICK
    assert gun(9999) == gun(int(held) + 2) == "AK-47"
    assert gun(1005) is gun(int(held)) is gun(9999, dies=1001) is None
    # and the next clip only has it once it is up
    came = lambda switch: moves.facts(c, {ME: {t: {"x": 0, "y": 0, "z": 0, "yaw": 0, "pitch": 0, "is alive": 1, "is ducking": 0, "is scoping": 0,
                                                   "weapon": "Knife" if t < switch else "AK-47"} for t in range(808, 1129)}}, ME)
    assert came(0)["held_from"] == 0 and came(850)["held"] == "AK-47"
    assert came(850)["held_from"] == round(csdm.seconds(c, 850) + moves.RAISED, 3)


def test_scope():
    """The scope effect: a kill through a sniper's scope, from the moment the scope comes off, over before the transition."""
    import app
    states = lambda scoped, weapon="AWP": {ME: {t: {
        "x": 0, "y": 0, "z": 0, "yaw": 0, "pitch": 0, "is alive": 1, "is ducking": 0, "is scoping": t in scoped, "weapon": weapon} for t in range(808, 1129)}}
    c = {**clip(0, [1000]), "victims": [FOE]}
    off = lambda *a: moves.facts(c, states(*a), ME)["unscopes"]
    assert off(range(900, 1002)) == [round(csdm.seconds(c, 1002), 3)] and off(range(900, 1000)) == [round(csdm.seconds(c, 1000), 3)]
    assert off(range(0)) == off(range(900, 1128)) == off(range(1005, 1010)) == off(range(900, 980)) == [None]  # no-scope, stays up, only after, long before
    assert off(range(900, 1002), "SG 553") == [None]  # a scope, but not a sniper's
    # in a plan: it starts when the scope comes off, and is over when the next transition moves the picture
    preset, kill = edit.preset_without("velocity"), 3.0
    shot = {"times": [10, 11, 13], "source": [1.5, kill, 5], "length": 6, "transition": None}
    after = lambda kind, n, hold=0, cut=13: {"times": [cut], "transition": (kind, n), "hold": hold}
    (start, stop, off), = edit.scopes(shot, preset, [kill + 0.03])
    assert off == kill + 0.03 and 0 <= edit.remap(shot, preset, np.array([start]))[0] - off < 0.001 and np.isclose(stop - start, edit.SCOPE)
    assert edit.scopes(shot, preset, [kill + 0.03], after("smoothleft", 16)) == [[start, stop, off]]
    short = {**shot, "times": [10, 11, 11.35], "source": [1.5, kill, kill + 0.2]}  # held on the kill until the cut, then moves
    assert edit.scopes(short, preset, [kill + 0.03], after("portal", 42, 21, 11.35)) == [[start, 11.35, off]]
    assert edit.scopes(short, preset, [kill + moves.SHOWN + 0.01], after("portal", 42, 21, 11.35)) == []  # stands still before it comes off
    assert edit.scopes(shot, preset, [0.5, 5.5]) == []  # not in the part that plays
    # the picture: enlarged in a lens, then whole again; the preview's numbers are the same
    shot["scopes"] = [[start, stop, off]]
    assert edit.scope(shot, start) == (edit.SCOPE_ZOOM, edit.LENS) and edit.scope(shot, start - 0.01) == edit.scope(shot, stop) == edit.scope({}, start) == (1, 0)
    sizes, radii = zip(*(edit.scope(shot, t) for t in np.linspace(start, stop - 1e-6, 30)))
    assert (np.diff(sizes) < 0).all() and (np.diff(radii) > 0).all() and radii[-1] - 14 > np.hypot(edit.W, edit.H) / 2
    t = np.linspace(start - 0.1, stop + 0.1, 50).tolist()
    script = (f"import {{scope}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};"
              f"console.log(JSON.stringify({json.dumps(t)}.map(t => scope({json.dumps(shot)}, t))))")
    got = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert np.allclose(got, [edit.scope(shot, x) for x in t])
    script = script.split("console.log")[0] + f"console.log(JSON.stringify([-0.01, 0.01].map(d => scope({json.dumps(shot)}, {start + 0.05}, {off} + d)[1] > 0)))"
    assert json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout) == [False, True]

    class Recording:
        """The scope is on the picture up to frame 361, whatever the demo says."""
        def set(self, _, n):
            self.n = n - 1

        def read(self):
            self.n += 1
            return True, np.full((90, 1920, 3), 0 if self.n < self.gone else 90, np.uint8)
    video = Recording()
    for video.gone, want in ((361, 361), (355, 355), (0, None), (9999, None)):  # never there, or not gone: as the demo says
        assert int(moves.scope_gone(video, 3.0) * csdm.FPS) == (want or 360)
    image = np.full((edit.H, edit.W, 3), 128, np.uint8)
    image[500:580, 920:1000] = 200
    seen = moves.through_scope(image, (2, edit.LENS), (2, edit.LENS))
    assert (seen[540, 960 - edit.LENS - 5] == (16, 128, 128)).all() and (seen[540, 960 - edit.LENS + 20] == 128).all()
    assert abs(int((seen[540, :, 0] > 170).sum()) - 160) <= 2
    assert np.array_equal(moves.through_scope(image, (1, edit.LENS_OPEN), (1, edit.LENS_OPEN)), image)
    # only where the kill is seen in first person
    c["offers"] = {"unscopes": [None, 1.0, csdm.seconds(c, 1002)]}
    cam = lambda shape: app.unscopes({**c, "camera": shape and {"shape": shape, "angle": "rifle"}})
    assert len(cam(None)) == 2 and cam("switch") == [1.0] and cam("whole") == cam("replay") == [] and app.unscopes({**c, "offers": None}) == []


def test_removed_transitions():
    """Zoom and Through the scope are no transitions any more: the planner is not asked for them, and what it still does is replaced."""
    import app
    import remote
    names = ("library", "songs", "read_beats", "find_song")
    keep, plan, rows = {n: getattr(app, n) for n in names}, remote.plan, app.feed
    app.feed = lambda *_: ([], "")
    kills = [1000]
    ours = [{**clip(i, kills), "clip": Path("none.mp4"), "used": False, "captured": True, "headshots": [], "reused": False, "map": "de_nuke", "tags": [], "feed": [], "offers": {"unscopes": [2.95]}} for i in "ab"]
    shots = [{"id": i, "parent": None, "camera": None, "times": [at, at + 1, at + 3], "source": [1.5, 2.9, 4.8], "length": 5, "drop": False,
              "transition": transition} for i, at, transition in (("a", 0, None), ("b", 3, ["zoomin", 12]))]
    asked = []

    def answer(request):
        asked.append(request["choice"])
        return {"song": "s", "style": "velocity", "seconds": 61, "fits": [[], []], "preset": edit.preset_without("velocity", request["choice"]["off"]),
                "line": {"shots": json.loads(json.dumps(shots)), "start": 0, "end": 6}}
    app.library, app.songs, app.find_song = lambda: ours, lambda: [{"id": "s", "uses": 0, "name": "S"}], lambda s: s
    app.read_beats, remote.plan = lambda s: {"beats": [], "bars": [], "drop": 0, "peaks": [], "duration": 0}, answer
    try:
        best = app.choose({})
        assert asked[-1]["off"] == ["scope"] and best["preset"]["scope"] == best["preset"]["others"] == best["preset"]["clans"] == 1
        assert best["line"]["shots"][1]["transition"] == ["smoothup", 12] and edit.kind_of(best["line"]["shots"][1]["transition"]) == "rise"
        assert [len(s["scopes"]) for s in best["line"]["shots"]] == [1, 1]
        best = app.choose({"look": {**edit.LOOKS["velocity"], "name": "Mine", "scope": False, "others": False}})  # the effect switched off
        assert (best["preset"]["others"], best["preset"]["clans"]) == (0, 1)
        assert best["preset"]["scope"] == 0 and not any(s["scopes"] for s in best["line"]["shots"])
        for gone in ("zoom", "scope"):
            try:
                app.choose({"cuts": {"a>b": gone}})
                raise AssertionError(f"took {gone}")
            except ValueError:
                pass
    finally:
        remote.plan, app.feed = plan, rows
        for n, was in keep.items():
            setattr(app, n, was)
    # looks made with Zoom before it went are still good
    mine = {**edit.LOOKS["velocity"], "name": "Mine"}
    assert edit.check_look({**mine, "cuts": ["slide", "zoom"], "drop": "zoom"}) == edit.check_look({**mine, "cuts": ["slide"], "drop": "rise"})
    assert edit.check_look({**mine, "cuts": ["zoom"]})["cuts"] == ["rise"]
    before = edit.check_look({k: v for k, v in {**mine, "moves": ["scope", "gun"]}.items() if k != "scope"})
    assert before["moves"] == ["gun"] and before["scope"] is True  # and with Through the scope, now an effect


def test_on_screen():
    me = {"x": 0, "y": 0, "z": 0, "yaw": 90, "pitch": 0, "is ducking": 0}
    x, y, tall = moves.on_screen(me, {"x": 0, "y": 720, "z": 28})  # straight ahead, chest at eye height
    assert np.allclose([x, y, tall], [960, 540, 72])
    assert moves.on_screen(me, {"x": 100, "y": 720, "z": 0})[0] > 960  # looking along +y, +x is to the right
    assert moves.on_screen(me, {"x": 0, "y": -100, "z": 0}) is None


def test_preview_matches_render():
    """The browser reads the speed changes off a curve with one value per frame."""
    cases = []
    for plan in PLANS["preview"]:
        preset = edit.preset_without("velocity", plan["off"], plan["timing"])
        for s in plan["shots"]:
            t = np.linspace(s["times"][0] - 0.2, s["times"][-1] + 0.2, 60)
            cases.append({"shot": {"times": s["times"], "curve": edit.curve(s, preset)}, "t": t.tolist(),
                          "want": edit.remap(s, preset, t).tolist()})
    script = (f"import {{remap}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};"
              "let s = ''; for await (const d of process.stdin) s += d;"
              "console.log(Math.max(...JSON.parse(s).flatMap(c => c.t.map((t, i) => Math.abs(remap(c.shot, t) - c.want[i])))))")
    out = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(cases), capture_output=True,
                         text=True, check=True).stdout
    assert float(out) < 1 / edit.SRC_FPS, out  # less than one recorded frame


def test_renew():
    """An open page loads the small copies that were made again, and only those."""
    import app
    keep = app.PREVIEW
    with tempfile.TemporaryDirectory() as tmp:
        app.PREVIEW = Path(tmp)
        try:
            for name in ("a.mp4", "a-gun.png", "b.mp4", "b.part.mp4", "a.m4a", "a.json"):
                (Path(tmp) / name).touch()
            assert sorted(app.copies()) == ["a-gun.png", "a.mp4", "b.mp4"]
        finally:
            app.PREVIEW = keep
    script = (f"import {{Preview}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};" + """
        const names = ['a.mp4', 'a.index.json', 'a.m4a', 'a-gun.png', 'b.mp4', 'b.index.json'], url = n => '/files/preview/' + n, closed = []
        const p = Object.assign(Object.create(Preview.prototype), {line: {}, loads: 0, prefetch() { this.loads++ }, views: [{shown: url('a-gun.png')}],
          files: new Map(names.map(n => [url(n), {}])), clips: new Map(['a', 'b'].map(id => [id + ' 0', {id, close: () => closed.push(id)}]))})
        const left = () => [names.filter(n => p.files.has(url(n))).join(), closed.join(), p.loads, p.views[0].shown !== null], out = []
        for (const copies of [undefined, {'a.mp4': 1, 'a-gun.png': 1, 'b.mp4': 1}, {'a.mp4': 2, 'a-gun.png': 1}, {'a.mp4': 2, 'a-gun.png': 3, 'b.mp4': 2}]) { p.renew(copies); out.push(left()) }
        console.log(JSON.stringify(out))""")
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    everything = "a.mp4,a.index.json,a.m4a,a-gun.png,b.mp4,b.index.json"
    assert out == [[everything, "", 0, True], [everything, "", 0, True], ["a.m4a,a-gun.png,b.mp4,b.index.json", "a", 1, True],
                   ["a.m4a", "a,b", 2, False]], out  # b was gone for a moment, and came back as another


def test_decoders():
    """The preview starts three decoders and keeps them running: WebKitGTK needs about 0.2 s to start or reset one."""
    script = ("""
        let made = 0, stopped = 0, decoded = 0, waiting = []
        globalThis.EncodedVideoChunk = class { constructor(chunk) { Object.assign(this, chunk) } }
        globalThis.VideoDecoder = class {
          constructor({output}) { made++; this.output = output; this.state = 'unconfigured' }
          configure() { this.state = 'configured' }
          reset() { stopped++ }
          close() { stopped++; this.state = 'closed' }
          decode({timestamp}) { decoded++; waiting.push(() => this.output({timestamp, close() {}})) }
        }
        const arrive = () => { for (const f of waiting.splice(0)) f() }
        """ + f"const {{Preview}} = await import({json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))});" + """
        const p = new (class extends Preview { constructor() { globalThis.requestAnimationFrame = () => {}; super({}, {}) } })()
        const index = {codec: 'x', description: [1], fps: 60, frames: Array.from({length: 600}, (_, i) => [i, 1, i % 10 === 0])}
        const shot = (id, from) => ({id, length: 10, source: [from, from + 1], times: [0, 1], curve: [0, 1], speed: 'none', transition: ['none', 0]})
        p.ready = new Set('abcdef')
        for (const id of p.ready) { const [video, , frames] = p.clipFiles(id); p.files.set(video, {value: new Uint8Array(600)}); p.files.set(frames, {value: index}) }
        const at = (s, n, more = false) => p.clip(s).at(n, more)?.[0] ?? null, out = []
        for (const id of p.ready) { const s = shot(id, 0); at(s, 305); arrive(); out.push(at(s, 305)); p.drop(() => true) }  // clip after clip
        const early = shot('a', 0), late = shot('a', 5)  // the same clip twice, both in use
        for (const s of [early, late, early, late]) { at(s, s === early ? 14 : 412); arrive(); out.push(at(s, s === early ? 14 : 412)) }
        decoded = 0; for (let n = 14; n < 500; n += 9) at(early, n)  // a drag, before any picture arrives: one request
        out.push(decoded); arrive(); at(early, 500); arrive(); out.push(at(early, 500), decoded)
        at(early, 501, true); arrive(); at(early, 501, true); arrive(); out.push(at(early, 520, true))  // playing: the next ones are there
        console.log(JSON.stringify([out, made, stopped]))""")
    out, made, stopped = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out[:10] == [305] * 6 + [14, 412] * 2 and (made, stopped) == (3, 0), (out, made, stopped)
    assert out[10] <= 10 and out[11] == 500 and out[12] <= out[10] + 1 and out[13] == 520, out


def test_hold():
    """A clip held on its last kill plays on until the kill is shown, and then stands still."""
    with tempfile.TemporaryDirectory() as tmp:
        shot = {"clip": Path(tmp) / "c.mp4", "times": [0, 1, 1.5], "source": [0.5, 1.5, 1.75], "length": 3}
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=1920x1080:120:d=3", "-vf", f"null{encoder.upload()}", *encoder.args(23, 4), str(shot["clip"])], check=True)
        preset = edit.preset_without("velocity")
        shown = shot["source"][-2] + moves.SHOWN
        still = next(k for k in range(60, 90) if edit.remap(shot, preset, np.array([k / 60]))[0] >= shown) - 60
        frames = list(edit.source_frames(shot, preset, 60, 90, shown))
        assert len(frames) == 30 and 6 < still < 25
        assert not np.array_equal(frames[0], frames[still]) and all(np.array_equal(f, frames[still]) for f in frames[still:])


def test_corners():
    """The preview reads the dark corners of MontCS's looks and of one's own, which the server writes as a number."""
    script = (f"import {{corners}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};"
              "console.log(JSON.stringify(['vignette=PI/7', 'vignette=0.448799', '', 0].map(corners)))")
    got = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert np.allclose(got, [np.pi / 7, 0.448799, 0, 0])


def test_effects():
    for name in edit.PRESETS:
        preset = edit.preset_without(name)
        for effect in edit.EFFECTS:
            assert effect in preset and not edit.preset_without(name, [effect])[effect] or effect == "transitions"
        plain = edit.preset_without(name, list(edit.EFFECTS))
        assert edit.picture(plain, False) == "null" and plain["drop"] == edit.CUT
    calm = edit.preset_without("velocity", ["flash"])
    assert "fadewhite" not in [t[0] for t in calm["transitions"] + [calm["drop"]]]


def test_ffmpeg_is_lgpl():
    """The app ships an LGPL ffmpeg, so nothing may need a GPL-only part. ./setup.sh downloads it."""
    version = subprocess.run([csdm.FFMPEG, "-version"], capture_output=True, text=True, check=True).stdout
    assert "--enable-gpl" not in version, f"{csdm.FFMPEG} is a GPL build: run ./setup.sh"


def test_encoder():
    """The first encoder that works is used. With none, it is said why, and looked for again the next time."""
    keep, works = encoder._works, set()
    encoder.found.cache_clear()
    try:
        encoder._works = lambda name, reach: name in works
        try:
            encoder.found()
            raise AssertionError("found an encoder where there is none")
        except csdm.Blocked as error:
            assert "NVIDIA" in str(error) and "AMD" in str(error)
        works.update(name for name, _ in encoder.candidates())
        assert encoder.found()[0] == "h264_nvenc" and not encoder.upload()
    finally:
        encoder._works = keep
        encoder.found.cache_clear()
    for name in ("h264_nvenc", "h264_amf", "h264_vaapi"):  # every make has settings for both, and they follow what is asked
        assert encoder.constant(name, 17, 4) != encoder.constant(name, 23, 4) and "4000000" in encoder.average(name, 4e6)
    assert [encoder.constant("h264_vaapi", q, 4)[-1] for q in (14, 17, 23, 28)] == ["17", "19", "23", "28"]


def test_upload():
    """Some cards have to be sent the pictures first (AMD's on Linux), so every filter graph has to end with that.
    Vulkan, which NVIDIA's have too, plays such a card here."""
    import guncam
    reach = ("-init_hw_device", "vulkan=v", "-filter_hw_device", "v")
    source = lambda size, fps, seconds: ["-f", "lavfi", "-i", f"testsrc2={size}:{fps}:d={seconds}", "-f", "lavfi", "-i", f"sine=880:d={seconds}"]
    ffmpeg = lambda *args: subprocess.run([csdm.FFMPEG, "-v", "error", "-y", *args], check=True)
    names = ("found", "constant", "average", "_upload")
    keep = {name: getattr(encoder, name) for name in names}
    try:
        encoder.found, encoder._upload = lambda: ("h264_vulkan", reach), lambda name: ",format=nv12,hwupload"
        encoder.constant = lambda name, quality, preset: ["-qp", str(quality)]
        encoder.average = lambda name, bitrate: ["-rc_mode", "vbr", "-b:v", f"{bitrate:.0f}", "-maxrate", f"{bitrate * 1.5:.0f}"]
        if subprocess.run([csdm.FFMPEG, "-v", "quiet", *source("1280x720", 60, 0.1), "-vf", "null" + encoder.upload(), *encoder.args(23, 4), "-f", "null", "-"]).returncode:
            return print("SKIPPED the Vulkan part of test_upload (this card's driver cannot)")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            info = lambda path: next(s for s in json.loads(subprocess.run([csdm.FFPROBE, "-v", "error", "-show_entries", "stream=codec_name,width,height,avg_frame_rate,color_space,nb_frames",
                                     "-of", "json", str(path)], capture_output=True, check=True).stdout)["streams"] if s["codec_name"] == "h264")
            clip, cam, fly = tmp / "clip.mp4", tmp / "cam.mp4", tmp / "fly.mp4"
            film = {"start": 0, "end": 45}
            for path, size, fps, seconds in ((clip, "1920x1080", 120, 3.2), (cam, "1920x1080", guncam.FPS, 1), (fly, "320x180", guncam.fly_fps(film), 0.75)):
                ffmpeg(*source(size, fps, seconds), "-vf", "null" + encoder.upload(), *encoder.args(17, 4), "-c:a", "aac", str(path))
            edit.make_preview(clip, tmp / "small")
            assert info(tmp / "small.mp4")["width"] == 960 and edit.preview_index(tmp / "small.mp4")["frames"][10][2]
            guncam.steady(cam)
            assert info(cam)["avg_frame_rate"] == "120/1" and info(cam)["color_space"] == "bt709"
            guncam.slow_down(fly, film)
            assert int(info(fly)["nb_frames"]) == guncam.FLY_FRAMES
            guncam.join(clip, cam, 0.5, tmp / "joined.mp4")
            assert info(tmp / "joined.mp4")["height"] == 1080
            small = edit.shrink(clip, 2, tmp)
            assert small.stat().st_size <= 2e6 and info(small)["codec_name"] == "h264"
            shot = {"clip": clip, "times": [0, 0.5, 0.8], "source": [0.1, 0.6, 0.9], "length": 1}
            edit.render_shot(shot, edit.preset_without("velocity"), 0, 30, tmp / "part.mp4", True)
            assert (info(tmp / "part.mp4")["width"], info(tmp / "part.mp4")["nb_frames"]) == (1080, "30")
    finally:
        for name in names:
            setattr(encoder, name, keep[name])


def test_grade():
    def eq(values, contrast, gamma=1.0):
        """What ffmpeg's eq filter does to 8-bit values, as in its C code (checked against eq itself once)."""
        if gamma == 1:
            m = int(contrast * 4096)
            return np.clip((values * m >> 12) + 127 - m // 32, 0, 255)
        v = contrast * (values / 255 - 0.5) + 0.5
        return np.where(v <= 0, 0, np.minimum(256 * np.maximum(v, 0) ** (1 / gamma), 255).astype(int))
    ramp = np.arange(256)
    luma = np.repeat(ramp, 2)[None].repeat(2, axis=0)  # 512 x 2, so each chroma plane holds the ramp once
    frame = np.concatenate([luma.ravel(), ramp, ramp]).astype(np.uint8).tobytes()
    for contrast, saturation, gamma in ((1.08, 1.25, 1.06), (1.05, 0.88, 1.0)):
        out = np.frombuffer(subprocess.run(
            [csdm.FFMPEG, "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "512x2", "-i", "-",
             "-vf", edit.grade(contrast, saturation, gamma), "-f", "rawvideo", "-"],
            input=frame, capture_output=True, check=True).stdout, np.uint8)
        assert (out[:512:2] == eq(ramp, contrast, gamma)).all()
        assert (out[1024:1280] == eq(ramp, saturation)).all() and (out[1280:] == eq(ramp, saturation)).all()


def test_motion():
    luma = np.full((edit.H, edit.W), 100, np.uint8)
    luma[:, edit.W // 2 + 200:] = 180  # an edge 200 pixels right of the centre
    raw = np.concatenate([luma.ravel(), np.full(edit.H * edit.W // 2, 128, np.uint8)])
    shot = {"times": [0, 1.0, 3]}  # a kill one second in
    velocity = edit.preset_without("velocity")
    assert edit.motion(raw, shot, velocity, 0, 59) is raw  # nothing moves before the kill

    flash = edit.motion(raw, shot, edit.preset_without("velocity", ["zoom", "shake"]), 0, 60)
    gain = flash[:edit.H * edit.W].astype(int) - raw[:edit.H * edit.W]
    assert (gain == 53).all() and (flash[edit.H * edit.W:] == raw[edit.H * edit.W:]).all()  # what eq=brightness=0.22 adds

    zoom = edit.motion(raw, shot, edit.preset_without("velocity", ["shake", "flash"]), 0, 60)
    row = zoom[edit.H // 2 * edit.W:][:edit.W].astype(int)
    edge = np.flatnonzero(row > 140)[0] - edit.W // 2
    scale = 1 / (1 + edit.PUNCH * velocity["zoom"])  # how much of the picture still fills the frame, at the kill
    assert abs(edge - 200 / scale) < 1.5, edge
    harder = edit.motion(raw, {**shot, "hits": edit.hits([0, 5, 8], [5])}, edit.preset_without("velocity", ["shake", "flash"]), 0, 60)
    edge = np.flatnonzero(harder[edit.H // 2 * edit.W:][:edit.W].astype(int) > 140)[0] - edit.W // 2
    assert abs(edge - 200 * (1 + 1.5 * edit.PUNCH * velocity["zoom"])) < 1.5, edge  # a headshot
    assert edit.hits([0, 1, 1.5, 3, 9], [1.05, 3]) == [True, False, True]  # one without a place of its own counts for the one before
    # each has a multiplier of its own: the zoom's does not change the shake's
    moved = lambda **own: edit.motion(raw, {**shot, "hits": [True] * (len(shot["times"]) - 2)}, {**edit.preset_without("velocity", ["zoom", "flash"]), **own}, 0, 61)
    assert (moved() == moved(zoom_headshot=2)).all() and (moved() != moved(shake_headshot=2)).any()
    # the page moves the picture the same
    script = (f"import {{Preview}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};"
              "console.log(JSON.stringify(Preview.prototype.move.call({line: {preset: {zoom: 0, shake: 10, flash: 0, zoom_headshot: 2, shake_headshot: 1.5}}}, {times: [0, 1, 3], hits: [true]}, 1 + 1 / 60)))")
    margin, dx, dy, _ = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    hit = 1.5 * np.exp(-0.1)
    assert abs(margin - (1 - 1 / (1 + 2.4 * 20 / 1080 * hit)) / 2) < 1e-9 and max(abs(dx), abs(dy)) <= margin and abs(dx * 1920 - 20 * hit * np.sin(61 * 2.1)) < 1e-6


def test_model_download():
    with tempfile.TemporaryDirectory() as tmp:
        tmp, data, models = Path(tmp), csdm.DATA, csdm.MODELS
        (tmp / "weights").write_bytes(b"w" * 3_000_000)
        good = hashlib.sha256(b"w" * 3_000_000).hexdigest()
        try:
            csdm.DATA = tmp / "data"
            csdm.MODELS = {"ok.pth": ((tmp / "weights").as_uri(), good), "bad.pth": ((tmp / "weights").as_uri(), "0" * 64)}
            assert csdm.model("ok.pth").read_bytes() == b"w" * 3_000_000
            try:
                csdm.model("bad.pth")
                raise AssertionError("a damaged download was kept")
            except RuntimeError:
                pass
            assert sorted(f.name for f in (csdm.DATA / "models").iterdir()) == ["ok.pth"]  # nothing half-written left
        finally:
            csdm.DATA, csdm.MODELS = data, models



def test_preview_index():
    """The page decodes preview files itself (WebCodecs): every frame must be found, in order, with its keyframes."""
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / "p.mp4"
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=960x540:60:d=1", "-vf", f"null{encoder.upload()}", *encoder.args(28, 4),
                        "-g", "10", "-bf", "0", "-movflags", "+faststart", str(clip)], check=True)  # as make_preview
        index = edit.preview_index(clip)
        frames, data = index["frames"], clip.read_bytes()
        assert index["codec"].startswith("avc1.") and index["fps"] == 60 and len(index["description"]) > 8
        assert len(frames) == 60 and [i for i, f in enumerate(frames) if f[2]] == list(range(0, 60, 10))
        assert all(b[0] >= a[0] + a[1] for a, b in zip(frames, frames[1:])) and frames[-1][0] + frames[-1][1] <= len(data)

def test_render():
    """Every filter the render uses exists in the shipped ffmpeg, in both formats."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        clips = [clip(i, [1000 + 60 * i, 1100 + 60 * i]) for i in range(2)]
        song = tmp / "song.m4a"
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=440:d=120", "-c:a", "aac", str(song)],
                       check=True)
        line = json.loads(json.dumps(PLANS["render"]))  # the server's plan for these two clips
        for shot, c in zip(line["shots"], clips):
            shot["clip"] = tmp / f"{c['id']}.mp4"
            subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", f"testsrc2=1920x1080:120:d={shot['length'] + 1}",
                            "-f", "lavfi", "-i", "sine=880", "-shortest", "-vf", f"null{encoder.upload()}", *encoder.args(23, 4), "-c:a", "aac", str(shot["clip"])],
                           check=True)
        # with the montage before it, black from its last kill on, and an outro without a kill after it
        first, last = line["shots"][0], line["shots"][-1]
        start, end = first["times"][0], last["times"][-1]
        first["transition"] = ("fade", 2)
        extra = {"hold": 0, "drop": False, "parent": "x", "length": 4}
        line["shots"] = [{**extra, "id": "x~flash", "part": "intro", "camera": None, "times": [start - 2, start - 1.9, start], "source": [1, 1.1, 3],
                          "black": start - 1.5, "transition": None, "clip": first["clip"]}, *line["shots"],
                         {**extra, "id": "x~outro", "part": "outro", "camera": {"shape": "whole", "angle": "away"}, "times": [end, end + 3], "source": [0, 3],
                          "transition": ("fade", 24), "clip": last["clip"]}]
        line.update(start=start - 2, end=end + 3)
        said = []
        videos = edit.render(line, song, edit.preset_without("velocity"), edit.FORMATS, tmp, tmp / "out", lambda text, fraction, shot: said.append((fraction, shot)))
        assert [f for f, _ in said] == sorted(f for f, _ in said) and said[0][0] < 0.2 and said[-1][0] > 0.95 and max(b - a for (a, _), (b, _) in zip(said, said[1:])) < 0.25, said
        assert {n for _, n in said} <= set(range(len(line["shots"])))
        # cancelled while it draws and while it writes the video, it ends at once
        short = {**line, "shots": line["shots"][-1:], "start": end}
        for far in (0.02, 0.92):
            def stop_at(_text, fraction, shot):
                csdm.go_on()  # as a job's progress
                if fraction > far and not csdm.cancelled.is_set():
                    csdm.cancelled.set()
                    asked.append(time.monotonic())
            asked = []
            try:
                edit.render(short, song, edit.preset_without("velocity"), ["vertical"], tmp, tmp / "none", stop_at)
                raise AssertionError("made a video although it was cancelled")
            except csdm.Cancelled:
                assert time.monotonic() - asked[0] < 3, far
            finally:
                csdm.cancelled.clear()
        for video in videos:
            light = lambda at: np.frombuffer(subprocess.run([csdm.FFMPEG, "-v", "error", "-ss", str(at), "-i", str(video), "-frames:v", "1", "-vf",
                "scale=16:16,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout, np.uint8).mean()
            loud = lambda at: np.abs(edit.decode(video, 8000, 1, at, 0.1)).mean()  # the music comes in, and everything goes out
            assert loud(0.15) > 0.002 and loud(0.8) < 0.6 * loud(1.7) and loud(line["end"] - line["start"] - 0.3) < 0.4 * loud(line["end"] - line["start"] - 2.3)
            assert light(0) < 25 and light(0.35) > 40 and light(1.0) < 18 and light(1.8) < 18 and light(2.05) < 0.6 * light(2.35) and light(2.35) > 40 and light(line["end"] - line["start"] - 0.05) < 30
        # the montage's gunshot comes in and stays quieter than the others
        shots = [np.abs(edit.mix_audio({**line, "shots": [{**s, "part": None, "black": start - 1.5 if black else None} for s in line["shots"][:1]]}, song, edit.preset_without("velocity"))
                        - edit.mix_audio({**line, "shots": [{**line["shots"][0], "times": [0, 1], "source": [0, 1], "part": None, "black": start - 1.5 if black else None}]}, song, edit.preset_without("velocity")))
                 for black in (True, False)]
        part = lambda a, b: [s[int(a * edit.SR):int(b * edit.SR)].max() for s in shots]
        assert part(0.05, 0.1)[0] < 0.2 * part(0.05, 0.1)[1] and abs(part(0.32, 0.4)[0] / part(0.32, 0.4)[1] - edit.CUTS_LEVEL) < 0.02
        # a headshot's gunshot is louder, and between the gunshots the clip is heard at the base level, whatever theirs is
        one = {**line["shots"][1], "transition": None, "source": [0, 2, 4], "times": [start, start + 2, start + 4], "length": 5}
        def game(hit=False, **own):
            plan = {"shots": [{**one, "hits": [hit]}], "start": start, "end": start + 4}
            own = {**edit.preset_without("velocity", ["speed"]), **own}
            heard = edit.mix_audio(plan, song, own) - edit.mix_audio({**plan, "shots": [{**one, "times": [start, start + 4], "source": [0, 4]}]}, song, {**own, "base": 0})
            return [np.abs(heard[int(a * edit.SR):int((a + 0.1) * edit.SR)]).max() for a in (0.5, 2, 3.5)]
        full = game(shots=1, base=0)[1]
        assert np.allclose(np.array(game(True, shots=0.4, headshot=2, base=0.1)) / full, [0.1, 0.8, 0.1], atol=0.01)
        assert np.allclose(np.array(game(shots=0, base=0.1)) / full, 0.1, atol=0.01) and game(base=0)[0] == game(base=0)[2] == 0
        # an outro's gunshot is muffled: the clip's 880 Hz tone is mostly gone
        def shot_in(part):
            plan = {"shots": [{**one, "part": part}], "start": start, "end": start + 4}
            own = {**edit.preset_without("velocity", ["speed"]), "shots": 1, "base": 0}
            quiet = edit.mix_audio({**plan, "shots": [{**one, "part": part, "times": [start, start + 4], "source": [0, 4]}]}, song, own)
            return np.abs(edit.mix_audio(plan, song, own) - quiet)[int(2 * edit.SR):int(2.1 * edit.SR)].max()
        assert 0.1 < shot_in("outro") / shot_in(None) < 0.3
        # it has no music until it is black
        music = np.abs(edit.mix_audio(line, song, {**edit.preset_without("velocity"), "shots": 0, "base": 0}))
        assert music[:int(0.49 * edit.SR)].max() == 0 and music[int(0.7 * edit.SR):int(0.9 * edit.SR)].max() > 0.01
        # an intro with a camera brings it in muffled and opens it up until the first clip: the high notes come later than the low ones
        tones = tmp / "tones.wav"
        subprocess.run([csdm.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=100:d=120", "-f", "lavfi", "-i", "sine=5000:d=120", "-filter_complex", "amix", str(tones)], check=True)
        camera = {**line, "shots": [{k: v for k, v in line["shots"][0].items() if k != "black"}, *line["shots"][1:]]}
        def tone(plan, hz, at):
            bit = edit.mix_audio(plan, tones, {**edit.preset_without("velocity"), "shots": 0, "base": 0})[int(at * edit.SR):int((at + 0.1) * edit.SR), 0]
            assert bit.dtype == np.float32
            return np.abs(np.fft.rfft(bit))[hz // 10]
        part = lambda hz, at: tone(camera, hz, at) / tone(camera, hz, 2.1)
        assert part(5000, 0.5) < 0.03 and 0.04 < part(5000, 1) < 0.15 < part(5000, 1.5) < 0.6 and 0.4 < part(100, 1) < 0.65 < part(100, 1.5) < 0.9
        # and an outro muffles it again until the end
        gone = lambda hz, left: tone(line, hz, line["end"] - line["start"] - left) / tone(line, hz, 2.1)
        assert gone(5000, 3.1) > 0.8 and 0.2 < gone(5000, 2) < 0.4 and gone(5000, 0.5) < 0.03 and gone(100, 0.5) > 0.7
        assert tone(line, 5000, 1.7) > 0.5 * tone(line, 5000, 2.1)  # not after the rapid kills
        # and its picture takes the whole intro to come up from black
        camera["shots"] = [{**camera["shots"][0], "times": [start - 2, start], "source": [1, 3]}, *camera["shots"][1:]]
        video, = edit.render(camera, song, edit.preset_without("velocity"), ["landscape"], tmp, tmp / "camera")
        assert light(0) < 25 and light(0.5) < 0.6 * light(1.8) and light(1) < 0.8 * light(1.8)
        for video, size in zip(videos, ("1920,1080", "1080,1920")):
            found = subprocess.run([csdm.FFPROBE, "-v", "error", "-select_streams", "v", "-show_entries",
                                    "stream=width,height:format=duration", "-of", "csv=p=0", str(video)],
                                   capture_output=True, text=True, check=True).stdout.split()
            assert found[0] == size and abs(float(found[1]) - (line["end"] - line["start"])) < 0.1, found


def test_engine_guard():
    import app
    client, app.PORT = app.app.test_client(), 5999
    host = {"Host": "127.0.0.1:5999"}
    assert client.get(f"/state?t={app.TOKEN}x", headers=host).status_code == 403
    assert client.get(f"/state?t={app.TOKEN}", headers={"Host": "evil.example:5999"}).status_code == 403
    refused = client.get("/song/x", headers={**host, "Origin": "tauri://localhost"})
    assert refused.status_code == 403 and refused.headers["Access-Control-Allow-Origin"] == "tauri://localhost"
    preflight = client.options("/draft", headers={**host, "Origin": "tauri://localhost"})
    assert preflight.status_code == 204 and "POST" in preflight.headers["Access-Control-Allow-Methods"]
    assert "Access-Control-Allow-Origin" not in client.options("/draft", headers={**host, "Origin": "https://evil.example"}).headers


def test_questions_wait_for_an_answer():
    """The shell's confirm() gives a promise, which counts as yes until it is awaited, and has to be allowed to ask."""
    ui = csdm.ROOT / "ui/app"
    asked = [line for f in ui.rglob("*") if f.suffix in (".vue", ".ts", ".js") for line in f.read_text().splitlines() if re.search(r"\bconfirm\((?!\.\.\.)", line)]
    assert len(asked) >= 6 and all("await confirm(" in line for line in asked), asked
    main = json.loads((csdm.ROOT / "src-tauri/capabilities/default.json").read_text())
    assert "dialog:allow-message" in main["permissions"]


def test_request_log():
    """Requests that worked stay out of the log, failed ones are in it."""
    import app
    logged, handler = [], app.Requests.__new__(app.Requests)
    handler.requestline, handler.path, handler.log = "GET / HTTP/1.1", "/", lambda kind, message, *args: logged.append(args[1])
    for code in (200, HTTPStatus.PARTIAL_CONTENT, 304, 404, HTTPStatus.INTERNAL_SERVER_ERROR, "-"):
        handler.log_request(code)
    assert logged == ["404", "500", "-"]


def test_engine_lifecycle():
    """Starts on a free port, prints how to reach it, answers only with its token, stops when stdin closes."""
    with tempfile.TemporaryDirectory() as tmp:
        engine = subprocess.Popen([sys.executable, str(Path(__file__).parent / "app.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  env={**os.environ, "MONTCS_DATA": tmp})
        try:
            ready = json.loads(engine.stdout.readline())
            base = f"http://127.0.0.1:{ready['port']}"
            assert json.load(urllib.request.urlopen(f"{base}/state?t={ready['token']}"))["clips"] == []
            try:
                urllib.request.urlopen(f"{base}/state")
                raise AssertionError("answered without the token")
            except urllib.error.HTTPError as error:
                assert error.code == 403
            engine.stdin.close()
            assert engine.wait(timeout=15) == 0
        finally:
            engine.kill()


def test_no_steam():
    """Without Steam the page still gets its state, which says so, and jobs still run. Once Steam is there, where Debian
    keeps it, it is found without a restart."""
    with tempfile.TemporaryDirectory() as tmp:
        home, songs = Path(tmp), Path(tmp) / "my songs"
        songs.mkdir()
        engine = subprocess.Popen([sys.executable, str(Path(__file__).parent / "app.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  env={**os.environ, "HOME": tmp, "MONTCS_DATA": f"{tmp}/data"})
        try:
            ready = json.loads(engine.stdout.readline())

            def ask(path, body=None):
                return json.load(urllib.request.urlopen(urllib.request.Request(
                    f"http://127.0.0.1:{ready['port']}{path}?t={ready['token']}", json.dumps(body).encode() if body else None,
                    {"Content-Type": "application/json"})))
            assert "Install Steam" in ask("/state")["steam"]
            time.sleep(3)  # the worker looks for something to do after 2
            ask("/folders", {"kind": "music", "path": str(songs)})
            until = time.monotonic() + 10
            while (job := ask("/state")["jobs"][-1])["state"] != "done":
                assert time.monotonic() < until, job
                time.sleep(.2)
            steam = home / ".steam/debian-installation"
            (steam / "config").mkdir(parents=True)
            (steam / "config/loginusers.vdf").write_text('"users" { "76561198000000001" { "Timestamp" "1" } }')
            (home / ".steam/steam").symlink_to(steam)
            assert ask("/state")["steam"] == ""
        finally:
            engine.kill()


def test_outside():
    """Programs of the system get the environment from before the AppImage and PyInstaller changed it."""
    app = "/tmp/.mount_MontCSx"
    assert csdm.outside({
        "APPDIR": app, "APPIMAGE": "/home/a/MontCS.AppImage", "HOME": "/home/a", "PATH": f"{app}/usr/bin/:{app}/bin/:/home/a/bin:/usr/bin",
        "LD_LIBRARY_PATH": f"{app}/engine/_internal:{app}/usr/lib/:/opt/cuda", "LD_LIBRARY_PATH_ORIG": f"{app}/usr/lib/:/opt/cuda",
        "PYTHONHOME": f"{app}/usr/", "GST_PLUGIN_SYSTEM_PATH": f"{app}/usr/lib/gstreamer:", "XDG_DATA_DIRS": f"{app}/usr/share/:/usr/share",
    }) == {"HOME": "/home/a", "PATH": "/home/a/bin:/usr/bin", "LD_LIBRARY_PATH": "/opt/cuda", "XDG_DATA_DIRS": "/usr/share"}
    assert csdm.outside({"HOME": "/home/a", "LD_LIBRARY_PATH": "/usr/share/montcs/engine/_internal"}) == {"HOME": "/home/a"}  # the deb


def test_song_download():
    """A downloaded song is converted with the ffmpeg that comes with the app: most PCs have none on the PATH."""
    import app
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", f"{tmp}/song.wav"], check=True)
        served = subprocess.Popen([sys.executable, "-u", "-m", "http.server", "0", "--bind", "127.0.0.1", "-d", tmp],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        try:
            port = re.search(r"port (\d+)", served.stdout.readline())[1]
            got = subprocess.run([*app.YTDLP, "-x", "--audio-format", "m4a", "-o", f"{tmp}/made.%(ext)s", f"http://127.0.0.1:{port}/song.wav"],
                                 capture_output=True, text=True, env={**os.environ, "PATH": "/nowhere"})
            assert (Path(tmp) / "made.m4a").exists(), got.stderr
        finally:
            served.kill()


def test_certificates():
    """https works where OpenSSL finds no certificates of the system, as in the packaged engine on Arch or Fedora."""
    check = "import csdm, urllib.request as u; https = next(h for h in u._opener.handlers if isinstance(h, u.HTTPSHandler)); " \
            "assert https._context.cert_store_stats()['x509_ca'] > 50 and https._context.check_hostname"
    subprocess.run([sys.executable, "-c", check], cwd=Path(__file__).parent, check=True,
                   env={**os.environ, "SSL_CERT_FILE": "/nowhere", "SSL_CERT_DIR": "/nowhere"})


def test_cs2_watch():
    """Asks after the player closes a CS2 they played in; not after a short run, a recording's or a headless one's."""
    played = csdm.PLAYED
    watch = csdm.Cs2Watch()
    assert not watch.update({10: 100}, set(), 200) and not watch.update({10: 100}, set(), 100 + played)
    assert watch.update({}, set(), 103 + played) and not watch.update({}, set(), 106 + played)  # once
    watch.update({11: 100}, set(), 101)
    assert not watch.update({}, set(), 100 + played - 10)  # only opened for a moment
    for ours in ({12}, set()):  # a recording's CS2, also when the recording is over before CS2 has closed
        watch.update({12: 100}, ours, 200)
    assert not watch.update({}, set(), 200 + played)
    # the player starts their own CS2 while a recording's is still closing: theirs counts, the recording's does not
    watch.update({13: 100}, {13}, 200)
    watch.update({13: 100, 14: 201}, {13}, 203)
    assert not watch.update({14: 201}, set(), 206) and watch.update({}, set(), 201 + played)
    # a pid used again by a new CS2 is a new run
    watch.update({15: 100}, set(), 100 + played)
    assert watch.update({15: 105 + played}, set(), 106 + played)

    with tempfile.TemporaryDirectory() as tmp:
        cs2 = Path(tmp) / "cs2"
        cs2.symlink_to(shutil.which("sleep"))  # a process is called by the name of the file it runs
        game = subprocess.Popen([cs2, "30"])
        try:
            assert abs(csdm.cs2_runs()[game.pid] - csdm.uptime()) < 5 and not csdm.headless(game.pid)
        finally:
            game.kill()
            game.wait()
        # a gamescope without a screen (as write_launcher starts) and one with: only the first is not the player's
        for backend, alone in (("headless", True), ("wayland", False)):
            scope = subprocess.Popen(["bash", "-c", f'exec -a gamescope "$0" -c "import subprocess; subprocess.run([\'{cs2}\', \'30\'])" --backend {backend}',
                                      sys.executable])
            try:
                for _ in range(50):
                    if child := [p for p in csdm.cs2_runs() if p != game.pid]:
                        break
                    time.sleep(0.1)
                assert len(child) == 1 and csdm.headless(child[0]) == alone
            finally:
                subprocess.run(["pkill", "-P", str(scope.pid)])
                scope.kill()
                scope.wait()


def test_remote():
    """Talking to the server: a token that ran out is renewed, a cancelled license is forgotten, offline is said."""
    import http.server
    import threading
    import remote
    seen, replies = [], {}

    class Server(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers.get("Authorization"), body))
            status, answer = replies[self.path].pop(0) if isinstance(replies[self.path], list) else replies[self.path]
            data = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    saved = remote.SERVER, remote.LICENSE, remote.token
    with tempfile.TemporaryDirectory() as tmp:
        try:
            remote.SERVER, remote.LICENSE, remote.token = f"http://127.0.0.1:{server.server_port}", Path(tmp) / "license.json", None
            remote.answers.clear()
            replies["/v1/activate"] = (200, {"token": "t1", "activation": "a1", "expires_in": 60})
            remote.activate(" MONTCS-KEY ")
            assert remote.licensed() and oct(remote.LICENSE.stat().st_mode)[-3:] == "600"
            assert json.loads(remote.LICENSE.read_text()) == {"key": "MONTCS-KEY", "activation": "a1"}
            # the token ran out: renewed with the key, and the plan asked again
            replies["/v1/plan"] = [(401, {"detail": "Sign in again"}), (200, {"line": None, "n": 1})]
            replies["/v1/token"] = (200, {"token": "t2", "activation": "a1", "expires_in": 60})
            assert remote.plan({"q": 1}) == {"line": None, "n": 1}
            assert [(path, auth) for path, auth, _ in seen[-3:]] == [("/v1/plan", "Bearer t1"), ("/v1/token", None), ("/v1/plan", "Bearer t2")]
            asked = len(seen)
            answer = remote.plan({"q": 1})  # the same question again: answered from memory, and a copy
            answer["n"] = 2
            assert len(seen) == asked and remote.plan({"q": 1})["n"] == 1
            # the license was cancelled: the server's reason is shown, and the key has to be entered again
            replies["/v1/plan"] = [(403, {"detail": "This license is not active any more."})]
            try:
                remote.plan({"q": 2})
                raise AssertionError("planned without a license")
            except remote.Refused as error:
                assert str(error) == "This license is not active any more." and not remote.licensed()
                assert remote.why_forgotten == str(error)  # what the sign-in window says
            try:
                remote.plan({"q": 3})
                raise AssertionError("planned without a license")
            except ValueError as error:
                assert "license key" in str(error)
            # no server to reach
            server.shutdown()
            server.server_close()
            remote.token = "t3"
            try:
                remote.plan({"q": 4})
                raise AssertionError("no error offline")
            except ValueError as error:
                assert str(error) == remote.OFFLINE
        finally:
            remote.SERVER, remote.LICENSE, remote.token = saved
            remote.answers.clear()

def test_lengths():
    """The lengths offered are ones the planner takes, and how long is too long follows the one chosen."""
    import app
    assert edit.MIN_SECONDS in edit.LENGTHS and all(edit.SHORTEST_VIDEO <= s <= edit.LONGEST_VIDEO for s in edit.LENGTHS)
    assert [app.length_words(s) for s in (edit.MIN_SECONDS, 45, 120)] == ["one-minute", "45-second", "2-minute"]
    assert edit.longest(edit.MIN_SECONDS) == edit.MAX_SECONDS and edit.longest(30) == 44 and edit.longest(180) == 266
    for wrong in (5, 3600, 60.0, True, "60"):
        try:
            app.choose({"seconds": wrong})
            raise AssertionError(f"took {wrong!r} seconds")
        except ValueError as error:
            assert "seconds" in str(error)


def test_looks():
    """MontCS's looks, as the look editor sets them, are the presets they stand for: a copy of one looks the same."""
    import app
    for name, look in edit.LOOKS.items():
        preset = edit.PRESETS[name]
        assert preset["grade"] == [look[k] for k in ("contrast", "saturation", "gamma", "tone", "fade")]
        assert [look[k] for k in ("glow", "shine", "clarity")] == [preset[k] for k in ("glow", "shine", "clarity")]
        assert set(look) - {"name"} == edit.LOOK_KEYS and look["name"] == name.title() and edit.reserved(f" {name.upper()} ")
        assert (look["speed"], look["blur"], look["shots"], look["uses"]) == (preset["timing"], preset["shutter"], preset["shots"], preset["repeat"])
        assert (look["zoom"], look["shake"], look["flash"]) == (preset["zoom"], preset["shake"], preset["flash"])
        assert look["guncam"] == preset["guncam"][0] and edit.ORDINARY[look["drop"]][0] == preset["drop"][0]
        assert sorted(set(edit.ORDINARY[c] for c in look["cuts"])) == sorted(set(preset["transitions"]))
        assert preset["color"].startswith(edit.grade(look["contrast"], look["saturation"], look["gamma"]))
        assert ("colorbalance" in preset["color"]) == bool(look["tone"])
        assert np.isclose(eval(preset["vignette"].split("=")[1].replace("PI", "np.pi")), look["corners"] * np.pi / 4)
        assert preset["sharpen"] == f"unsharp=5:5:{look['sharpen']:g}"
    for wrong in ({"look": "neon"}, {"look": {"speed": "snap", "filter": "drawtext"}}, {"look": {"speed": "snap"}, "style": "velocity"},
                  {"look": {**edit.LOOKS["velocity"], "name": "velocity"}}):  # MontCS's names are its own
        try:
            app.choose(wrong)
            raise AssertionError(f"took {wrong!r}")
        except ValueError as error:
            assert "preset" in str(error)
    assert app.look_name({"look": {"name": "Night/ops <1>"}}) == "Nightops 1" and app.look_name({}) == "Your own preset"
    assert edit.look_off(edit.LOOKS["velocity"]) == []
    assert edit.look_off({"moves": ["gun"], "scope": False, "killfeed": False}) == ["portal", "dive", "radar", "flick", "burn", "scope", "killfeed"]


def test_keeping_looks():
    """Looks of one's own are kept with the library, whole, with names of their own, and only when usable."""
    import app
    mine = {**edit.LOOKS["velocity"], "name": " Night  ops ", "zoom": 0.12}
    assert edit.check_look(mine)["name"] == "Night ops" and "filter" not in edit.check_look({**mine, "filter": "x"})
    old = edit.check_look({k: v for k, v in mine.items() if k not in edit.ADDED})  # shared before there were these
    assert {k: old[k] for k in edit.ADDED} == edit.ADDED and old["zoom"] == 0.12
    for wrong in ({"name": "CINEMATIC"}, {"name": " "}, {"zoom": 0.5}, {"zoom": True}, {"glow": 2}, {"base": 2}, {"headshot": 2.1}, {"zoom_headshot": 0.9}, {"shake_headshot": True}, {"moves": ["cut"]}, {"moves": None}, {"killfeed": 1}, {"others": 1}, {"clans": None}, {"scope": 1}, {"uses": 3}, {"cuts": []},
                  {"cuts": ["portal"]}, {"cuts": ["cut", "cut"]}, {"cuts": [{}]}, {"speed": "warp"}, {"guncam": "drone"}, {"intro": "bars"}, {"outro": "slow"}, {"intro": None}):
        try:
            edit.check_look({**mine, **wrong})
            raise AssertionError(f"kept {wrong!r}")
        except ValueError:
            pass
    with tempfile.TemporaryDirectory() as tmp:
        keep, app.LOOKS = app.LOOKS, Path(tmp) / "looks.json"
        client, app.PORT = app.app.test_client(), 5999
        url, host = f"/looks?t={app.TOKEN}", {"Host": "127.0.0.1:5999"}
        try:
            assert client.get(url, headers=host).get_json() == {"looks": {}, "default": None, "kept": False}
            kept = client.put(url, json={"looks": {"own-a1": mine}, "default": "own-a1"}, headers=host).get_json()
            assert kept["looks"]["own-a1"]["name"] == "Night ops" and kept["default"] == "own-a1" and kept["kept"]
            assert client.get(url, headers=host).get_json() == {**kept, "formats": None}
            before = {"looks": {"own-a1": {k: v for k, v in kept["looks"]["own-a1"].items() if k not in ("glow", "moves")}}, "default": "own-a1"}
            app.LOOKS.write_text(json.dumps(before))  # kept by an app from before glow: read with it, switched off
            assert client.get(url, headers=host).get_json() == {**kept, "formats": None}
            before["looks"]["own-a1"]["formats"] = ["landscape"]  # kept while presets had them: for the page to keep now
            app.LOOKS.write_text(json.dumps(before))
            assert client.get(url, headers=host).get_json() == {**kept, "formats": ["landscape"]}
            for wrong in ({"looks": {"own-a1": mine, "own-b2": {**mine, "name": "night OPS"}}, "default": "velocity"},  # the same name
                          {"looks": {"own-a1": mine}, "default": "own-zz"}, {"looks": {"../x": mine}, "default": "velocity"}, []):
                assert client.put(url, json=wrong, headers=host).status_code == 400
            assert client.get(url, headers=host).get_json() == {**kept, "formats": ["landscape"]}  # nothing kept from those
        finally:
            app.LOOKS = keep


def test_tidy_beats():
    true = 0.31 + np.arange(200) * 60 / 88
    heard = np.delete(np.round(true / 0.02) * 0.02, [50, 51, 120])  # 20 ms steps, three missed beats
    tidy = edit.tidy_beats(heard[2:], true[-1] + 2)
    assert np.abs(tidy[:, None] - true).min(axis=0).max() < 1 / 120  # within half an output frame
    # a stretch heard in double time, and a stray beat right after a real one, do not make the beats any faster
    extra = np.sort(np.concatenate([true, (true[150:171] + true[151:172]) / 2, [true[60] + 0.08]]))
    assert np.allclose(np.diff(edit.tidy_beats(extra, true[-1] + 0.1)), 60 / 88, atol=0.01)


def test_fit():
    for size in (10, 25, 50, 100):
        for seconds in (20, 68, 180):
            video, audio, _, _ = edit.fit(size, seconds)
            assert (video + audio) * seconds / 8e6 <= size
    assert edit.fit(100, 68)[2:] == (1080, 60) and edit.fit(10, 68)[2] < 1080


def test_used_clips():
    """Only published videos use up their clips, and unpublished ones only lend theirs when fresh ones run out."""
    import app
    with tempfile.TemporaryDirectory() as tmp:
        app.OUT = Path(tmp)
        (app.OUT / "a b-vertical.mp4").touch()
        (app.OUT / "a b-vertical-10MB.mp4").touch()
        (app.OUT / "a b.json").write_text(json.dumps({"clips": ["x"], "song": "s"}))
        (app.OUT / "old-landscape.mp4").touch()  # made before videos kept a list
        (app.OUT / "gone.json").write_text(json.dumps({"clips": ["y"]}))  # its video was deleted by hand
        found = {v["name"]: v for v in app.videos()}
        assert found["a b"]["clips"] == ["x"] and len(found["a b"]["files"]) == 2 and found["old"]["clips"] == []
        assert "y" not in [c for v in found.values() for c in v["clips"]]
        app.CAPTURE = Path(tmp) / "capture.json"
        app.matches = lambda: [{"clips": [{"id": i, "demo": "d", "start": 1, "end": 2, "kills": [1, 2], "tags": ["2x headshot"]} for i in "xz"]}]
        assert app.capture() == dict.fromkeys(csdm.CAPTURE_KINDS, "all") | {"2k": "headshots"}  # until it is set
        assert [(c["used"], c["reused"]) for c in app.library()] == [(False, True), (False, False)]
        (app.OUT / "a b.json").write_text(json.dumps({"clips": ["x"], "published": True}))
        assert [(c["used"], c["reused"]) for c in app.library()] == [(True, False), (False, False)]
        app.CAPTURE.write_text(json.dumps(dict.fromkeys(csdm.CAPTURE_KINDS, "all") | {"2k": "off"}))
        assert [c["id"] for c in app.library()] == ["x"]  # not a kind to record any more, but a video has it

        app.CAPTURE.unlink()
        app.NEVER, port, app.PORT = Path(tmp) / "never.json", app.PORT, 5999
        never = lambda i, on: app.app.test_client().post(f"/clips/{i}/never?t={app.TOKEN}", json={"never": on}, headers={"Host": "127.0.0.1:5999"}).status_code
        says = lambda: [(c["id"], c["captured"], c["never"]) for c in app.library()]
        try:
            assert never("z", True) == 200 and says() == [("x", True, False), ("z", False, True)]  # it stays in the library, to take it back
            assert never("z", False) == 200 and says()[1] == ("z", True, False) and never("gone", True) == 404
        finally:
            app.PORT = port


def test_video_follows_capture():
    """A video is only made of the kinds of clips the person picked, also where others are recorded."""
    import app
    names = ("library", "songs", "find_song", "read_beats")
    keep, plan, sent = {n: getattr(app, n) for n in names}, app.remote.plan, []
    choices = []
    clip = lambda i, captured: {**dict.fromkeys(app.PLAN_FIELDS, 0), "id": i, "used": False, "captured": captured}
    there = [clip("picked", True), clip("other kind", False)]
    app.library, app.songs = lambda: there, lambda: [{"id": "s", "name": "S", "uses": 0}]
    app.find_song, app.read_beats = lambda s: s, lambda s: {"beats": [], "bars": [], "drop": 0, "peaks": [], "duration": 0}

    def answer(question):
        sent.append([c["id"] for c in question["clips"]])
        choices.append(question["choice"])
        return {"line": None, "seconds": 0, "song": "s", "style": "velocity", "preset": {}}
    app.remote.plan = answer
    try:
        app.choose({"order": ["other kind", "picked"]})  # also when it was put in by hand before
        gone = there.pop(0)
        assert "kinds you capture" in app.choose({})["problem"]
        assert sent == [["picked"], []]
        # the server gets a preset of one's own without what it does not know, and that as effects switched off
        there.append(gone)
        app.choose({"look": {**edit.LOOKS["cinematic"], "name": "Mine", "moves": ["gun"], "killfeed": False}})
        asked = next(c for c in choices if c.get("look"))
        assert set(asked["look"]) == edit.LOOK_KEYS - edit.CLIENT_KEYS and asked["timing"] is None
        assert set(asked["off"]) == {*edit.moves.MOVES, "killfeed", "scope"} - {"gun"}
    finally:
        app.remote.plan = plan
        for n, was in keep.items():
            setattr(app, n, was)


def test_library():
    """What the library says: a clip's recordings as their files are, pictures of them, and how a video was made."""
    import app
    names = ("DATA", "OUT", "THUMBS", "MUSIC", "DEMOS", "library", "clip_file", "matches")
    keep, port = {n: getattr(app, n) for n in names}, app.PORT
    plan = PLANS["preview"][0]["shots"][:2]
    clip = {"id": "d_200_520", "demo": "d", "start": 200, "end": 520, "kills": [392, 400], "map": "de_nuke", "date": "2026-12-10", "round": 3,
            "weapons": ["AK-47"], "tags": [], "score": 1, "used": False, "reused": True, "captured": True, "never": False, "clip": Path("d.mp4")}
    with tempfile.TemporaryDirectory() as tmp:
        app.DATA = Path(tmp)
        app.OUT, app.THUMBS, app.MUSIC, app.DEMOS = (app.DATA / n for n in ("out", "thumbs", "music", "demos"))
        for folder in (app.OUT, app.THUMBS, app.MUSIC, app.DEMOS, app.DATA / "clips"):
            folder.mkdir()
        app.clip_file = lambda c: app.DATA / "clips" / f"{c['id']}{'_' + c['cam'] if c.get('cam') else ''}.mp4"
        app.library, app.matches, app.PORT = lambda: [clip], lambda: [], 5999
        made = app.clip_file({**clip, "cam": "rifle"})
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=4", "-c:v", "mpeg4", str(made)], check=True)
        app.clip_file(clip).write_bytes(b"not a video")
        shutil.copy(made, app.OUT / "v-vertical.mp4")
        (app.MUSIC / "s.m4a").touch()
        (app.MUSIC / "s.name").write_text("Song")
        (app.MUSIC / "s.m4a.beats.json").write_text(json.dumps({"bpm": 120, "beats": [0, 1], "drop": 0}))
        shots = [{**s, "emphasis": False} for s in plan]
        best = {"line": {"shots": shots, "start": shots[0]["times"][0], "end": shots[-1]["times"][-1]}, "song": "s", "style": "velocity",
                "preset": {"timing": "snap"}, "minimum": 61, "clips": [clip, clip]}
        recipe = app.recipe(best, {})
        (app.OUT / "v.json").write_text(json.dumps({"clips": [clip["id"]], "song": "s", "made": recipe}))
        client = app.app.test_client()
        get = lambda path: client.get(f"{path}?t={app.TOKEN}", headers={"Host": "127.0.0.1:5999"})
        try:
            first, gun = get("/clips/d_200_520").json["recordings"]
            assert first["angle"] is None and "could not read" in first["failed"] and "width" not in first
            assert (gun["angle"], gun["shape"], gun["width"], gun["height"], gun["fps"], gun["seconds"]) == ("rifle", "whole", 320, 180, 30, 4)
            assert get("/clips/other").status_code == 404
            assert get(f"/thumb/clips/{made.name}").data[:2] == get("/thumb/out/v-vertical.mp4").data[:2] == b"\xff\xd8"
            assert [get(f"/thumb/{p}").status_code for p in ("clips/none.mp4", "out/v.json", "music/s.m4a")] == [404] * 3
            assert get(f"/files/clips/{made.name}").data == made.read_bytes()
            found = get("/videos/v").json
            assert found["made"] == recipe and found["files"][0]["width"] == 320
            assert "made" not in get("/state").json["videos"][0]  # asked for every second
            assert recipe["song"]["drop"] == plan[1]["times"][1] and recipe["look"]["name"] == "Velocity"
            assert [(s["at"], s["transition"], s["map"]) for s in recipe["shots"]] == [(0, None, "de_nuke"), (
                plan[1]["times"][0] - plan[0]["times"][0], "white", "de_nuke")]
        finally:
            for n, was in keep.items():
                setattr(app, n, was)
            app.PORT = port


def test_folders():
    """Moving a folder takes its files along with their dates, leaves the person's own, and says when its drive is gone."""
    import app
    import folders
    keep, port, library = csdm.DATA, app.PORT, app.library
    def say(*_, **__):  # as a job's progress
        csdm.go_on()
    demo = "a" * 64

    def refused(kind, path, why):
        try:
            folders.check(kind, path)
        except ValueError as error:
            assert why in str(error), error
        else:
            raise AssertionError(f"{path} was taken")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        csdm.DATA, app.PORT, app.library = tmp / "data", 5999, lambda: []
        ask = lambda path, **how: app.app.test_client().open(f"{path}?t={app.TOKEN}", headers={"Host": "127.0.0.1:5999"}, **how)
        go = lambda kind, path: folders.move(kind, folders.check(kind, path and str(path)), say)
        try:
            folders.prepare()
            place, one, two = csdm.DATA / "demos", tmp / "one", tmp / "two"
            for f in (one, two, tmp / "songs"):
                f.mkdir()
            (place / f"{demo}.dem").write_text("demo")
            os.utime(place / f"{demo}.dem", (1000, 1000))
            (one / "mine.dem").write_text("the person's own")
            (one / "other.part").touch()
            go("demos", one)
            assert place.resolve() == one and (one / f"{demo}.dem").stat().st_mtime == 1000 and not list(csdm.DATA.glob("demos.*"))
            assert folders.leftovers() == []  # another program's download is not ours to delete
            refused("music", str(one), "Your demos are in that folder")
            refused("demos", str(one), "already in that folder")
            refused("clips", str(csdm.DATA / "preview"), "not there")
            refused("clips", str(csdm.DATA), "its own files")
            refused("clips", None, "already in that folder")
            # another file by the same name: nothing changes
            (two / f"{demo}.dem").write_text("not that demo")
            try:
                go("demos", two)
                raise AssertionError("wrote over a file")
            except RuntimeError as error:
                assert "same names" in str(error)
            assert place.resolve() == one and (one / f"{demo}.dem").read_text() == "demo" and (two / f"{demo}.dem").read_text() == "not that demo"
            (two / f"{demo}.dem").unlink()
            # as on another drive: copied, with its date
            link, os.link = os.link, lambda *_: (_ for _ in ()).throw(OSError("another drive"))
            try:
                go("demos", two)
            finally:
                os.link = link
            assert (two / f"{demo}.dem").stat().st_mtime == 1000 and sorted(f.name for f in one.iterdir()) == ["mine.dem", "other.part"]
            # the drive is gone, but its mount point is still there
            shutil.move(two, tmp / "unplugged")
            two.mkdir()
            assert folders.missing("demos") and ask("/state").json["folders"][0] == {"kind": "demos", "path": str(two), "picked": True, "missing": True}
            for path in ("/draft", "/start", "/export"):
                assert "demos folder is not there" in ask(path, method="POST", json={}).json["error"]
            folders.prepare()
            assert list(two.iterdir()) == []
            go("demos", tmp / "unplugged")  # where its files are now
            assert (place / f"{demo}.dem").read_text() == "demo"
            go("demos", None)
            assert not place.is_symlink() and [f.name for f in place.iterdir()] == [f"{demo}.dem"] and list((tmp / "unplugged").iterdir()) == []
            # killed between the two renames
            place.rename(csdm.DATA / "demos.new")
            folders.prepare()
            assert (place / f"{demo}.dem").exists()
            csdm.cancelled.set()
            try:
                go("demos", one)
                raise AssertionError("moved although cancelled")
            except csdm.Cancelled:
                assert not place.is_symlink() and (place / f"{demo}.dem").exists() and not (one / f"{demo}.dem").exists()
        finally:
            csdm.cancelled.clear()
            csdm.DATA, app.PORT, app.library = keep, port, library


def test_guncam():
    import guncam
    # the gun camera sits at the player's right shoulder and looks where they look
    for yaw, right in ((0, (0, -1)), (90, (1, 0))):
        me = {t: {"x": 0, "y": 0, "z": 0, "yaw": yaw, "pitch": 0, "is alive": 1, "is ducking": 0} for t in range(100, 140)}
        tick, x, y, z, pitch, cam_yaw = guncam.track(me, 100, 139, "rifle")[5]
        a = guncam.ANGLES["rifle"]
        ahead = (np.cos(np.radians(yaw)), np.sin(np.radians(yaw)))
        assert np.allclose([x, y], np.multiply(ahead, a["ahead"]) + np.multiply(right, a["right"]), atol=0.01)
        assert z == moves.EYES + a["up"] and abs(cam_yaw - yaw - a["toward"]) < 1 and tick == 105
        assert abs(pitch - a["tilt"]) < 1
        # what the player aims at is in the vertical video: the middle 608 of 1920 columns. fov is for a 4:3 picture
        half = np.tan(np.radians(a["fov"] / 2)) * (16 / 9) / (4 / 3)
        assert abs(np.tan(np.radians(a["toward"])) / half) < 0.8 * 608 / 1920
    # the face camera turns round to look back at the player
    assert abs(guncam.track(me, 100, 139, "face")[0][5] % 360 - (90 + 180 - 10.3)) < 1
    # camera moves join csdm's own actions of the right sequence, in tick order
    seqs = [{"actions": [{"cmd": "a", "tick": 96}, {"cmd": "b", "tick": 200}]}, {"actions": [{"cmd": "c", "tick": 96}]}]
    merged = guncam.merge(seqs, {"2": guncam.actions([(150, 1, 2, 3, 4, 5), (151, 1, 2, 3, 4, 6)], "rifle")})
    assert merged[0]["actions"] == [{"cmd": "a", "tick": 96}, {"cmd": "b", "tick": 200}]
    assert [a["tick"] for a in merged[1]["actions"]] == [96, 150, 150, 150, 151, 151]
    assert [a["cmd"] for a in merged[1]["actions"]][2:] == [f"fov_cs_debug {guncam.ANGLES['rifle']['fov']}", "spec_goto 1 2 3 4 5", "spec_goto 1 2 3 4 6", "fov_cs_debug 0"]
    # the camera is put where the player is `lead` ticks later
    moving = {t: {"x": t, "y": 0, "z": 0, "yaw": 0, "pitch": 0, "is alive": 1, "is ducking": 0} for t in range(100, 140)}
    guncam.ANGLES["test"] = {**guncam.ANGLES["face"], "lead": 4}
    assert guncam.track(moving, 100, 120, "test")[0][1] == 104 + guncam.ANGLES["face"]["ahead"]
    del guncam.ANGLES["test"]
    # the slow intro follows round a corner within half a body (16) of the way the player walked, and stays behind who stands still
    spot = lambda x, y: {**moving[100], "x": x, "y": y}
    corner = {t: spot(min(3 * t, 600), max(3 * t - 600, 0)) for t in range(1, 401)}
    seen = guncam.trail(corner, 150, 330)
    assert [t for t, *_ in seen] == list(range(150, 331))
    assert all(min(abs(y), abs(x - 600)) < 16 and np.hypot(x - corner[t]["x"], y - corner[t]["y"]) > 75 for t, x, y, *_ in seen)
    assert max(np.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(seen, seen[1:])) < 6
    assert all(abs(x + guncam.TRAIL) < 4 and abs(yaw_) < 1 for _, x, _, _, _, yaw_ in guncam.trail({t: spot(0, 0) for t in range(1, 401)}, 150, 330))
    respawned = {t: spot(5000, 0) if t < 140 else spot(3 * (t - 140), 0) for t in range(1, 401)}
    assert all(x < 1000 for _, x, *_ in guncam.trail(respawned, 150, 330)) and guncam.trail({}, 150, 330) == []
    # the frozen fly-in starts where the player came from and looks at them; someone who stands still is flown at from behind
    walk = {t: {**moving[100], "x": 4 * (t - 100)} for t in range(100, 200)}
    for states, x in ((walk, 0), ({t: moving[100] for t in range(100, 200)}, -100)):
        first, last, moves_ = guncam.fly(states, 100, 200)
        goto = [float(v) for v in next(a["cmd"] for a in moves_ if a["cmd"].startswith("spec_goto")).split()[1:]]
        assert 100 <= first < last <= 201 and x <= goto[0] < x + 20 and abs(goto[4]) < 1  # at most a tick closer than the line starts
        # it arrives in their head, where that is by then, just as the pictures are full
        go, stop = (next(a["tick"] for a in moves_ if a["cmd"] == c) for c in ("+forward", "-forward"))
        there = states[stop]
        head = [there["x"], there["y"], there["z"] + guncam.EYES - guncam.DUCK * bool(there["is ducking"])]
        assert abs(guncam.flown(stop - go) - np.linalg.norm(np.subtract(head, goto[:3]))) < 0.1
        fps = guncam.fly_fps({"start": first, "end": last})
        assert 0 <= (stop - first - guncam.FLY_CUT) * fps / 64 - guncam.FLY_FRAMES < 1
        placed, free = (max(a["tick"] for a in moves_ if a["cmd"].startswith("spec_goto")), next(a["tick"] for a in moves_ if a["cmd"] == "cl_demo_freecam 1"))
        assert placed < free and moves_[-1]["cmd"] == "cl_demo_freecam 0"
    assert guncam.fly({}, 100, 200) is None
    long = {"start": 1000, "end": 2000, "kills": [1192, 1872]}  # the intro and outro cameras record only what they show
    assert [guncam.film(long, a) for a in ("slow", "away", "victim", "orbit")] == [(1000, 1224), (1616, 2000), (1616, 2000), (1000, 2000)]
    shot = {"start": 10, "end": 20}
    assert csdm.clip_path("d", "p", shot) != csdm.clip_path("d", "p", {**shot, "cam": "rifle"})
    assert csdm.clip_path("d", "p", {**shot, "cam": "rifle"}).name == "d_p_10_20_rifle.mp4"


def test_to_record():
    """A shot needs recording until the picture chosen for it is there, but not a gun cam CS2 could not film."""
    import app
    with tempfile.TemporaryDirectory() as tmp:
        app.clip_file = lambda c: Path(tmp) / f"{c['id']}{c.get('cam', '')}.mp4"
        shot = {"id": "x", "clip": Path(tmp) / "x.mp4", "camera": None}
        filmed = {**shot, "camera": {"shape": "whole", "angle": "face"}}
        assert len(app.to_record([shot])) == 1 and len(app.to_record([filmed])) == 2
        (Path(tmp) / "x.mp4").touch()
        assert not app.to_record([shot]) and [c["cam"] for c in app.to_record([filmed])] == ["face"]
        app.broken["x", "face"] = "why"
        assert not app.to_record([filmed]) and app.why_broken(filmed) == "why" and not app.why_broken(shot)
        app.broken.clear()
        (Path(tmp) / "xface.mp4").touch()
        assert not app.to_record([filmed])


def test_more_clips():
    """A video that has all its clips does not stop others from being recorded: all there are, or a new match's."""
    import app
    names = ("library", "choose", "matches", "songs", "submit", "clip_file", "prepare_previews", "prepare_cameras", "fetch_matches")
    keep, recorder, running = {n: getattr(app, n) for n in names}, csdm.record, csdm.cs2_running
    with tempfile.TemporaryDirectory() as tmp:
        clip = lambda i, demo, used=False, captured=True: {"id": i, "demo": demo, "start": 0, "end": 64, "used": used, "captured": captured, "clip": Path(tmp) / f"{i}.mp4"}
        there = [clip("video", "old"), clip("spare", "old"), clip("gone", "old"), clip("published", "old", True), clip("other kind", "old", captured=False)]
        asked, tasks = [], []

        def record(demo, _player, group, _progress):
            asked.extend(c["id"] for c in group)
            for c in group:
                if c["id"] != "gone":  # CS2 cannot play this one: it must not be tried for ever
                    c["clip"].touch()

        def fetch(_progress):
            there.append(clip("new", "fetched"))
            return "Added 1 new match."
        app.library, app.matches = lambda: there, lambda: [{"id": d} for d in {c["demo"] for c in there}]
        app.choose = lambda body: {"clips": [{**there[0], "camera": None}], "problem": ""}
        app.clip_file, app.songs, app.fetch_matches = lambda c: c["clip"], lambda: ["song"], fetch
        app.prepare_previews = app.prepare_cameras = lambda *a: None
        app.submit = lambda kind, label, task, **extra: tasks.append(task) or "{}"
        csdm.record, csdm.cs2_running = record, lambda: False
        try:
            client, app.PORT = app.app.test_client(), 5999

            def start(**body):
                asked.clear()
                answer = client.post(f"/start?t={app.TOKEN}", json=body, headers={"Host": "127.0.0.1:5999"})
                if answer.status_code == 200:
                    tasks.pop()(lambda *a, **k: None)
                return answer.status_code, sorted(asked)
            there[0]["clip"].touch()
            assert start() == (200, [])  # as before: the video has all it needs
            assert start(fetch=True, more="new") == (200, ["new"])
            assert start(more="all") == (200, ["gone", "spare"]) and start(more="all") == (200, ["gone"])  # tried again when asked again
            assert start(more="everything")[0] == 400
            # too short a video is not recorded, however often matches are checked for; the clips of new ones are
            there[0]["clip"].unlink()
            there.pop()
            app.choose = lambda body: {"clips": [{**there[0], "camera": None}], "problem": "You are 49 seconds of clips short."}
            app.fetch_matches = lambda progress: "No new matches."
            assert start(fetch=True) == start(fetch=True, more="new") == (200, [])
            app.fetch_matches = fetch
            (Path(tmp) / "new.mp4").unlink()
            assert start(fetch=True, more="new") == (200, ["new"])
        finally:
            for n, was in keep.items():
                setattr(app, n, was)
            csdm.record, csdm.cs2_running = recorder, running
            app.broken.clear()


def test_unprepared():
    """A recorded gun cam used in another way needs other small copies, unless it cannot be used."""
    import app
    with tempfile.TemporaryDirectory() as tmp:
        app.clip_file = lambda c: Path(tmp) / f"{c['id']}{c.get('cam', '')}.mp4"
        app.PREVIEW = Path(tmp) / "preview"
        app.PREVIEW.mkdir()
        whole, switch = ({"id": "x", "clip": Path(tmp) / "x.mp4", "camera": {"shape": s, "angle": "face"}} for s in ("whole", "switch"))
        assert not app.unprepared([whole, switch, {**whole, "camera": None}])  # not recorded yet: to_record's work
        for name in ("xface.mp4", "xface_switch.mp4", "preview/x-face-switch.mp4"):
            (Path(tmp) / name).touch()
        assert not app.unprepared([whole, switch])  # joining needs the first-person recording too
        whole["clip"].touch()
        os.utime(whole["clip"], (1000, 1000))  # before it was joined, whatever the clock's steps are
        assert app.unprepared([whole, switch]) == [whole]
        (Path(tmp) / "preview/x-face.mp4").touch()
        later = (Path(tmp) / "preview/x-face.mp4").stat().st_mtime + 10
        os.utime(whole["clip"], (later, later))  # first person recorded again: only what is joined from it is old
        assert app.unprepared([whole, switch]) == [switch]
        (Path(tmp) / "preview/x-face.mp4").unlink()
        (Path(tmp) / "xface_switch.mp4").unlink()
        assert app.unprepared([whole, switch]) == [whole, switch]  # exporting needs the joined recording too
        app.broken["x", "face"] = "why"
        assert not app.unprepared([whole, switch])
        app.broken.clear()
        (Path(tmp) / "xface.mp4").unlink()
        assert app.footage(whole)[0].name == "xface.mp4"  # never first person in its place


def test_prepare_again():
    """Clips prepared by an older version get new small copies, and keep the old ones until those are there."""
    import app
    keep = app.PREVIEW, app.is_recorded, app.find_offers, edit.make_preview
    with tempfile.TemporaryDirectory() as tmp:
        app.PREVIEW, app.is_recorded, studied = Path(tmp), lambda c: True, []
        app.find_offers = lambda demo, clips, progress, later: studied.extend(c["id"] for c in clips)
        edit.make_preview = lambda clip, out: Path(f"{out}.mp4").write_text("new")
        try:
            for i, version in (("old", moves.VERSION - 1), ("now", moves.VERSION)):
                (Path(tmp) / f"{i}.json").write_text(json.dumps({"version": version}))
                for name in (i, f"{i}-rifle"):
                    (Path(tmp) / f"{name}.mp4").write_text("old")
            app.prepare_previews([{"id": i, "demo": "d", "used": False, "clip": Path(tmp) / "none.mp4"} for i in ("old", "now")], lambda *a, **k: None)
            assert studied == ["old"] and {f.stem: f.read_text() for f in Path(tmp).glob("*.mp4")} == {"old": "new", "now": "old", "now-rifle": "old"}
        finally:
            app.PREVIEW, app.is_recorded, app.find_offers, edit.make_preview = keep


def test_restart_while_preparing():
    """Closing the app stops preparing clips after the one it is at, and an engine started meanwhile waits for that."""
    import app
    keep, data = (app.PREVIEW, app.is_recorded, app.find_offers, edit.make_preview), csdm.DATA
    with tempfile.TemporaryDirectory() as tmp:
        app.PREVIEW, app.is_recorded, csdm.DATA, made, studied = Path(tmp), lambda c: True, Path(tmp), [], []
        app.find_offers = lambda demo, clips, progress, later: studied.append(demo)
        edit.make_preview = lambda clip, out: (made.append(clip), csdm.cancelled.set())
        try:
            try:
                app.prepare_previews([{"id": str(i), "demo": "d", "used": False, "clip": Path(str(i))} for i in range(3)], lambda *a, **k: csdm.go_on())
                raise AssertionError("went on although cancelled")
            except csdm.Cancelled:
                pass
            assert made == [Path("0")] and not studied
            before = csdm.lock_data()
            try:
                csdm.lock_data(wait=0)
                raise AssertionError("two engines at once")
            except SystemExit:
                pass
            threading.Timer(0.5, before.close).start()
            csdm.lock_data(wait=10).close()
        finally:
            csdm.cancelled.clear()
            app.PREVIEW, app.is_recorded, app.find_offers, edit.make_preview = keep
            csdm.DATA = data


def job_done(app, job, wait=10):
    """Waits for a job of the engine to be over, and gives its state."""
    until = time.monotonic() + wait
    while job["state"] in ("waiting", "running"):
        assert time.monotonic() < until, job
        time.sleep(0.02)
    return job["state"]


def test_cancel():
    """A job ends when it is cancelled, with the program it runs and what it had put there; the next one is left alone."""
    import app
    port, app.PORT = app.PORT, 5999
    post = lambda job: app.app.test_client().post(f"/jobs/{job['id']}/cancel?t={app.TOKEN}", headers={"Host": "127.0.0.1:5999"}).status_code
    worker = threading.Thread(target=app.worker, daemon=True)
    before, undone, failures = len(app.jobs), [], []
    with tempfile.TemporaryDirectory() as tmp:
        child = Path(tmp) / "child"

        def slow(progress):
            progress("Slow", expect=60)
            try:
                csdm.run(["sh", "-c", f"sleep 60 & echo $! > {child}; wait"])  # it started a program of its own
            except Exception as error:  # what a job does with a clip that fails
                failures.append(error)
        try:
            first, second = app.submit("music", "One", slow, lambda: undone.append(1)), app.submit("music", "Two", slow, lambda: undone.append(2))
            third = app.submit("music", "Three", lambda progress: progress("Fast") or "Done.")
            assert post(second) == 200 and second["state"] == "cancelled" and undone == [2]  # it had not begun
            worker.start()
            until = time.monotonic() + 5
            while not (child.exists() and child.read_text().strip()):
                assert time.monotonic() < until
                time.sleep(0.02)
            assert post(first) == 200
            assert job_done(app, first) == "cancelled" and undone == [2, 1] and not failures
            time.sleep(0.1)
            state = Path(f"/proc/{child.read_text().strip()}/stat")
            assert not state.exists() or state.read_text().rsplit(") ", 1)[1][0] == "Z"
            assert job_done(app, third) == "done" and third["text"] == "Done."
            assert post(third) == 200 and third["state"] == "done"  # too late: nothing to cancel
            # what nobody asked for has no Cancel, and makes way for a job that blocks the page
            quiet = app.submit("preview", "Preparing", slow)
            assert post(quiet) == 400
            asked = app.submit("export", "Making", lambda progress: None)
            assert job_done(app, quiet) == "cancelled" and job_done(app, asked) == "done"
        finally:
            app.work.put(None)
            worker.join(10)
            csdm.cancelled.clear()
            app.PORT = port
            del app.jobs[before:]


def test_job_progress():
    """A job's progress is that of all its steps: never back at a new one, and with the time all of them still take."""
    import app
    seen, clock = [], [100.0]
    now, app.time.monotonic = time.monotonic, lambda: clock[0]
    try:
        def task(progress):
            def look(seconds=0):
                clock[0] += seconds
                view = app.job_view(job)
                seen.append((view["fraction"] and round(view["fraction"], 2), view["left"] and round(view["left"])))
            progress("Nobody knows")
            look(10)
            progress("Copies", fraction=0, expect=10, later=80)
            look()
            look(10)
            progress("Copies", fraction=0.5, expect=10, later=80)  # twice as slow as expected
            look()
            progress("CS2", expect=60, later=20, at={"clip": "c", "number": 1, "count": 2, "cam": False})
            look(30)
            look(60)  # longer than expected: what comes after it is still to do
        job = app.submit("start", "Recording", task)
        app.run_job(*app.work.get())
        assert job["state"] == "done", job
        assert seen == [(None, None), (0.1, 90), (0.2, 80), (0.2, 90), (0.5, 50), (0.85, 20)], seen
        assert not {"undo", "adds", "began", "ends"} & set(app.job_view(job))
        json.dumps(app.job_view(job))
    finally:
        app.time.monotonic = now
        app.jobs.remove(job)


def test_cancelled_song():
    """Nothing of a song stays when adding it is cancelled, unless it was there before."""
    import app
    keep = app.MUSIC
    with tempfile.TemporaryDirectory() as tmp:
        app.MUSIC = Path(tmp)
        song = "a" * 64
        try:
            for there in (False, True):
                for name in (f"{song}.m4a", f"{song}.name", f"{song}.webm.part", *([f"{song}.m4a.beats.json"] if there else [])):
                    (app.MUSIC / name).touch()
                (app.MUSIC / f"{'b' * 64}.m4a").touch()
                job = app.add_song("Adding", song, None)
                assert app.add_song("Adding it twice", song, None) is job
                app.cancel(job)
                app.jobs.remove(job)
                app.work.get()
                assert (app.MUSIC / f"{song}.m4a").exists() == there and (app.MUSIC / f"{'b' * 64}.m4a").exists()
        finally:
            app.MUSIC = keep


def test_adding_answers():
    """The page gets an answer it can read for everything it can add: a song, a link and a demo."""
    import app
    keep = {n: getattr(app, n) for n in ("MUSIC", "DEMOS", "LINKS", "PORT")}
    with tempfile.TemporaryDirectory() as tmp:
        app.MUSIC = app.DEMOS = Path(tmp)
        app.LINKS, app.PORT, client = True, 5999, app.app.test_client()
        try:
            for ask, path, body in ((client.put, "/music", {"data": b"song"}), (client.put, "/demos", {"data": b"PBDEMS2\0"}),
                                    (client.post, "/music/download", {"json": {"url": "https://example.com/song"}})):
                got = ask(f"{path}?t={app.TOKEN}&name=song.mp3", headers={"Host": "127.0.0.1:5999"}, **body)
                job = app.jobs.pop()
                app.work.get()
                assert got.status_code == 200 and got.get_json()["id"] == job["id"], (path, got.status_code)
        finally:
            for n, v in keep.items():
                setattr(app, n, v)


def test_killfeed_twice():
    """The page asks for a video twice at once, as after two quick changes: the killfeed it needs is made once."""
    import app
    keep, failures, both = app.PREVIEW, [], threading.Barrier(2)

    def ask(clip):
        both.wait()
        try:
            app.feed(clip, False)
        except Exception as error:
            failures.append(error)
    me, csdm.steam_id = csdm.steam_id, lambda: ME
    with tempfile.TemporaryDirectory() as tmp:
        app.PREVIEW = Path(tmp)
        try:
            for n in range(20):
                threads = [threading.Thread(target=ask, args=({"id": str(n), "feed": []},)) for _ in range(2)]
                [thread.start() for thread in threads]
                [thread.join() for thread in threads]
        finally:
            app.PREVIEW, csdm.steam_id = keep, me
    assert not failures, failures[0]


def test_hide_from_friends():
    """A recording hides who is Online, which is also who never changed their status, and leaves everyone else alone."""
    names, said = ("STEAM", "HIDDEN", "steam_id", "_steam_status"), []
    keep = {n: getattr(csdm, n) for n in names}
    with tempfile.TemporaryDirectory() as tmp:
        csdm.STEAM, csdm.HIDDEN, csdm.steam_id, csdm._steam_status = Path(tmp), Path(tmp) / "hidden", lambda: "76561197960265729", said.append
        prefs = Path(tmp) / "userdata/1/config/localconfig.vdf"
        prefs.parent.mkdir(parents=True)
        try:
            for saved, hides in (('"friends" {}', True), (r'"{\"ePersonaState\":1,\"a\":\"\"}"', True), (r'"{\"ePersonaState\":3}"', False), (r'"{\"ePersonaState\":7}"', False)):
                prefs.write_text(saved)
                csdm.hide_from_friends()
                assert (said == ["invisible"]) == csdm.HIDDEN.exists() == hides, saved
                said.clear()
                csdm.HIDDEN.unlink(missing_ok=True)
        finally:
            for n, v in keep.items():
                setattr(csdm, n, v)


def test_end_recording():
    """Cancelling a recording ends CS2 and the ffmpeg that makes clips of it, and no other ffmpeg."""
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("cs2", "ffmpeg"):
            (Path(tmp) / name).symlink_to(shutil.which("sleep"))
        assert not csdm.cs2_runs(), "close CS2 first: this test would end it"
        started = [subprocess.Popen([f"{tmp}/{name}", "30", *more], stderr=subprocess.DEVNULL) for name, *more in (["cs2"], ["ffmpeg"])]
        # sleep takes no file names: a shell called ffmpeg stands in for the one that writes to the recording's folder
        shutil.copy(shutil.which("bash"), f"{tmp}/x")
        (Path(tmp) / "own").mkdir()
        shutil.move(f"{tmp}/x", f"{tmp}/own/ffmpeg")
        started.append(subprocess.Popen([f"{tmp}/own/ffmpeg", "-c", "read -t 30 < <(:) ; read -t 30", "/clips/.montcs-tmp/id/1.mp4"], stdin=subprocess.PIPE))
        try:
            time.sleep(0.3)
            assert [p.poll() for p in started] == [None] * 3
            csdm.end_recording()
            time.sleep(0.3)
            assert [p.poll() for p in started] == [-9, None, -9]
        finally:
            for p in started:
                p.kill()
                p.wait()


def test_inject():
    """The camera moves' file goes away only once they are in: _record_batch throws the recording away otherwise."""
    with tempfile.TemporaryDirectory() as tmp:
        keep, csdm.CAMERAS = csdm.CAMERAS, Path(tmp) / "cam.json"
        actions = Path(tmp) / "d.json"
        csdm.CAMERAS.write_text(json.dumps({"actions_file": str(actions), "sequences": {"1": [{"cmd": "x", "tick": 1}]}}))
        try:
            csdm.inject()
        except FileNotFoundError:
            pass
        assert csdm.CAMERAS.exists()
        actions.write_text(json.dumps([{"actions": []}]))
        csdm.inject()
        assert not csdm.CAMERAS.exists() and json.loads(actions.read_text())[0]["actions"][0]["cmd"] == "x"
        csdm.CAMERAS = keep


def test_game_settings():
    """What the settings tell CS2, and which recordings they make outdated."""
    import game
    shot = {"start": 200, "end": 400, "kills": [300], "victims": ["v"]}
    at = lambda x, scoping=0: {"x": x, "y": 0, "z": 0, "is scoping": scoping}
    states = {"me": {t: at(0, 250 <= t < 260) for t in range(200, 401)}, "v": {300: at(1000)}}
    asked = lambda cam=None, **own: [(a["cmd"], a["tick"]) for a in game.actions(game.DEFAULT | own, {**shot, "cam": cam}, states, "me")]
    assert asked() == []  # nothing to add: the recording is as it always was
    # everyone killed stays sharp, and the gun cam's gun does too
    strong = dict(c.split() for c, _ in asked(dof="strong"))
    assert float(strong["r_dof_override_far_crisp"]) > 1000 and strong["r_dof_override_near_crisp"] == "60"
    assert ("r_dof_override_near_crisp 0", 136) in asked("rifle", dof="strong")
    # a scope zooms as ever, and the view is CS2's own again at the end
    assert asked(gun="further") == [("fov_cs_debug 105", 136), ("fov_cs_debug 0", 250), ("fov_cs_debug 105", 260), ("fov_cs_debug 0", 400)]
    assert asked("rifle", gun="further") == asked("rifle", gun="hidden") == []
    assert game.outdated(game.DEFAULT, game.DEFAULT | {"gun": "hidden"}) and not game.outdated(game.DEFAULT, game.DEFAULT | {"gun": "hidden"}, "rifle")
    for wrong in ({}, game.DEFAULT | {"dof": "much"}, game.DEFAULT | {"glow": True}, game.DEFAULT | {"more": 1}, None, game.DEFAULT | {"gun": []}):
        try:
            game.check(wrong)
            raise AssertionError(wrong)
        except ValueError:
            pass
    # things are where the wider view has them: half as far from the middle in a view of twice the width
    me = {"x": 0, "y": 0, "z": 0, "yaw": 90, "pitch": 0, "is ducking": 0}
    x, _, tall = moves.on_screen(me, {"x": 100, "y": 720, "z": 28}, focal=moves.FOCAL / 2)
    assert np.allclose([x, tall], [1010, 36])


def test_max_graphics():
    """Only CS2's quality settings change, and only those it has."""
    import game
    with tempfile.TemporaryDirectory() as tmp:
        keep, csdm.cfg_dir = csdm.cfg_dir, lambda: Path(tmp)
        try:
            (Path(tmp) / "cs2_video.txt").write_text('"setting.defaultres"\t\t"1920"\n"setting.shaderquality"\t\t"0"\n"setting.videocfg_hdr_detail" "3"\n')
            csdm.use_max_graphics()
            assert csdm.antialiased(game.DEFAULT | {"graphics": "max"}) and not csdm.antialiased(game.DEFAULT)
            assert (Path(tmp) / "cs2_video.txt").read_text() == '"setting.defaultres"\t\t"1920"\n"setting.shaderquality"\t\t"1"\n"setting.videocfg_hdr_detail" "-1"\n'
        finally:
            csdm.cfg_dir = keep


def filtered(picture, chain):
    """An RGB picture after a chain of ffmpeg filters that works on what edit.py renders: yuv420p, as HD video has it."""
    h, w = picture.shape[:2]
    out = subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-", "-vf",
                          f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,{chain},scale=in_color_matrix=bt709:in_range=tv,format=rgb24",
                          "-f", "rawvideo", "-"], input=picture.tobytes(), capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(h, w, 3).astype(int)


def test_recording_filters():
    """CS2's swapped colours are put right."""
    import game
    picture = np.random.default_rng(1).integers(0, 255, (18, 32, 3), np.uint8)
    out = subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "32x18", "-i", "-", "-vf",
                          f"{game.filters(True)}format=rgb24", "-f", "rawvideo", "-"], input=picture.tobytes(), capture_output=True, check=True).stdout
    assert game.filters(False) == "" and (np.frombuffer(out, np.uint8).reshape(18, 32, 3) == picture[:, :, ::-1]).all()


def test_light():
    """Glow spreads what is bright, shine lights up what is brighter than around it, clarity widens every difference, and
    an even part of the picture stays as it is, in both formats."""
    plain = edit.preset_without("velocity", ["color", "sharpen", "vignette"])
    assert edit.light(plain, False) == edit.light({}, True) == "" and edit.look(plain, False) == "null"
    for vertical, (w, h) in ((False, (1920, 1080)), (True, (1080, 1920))):
        picture = np.full((h, w, 3), (60, 70, 80), np.uint8)
        y, x = h // 2, w // 2
        picture[y - 60:y + 60, x - 60:x + 60] = 255, 240, 200  # a lamp
        picture[y - 20:y + 20, 100:140] = 150, 150, 150        # a glint
        was = filtered(picture, "null")
        glow, shine, clear, all_ = (filtered(picture, edit.light({**plain, **own}, vertical)) for own in (
            {"glow": 0.5}, {"shine": 0.5}, {"clarity": 0.5}, {"glow": 1, "shine": 1, "clarity": 1}))
        for drawn in (glow, shine, clear, all_):
            assert drawn.shape == was.shape and np.abs(drawn[5, 5] - was[5, 5]).max() <= 2
        assert glow[y, x + 66].sum() > was[y, x + 66].sum() + 60 and np.abs(glow[y, 120] - was[y, 120]).max() <= 2
        assert shine[y, 120].sum() > was[y, 120].sum() + 60
        assert clear[y, 120].sum() > was[y, 120].sum() + 20 and clear[y, 145].sum() < was[y, 145].sum()
        # the same after a tone, which hands the picture over in RGB
        tone, lit = edit.PRESETS["cinematic"]["color"], edit.light({**plain, "glow": 1, "shine": 1, "clarity": 1}, vertical)
        assert np.abs(filtered(picture, f"{tone},{lit}")[5, 5] - filtered(picture, tone)[5, 5]).max() <= 2


def test_record_again():
    """Recordings made with other settings are outdated. Recording them again keeps the old one until the new one is there."""
    import app
    import game
    names = ("library", "clip_file", "submit", "prepare_previews", "PREVIEW")
    keep, recorder, running, was, port = {n: getattr(app, n) for n in names}, csdm.record, csdm.cs2_running, csdm.GAME, app.PORT
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        app.clip_file = lambda c: tmp / f"{c['id']}{c.get('cam') or ''}.mp4"
        there = [{"id": i, "demo": "d", "clip": tmp / f"{i}.mp4", "used": False} for i in ("good", "gone", "none")]
        tasks, asked = [], []
        app.library, app.prepare_previews, app.PREVIEW = lambda: there, lambda *a: None, tmp / "preview"
        app.submit = lambda kind, label, task, **extra: tasks.append(task) or "{}"
        csdm.GAME, csdm.cs2_running, app.PORT = tmp / "game.json", lambda: False, 5999
        for name in ("good", "goodrifle", "gone"):  # from before there were any settings
            (tmp / f"{name}.mp4").write_text("old")
            os.utime(tmp / f"{name}.mp4", (1000, 1000))
            (tmp / f"{name}.json").write_text(json.dumps({"killfeed": False}))

        def record(_demo, _player, group, _progress, again=False):
            time.sleep(.02)  # file times are coarser than the clock: what is written at once can seem older than its start
            for s in group:
                asked.append((s["id"], s["cam"], again))
                if s["id"] != "gone":  # CS2 cannot play this one any more
                    app.clip_file(s).write_text("new")
                    app.clip_file(s).with_suffix(".json").write_text(json.dumps({**csdm.game_settings(), "killfeed": False}))
        csdm.record = record
        post = lambda path, body: app.app.test_client().post(f"{path}?t={app.TOKEN}", json=body, headers={"Host": "127.0.0.1:5999"}).status_code
        try:
            assert [app.outdated(c) for c in there] == [[], [], []] and post("/again", {"ids": ["good"]}) == 400
            (tmp / "gone.json").unlink()  # one from before edit.py drew the killfeed: it has CS2's own in its picture
            assert [app.outdated(c) for c in there] == [[], [None], []]
            (tmp / "gone.json").write_text(json.dumps({"killfeed": False}))
            assert post("/game", {"graphics": "max"}) == 400 and post("/game", game.DEFAULT | {"gun": "hidden"}) == 200
            assert [app.outdated(c) for c in there] == [[None], [None], []]  # the gun cam does not show that
            assert post("/game", game.DEFAULT | {"graphics": "max"}) == 200
            assert [app.outdated(c) for c in there] == [[None, "rifle"], [None], []]
            # the timeline marks what a clip shows there: not a gun cam it does not use, nor one still to be recorded
            planned = lambda clip, shape=None, angle="rifle": {**clip, "camera": shape and {"shape": shape, "angle": angle}}
            assert [app.looks_old(planned(c)) for c in there] == [True, True, False]
            assert app.looks_old(planned(there[0], "whole")) and not app.looks_old(planned(there[0], "whole", "face"))
            assert post("/game", game.DEFAULT | {"gun": "hidden"}) == 200  # first person only
            assert app.looks_old(planned(there[0], "switch")) and not app.looks_old(planned(there[0], "whole"))
            assert post("/game", game.DEFAULT | {"graphics": "max"}) == 200
            assert post("/again", {"ids": ["good", "gone", "none"]}) == 200
            try:
                tasks.pop()(lambda *a, **k: None)
                raise AssertionError("one could not be recorded, and nothing said so")
            except RuntimeError as error:
                assert "1 clip again" in str(error)
            assert asked == [("good", None, True), ("good", "rifle", True), ("gone", None, True)]
            assert [app.outdated(c) for c in there] == [[], [None], []] and (tmp / "gone.mp4").read_text() == "old"
            # what was made from the old recording is made again
            (tmp / "small.mp4").touch()
            assert app.fresh(tmp / "small.mp4", tmp / "good.mp4", tmp / "not there.mp4")
            os.utime(tmp / "small.mp4", (1000, 1000))
            assert not app.fresh(tmp / "small.mp4", tmp / "good.mp4")
        finally:
            for n, value in keep.items():
                setattr(app, n, value)
            csdm.record, csdm.cs2_running, csdm.GAME, app.PORT = recorder, running, was, port


def test_releases():
    """Every release gets the next number, and only then replaces the one before; the newest three stay on the server."""
    import io
    sys.path.insert(0, str(Path(__file__).parent / "scripts"))
    import publish
    assert [publish.following(*v) for v in (("0.1.0", "0.2.0"), ("0.2.0", "0.2.0"), ("0.2.9", "0.2.0"), ("0.9.4", "1.0.0"))] == ["0.2.0", "0.2.1", "0.2.10", "1.0.0"]
    keep, before = (publish.ask, publish.subprocess, dict(os.environ)), {"version": "0.2.9", "previous": ["0.2.8", "0.2.7"]}
    done, arrives = [], True

    def ask(path, method="GET"):
        if method == "HEAD":
            answer = io.BytesIO()
            answer.headers = {"Content-Length": "3" if arrives else "1"}
            return answer
        return io.StringIO(json.dumps(before if path.startswith("/downloads") else {"version": "0.2.10", "notes": ""}))

    def run(command, **_):
        done.append([Path(c).name for c in command if "MontCS_" in c or c.endswith("latest.json")])
        return subprocess.CompletedProcess(command, 0, "One\nTwo\n", "")
    with tempfile.TemporaryDirectory() as tmp:
        for end in ("", ".sig"):
            Path(tmp, f"MontCS_0.2.10_amd64.AppImage{end}").write_text("app")
        publish.ask, publish.subprocess = ask, type("", (), {"run": staticmethod(run)})
        os.environ.update(DEPLOY_TO="nobody@nowhere", GITHUB_SHA="abc")
        try:
            assert publish.notes("a", 759e6).startswith("One. Two. It is a download of 759 MB")
            done.clear()
            publish.put("0.2.10", tmp)
            assert [d for d in done if d] == [["MontCS_0.2.10_amd64.AppImage", "MontCS_0.2.10_amd64.AppImage.sig"], ["latest.json"], ["MontCS_0.2.7_amd64.AppImage*"]]
            for version, arrives in (("0.2.9", True), ("0.2.10", False)):  # out already; or cut short: latest.json stays as it was
                done.clear()
                try:
                    publish.put(version, tmp)
                    raise AssertionError(f"{version} was released")
                except SystemExit:
                    assert ["latest.json"] not in done
        finally:
            publish.ask, publish.subprocess = keep[:2]
            os.environ.clear()
            os.environ.update(keep[2])


ENCODE = ("test_killfeed", "test_hold", "test_preview_index", "test_render", "test_upload")  # they need a graphics card that encodes

if __name__ == "__main__":
    # what a PC that runs MontCS has, and GitHub's do not
    (csdm.DATA / "preview").mkdir(parents=True, exist_ok=True)
    if not (csdm.STEAM / "config/loginusers.vdf").exists():
        csdm.steam_id = lambda: ME
    try:
        card = encoder.found()
    except csdm.Blocked:
        card = None
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            if name in ENCODE and not card:
                print("SKIPPED", name, "(no graphics card that encodes)")
                continue
            test()
            print("ok", name)
