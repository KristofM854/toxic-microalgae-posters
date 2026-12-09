"""Run every data check: taxonomy (WoRMS), references (Crossref), images.

    uv run python scripts/check_all.py [--refresh] [--strict]

Exit code 1 if any check fails. Run this before building a print PDF for an
edition; build_poster.py itself only runs the checks that need no network
(images, reference structure).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true", help="ignore cached WoRMS/Crossref responses")
    ap.add_argument("--strict", action="store_true", help="low image resolution is an error")
    args = ap.parse_args()

    runs = [
        ["check_taxonomy.py"] + (["--refresh"] if args.refresh else []),
        ["check_references.py"] + (["--refresh"] if args.refresh else []),
        ["check_images.py"] + (["--strict"] if args.strict else []),
    ]
    failed = []
    for cmd in runs:
        print(f"\n=== {cmd[0]} ===")
        if subprocess.run([sys.executable, str(HERE / cmd[0]), *cmd[1:]]).returncode != 0:
            failed.append(cmd[0])
    print("\n" + ("FAILED: " + ", ".join(failed) if failed else "all checks passed"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
