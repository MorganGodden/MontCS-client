#!/usr/bin/env python3
"""Numbers a release and puts it on the server. The release workflow does both on every push to main.
  publish.py next              the version after the newest one out, or tauri.conf.json's when that is higher
  publish.py put VERSION DIR   uploads the AppImage in DIR, then latest.json, which the updater and the website follow
MONTCS_SERVER: the server. DEPLOY_TO: user@host, whose key can only write to the server's releases/ (see the README)."""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = os.environ.get("MONTCS_SERVER", "").rstrip("/")
FIRST = "77e51e0"  # what 0.1.0 was built from: its latest.json does not say


def ask(path, method="GET"):
    return urllib.request.urlopen(urllib.request.Request(SERVER + path, method=method), timeout=30)


def number(version):
    return tuple(int(n) for n in version.split("."))


def following(newest, configured):
    major, minor, patch = number(newest)
    return ".".join(map(str, max((major, minor, patch + 1), number(configured))))


def notes(since, size):
    """What the app says when it offers the update: the titles of the commits that changed the app."""
    log = subprocess.run(["git", "log", "--no-merges", "--format=%s", f"{since}..HEAD", "--", ".", ":!*.md", ":!.github", ":!scripts",
                          ":!ui/a11y", ":!test_edit.py"], cwd=ROOT, capture_output=True, text=True)
    titles = log.stdout.splitlines() or ["Small fixes"]
    more = [f"And {len(titles) - 5} more"] if len(titles) > 5 else []
    # 0.1.0 shows no progress and does not wait for a recording, so it is said here
    return ". ".join([*titles[:5], *more, f"It is a download of {size / 1e6:.0f} MB, and MontCS then restarts by itself, so don't record meanwhile."])


def upload(*what):
    subprocess.run(["rsync", "-t", "--chmod=F644", *map(str, what), f"{os.environ['DEPLOY_TO']}:./"], check=True)


def put(version, folder):
    before = json.load(ask("/downloads/latest.json"))
    if number(version) <= number(before["version"]):
        raise SystemExit(f"{before['version']} is out already, so {version} would reach no one. Run the whole workflow again.")
    name = f"MontCS_{version}_amd64.AppImage"
    app, signature = Path(folder, name), Path(folder, f"{name}.sig")
    size = app.stat().st_size
    upload(app, signature)
    if int(ask(f"/downloads/{name}", "HEAD").headers["Content-Length"]) != size:
        raise SystemExit(f"{name} did not arrive whole. Nothing was switched over.")
    older = [before["version"], *before.get("previous", [])]
    with tempfile.TemporaryDirectory() as tmp:
        latest = Path(tmp, "latest.json")
        latest.write_text(json.dumps({
            "version": version, "notes": notes(before.get("commit", FIRST), size), "pub_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "platforms": {"linux-x86_64": {"url": f"{SERVER}/downloads/{name}", "signature": signature.read_text().strip()}},
            "commit": os.environ["GITHUB_SHA"], "previous": older[:2]}, indent=1))
        upload(latest)
        offered = json.load(ask(f"/v1/update/linux/x86_64/{before['version']}"))
        if offered["version"] != version:
            raise SystemExit(f"The server offers {offered['version']}, not {version}.")
        latest.unlink()
        for old in older[2:]:  # the newest three stay: a copy may be downloading the one before
            subprocess.run(["rsync", "-r", "--delete", f"--include=/MontCS_{old}_amd64.AppImage*", "--exclude=*", f"{tmp}/", f"{os.environ['DEPLOY_TO']}:./"], check=True)
    print(f"MontCS {version} is out.\n{offered['notes']}")


if __name__ == "__main__":
    if sys.argv[1:] == ["next"]:
        print(following(json.load(ask("/downloads/latest.json"))["version"], json.loads((ROOT / "src-tauri/tauri.conf.json").read_text())["version"]))
    elif sys.argv[1:2] == ["put"] and len(sys.argv) == 4:
        put(*sys.argv[2:])
    else:
        raise SystemExit(__doc__)
