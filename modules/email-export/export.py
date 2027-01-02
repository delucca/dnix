"""Write one mailbox as bilbo conversation files, one per thread.

The exported files are the truth: what is left to export, each thread's id, the order of its lines and each line's
`id`, `at` and `from` are read from them. `.state.json` only saves reading again.
Nothing printed here may hold message text, a name, a subject, an id, an address or the server's words.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import dataclasses
import hashlib
import itertools
import json
import os
import re
import signal
import sys
import traceback
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
# `python3 -I` adds no folder to the path by itself.
sys.path[:0] = [str(HERE), str(HERE.parent / "conversation-export")]
import mailbox  # noqa: E402
import message  # noqa: E402
from conversation_file import MARKER, SUFFIX, encode  # noqa: E402
from redact import redact  # noqa: E402

# Raise it when message.py or redact.py gets better: every exported message is then read again. Rehearse
# first, because what the new rules take for login mail is deleted.
RULES = 1

STATE = ".state.json"
CHECKPOINT = 200
# Runs without an answer, or that the connection ended on, until a message is given up.
GIVE_UP = 5
# The same while most of what is asked gets no answer, as in an outage of the server: two days of runs.
GIVE_UP_ALL = 192
# How often a header that ends the connection is asked again.
RETRY = timedelta(days=1)
# A message moved between two folders may be in neither listing of one run.
GRACE = timedelta(hours=1)
# This many lines that are also this share of the live ones are more likely a fault than a person deleting.
MANY = 50
SHARE = 0.05
BRAKE = timedelta(hours=24)
SECONDS = 10
MAX_TEXT = 100_000
MAX_NAME = 200
# What bilbo shows of an author.
SHOWN = 80
PREFIX = re.compile(r"(?:(?:re|res|fwd?|enc) ?: ?){1,20}", re.IGNORECASE)
NO_SUBJECT = "(no subject)"
DELETED = "(deleted)"
SUFFIXED = re.compile(r"#[0-9a-f]{8}\Z")
# Stands for a quoted line that a line being composed again did not hold, so that it goes as one already said.
UNHELD = "quoted text that the line did not hold"


class Slow(BaseException):
    """Not an Exception, so that nothing below catches it for a bad input."""


def alarm(*_):
    raise Slow


@contextlib.contextmanager
def limit():
    previous = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@dataclass(frozen=True)
class Settings:
    account: str
    host: str
    port: int
    user: str
    password: str = field(repr=False)
    folders: list[str]
    addresses: frozenset[str]
    me: str
    zone: ZoneInfo


def read_settings(account: str) -> Settings:
    env = os.environ
    return Settings(
        account=account,
        host=env["EMAIL_EXPORT_HOST"],
        port=int(env["EMAIL_EXPORT_PORT"]),
        user=env["EMAIL_EXPORT_USER"],
        password=Path(env["CREDENTIALS_DIRECTORY"], "password").read_text(encoding="utf-8").rstrip("\r\n"),
        folders=json.loads(env["EMAIL_EXPORT_FOLDERS"]),
        addresses=frozenset(address.lower() for address in json.loads(env["EMAIL_EXPORT_ADDRESSES"])),
        me=env["EMAIL_EXPORT_ME"],
        zone=ZoneInfo(env["EMAIL_EXPORT_TIME_ZONE"]),
    )


def digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def thread_file(thread_id: str) -> str:
    # No byte of a file name comes from a sender.
    return hashlib.sha256(thread_id.encode("utf-8", "replace")).hexdigest()[:32] + SUFFIX


def bare(subject: str) -> str:
    found = PREFIX.match(subject)
    return subject[found.end() if found else 0:].strip().casefold()


def said(line: str) -> str:
    line = line.removeprefix("> ").strip()
    return message.words(line) or line


def only_held(content: message.Content, old: str) -> message.Content:
    """`content` with only the quoted lines that `old` holds: any other may be the text of a deleted email."""
    held = {said(line) for text in (old, redact(old)) for line in text.split("\n")}
    return dataclasses.replace(content, lines=[
        dataclasses.replace(line, text=UNHELD)
        if line.quoted and not line.heading and line.text.strip() and said(line.text) not in held else line
        for line in message.redacted_lines(content)
    ])


# Files


@dataclass
class Thread:
    path: Path
    header: dict = field(default_factory=dict)
    head: str = ""
    # Each message as its bytes on disk and what they say: a line nobody changed is written back as it was.
    lines: list[tuple[str, dict]] = field(default_factory=list)
    before: bytes = b""
    broken: bool = False

    def set_header(self, header: dict) -> None:
        self.header, self.head = header, encode(header)

    def content(self) -> bytes:
        return "".join(f"{line}\n" for line in (self.head, *(raw for raw, _ in self.lines))).encode("utf-8", "replace")


def load(path: Path, source: str) -> Thread:
    thread = Thread(path, before=path.read_bytes())
    thread.broken = not thread.before.endswith(b"\n")
    # Not splitlines(): a message may hold U+2028, which ends no line of the file.
    for number, raw in enumerate(thread.before.split(b"\n")[:-1]):
        try:
            text = raw.decode()
            line = json.loads(text)
            if number == 0:
                if line["source"] != source or thread_file(line["id"]) != path.name or not isinstance(line["name"], str):
                    thread.broken = True
                thread.header, thread.head = line, text
            else:
                if not isinstance(line["id"], str) or not isinstance(line["from"], str):
                    raise TypeError
                datetime.fromisoformat(line["at"])
                thread.lines.append((text, line))
        except (ValueError, KeyError, TypeError, AttributeError):
            thread.broken = True
    thread.broken = thread.broken or not thread.header
    return thread


def write(path: Path, data: bytes, mode: int = 0o640) -> None:
    temp = path.with_name(f".{path.name.lstrip('.')}.tmp")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with open(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(descriptor)
    os.replace(temp, path)


def flush(folder: Path) -> None:
    """Makes the renames in a folder outlive a power cut."""
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def fresh_state() -> dict:
    return {
        # Not RULES: a lost state may have had deletions by rule waiting, so every line is read again.
        "rules": 0,
        # folder -> {"validity", "uids": {uid: key}}. A uid stands here once its message is a line or is left out.
        "folders": {},
        # Message-ID -> which From and Date have it without a suffix.
        "plain": {},
        "left_out": {},
        # Message-ID -> file.
        "refs": {},
        "missing": {},
        # Lines that new rules leave out, waiting to be deleted.
        "unwanted": {},
        # folder -> {uid: runs without its headers}, and the same without its body.
        "failed": {},
        "unread": {},
        # folder -> {uid: [for headers, for the body]}: how often the connection ended while it alone was asked.
        # Such a uid is asked alone.
        "ended": {},
        # folder -> {uid: when last asked}, of headers that ended it too often.
        "hung": {},
        "reread": [],
    }


def load_state(path: Path) -> dict:
    empty = fresh_state()
    try:
        state = json.loads(path.read_bytes())
        if all(type(state[key]) is type(value) for key, value in empty.items()):
            return state
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return empty


# A run


@dataclass
class Copy:
    folder: mailbox.Folder
    header: mailbox.Header
    envelope: message.Envelope

    @property
    def place(self) -> tuple[str, str]:
        return self.folder.name, str(self.header.uid)


@dataclass
class Item:
    """One message to read: all the copies of it that are new, the one to read from first."""

    key: str
    copies: list[Copy]
    target: str = ""

    @property
    def source(self) -> Copy:
        return self.copies[0]


class Export:
    def __init__(self, settings: Settings, out: Path, now: datetime):
        self.settings, self.out, self.now = settings, out, now
        self.source = f"email-{settings.account}"
        for stale in out.glob(".*.tmp"):
            stale.unlink()
        self.threads = {
            path.name: load(path, self.source)
            for path in sorted(out.glob(f"*{SUFFIX}"))
            if not path.name.startswith(".")
        }
        self.where: dict[str, tuple[Thread, int]] = {}
        for thread in self.threads.values():
            for position, (_, line) in enumerate(thread.lines):
                self.where.setdefault(line["id"], (thread, position))
        self.state = load_state(out / STATE)
        self.reread = set(self.state["reread"])
        if self.state["rules"] != RULES:
            self.state.update(rules=RULES, folders={}, left_out={}, failed={}, unread={}, ended={}, hung={}, unwanted={})
            self.reread = {key for key, (thread, _) in self.where.items() if not thread.broken and self.live(key)}
            for thread in self.threads.values():
                if not thread.broken:
                    thread.set_header({**thread.header, "name": redact(thread.header["name"])})
        self.count = collections.Counter()
        # Uids whose header was read in this run.
        self.seen: set[tuple[str, str]] = set()
        self.silent_headers: list[tuple[str, str]] = []
        self.silent_bodies: list[Item] = []
        self.items: list[Item] = []
        # Keys that a listed message stands for.
        self.present: set[str] = set()
        # New threads of this run: file -> thread id.
        self.started: dict[str, str] = {}

    def line(self, key: str) -> dict | None:
        found = self.where.get(key)
        return found[0].lines[found[1]][1] if found else None

    def live(self, key: str) -> bool:
        line = self.line(key)
        return line is not None and not line.get("deleted")

    # Listing and headers

    def list_folders(self, box: mailbox.Mailbox) -> None:
        self.folders = box.folders()
        entries = self.state["folders"]
        for name in set(entries) - {folder.name for folder in self.folders}:
            del entries[name]
        for folder in self.folders:
            entry = entries.get(folder.name)
            if not entry or entry["validity"] != folder.validity:
                entry = entries[folder.name] = {"validity": folder.validity, "uids": {}}
                for name in ("failed", "unread", "ended", "hung"):
                    self.state[name].pop(folder.name, None)
            listed = {str(uid) for uid in folder.uids}
            for counts in (self.state[name] for name in ("failed", "unread", "ended", "hung")):
                count = counts.setdefault(folder.name, {})
                if folder.whole:
                    for uid in set(count) - listed:
                        del count[uid]
            # What has no live line and was not left out is still to do, whatever was said before.
            entry["uids"] = {
                uid: key
                for uid, key in entry["uids"].items()
                if (uid in listed or not folder.whole) and (key in self.state["left_out"] or self.live(key))
            }

    def read_headers(self, box: mailbox.Mailbox) -> list[Copy]:
        copies = []
        for folder in self.folders:
            known, failed = self.state["folders"][folder.name]["uids"], self.state["failed"][folder.name]
            ended, hung = self.state["ended"][folder.name], self.state["hung"][folder.name]
            unknown = [uid for uid in folder.uids if str(uid) not in known]
            # One given up is asked again, last and never in parts: with no name it holds every deletion until it
            # is read. One that ends the connection waits for retry_hung.
            given_up = {uid for uid in unknown if failed.get(str(uid), 0) >= GIVE_UP_ALL}
            asked = [uid for uid in unknown if uid not in given_up]
            again = [uid for uid in given_up if str(uid) not in hung]
            alone = {uid for uid in unknown if str(uid) in ended}
            answered = set()
            for header in itertools.chain(
                box.headers(folder, asked, alone), box.headers(folder, again, alone, split=False),
            ):
                answered.add(header.uid)
                try:
                    with limit():
                        envelope = message.envelope(header.raw)
                except (Exception, Slow):
                    self.count["unreadable now"] += failed.get(str(header.uid), 0) < GIVE_UP_ALL
                    failed[str(header.uid)] = GIVE_UP_ALL
                    continue
                # A first run holds every header of the mailbox at once.
                copy = Copy(folder, dataclasses.replace(header, raw=b""), envelope)
                self.seen.add(copy.place)
                copies.append(copy)
            self.silent_headers += [(folder.name, str(uid)) for uid in asked if uid not in answered]
        return copies

    # Which message is which

    def identify(self, copies: list[Copy]) -> tuple[dict[str, list[Copy]], set[str]]:
        """The new copies by key, and the keys that drafts stand for, which are present and never exported."""
        plain = self.state["plain"]
        known = {key for entry in self.state["folders"].values() for key in entry["uids"].values()}
        found: dict[str, list[Copy]] = {}
        groups: dict[str, dict[str, list[Copy]]] = {}
        nameless: dict[str, list[Copy]] = {}
        drafts = set()
        lines = collections.defaultdict(list)
        for key in self.where:
            for mid in {key, SUFFIXED.sub("", key)}:
                lines[mid].append(key)
        for copy in copies:
            envelope = copy.envelope
            identity = digest(envelope.sender.name, envelope.sender.address, envelope.date)[:8]
            if copy.header.draft:
                self.state["failed"][copy.folder.name].pop(str(copy.header.uid), None)
                if envelope.id:
                    drafts.add(f"{envelope.id}#{identity}")
                    if plain.get(envelope.id) in (None, identity):
                        drafts.add(envelope.id)
            elif not envelope.id:
                at = copy.header.at.astimezone(timezone.utc).isoformat()
                key = digest(envelope.sender.name, envelope.sender.address, envelope.date, envelope.subject, at)
                nameless.setdefault(f"none-{key[:32]}", []).append(copy)
            else:
                groups.setdefault(envelope.id, {}).setdefault(identity, []).append(copy)
        stale = sorted(key for key in self.reread if key.startswith("none-") and key in self.where)
        for key, group in nameless.items():
            if key not in self.where and key not in self.state["left_out"]:
                key = self.line_of(stale, group, known | found.keys()) or key
            found[key] = group
        for mid, group in groups.items():
            waiting = []
            for identity in sorted(group, key=lambda one: (min(copy.header.at for copy in group[one]), one)):
                suffixed = f"{mid}#{identity}"
                remembered = next((key for key in (mid, *lines.get(mid, ())) if plain.get(key) == identity), None)
                if remembered:
                    found[remembered] = group[identity]
                elif suffixed in self.where or suffixed in known or suffixed in self.state["left_out"]:
                    found[suffixed] = group[identity]
                else:
                    waiting.append(identity)
            # The server date says which message a line is only where nothing else does: with the state lost, or
            # under new rules, which may read From differently.
            dated = [key for key in lines.get(mid, ()) if mid not in plain or key in self.reread]
            for identity in waiting:
                key = self.line_of(dated, group[identity], known | found.keys())
                if not key:
                    key = f"{mid}#{identity}" if mid in plain or mid in self.where else mid
                if key != f"{mid}#{identity}":
                    plain[key] = identity
                found[key] = group[identity]
        return found, drafts

    def line_of(self, keys, copies: list[Copy], taken: set[str]) -> str | None:
        """The one of these lines that was written from one of these copies."""
        dates = {copy.header.at for copy in copies}
        return next((
            key for key in keys
            if key not in taken and datetime.fromisoformat(self.line(key)["at"]) in dates
        ), None)

    def settle(self, key: str, copies: list[Copy]) -> None:
        """The message is a line or is left out: it is not read again."""
        for copy in copies:
            folder, uid = copy.place
            self.state["folders"][folder]["uids"][uid] = key
            for name in ("failed", "unread", "ended", "hung"):
                self.state[name][folder].pop(uid, None)
        found = self.where.get(key)
        if found:
            for ref in (key, *copies[0].envelope.refs):
                self.state["refs"].setdefault(ref, found[0].path.name)

    def choose(self, found: dict[str, list[Copy]]) -> list[Item]:
        """Settles what needs no body, and returns the rest."""
        left_out, items = self.state["left_out"], []
        for key, copies in found.items():
            # The copy in Sent is the one the account wrote, and a copy that came outside a list is its own mail.
            copies.sort(key=lambda copy: (
                not copy.header.sent, copy.envelope.listed, copy.header.at, copy.folder.name, copy.header.uid,
            ))
            source, live = copies[0], self.live(key)
            if source.envelope.listed and not source.header.sent:
                if not live:
                    if key not in left_out:
                        left_out[key] = "list"
                        self.count["read well"] += 1
                elif key in self.reread:
                    left_out[key] = "list"
                    self.state["unwanted"].setdefault(key, self.now.isoformat())
                    self.reread.discard(key)
                self.settle(key, copies)
                continue
            if left_out.get(key) == "list":
                del left_out[key]
            line = self.line(key)
            upgrade = live and source.header.sent and line["from"] != self.settings.me
            # Only a Sent copy gives `me`: a deleted line of the account's waits for one.
            unsent = line and not live and line["from"] == self.settings.me and not source.header.sent
            if unsent or key in left_out or (live and key not in self.reread and not upgrade):
                self.settle(key, copies)
            else:
                items.append(Item(key, copies))
        return items

    # Threads

    def place(self, items: list[Item]) -> list[Item]:
        """Gives each item its file, and returns them thread by thread, the oldest first."""
        refs = dict(self.state["refs"])
        for name, thread in self.threads.items():
            if thread.header:
                refs[thread.header.get("id")] = name
            refs.update((line["id"], name) for _, line in thread.lines)
        items.sort(key=lambda item: (item.source.header.at, item.key))
        threads: dict[str, list[Item]] = {}
        for item in items:
            # The key, not the Message-ID: a reused id must not lead to the other message's file.
            envelope, own = item.source.envelope, item.key
            if item.key in self.where:
                item.target = self.where[item.key][0].path.name
            else:
                item.target = next((
                    refs[ref]
                    for ref in (own, *reversed(envelope.refs))
                    if ref in refs and (refs[ref] in self.threads or refs[ref] in self.started)
                ), "")
            if not item.target:
                root = envelope.refs[0] if envelope.refs else own
                item.target = thread_file(root)
                if item.target not in self.threads:
                    self.started.setdefault(item.target, root)
            for ref in (own, *envelope.refs):
                refs.setdefault(ref, item.target)
            threads.setdefault(item.target, []).append(item)
        for group in threads.values():
            # Lines already there first, in their order: each is compared with the ones above it.
            group.sort(key=lambda item: self.where[item.key][1] if item.key in self.where else sys.maxsize)
        return [
            item
            for name, group in threads.items()
            if not (name in self.threads and self.threads[name].broken)
            for item in group
        ]

    # Lines

    def author(self, copy: Copy) -> str:
        sender = copy.envelope.sender
        # Anybody can write the account's own address in From.
        if sender.address.lower() in self.settings.addresses:
            return f"unverified: {sender.address}"
        # bilbo shows "from: text", so a colon in a name would pass the rest of it off as what was said.
        name = message.one_line(redact(sender.name).replace(":", " "))
        if not sender.address:
            # Never the name alone, which could read as the account's own.
            return f"{name[:SHOWN - 12]} <unknown>" if name else "unknown"
        name = name[:max(SHOWN - len(sender.address) - 3, 0)].rstrip()
        return f"{name} <{sender.address}>" if name else sender.address

    def words(self, envelope: message.Envelope, content: message.Content, earlier: list[str], thread: Thread | None,
              position: int) -> tuple[str, str]:
        """The line's text and the name its file takes."""
        words = message.own_words(content, earlier)
        words = "\n".join(line for line in words.split("\n") if line.removeprefix("> ") != UNHELD)
        # Redacted together: "Senha do wifi" above is what makes the one word under it a secret.
        subject, _, words = redact(f"{message.one_line(envelope.subject)}\n{words}").partition("\n")
        name = thread.header["name"] if thread else ""
        # Against the name as it stands: after "(deleted)" a subject is said again.
        if subject and (position == 0 or bare(subject[:MAX_NAME]) != bare(name)):
            words = f"{subject}\n{words}"
        # The first line that is not deleted names the thread, so that a deleted subject does not stay.
        first = next((
            index for index, (_, line) in enumerate(thread.lines if thread else [])
            if index == position or not line.get("deleted")
        ), position)
        if position == 0 or name in ("", DELETED) or position == first and bare(subject[:MAX_NAME]) != bare(name):
            name = subject[:MAX_NAME] or NO_SUBJECT
        return words.strip()[:MAX_TEXT], name

    def compose(self, item: Item, content: message.Content) -> tuple[dict, str]:
        """The line and the name its file takes."""
        copy, envelope = item.source, item.source.envelope
        thread = self.threads.get(item.target)
        found, old = self.where.get(item.key), self.line(item.key)
        lines = thread.lines if thread else []
        position = found[1] if found else len(lines)
        earlier = [line["text"] for _, line in lines[:position] if "text" in line]
        text, name = self.words(envelope, content, earlier, thread, position)
        # The text whose quoted lines alone may stay, when some may not.
        held = None
        if old and old.get("deleted"):
            # One that comes back while another stays deleted may quote it. With all coming back, nothing is cut.
            back = {one.key for one in self.items}
            if any(line.get("deleted") and line["id"] not in back for _, line in lines):
                held = ""
        elif old and text != old.get("text", ""):
            held = old.get("text", "")
        if held is not None:
            text, name = self.words(envelope, only_held(content, held), [*earlier, UNHELD], thread, position)
        if copy.header.sent:
            author = self.settings.me
        elif old and old["from"] != self.settings.me:
            author = old["from"]
        else:
            author = self.author(copy)
        at = old["at"] if old else copy.header.at.astimezone(self.settings.zone).isoformat()
        line = {"id": item.key, "at": at, "from": author}
        if text:
            line["text"] = text
        if envelope.refs and envelope.refs[-1] != envelope.id:
            line["reply_to"] = envelope.refs[-1]
        attachments = [redact(file) for file in content.attachments]
        if attachments:
            line["attachments"] = attachments
        return line, name

    def put(self, item: Item, line: dict, name: str) -> None:
        thread = self.threads.get(item.target)
        if thread is None:
            thread = self.threads[item.target] = Thread(self.out / item.target)
            thread.set_header({
                "bilbo_conversation": 1, "source": self.source, "id": self.started[item.target], "name": name,
            })
        elif thread.header["name"] != name:
            thread.set_header({**thread.header, "name": name})
        if item.key not in self.where:
            self.where[item.key] = thread, len(thread.lines)
            thread.lines.append((encode(line), line))
            self.count["added"] += 1
            return
        position = self.where[item.key][1]
        if thread.lines[position][1] != line:
            thread.lines[position] = encode(line), line
            self.count["changed"] += 1

    def read(self, item: Item, raw: bytes) -> None:
        self.count["bodies"] += 1
        left_out = self.state["left_out"]
        try:
            with limit():
                content = message.content(raw)
                login = message.is_login_mail(item.source.envelope.subject, content)
                composed = None if login else self.compose(item, content)
        except (Exception, Slow):
            left_out[item.key] = "unreadable"
            self.count["unreadable now"] += 1
        else:
            self.count["read well"] += 1
            if composed:
                self.put(item, *composed)
                self.state["unwanted"].pop(item.key, None)
            else:
                left_out[item.key] = "login"
                if self.live(item.key):
                    self.state["unwanted"].setdefault(item.key, self.now.isoformat())
        self.reread.discard(item.key)
        self.settle(item.key, item.copies)

    def read_bodies(self, box: mailbox.Mailbox, items: list[Item]) -> None:
        for start in range(0, len(items), CHECKPOINT):
            chunk = items[start:start + CHECKPOINT]
            for _, run in itertools.groupby(chunk, key=lambda item: item.source.folder.name):
                run = list(run)
                wanted = {item.source.header.uid: item for item in run}
                ended = self.state["ended"][run[0].source.folder.name]
                alone = {uid for uid in wanted if str(uid) in ended}
                for uid, raw in box.bodies(run[0].source.folder, list(wanted), alone):
                    self.read(wanted.pop(uid), raw)
                self.silent_bodies += wanted.values()
            self.save()

    def give_up(self, item: Item) -> None:
        self.state["left_out"][item.key] = "unreadable"
        self.count["unreadable now"] += 1
        self.reread.discard(item.key)
        self.settle(item.key, item.copies)

    def count_silence(self, unasked: set[tuple[str, int]]) -> None:
        """A uid that the server would not give in GIVE_UP runs, or in GIVE_UP_ALL, is given up."""
        def enough(silent: int, good: int) -> int:
            return GIVE_UP_ALL if silent >= GIVE_UP and silent > good else GIVE_UP

        def missed(counts: dict, folder: str, uid: str, runs: int) -> bool:
            if (folder, int(uid)) in unasked:
                return False
            counts[folder][uid] = counts[folder].get(uid, 0) + 1
            return counts[folder][uid] >= runs

        runs = enough(len(self.silent_headers), len(self.seen))
        for folder, uid in self.silent_headers:
            if missed(self.state["failed"], folder, uid, runs):
                self.state["failed"][folder][uid] = GIVE_UP_ALL
                self.count["unreadable now"] += 1
        runs = enough(len(self.silent_bodies), self.count["bodies"])
        for item in self.silent_bodies:
            if missed(self.state["unread"], *item.source.place, runs):
                self.give_up(item)

    def connection_ended(self, folder: str, uids: list[int], body: bool) -> None:
        """Marks what was asked, to be asked alone from now on, and gives up one that alone ended it too often."""
        ended = self.state["ended"][folder]
        for uid in map(str, uids):
            ended.setdefault(uid, [0, 0])[body] += len(uids) == 1
        if len(uids) > 1 or ended[uid][body] < GIVE_UP:
            return
        if body:
            self.give_up(next(item for item in self.items if item.source.place == (folder, uid)))
        else:
            self.state["failed"][folder][uid] = GIVE_UP_ALL
            self.state["hung"][folder][uid] = self.now.isoformat()

    def retry_hung(self, box: mailbox.Mailbox) -> None:
        """A header that ends the connection is asked again once a day, when all else of the run is saved."""
        for folder in self.folders:
            hung = self.state["hung"][folder.name]
            for uid, last in list(hung.items()):
                if int(uid) not in folder.uids or self.now - datetime.fromisoformat(last) < RETRY:
                    continue
                # Noted before it is asked: the run may die on it.
                hung[uid] = self.now.isoformat()
                self.save()
                try:
                    answered = list(box.headers(folder, [int(uid)]))
                except Exception:
                    if box.ended:
                        return
                    raise
                if answered:
                    # The next run reads it as any other.
                    del hung[uid]
                    self.state["failed"][folder.name].pop(uid, None)
                    self.save()

    # Deletions

    def delete(self, key: str) -> None:
        thread, position = self.where[key]
        old = thread.lines[position][1]
        line = {"id": old["id"], "at": old["at"], "from": old["from"], "deleted": True}
        thread.lines[position] = encode(line), line
        self.reread.discard(key)
        self.count["deleted"] += 1
        # When no line above lives, the next one names the thread now, and is read again for its subject.
        if all(line.get("deleted") for _, line in thread.lines[:position]):
            following = next((line["id"] for _, line in thread.lines[position:] if not line.get("deleted")), None)
            if following and following not in self.state["left_out"]:
                self.reread.add(following)
                for entry in self.state["folders"].values():
                    entry["uids"] = {uid: one for uid, one in entry["uids"].items() if one != following}

    def brake(self, marks: dict, ripe: list[str], live: int) -> list[str]:
        """The ones to delete now: all, unless they are so many that they wait a day."""
        if len(ripe) <= MANY or len(ripe) <= SHARE * live:
            return ripe
        ready = [key for key in ripe if self.now - datetime.fromisoformat(marks[key]) >= BRAKE]
        self.count["waiting"] += len(ripe) - len(ready)
        return ready

    def deletable(self) -> set[str]:
        """The keys of the live lines that a run may delete."""
        return {key for key, (thread, _) in self.where.items() if not thread.broken and self.live(key)}

    def apply_rules(self) -> None:
        unwanted = self.state["unwanted"]
        live = self.deletable()
        for key in set(unwanted) - live:
            del unwanted[key]
        # Counted together once every line was read again, so that no run takes them a few at a time. One whose
        # message is listed nowhere is not waited for: it may be gone for good.
        whole = all(folder.whole for folder in self.folders)
        if self.reread and (not whole or self.silent_headers or self.reread & self.present & live):
            return
        for key in self.brake(unwanted, list(unwanted), len(live)):
            self.delete(key)
            del unwanted[key]

    def find_missing(self, drafts: set[str], found: dict[str, list[Copy]]) -> None:
        missing, present, accounted = self.state["missing"], drafts | set(found), True
        self.present = present
        for folder in self.folders:
            uids = self.state["folders"][folder.name]["uids"]
            for uid in map(str, folder.uids):
                if uid in uids:
                    present.add(uids[uid])
                elif (folder.name, uid) not in self.seen:
                    accounted = False
        for key in present:
            missing.pop(key, None)
        whole = all(folder.whole for folder in self.folders)
        # A short listing, or a message nobody could name, could be any of the ones not seen.
        if not whole or not accounted:
            self.count["deletions held"] = not accounted
            return
        live = self.deletable()
        for key in set(missing) - live:
            del missing[key]
        for key in live - present:
            missing.setdefault(key, self.now.isoformat())
        ripe = [key for key, since in missing.items() if self.now - datetime.fromisoformat(since) >= GRACE]
        for key in self.brake(missing, ripe, len(live)):
            self.delete(key)
            del missing[key]
            self.state["left_out"].pop(key, None)

    # Writing

    def save(self) -> None:
        for thread in self.threads.values():
            if thread.broken or not thread.lines:
                continue
            content = thread.content()
            if content != thread.before:
                write(thread.path, content)
                thread.before = content
                self.count["written"] += 1
        # Once for all of them, and before the state, which must not outlive what it speaks of.
        flush(self.out)
        self.state["reread"] = sorted(self.reread)
        data = (json.dumps(self.state, sort_keys=True, separators=(",", ":")) + "\n").encode()
        path = self.out / STATE
        if not path.exists() or path.read_bytes() != data:
            write(path, data, 0o600)

    def name_deleted(self) -> None:
        # `recall --in` and the digest show a conversation's name, which is the subject.
        for thread in self.threads.values():
            if not thread.broken and thread.lines and all(line.get("deleted") for _, line in thread.lines):
                if thread.header["name"] != DELETED:
                    thread.set_header({**thread.header, "name": DELETED})

    def run(self, box: mailbox.Mailbox) -> int:
        try:
            self.list_folders(box)
            found, drafts = self.identify(self.read_headers(box))
            self.items = self.place(self.choose(found))
            self.read_bodies(box, self.items)
        except Exception:
            # Kept before the run fails, so that a message that ends the connection is in time passed by.
            if box.ended:
                self.connection_ended(*box.ended)
                self.save()
            raise
        self.count_silence(box.unasked)
        self.find_missing(drafts, found)
        self.apply_rules()
        self.name_deleted()
        self.save()
        code = self.report()
        self.retry_hung(box)
        return code

    def report(self) -> int:
        count = self.count
        left_out = collections.Counter(self.state["left_out"].values())
        whole = all(folder.whole for folder in self.folders)
        silent = len(self.silent_headers) + len(self.silent_bodies)
        broken = sum(thread.broken for thread in self.threads.values())
        print(
            f"lines added {count['added']}, changed {count['changed']}, deleted {count['deleted']}, "
            f"files written {count['written']}, left out: list {left_out['list']}, login {left_out['login']}, "
            f"unreadable {left_out['unreadable']}, not answered {silent}, threads skipped {broken}"
        )
        if not whole:
            print("listing not whole", file=sys.stderr)
        if count["deletions held"]:
            print("deletions held: a listed message could not be read", file=sys.stderr)
        if count["waiting"]:
            print(f"{count['waiting']} deletions wait 24 hours", file=sys.stderr)
        bad = count["unreadable now"] + silent
        mostly_bad = bad >= GIVE_UP and bad > count["read well"]
        if mostly_bad:
            print("most messages of this run could not be read", file=sys.stderr)
        if not whole or silent or broken:
            return 1
        # While deletions are held the marker ages, so that the alert comes.
        if not count["waiting"] and not count["deletions held"] and not mostly_bad:
            (self.out / MARKER).touch()
        return 0


def export(settings: Settings, out: Path, now: datetime) -> int:
    work = Export(settings, out, now)
    box = mailbox.Mailbox(settings.host, settings.port, settings.user, settings.password, settings.folders)
    try:
        return work.run(box)
    finally:
        box.close()


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write one mailbox as bilbo conversation files.")
    parser.add_argument("account", help="the account's name, which the files' source carries")
    parser.add_argument("folder", help="the folder of the conversation files")
    args = parser.parse_args(argv)
    # A warning can quote what was being read.
    warnings.filterwarnings("ignore")
    try:
        return export(read_settings(args.account), Path(args.folder), now or datetime.now(timezone.utc))
    except mailbox.SignInRefused:
        print("sign-in refused", file=sys.stderr)
    except mailbox.FolderMissing:
        print("a folder is missing", file=sys.stderr)
    except BaseException as error:
        # No message and no traceback: both can quote what was being read.
        frames = [
            frame for frame in traceback.extract_tb(error.__traceback__)
            if Path(frame.filename).resolve().parent == HERE
        ]
        print(f"export failed: {type(error).__name__} at {Path(frames[-1].filename).name} line {frames[-1].lineno}",
              file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
