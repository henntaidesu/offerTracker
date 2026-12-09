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
             /opt/homebrew/bin/python3 /usr/local/bin/python3 /opt/miniconda3/bin/python3 python3; do
        c="$(command -v "$c" 2>/dev/null || true)"
        if [[ -n "$c" ]] && py_ok "$c"; then echo "$c"; return 0; fi
    done
    return 1
}

if [[ -x "$VENV/bin/python" ]] && ! py_ok "$VENV/bin/python"; then
    echo "[*] $VENV uses $("$VENV/bin/python" --version 2>&1), the backend needs 3.10+. Recreating it ..."
    rm -rf "$VENV"
fi

if [[ ! -x "$VENV/bin/python" ]]; then
    if ! SYS_PY="$(find_python)"; then
        echo "[ERROR] Python 3.10+ not found. Install one: brew install python@3.12"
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

if ! command -v npm >/dev/null 2>&1; then
    echo "[ERROR] npm not found. Install Node.js: https://nodejs.org/ (or: brew install node)"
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
