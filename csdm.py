"""Everything that touches CS Demo Manager or the CS2 install."""
import csv
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections import defaultdict
from contextlib import suppress
from pathlib import Path

import certifi

import game

FROZEN = getattr(sys, "frozen", False)  # the PyInstaller build the app ships


def outside(env):
    """The environment as it was before the packaged app added its own libraries and settings to it. The system's programs
    must not get those: bash, gamescope and ffmpeg crash with the app's older libraries."""
    env = {k: v for k, v in env.items() if k not in ("LD_LIBRARY_PATH", "LD_LIBRARY_PATH_ORIG", "APPIMAGE")} | (
        {"LD_LIBRARY_PATH": env["LD_LIBRARY_PATH_ORIG"]} if "LD_LIBRARY_PATH_ORIG" in env else {})  # PyInstaller keeps it there
    if inside := env.get("APPDIR"):  # an AppImage: its start script puts folders of its own first in many lists
        for name in [k for k, v in env.items() if inside in v]:
            env[name] = ":".join(part for part in env[name].split(":") if part and not part.startswith(inside))
            if not env[name]:
                del env[name]
    return env


if FROZEN:  # before anything is started; this process has its libraries already, and the engine's own commands add theirs again
    kept = outside(os.environ)
    os.environ.clear()
    os.environ.update(kept)

ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).parent  # where vendor/ is
DATA = Path(os.environ.get("MONTCS_DATA") or ROOT / "data")  # the shell passes the user's app data folder
ENGINE = [sys.executable] if FROZEN else [sys.executable, str(ROOT / "app.py")]  # app.py, to run its subcommands
CSDM = ROOT / "vendor/csdm/csdm"
ANALYSER = ROOT / "vendor/csdm/resources/static/csda"  # what CS Demo Manager reads demos with
# The LGPL build setup.sh downloads, so the app never depends on GPL-only parts; PATH's only when it is missing.
CLANS = ROOT / "vendor/clans/montcs-clans"  # clans/: reads the players' clan tags
FFMPEG, FFPROBE = (str(f) if (f := ROOT / "vendor/ffmpeg/bin" / name).exists() else name for name in ("ffmpeg", "ffprobe"))
# The packaged engine's OpenSSL looks for certificates where the machine it was built on (Ubuntu) keeps them, and finds
# none on Arch or Fedora. So every https request also trusts the list that comes with the app.
TLS = ssl.create_default_context()
TLS.load_verify_locations(certifi.where())
urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS)))
# In the order CS Demo Manager looks, so both use the same one: Steam links the first to wherever it is installed.
STEAM = next((p for p in (Path.home() / ".steam/steam", Path.home() / ".local/share/Steam") if p.exists()), Path.home() / ".steam/steam")
BACKUP = DATA / "cfg-backup"
CSDM_SETTINGS = Path.home() / ".config/csdm/settings.json"
HIDDEN = DATA / "steam-invisible"  # there while we keep the player invisible to friends during a recording
HEADLESS = DATA / "headless.sh"  # what csdm starts CS2 through: adds the camera moves, runs it off screen in gamescope
CAMERAS = DATA / "cam-actions.json"  # camera moves and game settings for the next recording, until the launcher adds them
GAME = DATA / "game.json"  # how CS2 should look while it records (game.CHOICES), as the setup window sets it
TICK = 64
FPS = 120
SILENT = "CS2-montage-silent"
GB_PER_SECOND = 1.0  # measured: 0.95 GB of raw frames per recorded second at 1080p120
LATE = 4  # measured: recordings show and play everything this many ticks earlier than the demo says
SPLIT_GAP, LEAD, TAIL = 6 * TICK, 3 * TICK, 2 * TICK
CAPTURE_KINDS = ("2k", "3k", "4k", "5k", "smoke", "wallbang")  # 5k: five or more; the last two are tags of find_clips
CAPTURES = ("all", "headshots", "off")  # headshots: only when every kill of the clip is one
FEED_LASTS, OWN_FEED_LASTS = 5.7, 8.2  # seconds a killfeed row stays (measured: 5.25 and 7.85) and the next ones take to move up
# Model weights by file name: where they come from and their sha256. Licences: beat_this MIT, SAM Apache-2.0,
# torchvision's Mask R-CNN none stated (trained on COCO).
# shortcut: upstream URLs, which can move or vanish; point them at our own storage once there is one.
MODELS = {
    "beat_this-final0.ckpt": ("https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt",
                              "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331"),
    "maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth": (
        "https://download.pytorch.org/models/maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth",
        "73cbd0190fcbe3ba339921fbce2c3a0b6bb9126c9a133c85e43a2a8e060a109e"),
    "sam_vit_b_01ec64.pth": ("https://dl.fbaipublicfiles.com/segment_anything/sam_vit_b_01ec64.pth",
                             "ec2df62732614e57411cdcf32a23ffdf28910380d03139ee0f4fcbe91eb8c912"),
}


class Blocked(RuntimeError):
    """Recording cannot start right now; the demo itself is fine."""


# --- Cancelling the running job (app.cancel) -----------------------------

cancelled = threading.Event()  # the running job has to end, as soon as that leaves nothing half done


class Cancelled(BaseException):
    """The running job was cancelled. Not an Exception: what takes a failure in its stride must not go on after this."""


def go_on():
    """Between the steps of a job: ends it here when it was cancelled."""
    if cancelled.is_set():
        raise Cancelled


def run(args, look=None):
    """subprocess.run for a job's slow programs, with their output as text. A cancelled job ends the program and all it
    started; look(process), called a few times a second, takes that over for one that has to end in another way."""
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    while True:
        try:
            out, err = p.communicate(timeout=0.3)
        except subprocess.TimeoutExpired:
            if look:
                look(p)
            elif cancelled.is_set():
                kill_all(p)
            continue
        go_on()
        return subprocess.CompletedProcess(args, p.returncode, out, err)


def kill_all(p):
    """Ends a program run() started, with everything that started in turn."""
    with suppress(ProcessLookupError):
        os.killpg(p.pid, signal.SIGKILL)


def model(name):
    """The path of a model's weights, downloaded to DATA/models the first time and checked against their hash."""
    path = DATA / "models" / name
    if not path.exists():
        url, digest = MODELS[name]
        path.parent.mkdir(parents=True, exist_ok=True)
        found = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as answer, \
                tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as part:
            while chunk := answer.read(1 << 20):
                if cancelled.is_set():
                    Path(part.name).unlink()
                    raise Cancelled
                found.update(chunk)
                part.write(chunk)
        if found.hexdigest() != digest:
            Path(part.name).unlink()
            raise RuntimeError(f"The download of {name} was damaged. Try again.")
        Path(part.name).replace(path)
    return path


# --- Steam / CS2 ---------------------------------------------------------

def steam_id():
    """SteamID64 of the most recent login on this machine."""
    file = STEAM / "config/loginusers.vdf"
    users = re.findall(r'"(7656119\d{10})"\s*\{(.*?)\}', file.read_text() if file.exists() else "", re.S)
    if not users:
        raise RuntimeError("Install Steam and sign in to it, then MontCS goes on by itself. It does not work with the Flatpak or Snap version of Steam.")
    return max(users, key=lambda u: int((re.search(r'"timestamp"\s+"(\d+)"', u[1], re.I) or [0, 0])[1]))[0]


def cfg_dir():
    return STEAM / f"userdata/{int(steam_id()) - 76561197960265728}/730/local/cfg"


def game_dir():
    file = STEAM / "steamapps/libraryfolders.vdf"
    for lib in re.findall(r'"path"\s+"([^"]+)"', file.read_text() if file.exists() else ""):
        path = Path(lib) / "steamapps/common/Counter-Strike Global Offensive/game/csgo"
        if path.is_dir():
            return path
    raise RuntimeError("MontCS cannot find CS2. Install it in Steam, then try again.")


def cs2_running():
    return subprocess.run(["pgrep", "-x", "cs2"], stdout=subprocess.DEVNULL).returncode == 0


# --- Noticing the player close CS2 ---------------------------------------
# The shell asks whether to record highlights once the player is done playing. The CS2 runs a recording starts close
# too, several times per recording, and must not count: they run while `recording` is set, and in a headless gamescope.

recording = False  # set while a recording may have CS2 open
PLAYED = 5 * 60  # seconds CS2 has to run for a match to have been played in it; shorter runs ask nothing


def cs2_runs():
    """{pid: when it started, in seconds since boot} of the processes called cs2, as pgrep -x cs2 finds them."""
    found = {}
    for proc in Path("/proc").iterdir():
        try:
            if proc.name.isdigit() and (proc / "comm").read_text() == "cs2\n":
                # after the name, which is in brackets and may hold ") " itself: state is the first field, starttime the 20th
                stat = (proc / "stat").read_text().rsplit(") ", 1)[1].split()
                if stat[0] != "Z":  # a zombie has ended, its parent just has not noticed yet
                    found[int(proc.name)] = int(stat[19]) / os.sysconf("SC_CLK_TCK")
        except (OSError, ValueError, IndexError):  # gone in the meantime
            continue
    return found


def uptime():
    return float(Path("/proc/uptime").read_text().split()[0])


def headless(pid):
    """Whether a process runs inside a gamescope without a screen, as recordings do (write_launcher): nobody plays
    there. A gamescope with a screen, which some players play in, does not count."""
    while pid > 1:
        try:
            args = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")
            if Path(args[0]).name == "gamescope" and ("--headless" in args or "--backend=headless" in args
                                                     or ("--backend", "headless") in zip(args, args[1:])):
                return True
            pid = int(re.search(r"^PPid:\s*(\d+)", Path(f"/proc/{pid}/status").read_text(), re.M)[1])
        except (OSError, TypeError):  # gone, or not ours to read
            return False
    return False


class Cs2Watch:
    """Follows each CS2 process from one look to the next, and says when the player has closed one they played in:
    it ran for PLAYED seconds or more, and never while a recording ran or inside a headless gamescope."""

    def __init__(self):
        self.seen = {}  # (pid, when it started): whether the player is the one playing it

    def update(self, runs, ours, now):
        """runs: as cs2_runs() gives them; ours: the pids among them a recording opened; now: seconds since boot.
        True when the player has just closed CS2."""
        running = set(runs.items())
        closed = any(theirs and now - run[1] >= PLAYED for run, theirs in self.seen.items() if run not in running)
        self.seen = {run: self.seen.get(run, True) and run[0] not in ours for run in running}
        return closed

    def look(self):
        runs = cs2_runs()
        return self.update(runs, {pid for pid in runs if recording or headless(pid)}, uptime())


def restore_settings():
    """Undo what a recording leaves behind. Safe to call at any time; does nothing without a backup."""
    if cs2_running():
        return False
    if BACKUP.is_dir():
        shutil.copytree(BACKUP, cfg_dir(), dirs_exist_ok=True)
        shutil.rmtree(BACKUP)
    # A leftover plugin line would keep the player off VAC-secured servers.
    info = game_dir() / "gameinfo.gi"
    text = info.read_bytes()
    clean = re.sub(rb"[ \t]*Game[ \t]+csgo/csdm[ \t]*\r?\n", b"", text)
    if clean != text:
        info.write_bytes(clean)
    _use_headless(False)
    if HIDDEN.exists() and steam_running():  # otherwise once it is: this would open it
        _steam_status("online")
        HIDDEN.unlink()
    modules = subprocess.run(["pactl", "list", "short", "modules"], capture_output=True, text=True).stdout
    for line in modules.splitlines():
        if "sink_name=cs2montage" in line:
            subprocess.run(["pactl", "unload-module", line.split()[0]])
    return True


def steam_running():
    try:
        pid = int((Path.home() / ".steam/steam.pid").read_text())
        return Path(f"/proc/{pid}/comm").read_text() == "steam\n"
    except (OSError, ValueError):  # never opened, or closed: the file stays
        return False


def open_steam(progress=lambda text, **_: None, wait=120):
    """Open Steam if it is closed, and wait until it has signed in: CS2 cannot play demos without it."""
    if steam_running():
        return
    progress("Opening Steam", expect=20)
    log = STEAM / "logs/connection_log.txt"
    before = log.stat().st_size if log.exists() else 0
    # in a session of its own: it stays open when MontCS closes
    subprocess.Popen(["steam", "-silent"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    until = time.monotonic() + wait
    while time.monotonic() < until:
        time.sleep(1)
        go_on()
        said = log.read_bytes() if log.exists() else b""
        # what it wrote since; Steam starts a new file when this one gets long
        if steam_running() and b"[Logged On" in said[before if len(said) >= before else 0:]:
            return
    raise Blocked("Steam was closed, and did not sign in after MontCS opened it. Sign in to Steam, then record again.")


def _steam_status(status):
    """Only while Steam runs: otherwise this command becomes Steam, and does not return."""
    subprocess.run(["steam", f"steam://friends/status/{status}"], capture_output=True, timeout=60)


def hide_from_friends():
    """Appear offline while CS2 records, so friends do not see a game. Only from Online: other choices are the user's."""
    prefs = (STEAM / f"userdata/{int(steam_id()) - 76561197960265728}/config/localconfig.vdf").read_text()
    # shortcut: Steam saves the status a little after it changes, so a change made seconds ago can be missed.
    if re.search(r'ePersonaState\\?":1\b', prefs):
        HIDDEN.touch()
        _steam_status("invisible")


def _use_headless(on):
    """Point csdm at HEADLESS, or back at Steam's own runtime script if it points there now."""
    if not CSDM_SETTINGS.exists():
        return
    settings = json.loads(CSDM_SETTINGS.read_text())
    playback = settings["playback"]
    if not on and playback.get("cs2SteamRuntimeScriptPath") != str(HEADLESS):
        return  # leave a path the user set in CS Demo Manager alone
    playback.update(customCs2SteamRuntimeScriptLocationEnabled=on, cs2SteamRuntimeScriptPath=str(HEADLESS) if on else "")
    tmp = CSDM_SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, indent=2))
    tmp.replace(CSDM_SETTINGS)


def write_launcher(size=(1920, 1080)):
    """Start the next recording through HEADLESS: it adds the camera moves, and runs CS2 in a headless gamescope when
    there is one, so the PC stays usable. False when Steam's runtime is not found, then csdm starts CS2 itself."""
    runtime = next((p for p in (game_dir().parents[2] / "SteamLinuxRuntime_sniper/_v2-entry-point",
                                STEAM / "steamapps/common/SteamLinuxRuntime_sniper/_v2-entry-point") if p.exists()), None)
    if not runtime:
        return False
    # -r: a high refresh so presenting never slows down rendering; nice: the user's own programs come first.
    w, h = size
    game = (f'exec nice -n 10 gamescope --backend headless -w {w} -h {h} -W {w} -H {h} -r 240 -- "{runtime}" "$@"'
            if shutil.which("gamescope") else f'exec "{runtime}" "$@"')
    # csdm has written its actions file by now. CS2 starts even without the camera moves: _record_batch sees it and
    # throws that recording away.
    # CS Demo Manager does not pass MONTCS_DATA on, and inject needs it to find CAMERAS.
    HEADLESS.write_text(f'#!/bin/sh\nMONTCS_DATA={shlex.quote(str(DATA))} {shlex.join(ENGINE)} inject '
                        f'>>"{DATA / "inject.log"}" 2>&1\n'
                        # Steam's runtime shows CS2 only some of the disk: also the folder picked for the demos
                        f'export PRESSURE_VESSEL_FILESYSTEMS_RO={shlex.quote(str((DATA / "demos").resolve()))}\n{game}\n')
    HEADLESS.chmod(0o755)
    _use_headless(True)
    return True


def use_max_graphics():
    """CS2's highest video settings for the next recording. Only after backup_settings(): that is what undoes it."""
    path = cfg_dir() / "cs2_video.txt"
    if not path.exists():
        raise Blocked("CS2 has no video settings on this PC yet. Start CS2 once, then record again.")
    text = path.read_text()
    for name, value in game.MAX.items():
        text = re.sub(rf'("setting\.{name}"\s+)"[^"]*"', rf'\g<1>"{value}"', text)
    path.write_text(text)


def antialiased(settings):
    """Whether CS2 uses MSAA in a recording with these settings."""
    if settings["graphics"] == "max":
        return game.MAX["msaa_samples"] > 0
    path = cfg_dir() / "cs2_video.txt"
    found = re.search(r'"setting\.msaa_samples"\s+"(\d+)"', path.read_text()) if path.exists() else None
    return bool(found and int(found[1]))


def backup_settings():
    tmp = BACKUP.with_suffix(".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(cfg_dir(), tmp)
    tmp.rename(BACKUP)  # atomic, so a half-written backup is never restored


# --- Demos ---------------------------------------------------------------

def run_csdm(*args, look=None):
    p = run([CSDM, *args], look)
    if p.returncode:
        lines = [l for l in (p.stderr + p.stdout).splitlines() if l.strip()]
        raise RuntimeError("CS Demo Manager: " + " / ".join(lines[-4:]))


def analyse(demo):
    (Path.home() / ".config/csdm").mkdir(parents=True, exist_ok=True)  # csdm expects it to exist
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        run_csdm("json", str(demo), "--output-folder", tmp)
        # The export is named after the first path csdm ever saw this demo at, not after this one.
        found = next(Path(tmp).glob("*.json"), None)
        if not found:
            raise RuntimeError("CS Demo Manager could not analyse this demo")
        found.replace(DATA / f"analysis/{demo.stem}.json")


def download_latest(folder, known):
    """Download the matchmaking demos Steam lists as recent, except the known file names.

    Returns the new demos and how many could not be downloaded.
    """
    if cs2_running():
        raise Blocked("CS2 is running. Close it first, downloading would force-close your game.")
    (Path.home() / ".config/csdm").mkdir(parents=True, exist_ok=True)  # csdm expects it to exist
    for name in known:
        (folder / name).touch()  # csdm skips a match when its file is already there
    p = run([CSDM, "dl-valve", "--output", str(folder), "--json"])
    try:
        failed = len(json.loads(p.stdout)["failed"])
    except ValueError:  # no report: it never got as far as the match list
        lines = [l for l in p.stderr.splitlines() if l.strip()]
        raise RuntimeError("Steam did not return your matches. Check that Steam is open and signed in. "
                           + " / ".join(lines[-2:])) from None
    # the .info file is written last, so it marks a complete download
    return sorted(d for d in folder.glob("*.dem") if Path(f"{d}.info").exists()), failed


def clans(demo):
    """The clan tag of each player in a demo who has one, by Steam ID. CS Demo Manager only says one for a whole team,
    which not every player in it has. Read once, about a second, and kept beside the demo."""
    kept = DATA / f"demos/{demo}.clans"
    if not kept.exists():
        try:
            found = subprocess.run([CLANS, DATA / f"demos/{demo}.dem"], capture_output=True, check=True).stdout.decode(errors="replace")
        except (OSError, subprocess.CalledProcessError) as error:
            raise RuntimeError("The players' clan tags could not be read from the demo. Switch Clan tags off in your preset to go on without them.") from error
        part = kept.with_suffix(".clans.part")
        part.write_text(json.dumps(dict(line.split("\t", 1) for line in found.splitlines())))
        part.replace(kept)
    return json.loads(kept.read_text())


def seconds(clip, tick):
    """Where in a clip's recording something happens."""
    return (tick - clip["start"] - LATE) / TICK


def positions(demo, clips):
    """Where everyone is and looks during each of these clips of one demo: [{player: {tick: {...}}}]."""
    numbers = ("x", "y", "z", "yaw", "pitch", "is alive", "is ducking", "is scoping")
    result = [defaultdict(dict) for _ in clips]
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:  # about 300 MB
        p = run([ANALYSER, f"-demo-path={DATA / f'demos/{demo}.dem'}", f"-output={tmp}", "-format=csv", "-positions"])
        table = Path(tmp) / f"{demo}_positions.csv"
        if p.returncode or not table.exists():
            raise RuntimeError("The demo's positions could not be read. " + (p.stderr or p.stdout).strip()[-200:])
        with table.open(newline="") as f:
            for row in csv.DictReader(f):
                for clip, states in zip(clips, result):
                    if clip["start"] <= (tick := int(row["tick"])) <= clip["end"]:
                        states[row["steamid"]][tick] = {k: float(row[k]) for k in numbers} | {"weapon": row["active weapon name"]}
    return result


def find_clips(match, me):
    """A player's moments worth showing: kills close together, or a single wallbang or smoke kill."""
    kills, deaths = defaultdict(list), {}
    for k in sorted(match["kills"], key=lambda k: k["tick"]):
        if k["victimSteamId"] == me:
            deaths[k["roundNumber"]] = k["tick"]
        if k["killerSteamId"] == me and k["killerSide"] != k["victimSide"] and not k["isKillerControllingBot"]:
            kills[k["roundNumber"]].append(k)
    clutches = {c["roundNumber"]: c["opponentCount"] for c in match["clutches"]
                if c["clutcherSteamId"] == me and c["won"]}

    clips = []
    for rnd, ks in kills.items():
        groups = [[ks[0]]]
        for k in ks[1:]:
            if k["tick"] - groups[-1][-1]["tick"] > SPLIT_GAP:
                groups.append([])
            groups[-1].append(k)
        for g in groups:
            count = lambda field: sum(bool(k[field]) for k in g)
            # kills through a wall or smoke count against a clip: the victim can hardly be seen
            specials = {"wallbang": (count("penetratedObjects"), -3), "smoke": (count("isThroughSmoke"), -3),
                        "headshot": (count("isHeadshot"), 1), "no-scope": (count("isNoScope"), 4),
                        "airborne": (count("isKillerAirborne"), 3), "blind": (count("isKillerBlinded"), 3)}
            if len(g) == 1 and not specials["wallbang"][0] and not specials["smoke"][0]:
                continue
            first, last = g[0]["tick"], g[-1]["tick"]
            end = last + TAIL
            if last <= deaths.get(rnd, 0) < end:  # don't show the player's own death
                end = max(deaths[rnd], last + TICK * 3 // 4)
            tags = [f"{n}x {name}" if n > 1 else name for name, (n, _) in specials.items() if n]
            score = 5 * len(g) ** 1.5 + sum(n * points for n, points in specials.values())
            if rnd in clutches and g is groups[-1]:
                tags.insert(0, f"1v{clutches[rnd]} clutch")
                score += 6 * clutches[rnd]
            clips.append({"round": rnd, "start": max(1, first - LEAD), "end": end, "kills": [k["tick"] for k in g],
                          # the kills the killfeed has; measured: CS2 plays from a second before the recording, with an empty one
                          "feed": [k for k in sorted(match["kills"], key=lambda k: k["tick"]) if first - LEAD - TICK < k["tick"] < end],
                          "victims": [k["victimSteamId"] for k in g], "headshots": [k["tick"] for k in g if k["isHeadshot"]],
                          "score": round(score, 1), "tags": tags,
                          "weapons": list(dict.fromkeys(k["weaponName"] for k in g))})
    return clips


def captured(clip, wanted):
    """Whether a clip is of a kind the person wants recorded. wanted: each of CAPTURE_KINDS to one of CAPTURES."""
    n = len(clip["kills"])
    kinds = {f"{min(n, 5)}k", *(tag.split()[-1] for tag in clip["tags"])}
    headshots = (f"{n}x headshot" if n > 1 else "headshot") in clip["tags"]  # every kill is one
    return any(wanted.get(k) == "all" or wanted.get(k) == "headshots" and headshots for k in kinds)


# --- Recording -----------------------------------------------------------

def clip_path(demo, player, shot):
    """Where a shot's recording is kept. shot["cam"] names a guncam.ANGLES camera, otherwise it is first person."""
    # fly-in: not "fly", which are recordings from before it went into the player's head: those are made again
    cam = f"_{shot['cam'].replace('fly', 'fly-in')}" if shot.get("cam") else ""
    return DATA / f"clips/{demo}_{player}_{shot['start']}_{shot['end']}{cam}.mp4"


def known(kept):
    """The game settings in a file, without those that are gone by now (glow: a look has it), and the defaults for the rest."""
    found = json.loads(kept.read_text()) if kept.exists() else {}
    return {k: found.get(k, default) for k, default in game.DEFAULT.items()}


def game_settings():
    """How new recordings should look."""
    return known(GAME)


def recorded_with(path):
    """The game settings a recording was made with, kept beside it. Those from before there were any have none."""
    return known(path.with_suffix(".json"))


def baked(path):
    """Whether a recording has CS2's own killfeed in its picture: those from before edit.py drew it."""
    kept = path.with_suffix(".json")
    return not kept.exists() or json.loads(kept.read_text()).get("killfeed", True)


def batches(shots, budget_seconds):
    """Split shots so each game launch fits its raw frames on disk."""
    out, used = [], budget_seconds + 1
    for s in sorted(shots, key=lambda s: s["start"]):
        length = (s["end"] - s["start"]) / TICK
        if used + length > budget_seconds:
            out.append([])
            used = 0
        out[-1].append(s)
        used += length
    return out


def record_seconds(shots):
    """About how long recording these takes."""
    return 30 * len({s["demo"] for s in shots}) + 6 * sum(s["end"] - s["start"] for s in shots) / TICK


def record(demo, player, shots, progress=lambda text, **_: None, again=False):
    """Record the shots that are not cached yet, or again: all of them, and an old recording stays until its new one is
    there. CS2 opens, plays the demo and closes. progress also gets the shot CS2 is at, and how many there were (number)."""
    settings = game_settings()
    todo = [s for s in shots if again or not clip_path(demo, player, s).exists()]
    if not todo:
        return
    import encoder  # here, not at the top: it imports this module
    encoder.found()  # says so now when this PC cannot encode, not after CS2 has played everything
    budget = min(80, shutil.disk_usage(game_dir()).free / 1e9 / GB_PER_SECOND - 10)
    longest = max(s["end"] - s["start"] for s in todo) / TICK
    if budget < longest:
        raise Blocked(f"Not enough free space on the games drive: {longest + 10:.0f} GB needed to record")
    import guncam
    cams = [s for s in todo if s.get("cam")]
    tracks = {}
    located = todo if game.needs_positions(settings) else cams
    rest = record_seconds([{**s, "demo": demo} for s in todo])
    if located:
        progress("Working out the camera moves" if cams else "Working out where everyone is", expect=15, later=rest)
    where = {id(s): states for s, states in zip(located, positions(demo, [{**s, "start": s["start"] - guncam.BEFORE} if s.get("cam") == "slow" else s for s in located]))} if located else {}
    if cams:
        for s in cams:
            who = s["victims"][-1] if s["cam"] == "victim" else player
            if s["cam"] == "fly":  # a moment before the first kill, kept under the clip's own ticks
                if found := guncam.fly(where[id(s)].get(player, {}), s["start"], s["kills"][0]):
                    s["film"] = {"start": found[0], "end": found[1]}
                tracks[id(s)] = found[2] if found else []
                continue
            start, end = guncam.film(s, s["cam"])
            s["film"] = {"start": start, "end": end}
            # stops a tick early: on the end tick csdm already moves on to the next sequence
            path = (guncam.trail(where[id(s)].get(who, {}), start, end - 1) if s["cam"] == "slow"
                    else guncam.track(where[id(s)].get(who, {}), start, end - 1, s["cam"]))
            tracks[id(s)] = guncam.actions(path, s["cam"])
        cams = [s for s in cams if tracks[id(s)]]  # without moves CS2 would film something else
    for s in todo:
        tracks[id(s)] = tracks.get(id(s), []) + game.actions(settings, {**s, **s.get("film", {})}, where.get(id(s), {}), player)
    # free cameras need another frame rate, so another game launch
    groups = [(g, FPS, (1920, 1080)) for g in batches([s for s in todo if not s.get("cam")], budget)]
    if cams:  # raw frames grow with the picture, so fewer seconds fit on the drive at once
        size = guncam.SIZE
        groups += [(g, guncam.FPS, size) for g in batches([s for s in cams if s["cam"] != "fly"], budget * 1920 * 1080 / size[0] / size[1])]
        groups += [([s], guncam.fly_fps(s["film"]), size) for s in cams if s["cam"] == "fly"]
    open_steam(lambda text, **how: progress(text, later=rest, **how))
    # measured in headless gamescope: about 25 s to start and close, then 5 s per recorded second
    # a free camera's recording is rewritten once more afterwards (guncam.steady): about 1.5 s per second
    takes = lambda group: sum((5 + 1.5 * bool(s.get("cam"))) * (s["end"] - s["start"]) for s in group) / TICK
    done = 0
    for n, (group, fps, size) in enumerate(groups):
        later = sum(25 + takes(g) for g, *_ in groups[n + 1:])
        progress("Opening CS2", expect=25 + takes(group), later=later, number=done)
        _record_batch(demo, player, group, tracks, fps, size, settings, lambda at: progress(
            "Recording in CS2", expect=5 + takes(group[at - 1:]), later=later, number=done + at, shot=group[at - 1]))
        done += len(group)


def end_recording():
    """Ends what a recording has running: its CS2, or the ffmpeg that makes clips of the frames. CS Demo Manager takes that
    for a failure: it deletes the frames (a GB a second), takes its plugin out of CS2 again, and ends by itself. Ended
    itself, it leaves that to its background server, which also ends every other ffmpeg on the PC."""
    ours = []
    for proc in Path("/proc").iterdir():
        with suppress(OSError):  # gone in the meantime
            if proc.name.isdigit() and (proc / "comm").read_text() == "ffmpeg\n" and b".montcs-tmp" in (proc / "cmdline").read_bytes():
                ours.append(int(proc.name))
    for pid in [*cs2_runs(), *ours]:
        with suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


def _record_batch(demo, player, shots, tracks, fps=FPS, size=(1920, 1080), settings=game.DEFAULT, at=lambda number: None):
    """tracks: {id(shot): csdm actions}, a free camera's moves and what the game settings need. settings: the same ones.
    at: told the number of each shot when CS2 begins it."""
    import encoder
    global recording
    planned = {n: tracks[id(s)] for n, s in enumerate(shots, 1) if tracks.get(id(s))}
    if not restore_settings():  # also refuses here: csdm force-closes a running game
        raise Blocked("CS2 is running. Close it first, recording would force-close your game.")
    ticks = [(f["start"], f["end"]) for f in (s.get("film", s) for s in shots)]  # what CS2 plays
    out = DATA / "clips/.montcs-tmp"  # emptied: a name nobody has in a folder they picked themselves
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    config = {
        "demoPath": str(DATA / f"demos/{demo}.dem"), "outputFolderPath": str(out),
        "recordingSystem": "CS", "recordingOutput": "video", "encoderSoftware": "FFmpeg",
        "width": size[0], "height": size[1], "framerate": fps, "trueView": True,
        "closeGameAfterRecording": True, "concatenateSequences": False,
        "ffmpegSettings": {
            "audioBitrate": 256, "constantRateFactor": 14, "customLocationEnabled": True,
            "customExecutableLocation": shutil.which(FFMPEG), "videoContainer": "mp4",
            "videoCodec": encoder.found()[0], "audioCodec": "aac", "inputParameters": "",
            "outputParameters": " ".join([*encoder.settings(17, 4), *encoder.COLOR, "-vf",
                                          f'"{game.filters(antialiased(settings))}scale=out_color_matrix=bt709:out_range=tv,format=yuv420p{encoder.upload()}"'])},
        # csdm strips # and // from this file, so no player names or original file names in here.
        "sequences": [{
            "number": n, "startTick": start,
            "cfg": "cl_drawhud_force_deathnotices -1",  # no killfeed: edit.py draws it. Not a setting CS2 keeps
            "endTick": end, "showOnlyDeathNotices": True,
            "deathNoticesDuration": 5, "playersOptions": [], "cameras": [], "showXRay": False, "showAssists": True,
            "playerVoicesEnabled": False, "recordAudio": True,
            "playerCameras": [] if s.get("cam") else [{"tick": start, "playerSteamId": player, "playerName": "player"}],
        } for n, (s, (start, end)) in enumerate(zip(shots, ticks), 1)]}
    config_file = out / "config.json"
    config_file.write_text(json.dumps(config))

    # csdm forces the game volume to 100%. Play it into a silent output; the recording is not affected.
    sink = subprocess.run(["pactl", "load-module", "module-null-sink", "sink_name=cs2montage",
                           f"sink_properties=device.description={SILENT}"], capture_output=True, text=True)
    backup_settings()
    begun, asked = 0, None

    def look(csdm):
        nonlocal begun, asked
        if cancelled.is_set():
            asked = asked or time.monotonic()
            end_recording()
            if time.monotonic() - asked > 60:  # it should have ended by now
                kill_all(csdm)
        elif (now := min(len(list(game_dir().glob("movie/*/*.wav"))), len(shots))) > begun:  # CS2 starts one with each shot
            begun = now
            at(now)
    recording = True  # the CS2 this opens is not the player's: closing it asks nothing (Cs2Watch)
    try:
        if settings["graphics"] == "max":
            use_max_graphics()
        CAMERAS.unlink(missing_ok=True)
        if not write_launcher(size) and planned:  # restore_settings undoes the launcher
            raise Blocked("The gun cam and these game settings need Steam's Linux runtime (SteamLinuxRuntime_sniper)")
        if planned:
            CAMERAS.write_text(json.dumps({"actions_file": f"{config['demoPath']}.json", "sequences": planned}))
        hide_from_friends()
        convars = cfg_dir() / "cs2_machine_convars.vcfg"
        if sink.returncode == 0 and convars.exists():  # the backup undoes this
            convars.write_text(re.sub(r'("sound_device_override[^"]*"\s+)"[^"]*"', rf'\1"{SILENT}"', convars.read_text()))
        run_csdm("video", "--config-file", str(config_file), look=look)
        if planned and CAMERAS.exists():  # inject() removes it once they are in: this is not what was asked for
            raise RuntimeError(f"The camera moves and game settings did not reach CS2. The reason is in {DATA / 'inject.log'}")
        for n, (s, (start, end)) in enumerate(zip(shots, ticks), 1):
            go_on()
            # by number: a first-person and a camera recording of the same ticks only differ there
            found = next(out.glob(f"*/sequence-{n}-tick-{start}-to-{end}.mp4"), None)
            if found and s.get("cam"):
                import guncam
                guncam.slow_down(found, s["film"]) if s["cam"] == "fly" else guncam.steady(found, size=size)
            if found:
                path = clip_path(demo, player, s)
                found.replace(path)
                path.with_suffix(".json").write_text(json.dumps({**settings, "killfeed": False}))
    finally:
        recording = False
        CAMERAS.unlink(missing_ok=True)
        for _ in range(50):  # CS2 can take a moment to be gone, and writes its settings until then
            if restore_settings():
                break
            time.sleep(0.2)
        shutil.rmtree(out, ignore_errors=True)


def inject():
    """Run by HEADLESS between csdm writing its actions file and CS2 starting: add the camera moves and game settings to it."""
    if not CAMERAS.exists():
        return
    import guncam
    todo = json.loads(CAMERAS.read_text())
    path = Path(todo["actions_file"])
    sequences = json.loads(path.read_text())
    path.write_text(json.dumps(guncam.merge(sequences, todo["sequences"]), indent=2))
    CAMERAS.unlink()  # last: tells _record_batch that the moves are in
    print(f"{path.name}: camera moves for sequences {', '.join(todo['sequences'])} of {len(sequences)}")



def lock_data(wait=45):  # seconds: the shell gives up on an engine after 60
    """Hold DATA/.lock for as long as this process runs; exit if another engine holds it, because a second one
    would delete the first one's work in progress. Keep the returned file open.
    Waits a while first: after a restart, the engine from before may still be finishing what it was doing."""
    import fcntl  # shortcut: Linux only; Windows needs msvcrt.locking here
    lock = open(DATA / ".lock", "w")
    until = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return lock
        except BlockingIOError:
            if time.monotonic() > until:
                sys.exit("MontCS is already running")
            time.sleep(0.2)
