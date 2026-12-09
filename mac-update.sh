#!/usr/bin/env bash
# Offer Tracker - update from git (macOS)
# Pulls the latest code (fast-forward only) and installs the dependencies that changed.
# The app can also be updated from Settings -> 系统管理 -> 更新系统.
set -euo pipefail

echo "========================================"
echo "  Offer Tracker - update (macOS)"
echo "========================================"
echo

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$ROOT/.venv"
API_PORT=10011
cd "$ROOT"

if ! command -v git >/dev/null 2>&1; then
    echo "[ERROR] git not found. Install it: xcode-select --install (or: brew install git)"
    exit 1
fi
if [[ ! -d .git ]]; then
    echo "[ERROR] $ROOT is not a git checkout. Get the app with: git clone https://github.com/henntaidesu/offerTracker"
    exit 1
fi

# a pull could overwrite local edits, so they have to be committed or stashed first
DIRTY="$(git status --porcelain --untracked-files=no)"
if [[ -n "$DIRTY" ]]; then
    echo "[ERROR] These files have local changes:"
    echo "$DIRTY"
    echo
    echo "Commit them, or put them aside with: git stash  (and bring them back later with: git stash pop)"
    exit 1
fi

OLD="$(git rev-parse HEAD)"
echo "[1/3] Pulling from git ($(git rev-parse --abbrev-ref HEAD)) ..."
if ! GIT_TERMINAL_PROMPT=0 git pull --ff-only; then
    echo "[ERROR] git pull failed (no network, or local commits that are not on the server)."
    exit 1
fi
NEW="$(git rev-parse HEAD)"

if [[ "$OLD" == "$NEW" ]]; then
    echo
    echo "Already up to date: $(git log -1 --format='%h %s')"
    exit 0
fi

echo
echo "New commits:"
git log --format='  %h %s' "$OLD..$NEW"
echo

changed() { ! git diff --quiet "$OLD" "$NEW" -- "$@"; }

echo "[2/3] Backend dependencies ..."
if changed backend/requirements.txt && [[ -x "$VENV/bin/python" ]]; then
    "$VENV/bin/python" -m pip install -r backend/requirements.txt
else
    echo "    unchanged"
fi

echo "[3/3] Frontend dependencies ..."
if changed frontend/package.json frontend/package-lock.json && [[ -d frontend/node_modules ]]; then
    if command -v npm >/dev/null 2>&1; then
        (cd frontend && npm install)
    else
        echo "    npm not found, skipped (mac-start.sh installs them on the next start)"
    fi
else
    echo "    unchanged"
fi

echo
echo "========================================"
echo "  Updated to $(git log -1 --format='%h %s')"
if lsof -ti tcp:"$API_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "  The app is running: stop it (Ctrl+C) and run ./mac-start.sh again."
else
    echo "  Start the app with: ./mac-start.sh"
fi
echo "========================================"
