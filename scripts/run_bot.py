"""Managed bot entry: check the local runtime before starting NoneBot."""
from __future__ import annotations

import os
from pathlib import Path
import runpy
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.deploy_support import startup_errors


def main() -> int:
    os.chdir(PROJECT_ROOT)
    print("AlgoQuest managed startup: checking runtime, dependencies, configuration and Chromium...", flush=True)
    errors = startup_errors(PROJECT_ROOT)
    if errors:
        for error in errors:
            print(f"STARTUP CHECK: {error}", file=sys.stderr, flush=True)
        print("Bot was not started. Fix the environment and restart the service.", file=sys.stderr, flush=True)
        return 2
    print("Startup checks passed; starting AlgoQuest.", flush=True)
    sys.argv = [str(PROJECT_ROOT / "main.py")]
    # Run in the service's own process so systemd/WinSW retain signal handling.
    runpy.run_path(str(PROJECT_ROOT / "main.py"), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
