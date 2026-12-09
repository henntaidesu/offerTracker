"""Dev backend for windows-start.bat / mac-start.sh: runs uvicorn, and runs it again whenever it exits with
RESTART_CODE (the 更新系统 button on the settings page does that after pulling an update, see app/system.py).

Usage: python serve.py --host 127.0.0.1 --port 10011   (the arguments go to uvicorn)
"""
import os
import subprocess
import sys
from pathlib import Path

RESTART_CODE = 3  # same as app/system.py


def main() -> int:
    env = {**os.environ, "OFFERTRACKER_SUPERVISED": "1"}
    cmd = [sys.executable, "-m", "uvicorn", "app.main:app", *sys.argv[1:]]
    while True:
        try:
            code = subprocess.call(cmd, cwd=Path(__file__).resolve().parent, env=env)
        except KeyboardInterrupt:  # Ctrl+C reaches uvicorn too; it stops by itself
            return 130
        if code != RESTART_CODE:
            return code
        print("[*] Restarting backend to apply the update ...", flush=True)


if __name__ == "__main__":
    sys.exit(main())
