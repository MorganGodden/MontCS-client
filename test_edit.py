"""Run: python test_edit.py"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

import csdm
import edit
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
    assert np.abs(edit.put_back(raw[0], a).astype(int) - raw[0]).mean() < 1
    mask = np.zeros((edit.H, edit.W), np.uint8)
    mask[470:530, 870:930] = 255
    for kind in moves.MOVES:
        n, steps = 40, PLANS["blend"][kind]  # as the server works them out (frames()) for two clips
        picture = moves.art(kind, "", "de_dust2") if kind == "radar" else mask
        for k, want in ((0, a), (n - 1, b)):
            got = moves.blend(kind, steps, k, a, b, picture)
            other, middle = b if want is a else a, np.s_[300:780, 720:1200]  # the scope is black around the middle
            away = lambda image: np.abs(got[middle].astype(int) - image[middle]).mean()
            assert got.shape == a.shape and away(want) < 0.6 * away(other), (kind, k)
        # held on the kill first: the old picture as it is, then the same move
        held = steps[:1] * 12 + steps
        assert all(moves.blend(kind, held, k, a, b, picture, hold=12) is a for k in range(12))
        for k in (0, n // 2, n - 1):
            assert np.array_equal(moves.blend(kind, held, 12 + k, a, b, picture, hold=12), moves.blend(kind, steps, k, a, b, picture)), (kind, k)


def test_callout():
    """Big kill messages: they pop in at each kill; on vertical they land below the crosshair and fade out, on
    landscape they lie over CS2's killfeed and stay."""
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
    # a frame with one killfeed row in its strip: dark game, bright row
    h = edit.H + 2 * edit.FEED_H
    raw = np.full(h * edit.W * 3 // 2, 128, np.uint8)
    luma = raw[:h * edit.W].reshape(h, edit.W)
    luma[:edit.H] = 30
    luma[edit.H:edit.H + 17, 880:1040] = 220  # 160 x 17 killfeed pixels in the middle of the strip
    luma[edit.H + edit.FEED_H:] = 0
    luma[edit.H + edit.FEED_H:edit.H + edit.FEED_H + 17, 880:1040] = 255
    assert edit.with_callout(raw, 0, 1, False) is raw
    for vertical in (False, True):
        out = edit.with_callout(raw, 1, 1, vertical)
        game = out[:h * edit.W].reshape(h, edit.W)[:edit.H]
        ys, xs = np.nonzero(game > 125)
        kind, zoom = ("vertical", 1080 / 608) if vertical else ("landscape", 1)
        size = edit.CALLOUT_SIZE[kind] / zoom
        assert abs(xs.mean() - edit.W / 2) < 2 if vertical else abs(xs.max() + 1 - edit.CALLOUT_RIGHT) < 3
        assert abs(ys.min() - edit.CALLOUT_TOP[kind] / zoom) < 2
        assert abs(np.ptp(xs) + 1 - 160 * size) < 3 and abs(np.ptp(ys) + 1 - 17 * size) < 3
        assert np.array_equal(out[edit.H * edit.W:h * edit.W], raw[edit.H * edit.W:h * edit.W])  # the strips stay
        if vertical:
            assert xs.min() >= (edit.W - 608) // 2 and xs.max() < (edit.W + 608) // 2  # inside the vertical crop


def test_hide_feed():
    """Big kill messages replace CS2's killfeed: all of its rows go, while they are there, and nothing around them."""
    found, = csdm.find_clips({"clutches": [], "kills": [kill(740, killer=MATE), kill(990, killer=MATE), kill(1000), kill(1050), kill(4000, killer=MATE)]}, ME)
    shot = {"feed": csdm.feed(found)}
    assert [round(b - a, 3) for a, b in shot["feed"]] == [csdm.FEED_LASTS, csdm.OWN_FEED_LASTS, csdm.OWN_FEED_LASTS]  # not those from just before and after the recording
    at = csdm.seconds(found, 1000)
    bottoms = [edit.feed_bottom(shot, at + d) for d in (-1, -0.1, 0.1, 1, 6, 9)]
    assert bottoms == [0, 220, 254, 288, 254, 0] and edit.feed_bottom({}, 1) == 0
    script = (f"import {{feedBottom}} from {json.dumps(str(Path(__file__).parent / 'ui/app/utils/preview.js'))};"
              f"console.log(JSON.stringify({json.dumps([at + d for d in (-1, -0.1, 0.1, 1, 6, 9)])}.map(t => feedBottom({json.dumps(shot)}, t))))")
    assert json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout) == bottoms
    raw = np.full(edit.W * edit.H * 3 // 2, 90, np.uint8)
    luma = raw[:edit.W * edit.H].reshape(edit.H, edit.W)
    luma[184:216, 1090:1642] = luma[218:250, 1200:1642] = 20
    assert edit.hide_feed(raw, 0) is raw and (edit.hide_feed(raw, 254) == 90).all()
    assert (edit.hide_feed(raw, edit.feed_bottom({"feed": [[0, 1]] * 5}, 0)) == 90).sum() > 0.9 * raw.size  # five rows: as high as all above them
    luma[:170] = luma[260:] = np.arange(edit.W) % 200
    changed = np.argwhere(edit.hide_feed(raw, 254)[:edit.W * edit.H].reshape(edit.H, edit.W) != luma)
    assert changed[:, 0].min() >= 176 and changed[:, 0].max() < 254 and changed[:, 1].min() >= 1006 and changed[:, 1].max() < 1670


def test_callout_replaces_killfeed():
    """On vertical, a clip with big kill messages shows them instead of the small killfeed at the top, not as well."""
    planes = [np.full((edit.H, edit.W), 90, np.uint8), *np.full((2, edit.H // 2, edit.W // 2), 128, np.uint8)]
    planes[0][226:258, edit.FEED_RIGHT - 400:edit.FEED_RIGHT] = 30  # a dark row with a red outline
    for y in (113, 128):
        planes[2][y, edit.FEED_RIGHT // 2 - 200:edit.FEED_RIGHT // 2] = 200
    planes[2][113:129, [edit.FEED_RIGHT // 2 - 200, edit.FEED_RIGHT // 2 - 1]] = 200
    image = np.concatenate([p.ravel() for p in planes])
    preset, frames = edit.preset_without("velocity", ["zoom", "shake", "flash"]), edit.source_frames
    edit.source_frames = lambda shot, preset, first, last: (image for _ in range(last - first))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            def seen(emphasis, t):
                """Whether the row shows at the top, and large below the crosshair, t seconds after the kill."""
                out, first = Path(tmp) / "shot.mp4", round((1 + t) * edit.OUT_FPS)
                edit.render_shot({"times": [0, 1, 5], "emphasis": emphasis}, preset, first, first + 30, out, True)
                raw = subprocess.run([csdm.FFMPEG, "-v", "error", "-i", str(out), "-frames:v", "1", "-pix_fmt", "gray",
                                      "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
                middle = np.frombuffer(raw, np.uint8).reshape(1920, 1080)[:, 400:680].mean(axis=1)
                return tuple(bool(middle[y] < middle[900] - 30) for y in (edit.FEED_Y + 24, edit.CALLOUT_TOP["vertical"] + 29))
            assert seen(False, 0.5) == (True, False)
            assert seen(True, 0.5) == (False, True)
            assert seen(True, edit.CALLOUT + 0.1) == (False, False)  # nor does it come back after them
            # CS2's own killfeed is only hidden on landscape, and only while the big one is there
            hidden, hide = [], edit.hide_feed
            edit.hide_feed = lambda raw, bottom: hidden.append(bottom) or hide(raw, bottom)
            shot = {"times": [0, 1, 5], "source": [0, 1, 5], "length": 5, "emphasis": True, "feed": [[0, 5]]}
            try:
                for picture, vertical, want in ((image, True, 0), (image, False, 2), (np.full_like(image, 128), False, 0)):
                    hidden.clear()
                    edit.source_frames = lambda shot, preset, first, last: (picture for _ in range(last - first))
                    edit.render_shot(shot, preset, 90, 92, Path(tmp) / "shot.mp4", vertical)
                    assert hidden == [220] * want, (vertical, hidden)
            finally:
                edit.hide_feed = hide
    finally:
        edit.source_frames = frames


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
          files: new Map(names.map(n => [url(n), {}])), clips: new Map(['a', 'b'].map(id => [id, {close: () => closed.push(id)}]))})
        const left = () => [names.filter(n => p.files.has(url(n))).join(), closed.join(), p.loads, p.views[0].shown !== null], out = []
        for (const copies of [undefined, {'a.mp4': 1, 'a-gun.png': 1, 'b.mp4': 1}, {'a.mp4': 2, 'a-gun.png': 1}, {'a.mp4': 2, 'a-gun.png': 3, 'b.mp4': 2}]) { p.renew(copies); out.push(left()) }
        console.log(JSON.stringify(out))""")
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    everything = "a.mp4,a.index.json,a.m4a,a-gun.png,b.mp4,b.index.json"
    assert out == [[everything, "", 0, True], [everything, "", 0, True], ["a.m4a,a-gun.png,b.mp4,b.index.json", "a", 1, True],
                   ["a.m4a", "a,b", 2, False]], out  # b was gone for a moment, and came back as another


def test_killfeed():
    planes = [np.full((edit.H, edit.W), 90, np.uint8), *np.full((2, edit.H // 2, edit.W // 2), 128, np.uint8)]

    def plate(top, width, outline):
        left = edit.FEED_RIGHT - width
        planes[0][top:top + 32, left:edit.FEED_RIGHT] = 30
        for y in (top // 2, top // 2 + 15):
            planes[2][y, left // 2:edit.FEED_RIGHT // 2] = outline
        planes[2][top // 2:top // 2 + 16, [left // 2, edit.FEED_RIGHT // 2 - 1]] = outline
    plate(184, 300, 128)  # someone else's kill
    plate(226, 400, 160)  # mine, faint outline, sliding between two positions
    plate(262, 300, 200)  # mine
    planes[2][150:167, 400:] = 200  # red damage flash further down
    assert [bottom - top for top, bottom, _ in edit.find_kills(planes[2])] == [15, 15]
    before = planes[0].copy()
    image = np.concatenate([p.ravel() for p in planes])
    lumas = lambda frame: frame[:edit.W * (edit.H + 2 * edit.FEED_H)].reshape(-1, edit.W)
    luma = lumas(edit.with_killfeed(image, [], True))
    strip, mask = luma[edit.H:edit.H + edit.FEED_H], luma[edit.H + edit.FEED_H:]
    for row, width in ((0, 400), (1, 300)):
        line = row * edit.FEED_STEP + 16
        assert abs(int((mask[line] > 0).sum()) - width) <= 4 and strip[line][mask[line] > 0].max() == 30
        assert abs(np.flatnonzero(mask[line]).mean() - edit.W / 2) < 3  # centred
    assert mask[2 * edit.FEED_STEP:].max() == 0
    assert luma[240][:(edit.W + 608) // 2].min() == 90 and luma[240][1400] == 30  # gone from the vertical crop only
    whole, small = lumas(edit.with_killfeed(image, [], False)), lumas(edit.for_preview(image, []))
    assert (whole[:edit.H] == before).all() and (small[:edit.H] == before).all()  # landscape shows all of every row
    # the small copy has the vertical crop's version beside the killfeed rows, in two parts
    x0, x1, y0, y1 = edit.REACH
    side = lambda top: np.concatenate([small[top:top + 168, :x1 - x0], small[top:top + y1 - y0 - 168, 1400:1400 + x1 - x0]])
    assert (np.where(side(edit.H + edit.FEED_H) > 0, side(edit.H), small[y0:y1, x0:x1]) == luma[y0:y1, x0:x1]).all()
    assert (planes[0] == before).all()
    whole = edit.find_kills(planes[2])
    planes[2][[113, 128], 700:705] = 140  # the outline breaks off half way, over some backgrounds
    assert edit.find_kills(planes[2]) == whole and whole[0][2] == (edit.FEED_RIGHT - 400) // 2
    planes[2][113:129, (edit.FEED_RIGHT - 400) // 2] = 128  # only half of a row to be seen: none rather than a part
    assert edit.find_kills(planes[2]) == whole[1:]
    planes[2][:] = 128
    plate(226, 400, 200)  # two of mine right below each other, with a soft line in between
    plate(260, 400, 200)
    planes[2][129, (edit.FEED_RIGHT - 400) // 2:edit.FEED_RIGHT // 2] = 149
    assert len(edit.find_kills(planes[2])) == 2
    # two long ones right below each other: neither is mirrored into the other's place on vertical
    for plane, plain in zip(planes, (90, 128, 128)):
        plane[:] = plain
    plate(226, 500, 200)
    plate(260, 430, 200)
    luma = lumas(edit.with_killfeed(np.concatenate([p.ravel() for p in planes]), rows := [], True))
    assert len(rows) == 2 and luma[:edit.H, :(edit.W + 608) // 2].min() == 90


def test_hold():
    """A clip held on its last kill plays on until the kill is shown, and then stands still."""
    with tempfile.TemporaryDirectory() as tmp:
        shot = {"clip": Path(tmp) / "c.mp4", "times": [0, 1, 1.5], "source": [0.5, 1.5, 1.75], "length": 3}
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=1920x1080:120:d=3", *edit.ENCODE, str(shot["clip"])], check=True)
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
    h = edit.H + 2 * edit.FEED_H  # with the killfeed strips below the game picture
    luma = np.full((h, edit.W), 100, np.uint8)
    luma[:edit.H, edit.W // 2 + 200:] = 180  # an edge 200 pixels right of the centre
    raw = np.concatenate([luma.ravel(), np.full(h * edit.W // 2, 128, np.uint8)])
    shot = {"times": [0, 1.0, 3]}  # a kill one second in
    velocity = edit.preset_without("velocity")
    assert edit.motion(raw, shot, velocity, 0, 59) is raw  # nothing moves before the kill

    flash = edit.motion(raw, shot, edit.preset_without("velocity", ["zoom", "shake"]), 0, 60)
    gain = flash[:edit.H * edit.W].astype(int) - raw[:edit.H * edit.W]
    assert (gain == 53).all() and (flash[edit.H * edit.W:] == raw[edit.H * edit.W:]).all()  # what eq=brightness=0.22 adds

    zoom = edit.motion(raw, shot, edit.preset_without("velocity", ["shake", "flash"]), 0, 60)
    row = zoom[edit.H // 2 * edit.W:][:edit.W].astype(int)
    edge = np.flatnonzero(row > 140)[0] - edit.W // 2
    scale = 1 / (1 + velocity["zoom"])  # how much of the picture still fills the frame, at the kill
    assert abs(edge - 200 / scale) < 1.5, edge
    assert (zoom[edit.H * edit.W:h * edit.W] == raw[edit.H * edit.W:h * edit.W]).all()  # the strips stay put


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
        subprocess.run([csdm.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=960x710:60:d=1", *edit.ENCODE, "-preset", "p4",
                        "-cq", "28", "-g", "10", "-bf", "0", "-movflags", "+faststart", str(clip)], check=True)  # as make_preview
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
                            "-f", "lavfi", "-i", "sine=880", "-shortest", *edit.ENCODE, "-c:a", "aac", str(shot["clip"])],
                           check=True)
        videos = edit.render(line, song, edit.preset_without("velocity"), edit.FORMATS, tmp, tmp / "out")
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
    assert edit.look_off({"moves": ["gun", "scope"], "killfeed": False}) == ["portal", "dive", "radar", "flick", "burn", "killfeed"]


def test_keeping_looks():
    """Looks of one's own are kept with the library, whole, with names of their own, and only when usable."""
    import app
    mine = {**edit.LOOKS["velocity"], "name": " Night  ops ", "zoom": 0.12}
    assert edit.check_look(mine)["name"] == "Night ops" and "filter" not in edit.check_look({**mine, "filter": "x"})
    old = edit.check_look({k: v for k, v in mine.items() if k not in edit.ADDED})  # shared before there were these
    assert {k: old[k] for k in edit.ADDED} == edit.ADDED and old["zoom"] == 0.12
    for wrong in ({"name": "CINEMATIC"}, {"name": " "}, {"zoom": 0.5}, {"zoom": True}, {"glow": 2}, {"moves": ["cut"]}, {"moves": None}, {"killfeed": 1}, {"uses": 3}, {"cuts": []},
                  {"cuts": ["portal"]}, {"cuts": ["cut", "cut"]}, {"cuts": [{}]}, {"speed": "warp"}, {"guncam": "drone"}):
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
    app.find_song, app.read_beats = lambda s: s, lambda s: {"beats": [], "bars": [], "drop": 0}

    def answer(question):
        sent.append([c["id"] for c in question["clips"]])
        choices.append(question["choice"])
        return {"line": None, "seconds": 0, "song": "s", "style": "velocity"}
    app.remote.plan = answer
    try:
        app.choose({"order": ["other kind", "picked"]})  # also when it was put in by hand before
        gone = there.pop(0)
        assert "kinds you capture" in app.choose({})["problem"]
        assert sent == [["picked"], []]
        # the server gets a preset of one's own without what it does not know, and that as effects switched off
        there.append(gone)
        app.choose({"look": {**edit.LOOKS["cinematic"], "name": "Mine", "moves": ["scope"], "killfeed": False}})
        asked = next(c for c in choices if c.get("look"))
        assert set(asked["look"]) == edit.LOOK_KEYS - edit.CLIENT_KEYS and asked["timing"] is None
        assert set(asked["off"]) == {*edit.moves.MOVES, "killfeed"} - {"scope"}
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
        clip = lambda i, demo, used=False, captured=True: {"id": i, "demo": demo, "used": used, "captured": captured, "clip": Path(tmp) / f"{i}.mp4"}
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
        assert app.unprepared([whole, switch]) == [whole]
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
        app.find_offers = lambda demo, clips, progress: studied.extend(c["id"] for c in clips)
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
        app.find_offers = lambda demo, clips, progress: studied.append(demo)
        edit.make_preview = lambda clip, out: (made.append(clip), app.stopping.set())
        try:
            app.prepare_previews([{"id": str(i), "demo": "d", "used": False, "clip": Path(str(i))} for i in range(3)], lambda *a, **k: None)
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
            app.stopping.clear()
            app.PREVIEW, app.is_recorded, app.find_offers, edit.make_preview = keep
            csdm.DATA = data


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

        def record(_demo, _player, group, _progress, again=False):
            for s in group:
                asked.append((s["id"], s["cam"], again))
                if s["id"] != "gone":  # CS2 cannot play this one any more
                    app.clip_file(s).write_text("new")
                    app.clip_file(s).with_suffix(".json").write_text(json.dumps(csdm.game_settings()))
        csdm.record = record
        post = lambda path, body: app.app.test_client().post(f"{path}?t={app.TOKEN}", json=body, headers={"Host": "127.0.0.1:5999"}).status_code
        try:
            assert [app.outdated(c) for c in there] == [[], [], []] and post("/again", {"ids": ["good"]}) == 400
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


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
