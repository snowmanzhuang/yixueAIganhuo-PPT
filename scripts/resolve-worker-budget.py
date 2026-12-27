#!/usr/bin/env python3
"""Report this skill's worker budget without exposing Codex credentials."""

import runpy
from pathlib import Path


if __name__ == "__main__":
    runtime = Path(__file__).resolve().parents[1] / "cli" / "editppt" / "runtime"
    runpy.run_path(str(runtime / "worker_budget.py"), run_name="__main__")
