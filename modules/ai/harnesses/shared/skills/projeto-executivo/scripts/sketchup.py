#!/usr/bin/env python3
"""CLI for the automation bridge that runs inside SketchUp."""

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import socket
import sys
import time


SKILL = Path(__file__).resolve().parents[1]
BRIDGE = SKILL / "scripts" / "bridge"
ROUTINES = SKILL / "scripts" / "ruby"
STATE = Path.home() / ".sketchup-bridge.json"
REQUEST_LIMIT = 4 * 1024 * 1024
REPLY_LIMIT = 32 * 1024 * 1024


class BridgeError(Exception):
    pass


def positive_timeout(value):
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("timeout must be a finite positive number") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("timeout must be a finite positive number")
    return number


def json_object(raw):
    if raw == "-":
        raw = sys.stdin.read()
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise BridgeError(f"--args must be valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise BridgeError("--args must be a JSON object")
    return value


def read_state(path):
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BridgeError(
            f"no bridge state at {path}; nothing was sent. Open SketchUp with the bridge installed "
            "(sketchup.py install, then restart SketchUp) and check Extensions > Automation Bridge > Status"
        ) from exc
    except (OSError, ValueError) as exc:
        raise BridgeError(f"cannot read the bridge state at {path}; nothing was sent: {exc}") from exc
    if not isinstance(state, dict) or type(state.get("port")) is not int or not isinstance(state.get("token"), str):
        raise BridgeError(f"the bridge state at {path} has no port and token; nothing was sent. Restart SketchUp")
    return state


def request(state, method, params, timeout):
    try:
        payload = json.dumps({"id": 1, "token": state["token"], "method": method, "params": params},
                             ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise BridgeError(f"the request is not valid JSON: {exc}") from exc
    if len(payload) > REQUEST_LIMIT:
        raise BridgeError(f"the request exceeds {REQUEST_LIMIT} bytes; pass large data as a file path")

    deadline = time.monotonic() + timeout

    def remaining():
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError(f"no reply in {timeout:g} s")
        return left

    connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        connection.settimeout(min(remaining(), 5.0))
        connection.connect(("127.0.0.1", state["port"]))
    except (OSError, TimeoutError) as exc:
        connection.close()
        raise BridgeError(
            f"cannot connect to the bridge on 127.0.0.1:{state['port']}; nothing was sent. SketchUp is closed, "
            f"or the bridge is stopped (Extensions > Automation Bridge > Start): {exc}"
        ) from exc

    with connection:
        try:
            connection.settimeout(remaining())
            connection.sendall(payload + b"\n")
            reply = bytearray()
            while True:
                connection.settimeout(remaining())
                chunk = connection.recv(65536)
                if not chunk:
                    raise ConnectionError("the bridge closed the connection before a complete reply")
                newline = chunk.find(b"\n")
                reply.extend(chunk if newline < 0 else chunk[:newline])
                if len(reply) > REPLY_LIMIT:
                    raise ValueError("the reply exceeds 32 MiB")
                if newline >= 0:
                    break
            message = json.loads(reply.decode("utf-8"))
            if not isinstance(message, dict) or type(message.get("ok")) is not bool:
                raise ValueError("the reply is not a bridge message")
        except (OSError, TimeoutError, ValueError, ConnectionError) as exc:
            raise BridgeError(
                f"the bridge reply failed after the request was sent; the action may have run or still be running. "
                f"Check SketchUp before retrying: {exc}"
            ) from exc

    if not message["ok"]:
        error = message.get("error")
        trace = message.get("trace")
        lines = [error if isinstance(error, str) else "the bridge reported an error without a message"]
        if isinstance(trace, list):
            lines.extend(f"  {line}" for line in trace if isinstance(line, str))
        raise BridgeError("\n".join(lines))
    return message.get("result")


def plugin_folders(year):
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "SketchUp"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        raise BridgeError("SketchUp runs on Windows and macOS only; pass --plugins with the folder to install into")
    if year:
        return [base / f"SketchUp {year}" / "SketchUp" / "Plugins"]
    return [folder / "Plugins" for folder in sorted(base.glob("SketchUp 20[0-9][0-9]/SketchUp"), reverse=True)]


def install(options):
    if options.plugins:
        target = Path(options.plugins).expanduser()
    else:
        found = plugin_folders(options.year)
        target = next((folder for folder in found if folder.parent.is_dir()), None)
        if target is None:
            raise BridgeError("no SketchUp user folder found; open SketchUp once, or pass --plugins with its Plugins folder")
    # Contents only: the source may be read-only, and a copy that inherits that cannot be upgraded.
    for source in sorted(BRIDGE.rglob("*.rb")):
        destination = target / source.relative_to(BRIDGE)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    return {"installed": str(target), "next": "restart SketchUp, then run: sketchup.py status"}


def routines():
    listed = []
    for path in sorted(ROUTINES.glob("*.rb")):
        if path.name == "kit.rb":
            continue
        summary = next((line[1:].strip() for line in path.read_text(encoding="utf-8").splitlines()
                        if line.startswith("#") and not line.startswith("# frozen")), "")
        listed.append({"name": path.stem, "summary": summary})
    return listed


def parser():
    cli = argparse.ArgumentParser(description="Drive SketchUp through its automation bridge")
    # Rendering and exporting a full sheet set inside SketchUp takes minutes, not seconds.
    cli.add_argument("--timeout", type=positive_timeout, default=600.0, help="seconds to wait for a reply (default: 600)")
    cli.add_argument("--state", default=str(STATE), help="bridge state file written by SketchUp")
    cli.add_argument("--out", help="write the result to this UTF-8 file instead of stdout")
    commands = cli.add_subparsers(dest="action", required=True)
    setup = commands.add_parser("install", help="copy the bridge extension into SketchUp's Plugins folder")
    setup.add_argument("--year", help="SketchUp release, for example 2026 (default: the newest installed)")
    setup.add_argument("--plugins", help="Plugins folder to install into")
    commands.add_parser("status", help="show SketchUp, bridge and open model")
    commands.add_parser("routines", help="list the routines this skill ships")
    run = commands.add_parser("run", help="run one routine inside SketchUp")
    run.add_argument("routine", help="routine name, or the path of a .rb file")
    # Windows PowerShell pipes text to programs in ASCII, so accents never reach stdin: the file options read UTF-8.
    given = run.add_mutually_exclusive_group()
    given.add_argument("--args", default="{}", help="JSON object of arguments, or - to read it from stdin")
    given.add_argument("--args-file", help="UTF-8 file holding the JSON object of arguments")
    evaluate = commands.add_parser("eval", help="evaluate Ruby inside SketchUp")
    source = evaluate.add_mutually_exclusive_group(required=True)
    source.add_argument("code", nargs="?", help="Ruby source, or - to read it from stdin")
    source.add_argument("--file", help="UTF-8 file holding the Ruby source")
    return cli


def read_text(path):
    try:
        return Path(path).expanduser().read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise BridgeError(f"cannot read {path}; nothing was sent: {exc}") from exc


def main(argv=None):
    # Windows pipes default to a legacy code page, which mangles accented arguments and results.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    options = parser().parse_args(argv)
    try:
        if options.action == "install":
            result = install(options)
        elif options.action == "routines":
            result = routines()
        else:
            state = read_state(options.state)
            if options.action == "status":
                result = request(state, "status", {}, options.timeout)
            elif options.action == "eval":
                if options.file:
                    code = read_text(options.file)
                else:
                    code = sys.stdin.read() if options.code == "-" else options.code
                result = request(state, "eval", {"code": code}, options.timeout)
            else:
                named = ROUTINES / f"{options.routine}.rb"
                path = named if named.is_file() else Path(options.routine).expanduser().resolve()
                if not path.is_file():
                    raise BridgeError(f"no routine named {options.routine}; nothing was sent. Run: sketchup.py routines")
                raw = read_text(options.args_file) if options.args_file else options.args
                result = request(state, "run", {"path": path.as_posix(), "args": json_object(raw)}, options.timeout)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if options.out:
            # Windows PowerShell decodes a program's output in the console code page, which garbles accents.
            Path(options.out).expanduser().write_text(text + "\n", encoding="utf-8")
            print(json.dumps({"written": str(Path(options.out).expanduser())}, ensure_ascii=False))
        else:
            print(text)
        return 0
    except (BridgeError, OSError, UnicodeError) as exc:
        print(f"sketchup: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
