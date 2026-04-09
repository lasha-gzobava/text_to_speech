#!/usr/bin/env python3
"""Tiny smoke test harness for the HW2 audio pipeline."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    script = root / "hw2-audio-pipeline.py"

    result = subprocess.run(
        [sys.executable, str(script), "--dry-run"],
        cwd=root,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        print("Smoke test failed: non-zero exit code")
        print(result.stdout)
        print(result.stderr)
        return 1

    required_markers = [
        "=== HW2 Audio Pipeline ===",
        "Word overlap accuracy:",
        "=== Cost and Latency Summary ===",
        "=== Pipeline complete ===",
    ]

    missing = [marker for marker in required_markers if marker not in result.stdout]
    if missing:
        print("Smoke test failed: missing expected output markers")
        for marker in missing:
            print(f"- {marker}")
        print(result.stdout)
        return 1

    print("Smoke test passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

