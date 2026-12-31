#!/bin/sh
# Installs exactly what requirements.lock holds into a virtual environment: scripts/install-locked.sh .venv
set -e
cd "$(dirname "$0")/.."
# setuptools first: to build what is only published as source, pip would otherwise fetch the newest one, unchecked
grep '^setuptools==' requirements.lock | "$1/bin/python" -m pip install -q --require-hashes -r /dev/stdin
"$1/bin/python" -m pip install -q --require-hashes --no-build-isolation -r requirements.lock
