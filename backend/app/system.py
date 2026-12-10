"""系统管理: the installed version, and updating it from git (settings page → 更新系统).

Only a git checkout can be updated here. Started with windows-start.bat / mac-start.sh the backend runs under
backend/serve.py, which starts it again after an update (``restart``); started any other way, the update still pulls
the code, but the app has to be started again by hand. windows-update.bat / mac-update.sh do the same update from a terminal.

自动检查更新 (setting ``update_check``: every 1, 3 or 7 days, or off) fetches and remembers what it found, for the page
to show; installing waits for the user to press 更新系统. With 自动更新 (setting ``auto_update``) on as well, what that
check finds is installed at once (then the backend restarts, like the button does). With the check off, 自动更新 does
nothing either.
"""
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import traceback
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException

from .database import connect, get_settings, now_iso

router = APIRouter(prefix="/api/system")

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
RESTART_CODE = 3  # same as backend/serve.py: exiting with it makes serve.py start the backend again
SUPERVISED = os.environ.get("OFFERTRACKER_SUPERVISED") == "1"  # set by backend/serve.py
FRONTEND_DEPS = ("frontend/package.json", "frontend/package-lock.json")
SHOWN_COMMITS = 30
BOOT = uuid.uuid4().hex  # changes with every start: the page waits for a new one after /restart

CHECK_TICK = 60  # seconds between looks at whether an automatic update check is due

_updating = threading.Lock()  # one git operation at a time: a check, or an update
_restart = False
_last_check: dict | None = None  # the latest check (by hand or automatic): what fetch() found, or the error
_stop = threading.Event()
_checker: threading.Thread | None = None


def unsupported() -> str | None:
    """Why this install cannot update itself, or None."""
    if not shutil.which("git"):
        return "no_git"
    if not (ROOT / ".git").exists():
        return "no_repo"
    return None


def run(cmd: list[str], *, cwd: Path = ROOT, timeout: int = 60, code: str = "errors.update_git_failed",
        tool: str = "git") -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}  # a fetch that wants a password fails instead of hanging
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, detail={"code": "errors.update_timeout"})
    if r.returncode:
        error = (r.stderr.strip() or r.stdout.strip())[-500:]
        raise HTTPException(502, detail={"code": code, "params": {"error": error, "tool": tool}})
    return r.stdout.strip()


def git(*args: str, timeout: int = 30) -> str:
    return run(["git", *args], timeout=timeout)


def require_supported() -> None:
    if reason := unsupported():
        raise HTTPException(409, detail={"code": "errors.update_unsupported", "params": {"reason": reason}})


def commit(ref: str) -> dict:
    full, short, date, subject = git("log", "-1", "--format=%H%x1f%h%x1f%cI%x1f%s", ref).split("\x1f")
    return {"hash": full, "short": short, "date": date, "subject": subject}


def upstream() -> str:
    try:
        return git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    except HTTPException:
        raise HTTPException(409, detail={"code": "errors.update_no_upstream"})


def dirty_files() -> list[str]:
    """Tracked files changed locally: a pull could overwrite them, so the update refuses to run while there are any."""
    return git("diff", "--name-only", "HEAD").splitlines()  # staged and unstaged


def fetch() -> dict:
    """Fetches the upstream branch and compares it with HEAD."""
    remote = upstream()
    git("fetch", "--quiet", remote.split("/", 1)[0], timeout=120)
    behind = int(git("rev-list", "--count", "HEAD..@{u}"))
    ahead = int(git("rev-list", "--count", "@{u}..HEAD"))
    log = git("log", f"-{SHOWN_COMMITS}", "--format=%h%x1f%cI%x1f%s", "HEAD..@{u}")
    commits = [dict(zip(("short", "date", "subject"), line.split("\x1f"))) for line in log.splitlines() if line]
    return {"upstream": remote, "behind": behind, "ahead": ahead, "commits": commits, "latest": commit("@{u}")}


def lan_addresses() -> list[str]:
    """This computer's IPv4 addresses that other devices of the network can reach (no loopback / link-local).
    The UDP "connect" only picks the outgoing interface: nothing is sent."""
    found = set()
    try:
        found |= {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in found if not ip.startswith(("127.", "169.254.", "0.")))


@router.get("/access")
def access():
    """允许其他设备访问: asked every few seconds by the page server (frontend/accessGuard.js), which turns away the
    requests of other devices while it is off; the settings page shows the addresses they can use."""
    db = connect()
    try:
        allow = get_settings(db)["allow_remote"]
    finally:
        db.close()
    return {"allow_remote": allow, "addresses": lan_addresses()}


@router.get("/version")
def version():
    reason = unsupported()
    db = connect()
    try:
        auto_update = get_settings(db)["auto_update"]
    finally:
        db.close()
    info = {"supported": reason is None, "reason": reason, "supervised": SUPERVISED, "boot": BOOT, "last_check": _last_check,
            "auto_update": auto_update}
    if reason is None:
        info |= {"branch": git("rev-parse", "--abbrev-ref", "HEAD"), "current": commit("HEAD")}
    return info


def record_check() -> dict:
    """Fetches and remembers the result (or the error) as the latest check. The caller holds _updating."""
    global _last_check
    try:
        _last_check = {**fetch(), "dirty": dirty_files(), "checked_at": now_iso()}
    except HTTPException as e:
        _last_check = {"error": e.detail, "checked_at": now_iso()}
        raise
    return _last_check


@router.post("/check")
def check():
    require_supported()
    if not _updating.acquire(blocking=False):
        raise HTTPException(409, detail={"code": "errors.update_running"})
    try:
        return record_check()
    finally:
        _updating.release()


# ---------- 自动检查更新 ----------

def check_due(minutes: int) -> bool:
    if not minutes:
        return False
    if _last_check is None:
        return True
    return datetime.now() - datetime.fromisoformat(_last_check["checked_at"]) >= timedelta(minutes=minutes)


def _check_loop() -> None:
    while not _stop.wait(CHECK_TICK):
        db = connect()
        try:
            settings = get_settings(db)
        finally:
            db.close()
        minutes = settings["update_check"]
        auto = settings["auto_update"] and bool(minutes)  # 自动更新 installs what 自动检查更新 finds
        # 自动更新 just switched on after a check had already found something: no need to wait for the next check
        found = auto and _last_check and _last_check.get("behind") and not _last_check.get("dirty") \
            and not _last_check.get("ahead")
        if not (check_due(minutes) or found) or not _updating.acquire(blocking=False):
            continue
        result = None
        try:
            state = record_check()
            if auto and state["behind"] and not state["dirty"] and not state["ahead"]:
                result = install(state)
        except HTTPException:
            pass  # offline etc.: remembered as the latest check, tried again after the next interval
        except Exception:  # a broken check must not end the loop
            traceback.print_exc()
        finally:
            _updating.release()
        if result and result["restart"]:
            restart()  # the new backend code runs from now on; the page sees the new boot id and reloads


def start_update_checker() -> None:
    global _checker
    if unsupported() or (_checker and _checker.is_alive()):
        return
    _stop.clear()
    _checker = threading.Thread(target=_check_loop, name="update-checker", daemon=True)
    _checker.start()


def stop_update_checker() -> None:
    _stop.set()


def install(state: dict) -> dict:
    """git merge --ff-only, then the dependencies that changed. ``state`` is the check just made (_last_check);
    the caller holds _updating. Answers what changed and whether the backend restarts."""
    if dirty := state["dirty"]:
        raise HTTPException(409, detail={"code": "errors.update_dirty", "params": {"files": ", ".join(dirty[:10])}})
    if state["ahead"]:
        raise HTTPException(409, detail={"code": "errors.update_diverged", "params": {"n": state["ahead"]}})
    before, found = git("rev-parse", "HEAD"), state["behind"]
    if found:
        git("merge", "--ff-only", "@{u}", timeout=120)
    after = git("rev-parse", "HEAD")
    if before == after:
        return {"updated": False, "current": commit("HEAD"), "restart": False}

    changed = git("diff", "--name-only", before, after).splitlines()
    if "backend/requirements.txt" in changed:
        run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "backend" / "requirements.txt")],
            timeout=900, code="errors.update_deps_failed", tool="pip")
    frontend_deps = any(f in changed for f in FRONTEND_DEPS)
    npm = shutil.which("npm")
    if frontend_deps and npm and (FRONTEND / "node_modules").exists():
        run([npm, "install"], cwd=FRONTEND, timeout=900, code="errors.update_deps_failed", tool="npm")
    # a checkout that serves a built frontend (frontend/dist, no Vite dev server) has to build it again;
    # docs/ is bundled into it too (the 使用手册 page)
    if npm and (FRONTEND / "dist").exists() and any(f.startswith(("frontend/", "docs/")) for f in changed):
        run([npm, "run", "build"], cwd=FRONTEND, timeout=900, code="errors.update_deps_failed", tool="npm")

    backend_changed = any(f.startswith("backend/") for f in changed)
    state.update(behind=0, commits=[])  # state is _last_check: what it found is installed now
    return {
        "updated": True,
        "from": commit(before),
        "current": commit(after),
        "commits": found,
        "frontend_deps": frontend_deps,
        "backend_changed": backend_changed,
        "restart": backend_changed and SUPERVISED,  # the page calls /restart next
        "manual_restart": backend_changed and not SUPERVISED,
    }


@router.post("/update")
def update():
    require_supported()
    if not _updating.acquire(blocking=False):
        raise HTTPException(409, detail={"code": "errors.update_running"})
    try:
        return install(record_check())
    finally:
        _updating.release()


@router.post("/restart", status_code=202)
def restart():
    """Stops the backend with RESTART_CODE once this answer is out; serve.py starts it again with the new code."""
    if not SUPERVISED:
        raise HTTPException(409, detail={"code": "errors.restart_unsupported"})
    global _restart
    _restart = True
    threading.Timer(0.5, _shutdown).start()
    return {"restarting": True}


def _shutdown() -> None:
    # uvicorn's Server installs its own handle_exit as the signal handler: setting should_exit on it is what Ctrl+C
    # does, a graceful stop in which the app's lifespan shutdown runs (and ends with exit_if_restarting)
    server = getattr(signal.getsignal(signal.SIGINT), "__self__", None)
    if server is not None and hasattr(server, "should_exit"):
        server.should_exit = True
        threading.Timer(15, _exit).start()  # a request that never finishes must not keep the old backend up
    else:
        _exit()


def _exit() -> None:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(RESTART_CODE)


def exit_if_restarting() -> None:
    """Called last in the app's lifespan shutdown: after a restart request, the process ends with RESTART_CODE."""
    if _restart:
        _exit()
