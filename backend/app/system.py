"""系统管理: the installed version, and updating it from git (settings page → 更新系统).

Only a git checkout can be updated here. Started with windows-start.bat / mac-start.sh the backend runs under
backend/serve.py, which starts it again after an update (``restart``); started any other way, the update still pulls
the code, but the app has to be started again by hand. The packaged exe has no checkout and is updated by downloading
a new release. windows-update.bat / mac-update.sh do the same update from a terminal, with the app closed.
"""
import os
import shutil
import signal
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/system")

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
RESTART_CODE = 3  # same as backend/serve.py: exiting with it makes serve.py start the backend again
SUPERVISED = os.environ.get("OFFERTRACKER_SUPERVISED") == "1"  # set by backend/serve.py
FRONTEND_DEPS = ("frontend/package.json", "frontend/package-lock.json")
SHOWN_COMMITS = 30
BOOT = uuid.uuid4().hex  # changes with every start: the page waits for a new one after /restart

_updating = threading.Lock()
_restart = False


def unsupported() -> str | None:
    """Why this install cannot update itself, or None."""
    if getattr(sys, "frozen", False):
        return "frozen"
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


@router.get("/version")
def version():
    reason = unsupported()
    info = {"supported": reason is None, "reason": reason, "supervised": SUPERVISED, "boot": BOOT}
    if reason is None:
        info |= {"branch": git("rev-parse", "--abbrev-ref", "HEAD"), "current": commit("HEAD")}
    return info


@router.post("/check")
def check():
    require_supported()
    return {**fetch(), "dirty": dirty_files()}


@router.post("/update")
def update():
    """git pull --ff-only, then the dependencies that changed. Answers what changed and whether the backend restarts."""
    require_supported()
    if not _updating.acquire(blocking=False):
        raise HTTPException(409, detail={"code": "errors.update_running"})
    try:
        state = fetch()
        if dirty := dirty_files():
            raise HTTPException(409, detail={"code": "errors.update_dirty", "params": {"files": ", ".join(dirty[:10])}})
        if state["ahead"]:
            raise HTTPException(409, detail={"code": "errors.update_diverged", "params": {"n": state["ahead"]}})
        before = git("rev-parse", "HEAD")
        if state["behind"]:
            git("merge", "--ff-only", "@{u}", timeout=120)
        after = git("rev-parse", "HEAD")
        if before == after:
            return {"updated": False, "current": commit("HEAD")}

        changed = git("diff", "--name-only", before, after).splitlines()
        if "backend/requirements.txt" in changed:
            run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "backend" / "requirements.txt")],
                timeout=900, code="errors.update_deps_failed", tool="pip")
        frontend_deps = any(f in changed for f in FRONTEND_DEPS)
        npm = shutil.which("npm")
        if frontend_deps and npm and (FRONTEND / "node_modules").exists():
            run([npm, "install"], cwd=FRONTEND, timeout=900, code="errors.update_deps_failed", tool="npm")
        # a checkout that serves a built frontend (frontend/dist, no Vite dev server) has to build it again
        if npm and (FRONTEND / "dist").exists() and any(f.startswith("frontend/") for f in changed):
            run([npm, "run", "build"], cwd=FRONTEND, timeout=900, code="errors.update_deps_failed", tool="npm")

        backend_changed = any(f.startswith("backend/") for f in changed)
        return {
            "updated": True,
            "from": commit(before),
            "current": commit(after),
            "commits": state["behind"],
            "frontend_deps": frontend_deps,
            "backend_changed": backend_changed,
            "restart": backend_changed and SUPERVISED,  # the page calls /restart next
            "manual_restart": backend_changed and not SUPERVISED,
        }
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
