"""Where demos, clips, exports and songs are kept: in DATA, or in a folder the person picked in Settings.

A picked folder is a link in DATA, so everything else keeps using DATA/clips and the like and never has to know."""
import filecmp
import os
import re
import shutil
import tempfile
from contextlib import suppress
from pathlib import Path

import csdm

NAMES = {"demos": "demos", "clips": "clips", "out": "exports", "music": "songs"}  # the folder in DATA: what the page calls it
MARKER = ".montcs"  # in every picked folder: without it, the drive is not connected and this is only its empty mount point
# What MontCS made. A picked folder can have the person's own files too, which are never moved or deleted.
OURS = dict.fromkeys(("demos", "clips", "music"), re.compile(r"[0-9a-f]{64}[._]")) | {
    "out": re.compile(r"\d{4}-\d\d-\d\d \d\d\.\d\d.*(\.json|-(vertical|landscape)\b.*\.mp4)$")}


def missing(kind):
    place = csdm.DATA / kind
    return place.is_symlink() and not (place / MARKER).exists()


def why_missing():
    """What to tell the person when a folder they picked is not there, or an empty string."""
    gone = next((k for k in NAMES if missing(k)), None)
    return gone and (f"Your {NAMES[gone]} folder is not there: {os.path.realpath(csdm.DATA / gone)}. "
                     "Connect its drive, or pick another folder in Settings.") or ""


def view():
    return [{"kind": k, "path": os.path.realpath(csdm.DATA / k), "picked": (csdm.DATA / k).is_symlink(), "missing": missing(k)} for k in NAMES]


def ours(kind):
    place = csdm.DATA / kind
    return [] if missing(kind) else [f for f in place.iterdir() if f.is_file() and f.name != MARKER
                                     and (not place.is_symlink() or OURS[kind].match(f.name))]


def leftovers():
    """Files that were being written when the engine was killed."""
    return [f for k in NAMES for f in (csdm.DATA / k).glob("*") if f.is_file()
            and (f.suffix in (".part", ".copy") and OURS[k].match(f.stem) or re.fullmatch(r"tmp\w{8}\.part", f.name))]


def bring(source, target):
    """Gives a file a second place, whole or not at all: at once on the same drive, as a copy with its date on another."""
    try:
        os.link(source, target)
    except OSError:  # another drive, or one without links
        part = Path(f"{target}.copy")
        try:
            shutil.copyfile(source, part)
            os.utime(part, ns=((found := source.stat()).st_atime_ns, found.st_mtime_ns))  # dates say what is made from what
            part.replace(target)
        except OSError:
            part.unlink(missing_ok=True)
            raise


def check(kind, path):
    """The folder to move to, None for MontCS's own, or a ValueError that says why it cannot be that one."""
    if kind not in NAMES or not (path is None or isinstance(path, str)):
        raise ValueError("Unknown folder")
    data, place, target = csdm.DATA.resolve(), csdm.DATA / kind, None
    if path is not None and Path(path).resolve() != data / kind:
        target = Path(path).resolve()
        if not Path(path).is_absolute() or not target.is_dir():
            raise ValueError("That folder is not there. Pick another.")
        if data == target or data in target.parents:
            raise ValueError("MontCS keeps its own files in that folder. Pick another.")
        if other := next((k for k in NAMES if k != kind and (csdm.DATA / k).resolve() == target), None):
            raise ValueError(f"Your {NAMES[other]} are in that folder. Pick another.")
    if not missing(kind) and place.resolve() == (target or data / kind):
        raise ValueError(f"Your {NAMES[kind]} are already in that folder")
    into = target or data
    try:
        tempfile.TemporaryFile(dir=into).close()
    except OSError:
        raise ValueError("MontCS cannot write in that folder. Pick another.") from None
    need = sum(f.stat().st_size for f in ours(kind) if f.stat().st_dev != into.stat().st_dev and not (target and (target / f.name).exists()))
    if need > (free := shutil.disk_usage(into).free):
        raise ValueError(f"Your {NAMES[kind]} need {need / 1e9:.1f} GB, and that drive has {free / 1e9:.1f} GB free. Pick another.")
    return target


def move(kind, target, progress, stopping):
    """Moves a folder's files to target (as check() gives it) and uses that from then on. The old files go last, so
    whatever happens, everything is in the place that is used. From a missing folder nothing moves: only the place changes."""
    name, place, new = NAMES[kind], csdm.DATA / kind, csdm.DATA / f"{kind}.new"
    files, source = ours(kind), place.resolve()
    if new.is_symlink():  # from a move that was cut short
        new.unlink()
    shutil.rmtree(new, ignore_errors=True)
    if target:
        new.symlink_to(target)
    else:
        new.mkdir()
    sizes = {f: f.stat().st_size for f in files}
    done, made = 0, []
    try:
        for f in files:
            if stopping.is_set():
                raise RuntimeError(f"MontCS was closed. Your {name} are still where they were.")
            progress(f"Moving your {name}", fraction=done / max(sum(sizes.values()), 1))
            if not (to := new / f.name).exists():
                made.append(to)
                bring(f, to)
            elif not filecmp.cmp(f, to):
                raise RuntimeError(f"That folder has other files with the same names, such as {f.name}. Your {name} are still where they were. Pick another folder.")
            done += sizes[f]
        if target:
            (target / MARKER).touch()
    except BaseException:
        for f in made:
            with suppress(OSError):
                f.unlink()
        new.unlink() if target else shutil.rmtree(new, ignore_errors=True)
        raise
    if place.is_symlink():
        place.unlink()
    else:
        source = Path(tempfile.mkdtemp(prefix=f"{kind}.old-", dir=csdm.DATA))
        place.rename(source)
    new.rename(place)  # cut short just before this: prepare() does it
    kept = 0
    for f in files:
        try:
            (source / f.name).unlink(missing_ok=True)
        except OSError:
            kept += 1
    with suppress(OSError):
        (source / MARKER).unlink()
    if source.parent == csdm.DATA:
        with suppress(OSError):  # anything in it that MontCS did not make stays
            source.rmdir()
    return f"Your {name} are in {place.resolve()} now." + (f" {kept} old files could not be deleted from {source}." if kept else "")


def prepare():
    """At start-up: every folder is there, unless it is a picked one whose drive is not."""
    for kind in NAMES:
        place, new = csdm.DATA / kind, csdm.DATA / f"{kind}.new"
        if not place.is_symlink() and not place.exists() and (new.is_symlink() or new.exists()):
            new.rename(place)
        if not place.is_symlink():
            place.mkdir(parents=True, exist_ok=True)
