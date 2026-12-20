#!/usr/bin/env python3
"""Reads Enscape's renderer logs, newest first: whether Enscape started, and each FATAL line with the line after it."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys


FATAL = re.compile(r"\bFATAL\b")
STARTED = "Enscape started"
SEEN_ON_WINDOWS = "%LOCALAPPDATA%/Enscape/Logs/Enscape.RendererHost"


def default_folder():
    # The folder was seen on Windows only; where Enscape logs on macOS was never seen.
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    return Path(base) / "Enscape" / "Logs" / "Enscape.RendererHost" if base else None


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("--last must be 1 or more")
    return number


def read_log(path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    fatal = [{"line": number + 1, "text": text.strip(),
              "next": lines[number + 1].strip() if number + 1 < len(lines) else None}
             for number, text in enumerate(lines) if FATAL.search(text)]
    return {
        "file": path.name,
        "modified": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
        "started": any(STARTED in line for line in lines),
        "fatal": fatal,
    }


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path,
                        help="the log folder; on Windows it defaults to " + SEEN_ON_WINDOWS.replace("%", "%%"))
    parser.add_argument("--last", type=positive, default=5, help="how many logs to read, newest first (default 5)")
    options = parser.parse_args(argv)

    folder = options.folder or default_folder()
    if folder is None:
        print(f"pass --folder: Enscape's log folder was seen only on Windows, at {SEEN_ON_WINDOWS}", file=sys.stderr)
        return 1
    if not folder.is_dir():
        print(f"no folder at {folder}: is Enscape installed for this user, and has it ever started?", file=sys.stderr)
        return 1

    logs = sorted(folder.glob("*.log"), key=lambda path: (path.stat().st_mtime, path.name), reverse=True)
    report = {"folder": str(folder), "logs_in_folder": len(logs), "logs": [read_log(path) for path in logs[:options.last]]}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
