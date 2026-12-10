#!/usr/bin/env bash
# Offer Tracker - dev startup (macOS, uses a local .venv instead of conda)
set -euo pipefail

echo "========================================"
echo "  Offer Tracker - dev startup (macOS)"
echo "========================================"
echo

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VENV="$ROOT/.venv"
WEB_PORT=10010
API_PORT=10011
# Python / Node.js are downloaded into .tools when the Mac has none (see get_python / get_node)
TOOLS="$ROOT/.tools"
PBS_TAG=20261208
PY_VER=3.12.16
NODE_VER=26.15.0
case "$(uname -m)" in
    arm64) PY_ARCH=aarch64; NODE_ARCH=arm64 ;;
    *)     PY_ARCH=x86_64;  NODE_ARCH=x64 ;;
esac

# Make sure we never pick up an active conda env by accident.
if [[ -n "${CONDA_PREFIX:-}" ]]; then
    echo "[*] Ignoring active conda env ($CONDA_PREFIX), using .venv instead."
fi

# ---- python / venv check (before starting anything, so a failure leaves nothing running) ----
# The backend needs Python >= 3.10 (it uses `X | None` annotations); macOS's own /usr/bin/python3 is 3.9.
py_ok() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; }

find_python() {
    local c
    for c in python3.13 python3.12 python3.11 python3.10 python3.14 \
             /opt/homebrew/bin/python3 /usr/local/bin/python3 /opt/miniconda3/bin/python3 python3              "$TOOLS/python/bin/python3"; do
        c="$(command -v "$c" 2>/dev/null || true)"
        if [[ -n "$c" ]] && py_ok "$c"; then echo "$c"; return 0; fi
    done
    return 1
}

# no usable Python: download a standalone build (python-build-standalone) into .tools/python
get_python() {
    echo "[*] Python 3.10+ not found. Downloading Python $PY_VER into $TOOLS/python ..." >&2
    mkdir -p "$TOOLS"
    rm -rf "$TOOLS/python"
    curl -L --fail --progress-bar         "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/cpython-$PY_VER+$PBS_TAG-$PY_ARCH-apple-darwin-install_only.tar.gz"         | tar -xz -C "$TOOLS" || return 1
    echo "$TOOLS/python/bin/python3"
}

if [[ -x "$VENV/bin/python" ]] && ! py_ok "$VENV/bin/python"; then
    echo "[*] $VENV uses $("$VENV/bin/python" --version 2>&1), the backend needs 3.10+. Recreating it ..."
    rm -rf "$VENV"
fi

if [[ ! -x "$VENV/bin/python" ]]; then
    if ! SYS_PY="$(find_python)" && ! SYS_PY="$(get_python)"; then
        echo "[ERROR] Downloading Python failed. Check the network and start again."
        exit 1
    fi
    echo "[*] Creating virtualenv at $VENV using $SYS_PY ($("$SYS_PY" --version 2>&1)) ..."
    "$SYS_PY" -m venv "$VENV"
    "$VENV/bin/python" -m pip install --upgrade pip
fi

PY="$VENV/bin/python"
echo "Using python: $PY ($("$PY" --version))"

if ! "$PY" -c "import fastapi, uvicorn, playwright" >/dev/null 2>&1; then
    echo "[*] Installing backend deps ..."
    if ! "$PY" -m pip install -r "$BACKEND/requirements.txt"; then
        echo "[ERROR] pip install failed."
        exit 1
    fi
fi

# ---- node check (a Node.js downloaded earlier goes first on PATH) ----
# Vite needs Node.js ^20.19 or >=22.12
node_ok() {
    command -v npm >/dev/null 2>&1 && node -e "const [a, b] = process.versions.node.split('.').map(Number);         process.exit(a > 22 || (a === 22 && b >= 12) || (a === 20 && b >= 19) ? 0 : 1)" >/dev/null 2>&1
}

# no usable Node.js: download the official tarball into .tools/node
get_node() {
    local name="node-v$NODE_VER-darwin-$NODE_ARCH"
    echo "[*] Node.js 20.19+ / 22.12+ not found. Downloading Node.js $NODE_VER into $TOOLS/node ..."
    mkdir -p "$TOOLS"
    rm -rf "$TOOLS/node" "$TOOLS/$name"
    curl -L --fail --progress-bar "https://nodejs.org/dist/v$NODE_VER/$name.tar.gz" | tar -xz -C "$TOOLS" || return 1
    mv "$TOOLS/$name" "$TOOLS/node"
}

if [[ -x "$TOOLS/node/bin/node" ]]; then
    export PATH="$TOOLS/node/bin:$PATH"
fi
if ! node_ok; then
    if ! get_node; then
        echo "[ERROR] Downloading Node.js failed. Check the network and start again."
        exit 1
    fi
    export PATH="$TOOLS/node/bin:$PATH"
fi
echo "Using node: $(node --version)"

# ---- already running? ----
# A second start would stop the running backend and then fail on the frontend port, leaving nothing working.
if lsof -ti tcp:"$WEB_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "[ERROR] Port $WEB_PORT is already in use: Offer Tracker is probably running already."
    echo "        Open http://localhost:$WEB_PORT in the browser, or stop the other start script (Ctrl+C) first."
    exit 1
fi

# ---- stale backend ----
# A backend left over from a killed terminal still holds the port, and the new one would fail to bind.
stop_port() {
    local pids
    pids="$(lsof -ti tcp:"$API_PORT" -sTCP:LISTEN 2>/dev/null || true)"
    if [[ -n "$pids" ]]; then
        echo "[*] Port $API_PORT is held by PID(s) $(echo $pids), stopping ..."
        kill $pids 2>/dev/null || true
        sleep 1
        kill -9 $pids 2>/dev/null || true
    fi
}
stop_port

# ---- backend ----
echo "[1/2] Starting backend (uvicorn :$API_PORT) ..."
# serve.py runs uvicorn and starts it again after the 更新系统 button (settings page) has pulled an update
(cd "$BACKEND" && exec "$PY" serve.py --host 127.0.0.1 --port "$API_PORT") &
BACKEND_PID=$!

cleanup() {
    echo
    echo "Stopping backend on port $API_PORT ..."
    kill "$BACKEND_PID" 2>/dev/null || true
    stop_port
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# wait until it answers (the first start imports faster-whisper etc. and can take a while); stop if it crashed
printf "    waiting for backend"
for _ in $(seq 1 120); do
    if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
        echo
        echo "[ERROR] Backend exited during startup, see the traceback above."
        exit 1
    fi
    if curl -s -o /dev/null "http://127.0.0.1:$API_PORT/api/settings"; then
        echo " ok"
        break
    fi
    printf "."
    sleep 1
done

# ---- frontend ----
echo "[2/2] Preparing frontend dev server ..."
cd "$FRONTEND"
if [[ ! -d node_modules ]]; then
    echo "Installing frontend deps ..."
    if ! npm install; then
        echo "[ERROR] npm install failed. Check the network or package.json"
        exit 1
    fi
fi

echo
echo "========================================"
echo "  Frontend:  http://localhost:$WEB_PORT"
echo "  Backend :  http://localhost:$API_PORT  (API docs: /docs)"
echo "  Press Ctrl+C to stop both."
echo "========================================"
echo

npm run dev
