"""Transitions made from what happens in the clips.

study() collects what a recorded clip offers: where the victim is on screen, real flicks, the muzzle flash, and when the
scope comes off after a kill, for the effect on scoped kills (edit.scope()).
The server decides which transitions fit two clips and works out their geometry (the plan's "steps"); blend() draws
them here. The preview has its own blend() in ui/app/utils/preview.js.
"""
import json
import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

import csdm
import flight
import game

W, H, FPS = 1920, 1080, 60
FOCAL = 720  # pixels, CS2's view without a scope at 1080p
CENTRE = np.array([W / 2, H / 2])
BODY, EYES, DUCK = 72, 64, 18  # game units: player height, eye height, how much lower when crouching
SPREAD = 32  # the outline picture runs from black to white over this many pixels

VERSION = 9  # of what study() and edit.make_preview() write: raise it when that changes, and every clip is prepared again
MOVES = {"portal": "Victim portal", "dive": "Target dive", "radar": "Map flight",
         "flick": "Flick-through", "gun": "Gun stays", "burn": "Muzzle burn"}
DIVE_IN = 0.7  # seconds before the first kill at which a dive comes out of the victim
HOLD = ("gun", "portal", "burn")  # the old clip plays on until its kill is SHOWN, then stands still
# Seconds from a kill until its message is in the picture (measured: it starts to fade in after 0.06 to 0.1). Standing
# still at the kill itself showed the shot, but not that it hit. preview.js has the same.
SHOWN = 0.15
RAISED = 1.0  # seconds from switching to a gun until it is held still in its usual place (measured: 0.8 to 1)
# Where guns in hand are at 1080p just after a shot: points on the gun, hand and arm, points on the world around them, and a
# box around it all. A gun not in GUNS is held like a rifle.
# shortcut: fits this machine's viewmodel settings, other ones need other numbers
RIFLE = ([(1330, 900), (1560, 1010), (1200, 860), (1120, 990)], [(1000, 700), (1160, 480), (1520, 520), (1790, 650)], (1000, 560, 1900, 1079))
PISTOL = ([(1285, 785), (1255, 960)], [(400, 700), (900, 800), (1650, 800)], (1060, 560, 1520, 1079))
HEAVY_PISTOL = ([(1465, 540), (1430, 910)], [(400, 700), (1000, 800), (1800, 700)], (1180, 300, 1720, 1079))  # kicks up high
RIGHT_PISTOL = ([(1460, 770), (1550, 985)], [(1060, 900), (1850, 650)], (1220, 500, 1800, 1079))
LEFT_PISTOL = ([(640, 800), (570, 985)], [(1060, 900), (200, 650)], (330, 560, 850, 1079))
GUNS = {**dict.fromkeys(("Glock-18", "USP-S", "P2000", "P250", "Five-SeveN", "Tec-9", "CZ75 Auto"), [PISTOL]),
        **dict.fromkeys(("Desert Eagle", "R8 Revolver"), [HEAVY_PISTOL]), "Dual Berettas": [RIGHT_PISTOL, LEFT_PISTOL]}
SNIPERS = ("AWP", "SSG 08", "SCAR-20", "G3SG1")  # the guns whose scope is a round lens in a black picture
SCOPE_OFF = 32  # ticks after a kill in which its scope has to come off: an AWP's does right after the shot


# --- What a clip offers ---------------------------------------------------

def on_screen(me, them, height=BODY / 2, focal=FOCAL):
    """Where a point above someone's feet is in the picture, and how many pixels tall they are. None if behind."""
    yaw, pitch = np.radians(me["yaw"]), np.radians(me["pitch"])
    ahead = np.array([np.cos(yaw) * np.cos(pitch), np.sin(yaw) * np.cos(pitch), -np.sin(pitch)])
    right = np.array([np.sin(yaw), -np.cos(yaw), 0])
    way = np.array([them["x"] - me["x"], them["y"] - me["y"],
                    them["z"] + height - me["z"] - EYES + DUCK * me["is ducking"]])
    depth = way @ ahead
    if depth < 10:
        return None
    return [float(W / 2 + focal * (way @ right) / depth), float(H / 2 - focal * (way @ np.cross(right, ahead)) / depth),
            float(BODY * focal / depth)]


def facts(clip, states, player, zoom=1):
    """Everything study() can tell from the demo alone. Times are seconds into the recording. zoom: game.zoom() of it."""
    when = lambda tick: csdm.seconds(clip, tick)
    me = {t: s for t, s in states.get(player, {}).items() if s["is alive"]}
    first, last = clip["kills"][0], clip["kills"][-1]

    def aim(victim, start, end):
        """The victim's place on screen, tick by tick. A dead one stays where they fell."""
        found, at = [], None
        for t in range(start, end):
            them = states.get(victim, {}).get(t)
            at = them if them and (them["is alive"] or not at) else at
            if at and t in me and not me[t]["is scoping"] and (place := on_screen(me[t], at, focal=FOCAL * zoom)):
                found.append([round(v, 3) for v in (when(t), *place)])
        return found

    def unscoped(kill):
        """When the scope this kill was made through comes off, or None: made without one, or it stays up."""
        for t in range(kill - 5, kill + SCOPE_OFF):
            if t - 1 in me and t in me and me[t - 1]["is scoping"] and not me[t]["is scoping"]:
                through = t <= kill or kill in me and me[kill]["is scoping"]  # not one put up only after the kill
                return round(when(t), 3) if through and me[t - 1]["weapon"] in SNIPERS else None
        return None

    flicks = []  # (seconds, degrees per second), positive is to the left
    for t in me:
        if t - 3 in me and t + 3 in me and not me[t]["is scoping"]:
            rate = ((me[t + 3]["yaw"] - me[t - 3]["yaw"] + 180) % 360 - 180) / 6 * csdm.TICK
            if abs(rate) > 280:
                flicks.append([round(when(t), 3), round(rate)])
    fastest = lambda some: max(some, key=lambda f: abs(f[1]), default=None)
    victims = clip["victims"]
    shown = {me[t]["weapon"] if t in me else None for t in range(last, last + math.ceil(SHOWN * csdm.TICK) + 1)}
    in_hand = lambda t: "scope" if me[t]["is scoping"] else me[t]["weapon"]
    held = {in_hand(t) for t in range(first - 100, first - 20) if t in me}
    switched = next((t for t in sorted(me, reverse=True) if t < first - 20 and in_hand(t) not in held), None)
    early = aim(victims[0], clip["start"], first + 30)
    ahead = [a for a in early if abs(a[0] - when(first) + DIVE_IN) < 0.2]
    return {
        "last": aim(victims[-1], last - 6, last + 40), "first": early,
        "ahead": bool(ahead) and all(0.3 * W < x < 0.7 * W and 0 < y < H for _, x, y, _ in ahead),
        "scoped": any(me[t]["is scoping"] for t in range(last - 6, last) if t in me),
        "unscopes": [unscoped(kill) for kill in clip["kills"]],
        "leave": fastest([f for f in flicks if when(last) + 0.2 < f[0] < when(clip["end"]) - 0.25]),
        "enter": fastest([f for f in flicks if 0.3 < f[0] < when(first) - 0.4]),
        # the gun in hand from the last kill until the picture a transition holds (None: put away or dead by then), and the
        # one held when a transition could come in
        "gun": shown.pop() if len(shown) == 1 else None,
        "held": held.pop() if len(held) == 1 else None,
        # the second from which that one is up: Gun stays must not show this clip any earlier
        "held_from": 0 if switched is None else round(when(switched + 1) + RAISED, 3),
        # seconds, x, y, eye height over the floor, yaw, pitch
        # shortcut: none in a wider view, so no Map flight: the server draws it in CS2's own view and would land with a
        # jump. Send it the zoom once its planner can take one.
        "view": [] if zoom != 1 else [[round(v, 2) for v in (when(t), me[t]["x"], me[t]["y"], EYES - DUCK * me[t]["is ducking"], me[t]["yaw"], me[t]["pitch"])]
                 for t in sorted(me)[::3]]}


@lru_cache(maxsize=1)
def outline_model():
    import torch
    from torchvision.models import detection  # slow import, only needed for new clips
    model = detection.maskrcnn_resnet50_fpn_v2(weights=None, weights_backbone=None)
    model.load_state_dict(torch.load(csdm.model("maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth"), map_location="cpu"))
    return model.eval()


def find_outline(image, x, y, tall):
    """The person at this spot as a mask, or None. Looks at a cut-out, so people far away are large enough."""
    import torch
    half = int(np.clip(tall * 1.1, 90, H // 2))
    left, top = int(np.clip(x - half, 0, W - 2 * half)), int(np.clip(y - half, 0, H - 2 * half))
    part = cv2.resize(image[top:top + 2 * half, left:left + 2 * half], (800, 800))[:, :, ::-1].copy()
    with torch.no_grad():
        found = outline_model()([torch.from_numpy(part).permute(2, 0, 1).float() / 255])[0]
    best, most = None, 0
    spot = np.array([x - left, y - top]) * 400 / half
    for label, score, mask in zip(found["labels"], found["scores"], found["masks"]):
        mask = mask[0].numpy() > 0.5
        rows = np.flatnonzero(mask.any(axis=1))
        if label != 1 or score < 0.6 or not len(rows):
            continue
        ratio = (rows[-1] - rows[0]) * half / 400 / tall  # against the height the demo says they have
        px, py = np.clip(spot, 100, 700).astype(int)
        near = mask[py - 80:py + 80, px - 80:px + 80].mean()
        if 0.35 < ratio < 1.5 and near * score > max(most, 0.05):
            best, most = mask, near * score
    if best is None:
        return None
    full = np.zeros((H, W), np.float32)
    full[top:top + 2 * half, left:left + 2 * half] = cv2.resize(cv2.GaussianBlur(best.astype(np.float32), (0, 0), 6), (2 * half, 2 * half))
    return (full > 0.5).astype(np.uint8)


@lru_cache(maxsize=1)
def gun_model():
    import torch
    from segment_anything import SamPredictor, sam_model_registry  # slow import, only needed for new clips
    model = sam_model_registry["vit_b"]()
    model.load_state_dict(torch.load(csdm.model("sam_vit_b_01ec64.pth"), map_location="cpu"))
    return SamPredictor(model.eval())


def find_gun(image, gun, zoom=1):
    """The gun, hands and arms in front of the picture as a mask from 0 to 255, or None if they cannot be told apart."""
    fit = lambda points: np.clip(np.round(CENTRE + (np.array(points) - CENTRE) * zoom), 0, (W - 1, H - 1)).astype(int)
    brush = lambda size: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    gun_model().set_image(image[:, :, ::-1])
    whole = np.zeros((H, W), np.uint8)
    for on, off, (left, top, right, bottom) in GUNS.get(gun, [RIFLE]):
        on, off = fit(on), [(960, 300), *fit(off)]
        # a wider view shows more of the arms, down to the edge of the picture
        asked = {"point_coords": np.array([*on, *off]), "point_labels": np.array([1] * len(on) + [0] * len(off)),
                 "box": fit([(left, top), (right, bottom if zoom == 1 else 2 * H)]).ravel()}
        _, scores, rough = gun_model().predict(**asked)
        rough = rough[scores.argmax()][None]
        for _ in range(2):  # shown its own answer again, it lets go of the wall behind the gun
            masks, scores, rough = gun_model().predict(**asked, mask_input=rough, multimask_output=False)
        clean = cv2.morphologyEx(cv2.morphologyEx(masks[0].astype(np.uint8), cv2.MORPH_CLOSE, brush(9)), cv2.MORPH_OPEN, brush(9))
        _, parts = cv2.connectedComponents(clean)
        found = {int(parts[y, x]) for x, y in on}
        if 0 in found or scores[0] < 0.8:  # a part of the gun is missing, or the model is not sure (tested: 0.83 is good)
            return None
        whole |= np.isin(parts, list(found)).astype(np.uint8)
    # with the hands a pistol covers a twentieth of the picture, a rifle up to a sixth; much more is gun and wall
    return cv2.GaussianBlur(whole * 255, (0, 0), 2) if 0.03 < whole.mean() < 0.18 else None


def burn_order(before, flash):
    """How early each pixel burns away, from 0 (last) to 255 (first), or None without a visible muzzle flash."""
    light = lambda image: cv2.GaussianBlur(image.max(axis=2).astype(np.float32), (0, 0), 12)
    change = np.maximum(light(flash) - light(before), 0)
    if (change > 60).mean() < 0.004:  # silencers
        return None
    y, x = np.unravel_index(change.argmax(), change.shape)
    far = np.hypot(np.arange(W)[None] - x, np.arange(H)[:, None] - y) / W
    rough = cv2.GaussianBlur(np.random.default_rng(1).random((H, W)).astype(np.float32), (0, 0), 22)
    rough = (rough - rough.mean()) / rough.std()
    order = change / change.max() - 1.6 * far + 0.09 * rough
    ranks = np.interp(order, np.quantile(order, np.linspace(0, 1, 256)), np.arange(256))  # the same area every frame
    return ranks.astype(np.uint8)


def frame_at(video, seconds):
    video.set(cv2.CAP_PROP_POS_FRAMES, max(round(seconds * csdm.FPS), 0))
    return video.read()[1]


def scope_gone(video, at):
    """The second of a recording at which the scope is off the picture, looked for around the one the demo says: a frame
    early, the effect would enlarge the scope itself. It is black left of the lens for as long as it is there."""
    first = max(round((at - 0.1) * csdm.FPS), 0)
    video.set(cv2.CAP_PROP_POS_FRAMES, first)
    black = [frame is not None and (frame[:, :480].max(axis=2) < 40).mean() > 0.97
             for _, frame in (video.read() for _ in range(round(0.35 * csdm.FPS)))]
    gone = next((i for i in range(1, len(black)) if black[i - 1] and not black[i]), None)
    return at if gone is None else round((first + gone) / csdm.FPS + 0.0005, 4)  # just inside that frame


def study(clip, states, player, out):
    """Write what a clip offers to {out}.json, and the pictures it needs next to it."""
    settings = csdm.recorded_with(clip["clip"])
    zoom = game.zoom(settings)
    found = {"version": VERSION, **facts(clip, states, player, zoom), "outline": None, "flash": False, "cutout": False,
             "tone": [0.6, 0.6, 0.6]}
    kill = csdm.seconds(clip, clip["kills"][-1])
    video = cv2.VideoCapture(str(clip["clip"]))
    image = frame_at(video, kill + SHOWN)  # the picture a transition holds, so masks fit it
    if image is not None and image.shape == (H, W, 3):
        found["unscopes"] = [off and scope_gone(video, off) for off in found["unscopes"]]
        tone = image[:H // 2].mean(axis=(0, 1))[::-1]  # the colour of the air around here
        found["tone"] = [round(float(t), 3) for t in tone / max(tone.max(), 1) * 0.68]
        place = next((a for a in found["last"] if a[0] >= kill + SHOWN - 0.01), None)
        if place and (mask := find_outline(image, *place[1:])) is not None:
            inside, outside = (cv2.distanceTransform(m, cv2.DIST_L2, 5) for m in (mask, 1 - mask))
            y, x = np.unravel_index(inside.argmax(), inside.shape)
            if inside.max() >= 4:  # the widest part, which is where the window opens
                found["outline"] = [int(x), int(y), float(inside.max())]
                edge = cv2.GaussianBlur(inside - outside, (0, 0), max(0.12 * inside.max(), 0.8))  # no stairs when enlarged
                cv2.imwrite(f"{out}-outline.png", np.clip(edge / SPREAD * 255 + 127.5, 0, 255).astype(np.uint8))
        # furthest: its arm is not found (tested), and a gun without one would stay
        if (found["gun"] and not found["scoped"] and settings["gun"] in ("mine", "further")
                and (gun := find_gun(image, found["gun"], zoom)) is not None):
            found["cutout"] = True
            cv2.imwrite(f"{out}-gun.png", gun)
        before = frame_at(video, kill - 0.15)
        flash = max((f for d in (-2, -1, 0, 1, 2, 3) if (f := frame_at(video, kill + d / csdm.FPS)) is not None),
                    key=lambda f: int((f.max(axis=2) > 235).sum()))
        if (order := burn_order(before, flash)) is not None:
            found["flash"] = True
            cv2.imwrite(f"{out}-flash.png", order)
    Path(f"{out}.json").write_text(json.dumps(found))  # last, so this file means everything is ready


# --- Choosing -------------------------------------------------------------


# --- Geometry -------------------------------------------------------------

ease = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))


# --- Drawing --------------------------------------------------------------

grid = lambda: np.stack(np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)), -1)
mix = lambda a, b, m: a + (b - a) * m


def through(matrix, x, y):
    u, v, w = np.reshape(matrix, (3, 3)) @ np.array([x, y, 1.0])
    return np.array([u / w, v / w])


def warp(image, start, end):
    """The picture while the view moves from one matrix to the next, blurred along the way."""
    start, end = np.reshape(start, (3, 3)), np.reshape(end, (3, 3))
    end = start + (end - start) * 0.8
    scale = np.linalg.norm(through(start, W / 2 + 1, H / 2) - through(start, W / 2, H / 2))  # source pixels per pixel
    moved = max(np.linalg.norm(through(end, x, y) - through(start, x, y)) for x in (0, W / 2, W) for y in (0, H)) / max(scale, 1e-6)
    if moved < 0.5 and np.allclose(start, np.eye(3)):
        return image.astype(np.float32)
    count = int(np.clip(moved / 5, 1, 32))
    half = moved > 40  # strongly blurred: half the size looks the same and is four times faster
    size, shrink = ((W // 2, H // 2), np.diag([2.0, 2.0, 1.0])) if half else ((W, H), np.eye(3))
    gap = np.abs(through(end, W / 2, H / 2) - through(start, W / 2, H / 2)) / count * 1.5  # more at the sides
    if gap.max() > 3:  # too fast for this many samples: smear each one over the gap to the next
        image = cv2.blur(image, tuple(int(g) + 1 for g in gap), borderType=cv2.BORDER_REFLECT)
    total = np.zeros((size[1], size[0], 3), np.float32)
    for i in range(count):
        total += cv2.warpPerspective(image, (start + (end - start) * i / count) @ shrink, size,
                                     flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
    return cv2.resize(total / count, (W, H)) if half else total / count


def mask_at(mask, matrix):
    return cv2.warpPerspective(mask, np.reshape(matrix, (3, 3)), (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                               borderMode=cv2.BORDER_REPLICATE).astype(np.float32)[..., None]


def to_yuv(red, green, blue):
    """A colour as it is stored in the video (bt709, tv range)."""
    luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return np.stack([16 + 219 * luma, 128 + 224 * (blue - luma) / 1.8556, 128 + 224 * (red - luma) / 1.5748], -1).astype(np.float32)


def added(red, green, blue):
    """The same for light that is added to a picture."""
    return to_yuv(red, green, blue) - np.array([16, 128, 128], np.float32)


def through_scope(image, now, then):
    """A clip's picture (1080p YUV with full colour) while its scope comes off: enlarged around the middle, in a round
    lens with black around it. now, then: (how much larger, the lens's radius) on this frame and the next."""
    middle = lambda size: np.array([[1 / size, 0, W / 2 * (1 - 1 / size)], [0, 1 / size, H / 2 * (1 - 1 / size)], [0, 0, 1]])
    away = np.linalg.norm(grid() - CENTRE.astype(np.float32), axis=-1, keepdims=True)
    lens = mix(warp(image, middle(now[0]), middle(then[0])), to_yuv(0, 0, 0), ease((away - now[1]) / 14 + 1))
    return np.clip(lens, 0, 255).astype(np.uint8)


def art(kind, clip_files, name):
    """The picture a transition needs besides the clips: an outline, a burn order or the map."""
    if kind == "radar":
        return cv2.imread(str(flight.relief(name)))
    return {"portal": f"{clip_files}-outline.png", "burn": f"{clip_files}-flash.png", "gun": f"{clip_files}-gun.png"}.get(kind)


def blend(kind, steps, k, a, b, picture=None, columns=(0, W), hold=0):
    """Frame k of a transition. a, b: both clips' pictures as 1080p YUV with full colour. columns: the part that is needed.
    hold: frames at the start that show the old picture as it is, so its kill can be seen. The move runs after them."""
    if k < hold:
        return a
    now, then, p = steps[k], steps[k + 1], (k - hold) / (len(steps) - 1 - hold)
    v = now["v"]
    if kind in ("dive", "flick"):
        result = warp(a, now["a"], then["a"]) if p < 0.5 else warp(b, now["b"], then["b"])
    elif kind == "portal":
        edge = (mask_at(picture, now["m"]) / 255 - 0.5) * SPREAD * v[0]  # pixels inside the outline
        inside = ease((edge + 1) / 2) * v[1]
        glow = np.exp(-(np.minimum(edge, 0) / 9) ** 2) * (1 - inside) * (1 - p) * v[1]
        result = mix(warp(a, now["a"], then["a"]), warp(b, now["b"], then["b"]), inside) + glow * added(1, 0.35, 0.35)
    elif kind == "gun":
        gun = picture.astype(np.float32)[..., None] / 255
        # what is past the edge of the old picture is the new one; the edge is as soft as the movement
        slid, soft = -now["a"][2], max(abs(then["a"][2] - now["a"][2]), 2)
        x = grid()[..., :1]
        there = ease((x - slid) / soft) if v[0] > 0 else ease((W + slid - x) / soft)
        world = mix(warp(b, now["b"], then["b"]), warp(a, now["a"], then["a"]), there)
        result = mix(world, a, gun * (1 - v[1]))
    elif kind == "burn":
        gone = ease((picture.astype(np.float32)[..., None] / 255 - 1 + 1.1 * p) / 0.08)
        result = mix(a.astype(np.float32), b, gone) + (1 - np.abs(2 * gone - 1)) * (1 - p) * added(1.3, 0.8, 0.3)
    elif kind == "radar":
        result = flight.draw(picture, (now["m"], v), (then["m"], then["v"]), a, b, to_yuv, columns)
    return np.clip(result, 0, 255).astype(np.uint8)
