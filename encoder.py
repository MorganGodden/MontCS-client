"""How every video is encoded: on the graphics card, whichever this PC has. Nothing else knows about the makes.

Quality is NVENC's -cq (lower is better) and preset its p1 (fast) to p7 (good); the others get what comes closest."""
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import csdm

COLOR = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def candidates():
    """Every encoder this PC could have, in the order they are tried: its name, and how ffmpeg reaches its card."""
    yield "h264_nvenc", ()  # needs NVIDIA driver 610+
    if sys.platform == "win32":
        yield "h264_amf", ()
    else:
        for card in sorted(Path("/dev/dri").glob("renderD*")):
            yield "h264_vaapi", ("-vaapi_device", str(card))


def constant(name, quality, preset):
    """Settings for the same quality all through a video, whatever size that makes it."""
    # NVENC: about twice as fast as x264 veryfast at the same quality, files ~30% bigger.
    # AMD spends far more on the same number below 23: 14, 17 and 23 come closest as 17, 19 and 23 (RX 9070 XT, VAAPI).
    amd = str(quality + max(0, (23 - quality) // 3))
    return {
        "h264_nvenc": ["-tune", "hq", "-rc", "vbr", "-b:v", "0", "-preset", f"p{preset}", "-cq", str(quality)],
        "h264_amf": ["-quality", "speed" if preset < 3 else "balanced" if preset < 5 else "quality", "-rc", "cqp",
                     *(a for frames in "ipb" for a in (f"-qp_{frames}", amd))],
        "h264_vaapi": ["-rc_mode", "CQP", "-qp", amd],
    }[name]


def average(name, bitrate):
    """Settings for a file of a certain size. None of them keeps to it exactly (edit.shrink tries again)."""
    limits = ["-b:v", f"{bitrate:.0f}", "-maxrate", f"{bitrate * 1.5:.0f}", "-bufsize", f"{bitrate * 2:.0f}"]
    return {
        # looks at each frame twice (multipass). Not libx264 two-pass: x264 is GPL-only, and the app ships an LGPL ffmpeg.
        "h264_nvenc": ["-tune", "hq", "-preset", "p6", "-rc", "vbr", "-multipass", "fullres"],
        "h264_amf": ["-quality", "quality", "-rc", "vbr_peak"],
        "h264_vaapi": ["-rc_mode", "VBR"],
    }[name] + limits


def _upload(name):
    return ",format=nv12,hwupload" if name == "h264_vaapi" else ""


def _works(name, reach):
    """Whether it encodes a few pictures. The only sure sign: an encoder can be listed without its card or driver."""
    return not subprocess.run([csdm.FFMPEG, "-v", "quiet", "-f", "lavfi", "-i", "color=s=1280x720:d=0.1", "-vf", f"format=yuv420p{_upload(name)}",
                               "-c:v", name, *reach, *constant(name, 23, 4), "-f", "null", "-"], stdin=subprocess.DEVNULL).returncode


@lru_cache(maxsize=1)
def found():
    """This PC's encoder, as candidates() gives it. One that is missing is not remembered: a driver can be installed meanwhile."""
    for card in candidates():
        if _works(*card):
            return card
    raise csdm.Blocked("MontCS cannot make videos with this PC's graphics card. It needs an NVIDIA card with driver 610 or newer, or an AMD "
                       "card with its newest driver." + (" On Fedora, AMD cards also need the package mesa-va-drivers-freeworld from RPM Fusion."
                                                         if Path("/etc/fedora-release").exists() else ""))


def upload():
    """The end of every filter graph that goes to the encoder: some cards have to be sent the pictures first."""
    return _upload(found()[0])


def settings(quality, preset):
    """What constant() says for this PC, for CS Demo Manager, which takes the encoder's name apart."""
    name, reach = found()
    return [*reach, *constant(name, quality, preset)]


def _video(how):
    name, reach = found()
    # a card that is sent its pictures takes no -pix_fmt: they are its own kind by then
    return ["-c:v", name, *reach, *how, *([] if _upload(name) else ["-pix_fmt", "yuv420p"]), *COLOR]


def args(quality, preset):
    """ffmpeg's output settings for a video of this quality. Its filters have to end with upload()."""
    return _video(constant(found()[0], quality, preset))


def sized(bitrate):
    """The same for a video of about this many bits a second."""
    return _video(average(found()[0], bitrate))
