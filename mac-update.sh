#!/usr/bin/env bash
# Offer Tracker - update from git (macOS)
# Looks for a new version, shows what changed and asks before installing it (fast-forward pull + the dependencies
# that changed). After the update the app is (re)started with mac-start.sh.
# The app can also be updated from Settings -> 系统管理 -> 更新系统.
set -euo pipefail

echo "========================================"
echo "  Offer Tracker - update (macOS)"
echo "========================================"
echo

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$ROOT/.venv"
WEB_PORT=10010
API_PORT=10011
export GIT_TERMINAL_PROMPT=0  # a fetch that wants a password fails instead of hanging
# a Node.js that mac-start.sh downloaded goes first on PATH
if [[ -x "$ROOT/.tools/node/bin/node" ]]; then
    export PATH="$ROOT/.tools/node/bin:$PATH"
fi
cd "$ROOT"

if ! command -v git >/dev/null 2>&1; then
    echo "[ERROR] git not found. Install it: xcode-select --install (or: brew install git)"
    exit 1
fi
if [[ ! -d .git ]]; then
    echo "[ERROR] $ROOT is not a git checkout. Get the app with: git clone https://github.com/henntaidesu/offerTracker"
    exit 1
fi
if ! git rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1; then
    echo "[ERROR] The branch $(git rev-parse --abbrev-ref HEAD) has no remote branch to update from."
    exit 1
fi

echo "[1/4] Checking for updates ..."
if ! git fetch --quiet; then
    echo "[ERROR] git fetch failed (no network?)."
    exit 1
fi
BEHIND="$(git rev-list --count 'HEAD..@{u}')"
AHEAD="$(git rev-list --count '@{u}..HEAD')"
if [[ "$BEHIND" == 0 ]]; then
    echo
    echo "Already up to date: $(git log -1 --format='%h %s')"
    exit 0
fi

echo
echo "$BEHIND new update(s):"
git log --format='  %h %s' 'HEAD..@{u}'
echo

# a pull could overwrite local edits, so they have to be committed or stashed first
DIRTY="$(git status --porcelain --untracked-files=no)"
if [[ -n "$DIRTY" ]]; then
    echo "[ERROR] These files have local changes:"
    echo "$DIRTY"
    echo
    echo "Commit them, or put them aside with: git stash  (and bring them back later with: git stash pop)"
    exit 1
fi
if [[ "$AHEAD" != 0 ]]; then
    echo "[ERROR] There are $AHEAD local commit(s) that are not on the server, so the update cannot fast-forward."
    exit 1
fi

# nothing is installed without the user's OK
read -r -p "Update now? The running app will be restarted. [Y/n] " ANSWER || ANSWER=n
if [[ "$ANSWER" =~ ^[Nn] ]]; then
    echo "Update cancelled."
    exit 0
fi

OLD="$(git rev-parse HEAD)"
echo "[2/4] Pulling from git ..."
if ! git merge --ff-only --quiet '@{u}'; then
    echo "[ERROR] git pull failed."
    exit 1
fi
NEW="$(git rev-parse HEAD)"

changed() { ! git diff --quiet "$OLD" "$NEW" -- "$@"; }

echo "[3/4] Dependencies ..."
if changed backend/requirements.txt && [[ -x "$VENV/bin/python" ]]; then
    if ! "$VENV/bin/python" -m pip install -r backend/requirements.txt; then
        echo "[ERROR] pip install failed. Run it again with: .venv/bin/python -m pip install -r backend/requirements.txt"
        exit 1
    fi
fi
if changed frontend/package.json frontend/package-lock.json && [[ -d frontend/node_modules ]]; then
    if command -v npm >/dev/null 2>&1; then
        if ! (cd frontend && npm install); then
            echo "[ERROR] npm install failed. Run it again with: cd frontend && npm install"
            exit 1
        fi
    else
        echo "    npm not found, skipped (mac-start.sh installs them on start)"
    fi
fi

echo
echo "Updated to $(git log -1 --format='%h %s')"
echo

# ---- restart: stop the running app (its mac-start.sh stops with it), then start it again here ----
echo "[4/4] Restarting the app ..."
listening() { lsof -ti tcp:"$1" -sTCP:LISTEN 2>/dev/null || true; }
for port in "$WEB_PORT" "$API_PORT"; do
    pids="$(listening "$port")"
    if [[ -n "$pids" ]]; then
        echo "    stopping the app on port $port ..."
        kill $pids 2>/dev/null || true
    fi
done
# wait for the old start script to finish its own cleanup, which would otherwise stop the new backend
for _ in $(seq 1 20); do
    if [[ -z "$(listening "$WEB_PORT")$(listening "$API_PORT")" ]] && ! pgrep -f mac-start.sh >/dev/null 2>&1; then
        break
    fi
    sleep 0.5
done
for port in "$WEB_PORT" "$API_PORT"; do
    pids="$(listening "$port")"
    [[ -n "$pids" ]] && kill -9 $pids 2>/dev/null || true
done

exec "$ROOT/mac-start.sh"
