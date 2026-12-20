"""How CS2 looks while it records a clip: the graphics, the gun, depth of field and glow. It is in the footage for good,
so each recording keeps what it was made with, and counts as outdated once the person wants something else.

CS Demo Manager's action file carries the console commands (csdm.inject). None of them are settings CS2 keeps, so nothing
of the player's own changes. A demo has the player's view model in it: CS2 ignores the viewmodel_ commands there
(tested), so a wider view is what puts the gun further away. It ignores its r_csgo_, bloom and fog ones too (tested: not
even r_csgo_render_post_mirror_horizontal does anything), so the glow is drawn as the recording is encoded."""
import math

# The first of each is how CS2 is without any of this, and how every clip from before these settings was recorded.
CHOICES = {"graphics": ("mine", "max"), "gun": ("mine", "further", "furthest", "hidden"), "dof": ("off", "soft", "strong"),
           "glow": (False, True)}
DEFAULT = {k: v[0] for k, v in CHOICES.items()}
FOV = {"further": 105, "furthest": 115}  # degrees across a 4:3 picture, as fov_cs_debug counts; CS2's own is 90
# CS2's own highest preset (cfg/video_defaults_3.txt in its pak01)
MAX = {"shaderquality": 1, "r_texturefilteringquality": 5, "msaa_samples": 8, "r_csgo_cmaa_enable": 0, "videocfg_shadow_quality": 3,
       "videocfg_dynamic_shadows": 1, "videocfg_texture_detail": 2, "videocfg_particle_detail": 3, "videocfg_ao_detail": 3,
       "videocfg_parallax_detail": 1, "videocfg_hdr_detail": -1, "videocfg_fsr_detail": 0}


def check(settings):
    """The settings as someone sent them, once every one is there and known."""
    if not isinstance(settings, dict) or set(settings) != set(CHOICES) or not all(repr(v) in map(repr, CHOICES[k]) for k, v in settings.items()):
        raise ValueError("Unknown game settings")
    return settings


def outdated(made, wanted, cam=None):
    """Whether a recording would look different now. A free camera does not show the gun as the player holds it."""
    return any(made[k] != wanted[k] for k in CHOICES if not (cam and k == "gun"))


def zoom(settings):
    """How large things are next to CS2's own view."""
    fov = FOV.get(settings["gun"])
    return 1 / math.tan(math.radians(fov / 2)) if fov else 1


def needs_positions(settings):
    return settings["dof"] != "off" or settings["gun"] in FOV


def furthest_kill(shot, states, player):
    """How far away the furthest victim is when they die, in game units: depth of field starts behind them."""
    pairs = [(states.get(player, {}).get(t), states.get(v, {}).get(t)) for t, v in zip(shot["kills"], shot["victims"])]
    return max((math.dist(*([s[k] for k in "xyz"] for s in pair)) for pair in pairs if all(pair)), default=1000)


def actions(settings, shot, states, player):
    """CS Demo Manager's console actions for one shot. states: where everyone is (csdm.positions), if needs_positions()."""
    cam, start = shot.get("cam"), max(1, shot["start"] - 64)  # a second early, with csdm's own for this shot
    commands, scoping = [], []
    if settings["graphics"] == "max":
        commands += ["r_drawtracers 1", "r_drawtracers_firstperson 1"]
    if settings["dof"] != "off":
        strong, far = settings["dof"] == "strong", furthest_kill(shot, states, player)
        near = 60 if strong and not cam else 0  # the gun too, but not in the gun cam, which is there to show it
        commands += ["r_dof_override 1", f"r_dof_override_near_blurry {0 if near else -100}", f"r_dof_override_near_crisp {near}",
                     f"r_dof_override_far_crisp {far * 1.15:.0f}", f"r_dof_override_far_blurry {far * (1.6 if strong else 3.5):.0f}"]
    if settings["gun"] == "hidden" and not cam:
        commands += ["r_drawviewmodel 0"]
    if settings["gun"] in FOV and not cam:
        # through a scope CS2 zooms by itself, unless this command is on
        me, was = states.get(player, {}), None
        for t in range(start, shot["end"] + 1):
            now = bool(me[t]["is scoping"]) if t in me else was or False
            if now != was:
                scoping.append({"cmd": f"fov_cs_debug {0 if now else FOV[settings['gun']]}", "tick": t})
                was = now
        scoping.append({"cmd": "fov_cs_debug 0", "tick": shot["end"]})
    return [{"cmd": c, "tick": start} for c in commands] + scoping


def filters(settings, antialiased, size):
    """What ffmpeg does to CS2's pictures before anything else, as the start of its -vf. antialiased: whether CS2 used MSAA,
    with which it writes red and blue the wrong way round."""
    w, h = size
    found = "colorchannelmixer=rr=0:rb=1:bb=0:br=1," if antialiased else ""
    if settings["glow"]:
        # what is brighter than 0.75, in its own colour, blurred at a quarter of the size and laid over the picture. Bright
        # counts red most, then green: orange muzzle flashes glow, and Dust2's sand is not washed out (tuned by eye on both).
        weigh, lift = ":".join(f"{c}r=0.5:{c}g=0.4:{c}b=0.1" for c in "rgb"), "'max(val-0.75*maxval,0)*4'"
        found += (f"format=gbrp,split[a][b];[b]scale={w // 4}:{h // 4}:flags=area,split[c][d];"
                  f"[d]colorchannelmixer={weigh},lutrgb=r={lift}:g={lift}:b={lift}[e];[c][e]blend=all_mode=multiply,"
                  f"gblur=sigma={w / 274:g},scale={w}:{h}:flags=bicubic[f];[a][f]blend=all_mode=screen,")
    return found
