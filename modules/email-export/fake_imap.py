"""A small TLS IMAP server with invented mail, for tests. It fails on any command that could change a mailbox.

As a module, `Server` holds the mail in memory and a test moves, deletes and cuts answers on it.
As a program, `serve` reads the mail from folders of .eml files, so that a test moves and deletes files:

    fake_imap.py certificate <folder> <name>...
    fake_imap.py serve --cert C --key K [--host H] [--port P] <config.json>

The config maps each user to `{"password", "gmail", "root", "folders": {<folder name>: [<flag>, ...]}}`. A folder's
messages are `<root>/<folder name>/*.eml`, with "/" in the name as "_". A file may begin with `X-Fake-Flags`,
`X-Fake-Labels` and `X-Fake-Date` (ISO 8601) headers. Without a date it is the file's modification time.
`<root>/.fault` holds `refuse <COMMAND>` or `cut <COMMAND>` lines, and stays in effect while it is there.
A command that could change a mailbox ends the program with status 1.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import socketserver
import ssl
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ARGUMENT = re.compile(rb'"((?:[^"\\]|\\.)*)"|([^\s"]+)')
# What reads a message without marking it read.
ITEMS = re.compile(
    rb"UID|INTERNALDATE|FLAGS|RFC822\.SIZE|X-GM-LABELS"
    rb"|BODY\.PEEK\[(HEADER\.FIELDS \([^)\]]*\))?\](<\d+\.\d+>)?"
)


def certificate(folder: Path, *names: str) -> tuple[Path, Path]:
    """A self-signed certificate that is its own authority, for `SSL_CERT_FILE` and for the server."""
    cert, key = Path(folder) / "cert.pem", Path(folder) / "key.pem"
    alternatives = ",".join(f"IP:{name}" if re.fullmatch(r"[\d.]+", name) else f"DNS:{name}" for name in names)
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
            "-days", "30", "-subj", "/CN=fake-imap", "-keyout", str(key), "-out", str(cert),
            "-addext", f"subjectAltName={alternatives}",
            "-addext", "keyUsage=critical,digitalSignature,keyCertSign",
            "-addext", "extendedKeyUsage=serverAuth",
        ],
        check=True,
        capture_output=True,
    )
    return cert, key


@dataclass
class Mail:
    raw: bytes
    at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    flags: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()


@dataclass
class Box:
    flags: tuple[str, ...] = ()
    validity: int = 1
    mails: dict[int, Mail] = field(default_factory=dict)
    next_uid: int = 1

    def add(self, mail: Mail) -> int:
        uid, self.next_uid = self.next_uid, self.next_uid + 1
        self.mails[uid] = mail
        return uid


class Account:
    def __init__(self, password: str, gmail: bool = False, folders: dict | None = None):
        self.password, self.gmail = password, gmail
        self.boxes = {name: Box(tuple(flags)) for name, flags in (folders or {}).items()}

    def add(self, folder: str, raw: bytes, at: datetime | None = None, flags=(), labels=()) -> int:
        mail = Mail(raw, at or datetime.now(timezone.utc), tuple(flags), tuple(labels))
        return self.boxes[folder].add(mail)

    def move(self, folder: str, uid: int, to: str) -> int:
        return self.boxes[to].add(self.boxes[folder].mails.pop(uid))

    def delete(self, folder: str, uid: int) -> None:
        del self.boxes[folder].mails[uid]

    def renumber(self, folder: str) -> None:
        """A new UIDVALIDITY, under which the old uids name other messages."""
        box = self.boxes[folder]
        mails = list(box.mails.values())
        box.validity, box.mails, box.next_uid = box.validity + 1, {}, 1
        for mail in reversed(mails):
            box.add(mail)

    def refresh(self) -> None:
        pass


class DiskAccount(Account):
    """The folders are read again on every command. A file keeps its uid while it stays where it is."""

    def __init__(self, settings: dict):
        super().__init__(settings["password"], settings.get("gmail", False), settings["folders"])
        self.root = Path(settings["root"])
        self.uids: dict[tuple[str, str], int] = {}
        self.refresh()

    def refresh(self) -> None:
        for name, box in self.boxes.items():
            mails = {}
            for path in sorted((self.root / name.replace("/", "_")).glob("*.eml")):
                key = name, path.name
                if self.uids.get(key) not in box.mails:
                    self.uids[key], box.next_uid = box.next_uid, box.next_uid + 1
                mails[self.uids[key]] = read_eml(path)
            box.mails = mails

    def faults(self) -> set[tuple[str, str]]:
        with contextlib.suppress(OSError):
            return {tuple(line.split()) for line in (self.root / ".fault").read_text().splitlines() if line.strip()}
        return set()


def read_eml(path: Path) -> Mail:
    raw, fake = path.read_bytes(), {}
    while raw.startswith(b"X-Fake-"):
        line, _, raw = raw.partition(b"\n")
        name, _, value = line.decode().partition(":")
        fake[name] = value.strip()
    raw = re.sub(rb"(?<!\r)\n", b"\r\n", raw)
    at = fake.get("X-Fake-Date")
    return Mail(
        raw,
        datetime.fromisoformat(at) if at else datetime.fromtimestamp(int(path.stat().st_mtime), timezone.utc),
        tuple(fake.get("X-Fake-Flags", "").split()),
        tuple(fake.get("X-Fake-Labels", "").split()),
    )


def header_fields(raw: bytes, names: set[bytes]) -> bytes:
    head = re.split(rb"\r?\n\r?\n", raw, maxsplit=1)[0]
    kept, keeping = [], False
    for line in re.split(rb"\r?\n", head):
        if not line.startswith((b" ", b"\t")):
            keeping = line.partition(b":")[0].strip().upper() in names
        if keeping:
            kept.append(line + b"\r\n")
    return b"".join(kept) + b"\r\n"


def string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class Cut(Exception):
    pass


class Session(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        server: Server = self.server
        try:
            with server.context.wrap_socket(self.request, server_side=True) as connection:
                self.stream = connection.makefile("rwb", buffering=1 << 20)
                self.account: Account | None = None
                self.box: Box | None = None
                self.put(b"* OK fake IMAP ready")
                self.stream.flush()
                while line := self.stream.readline():
                    with server.lock:
                        done = not self.command(line.rstrip(b"\r\n"))
                    # One write for a whole answer, or Nagle holds its pieces back.
                    self.stream.flush()
                    if done:
                        break
        except (OSError, Cut):
            pass

    def put(self, line: bytes) -> None:
        self.stream.write(line + b"\r\n")

    def faulty(self, kind: str, command: str, account: Account | None = None) -> bool:
        faults = getattr(self.server, kind)
        account = account or self.account
        disk = account.faults() if isinstance(account, DiskAccount) else set()
        return command in faults or (kind, command) in disk

    def command(self, line: bytes) -> bool:
        server: Server = self.server
        tag, _, rest = line.partition(b" ")
        name, _, rest = rest.partition(b" ")
        name = name.upper()
        if name == b"UID":
            sub, _, rest = rest.partition(b" ")
            name = sub.upper()
            if name not in (b"SEARCH", b"FETCH"):
                return self.violation(tag, f"UID {name.decode(errors='replace')}")
        elif name == b"FETCH" or name == b"SEARCH":
            self.put(tag + b" BAD only by UID here")
            return True
        command = name.decode(errors="replace")
        if command not in ("CAPABILITY", "NOOP", "LOGOUT", "LOGIN", "LIST", "EXAMINE", "SEARCH", "FETCH"):
            return self.violation(tag, command)
        server.log.append((command, rest.decode(errors="replace")))
        if command == "LOGOUT":
            self.put(b"* BYE")
            self.put(tag + b" OK done")
            return False
        if command == "CAPABILITY":
            gmail = b" X-GM-EXT-1" if self.account and self.account.gmail else b""
            self.put(b"* CAPABILITY IMAP4rev1" + gmail)
        elif command == "LOGIN":
            user, password = (re.sub(rb"\\(.)", rb"\1", a or b).decode() for a, b in ARGUMENT.findall(rest)[:2])
            account = server.accounts.get(user)
            if not account or account.password != password or self.faulty("refuse", command, account):
                self.put(tag + b" NO [AUTHENTICATIONFAILED] Invalid credentials for " + user.encode())
                return True
            self.account = account
        elif not self.account:
            self.put(tag + b" BAD sign in first")
            return True
        else:
            self.account.refresh()
            key = command
            if command == "EXAMINE":
                key = f"EXAMINE {b''.join(ARGUMENT.findall(rest)[0]).decode()}"
            for hook in server.before.pop(key, []):
                hook()
            return self.selected(tag, command, rest)
        self.put(tag + b" OK done")
        return True

    def violation(self, tag: bytes, command: str) -> bool:
        self.server.violations.append(command)
        if self.server.exit_on_violation:
            print(f"violation: {command}", file=sys.stderr, flush=True)
            os._exit(1)
        self.put(tag + b" BAD that would change the mailbox")
        return True

    def selected(self, tag: bytes, command: str, rest: bytes) -> bool:
        server: Server = self.server
        refused = self.faulty("refuse", command)
        if command == "LIST":
            if refused:
                self.put(tag + b" NO the server says no")
                return True
            for name, box in self.account.boxes.items():
                flags = " ".join(("\\HasNoChildren", *box.flags))
                self.put(f'* LIST ({flags}) "/" {string(name)}'.encode())
        elif command == "EXAMINE":
            quoted, atom = ARGUMENT.findall(rest)[0]
            name = re.sub(rb"\\(.)", rb"\1", quoted or atom).decode()
            self.box = self.account.boxes.get(name)
            if refused or self.box is None:
                self.put(tag + b" NO cannot open that folder, says the server")
                return True
            self.put(b"* FLAGS (\\Answered \\Flagged \\Deleted \\Seen \\Draft)")
            self.put(b"* %d EXISTS" % len(self.box.mails))
            self.put(b"* 0 RECENT")
            self.put(b"* OK [UIDVALIDITY %d] UIDs valid" % self.box.validity)
            self.put(b"* OK [UIDNEXT %d] next" % self.box.next_uid)
            self.put(tag + b" OK [READ-ONLY] EXAMINE completed")
            return True
        elif self.box is None:
            self.put(tag + b" BAD no folder is open")
            return True
        elif command == "SEARCH":
            if refused:
                self.put(tag + b" NO the search failed, says the server")
                return True
            name = next(name for name, box in self.account.boxes.items() if box is self.box)
            uids = [uid for uid in sorted(self.box.mails) if uid not in server.unlisted.get(name, ())]
            answer = b"* SEARCH " + b" ".join(b"%d" % uid for uid in uids)
            if self.faulty("cut", command):
                self.stream.write(answer[:len(answer) // 2 + 5])
                self.stream.flush()
                raise Cut
            # As iCloud does, an empty folder gets no SEARCH line at all.
            if uids:
                self.put(answer)
        elif command == "FETCH":
            return self.fetch(tag, rest)
        self.put(tag + b" OK done")
        return True

    def fetch(self, tag: bytes, rest: bytes) -> bool:
        server: Server = self.server
        uid_set, _, items = rest.partition(b" ")
        if not (items.startswith(b"(") and items.endswith(b")")):
            items = b"(" + items + b")"
        items = items[1:-1]
        if ITEMS.sub(b"", items).strip():
            return self.violation(tag, f"FETCH {items.decode(errors='replace')}")
        asked: set[int] = set()
        for part in uid_set.split(b","):
            first, _, last = part.partition(b":")
            asked.update(range(int(first), int(last or first) + 1))
        name = next(name for name, box in self.account.boxes.items() if box is self.box)
        section = re.search(rb"BODY\.PEEK\[(.*?)\](?:<(\d+)\.(\d+)>)?", items)
        headers = section and section[1]
        kind = "headers" if headers else "body" if section else "size"
        refused = False
        for number, uid in enumerate(sorted(self.box.mails), 1):
            if uid not in asked or uid in server.silent.get((name, kind), ()):
                continue
            if uid in server.cut_uids.get((name, kind), ()):
                self.stream.flush()
                raise Cut
            if uid in server.refused_uids.get((name, kind), ()) or self.faulty("refuse", "FETCH"):
                refused = True
                continue
            mail = self.box.mails[uid]
            before = f"UID {uid}"
            if b"INTERNALDATE" in items:
                before += f' INTERNALDATE "{mail.at.strftime("%d-%b-%Y %H:%M:%S %z")}"'
            # FLAGS follow the literal: a server may put an attribute on either side of it.
            after = f" FLAGS ({' '.join(mail.flags)})" if b"FLAGS" in items else ""
            if b"RFC822.SIZE" in items:
                before += f" RFC822.SIZE {len(mail.raw)}"
            labels = " ".join(
                label if label.startswith("\\") and not server.quote_labels else string(label) for label in mail.labels
            )
            if b"X-GM-LABELS" in items:
                before += f" X-GM-LABELS ({labels})"
            head = b"* %d FETCH (%s" % (number, before.encode())
            if section:
                if headers:
                    names = set(headers[headers.index(b"(") + 1:-1].upper().split())
                    data, label = header_fields(mail.raw, names), b"BODY[" + headers + b"]"
                else:
                    start, length = int(section[2] or 0), int(section[3] or len(mail.raw))
                    data = mail.raw[start:start + length]
                    label = b"BODY[]" + (b"<%d>" % start if section[2] else b"")
                head += b" %s {%d}" % (label, len(data))
                if self.faulty("cut", "FETCH"):
                    self.put(head)
                    self.stream.write(data[:len(data) // 2])
                    self.stream.flush()
                    raise Cut
                self.put(head)
                self.stream.write(data + after.encode() + b")\r\n")
            else:
                self.put(head + after.encode() + b")")
        self.put(tag + (b" NO some messages could not be fetched" if refused else b" OK done"))
        return True


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, cert: Path, key: Path, accounts: dict[str, Account], host: str = "127.0.0.1", port: int = 0):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(cert, key)
        self.accounts = accounts
        self.lock = threading.RLock()
        self.violations: list[str] = []
        self.exit_on_violation = False
        # Every command served, as (name, arguments).
        self.log: list[tuple[str, str]] = []
        # Faults a test sets: commands answered NO, and commands whose answer is cut with the connection.
        self.refuse: set[str] = set()
        self.cut: set[str] = set()
        # folder -> uids that SEARCH leaves out although EXISTS counts them.
        self.unlisted: dict[str, set[int]] = {}
        # (folder, "headers" or "body" or "size") -> uids that FETCH passes over, or refuses with a NO.
        self.silent: dict[tuple[str, str], set[int]] = {}
        self.refused_uids: dict[tuple[str, str], set[int]] = {}
        # Uids at which a FETCH ends the connection, keyed as above.
        self.cut_uids: dict[tuple[str, str], set[int]] = {}
        # Gmail labels that start with "\\" sent as quoted strings.
        self.quote_labels = False
        # "SEARCH", "FETCH" or "EXAMINE <folder>" -> calls to make before the next one is answered, such as a move
        # halfway through a listing.
        self.before: dict[str, list[Callable[[], None]]] = {}
        super().__init__((host, port), Session)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def start(self) -> None:
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="A TLS IMAP server with invented mail, for tests.")
    commands = parser.add_subparsers(dest="command", required=True)
    made = commands.add_parser("certificate")
    made.add_argument("folder", type=Path)
    made.add_argument("names", nargs="+")
    serve = commands.add_parser("serve")
    serve.add_argument("--cert", required=True, type=Path)
    serve.add_argument("--key", required=True, type=Path)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=993)
    serve.add_argument("config", type=Path)
    args = parser.parse_args(argv)
    if args.command == "certificate":
        certificate(args.folder, *args.names)
        return
    accounts = {user: DiskAccount(settings) for user, settings in json.loads(args.config.read_text()).items()}
    server = Server(args.cert, args.key, accounts, args.host, args.port)
    server.exit_on_violation = True
    server.serve_forever()


if __name__ == "__main__":
    main()
