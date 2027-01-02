"""The only IMAP code of the export: LIST, EXAMINE, SEARCH and FETCH with PEEK, so that nothing in a mailbox changes.

No exception raised here holds the server's words.
"""
from __future__ import annotations

import contextlib
import imaplib
import re
import ssl
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

from message import HEADER_FIELDS

# Of each message, the part that is read.
MAX_BYTES = 4 * 1024 * 1024
MAX_REQUEST = 16 * 1024 * 1024
BATCH = 500
# How often a refused request is split to find the message. A server that keeps answering NO is not speaking about
# one message, and asking on only hammers it.
MAX_REFUSALS = 100
TIMEOUT = 120

# imaplib refuses a longer response line, and one SEARCH answer holds every uid of a folder.
imaplib._MAXLINE = 20_000_000

TOKEN = re.compile(rb'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|((?:[^\s()"\[]|\[[^\]]*\])+))')
LITERAL_MARK = re.compile(rb"\{\d+\}\Z")


class Refused(Exception):
    """An answer that is not OK, or not understood."""


class SignInRefused(Refused):
    pass


class FolderMissing(Refused):
    pass


@dataclass(frozen=True)
class Folder:
    name: str
    sent: bool
    validity: int
    uids: frozenset[int]
    # Every message of the folder is in `uids`. Only then may one that is not there be taken for gone.
    whole: bool


@dataclass(frozen=True)
class Header:
    uid: int
    at: datetime
    sent: bool
    draft: bool
    raw: bytes


def parse(parts: list, tail: bytes) -> list:
    """One response as nested lists of bytes, from the (text, literal) pairs imaplib cut it into and its end."""
    stack: list[list] = [[]]

    def feed(text: bytes) -> None:
        text, position = text.rstrip(), 0
        while position < len(text):
            found = TOKEN.match(text, position)
            if not found:
                raise Refused
            position = found.end()
            opening, closing, quoted, atom = found.groups()
            if opening:
                stack.append([])
            elif closing:
                if len(stack) == 1:
                    raise Refused
                done = stack.pop()
                stack[-1].append(done)
            elif quoted is not None:
                stack[-1].append(re.sub(rb"\\(.)", rb"\1", quoted))
            else:
                stack[-1].append(None if atom.upper() == b"NIL" else atom)

    for text, literal in parts:
        feed(LITERAL_MARK.sub(b"", text))
        stack[-1].append(literal)
    feed(tail)
    if len(stack) != 1:
        raise Refused
    return stack[0]


def responses(data: list) -> Iterator[tuple[list, bytes]]:
    """imaplib's flat list, one response at a time: each ends with the only item that is not a tuple."""
    parts: list = []
    for item in data:
        if isinstance(item, tuple):
            parts.append(item)
        elif item is not None:
            yield parts, item
            parts = []


def attributes(parts: list, tail: bytes) -> dict[bytes, object]:
    """What one FETCH response says, or nothing when it is not understood."""
    try:
        found = parse(parts, tail)[1]
        return {key.upper(): value for key, value in zip(found[::2], found[1::2], strict=True)}
    except (Refused, IndexError, TypeError, ValueError, AttributeError):
        return {}


def quoted(name: str) -> bytes:
    return b'"' + name.encode("utf-8", "surrogateescape").replace(b"\\", b"\\\\").replace(b'"', b'\\"') + b'"'


def moment(value: bytes) -> datetime:
    return datetime.strptime(value.decode("ascii").strip(), "%d-%b-%Y %H:%M:%S %z")


def chunks(items: list, size: int) -> Iterator[list]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


class Mailbox:
    def __init__(self, host: str, port: int, user: str, password: str, folders: list[str]) -> None:
        """`folders` holds names, or special-use flags such as \\All and \\Sent."""
        self.wanted = folders
        self.current: str | None = None
        self.refusals = 0
        self.sizes: dict[tuple[str, int], int] = {}
        # Of requests refused and no longer split: nobody knows which of their messages the server refuses.
        self.unasked: set[tuple[str, int]] = set()
        # The folder and uids asked when the connection ended, and whether for bodies.
        self.ended: tuple[str, list[int], bool] | None = None
        context = ssl.create_default_context()
        self.conn = imaplib.IMAP4_SSL(host, port, ssl_context=context, timeout=TIMEOUT)
        try:
            self.conn.login(user, password)
        except imaplib.IMAP4.abort:
            raise
        except imaplib.IMAP4.error:
            self.close()
            raise SignInRefused from None
        typ, data = self.conn.capability()
        if typ != "OK":
            raise Refused
        self.gmail = b"X-GM-EXT-1" in data[-1].upper().split()

    def close(self) -> None:
        with contextlib.suppress(imaplib.IMAP4.error, OSError):
            self.conn.logout()

    def folders(self) -> list[Folder]:
        typ, data = self.conn.list()
        if typ != "OK":
            raise Refused
        listed: list[tuple[set[str], str]] = []
        for parts, tail in responses(data):
            try:
                flags, _, name = parse(parts, tail)
                listed.append((
                    {flag.decode("ascii", "replace").lower() for flag in flags},
                    name.decode("utf-8", "surrogateescape"),
                ))
            except (TypeError, ValueError, AttributeError):
                raise Refused from None
        found: dict[str, bool] = {}
        for wanted in self.wanted:
            if wanted.startswith("\\"):
                # All that carry it: taking one would make the others' messages look gone.
                matches = [(flags, name) for flags, name in listed if wanted.lower() in flags]
            else:
                # INBOX is the one name that a server may spell in any case.
                matches = [
                    (flags, name) for flags, name in listed
                    if name == wanted or name.upper() == wanted.upper() == "INBOX"
                ]
            if not matches:
                raise FolderMissing
            found.update((name, "\\sent" in flags) for flags, name in matches)
        if not found:
            raise FolderMissing
        return [self._examine(name, sent) for name, sent in found.items()]

    def _select(self, name: str) -> int:
        """Opens a folder read-only and returns its UIDVALIDITY."""
        self.current = None
        typ, _ = self.conn.select(quoted(name), readonly=True)
        if typ != "OK":
            raise Refused
        validity = self.conn.response("UIDVALIDITY")[1][-1]
        if validity is None or not validity.isdigit():
            raise Refused
        self.current = name
        return int(validity)

    def _examine(self, name: str, sent: bool) -> Folder:
        validity = self._select(name)
        typ, data = self.conn.uid("SEARCH", "ALL")
        if typ != "OK":
            return Folder(name, sent, validity, frozenset(), False)
        found = b" ".join(line for line in data if line).split()
        if not all(uid.isdigit() for uid in found):
            raise Refused
        uids = frozenset(map(int, found))
        # The last count stands. One that fell, or an EXPUNGE, means the folder moved while it was listed.
        exists = self.conn.response("EXISTS")[1][-1]
        expunged = self.conn.response("EXPUNGE")[1][-1] is not None
        whole = not expunged and exists is not None and len(found) == len(uids) == int(exists)
        return Folder(name, sent, validity, uids, whole)

    def _open(self, folder: Folder) -> None:
        # A folder renumbered since it was listed would give other messages under the same uids.
        if self.current != folder.name and self._select(folder.name) != folder.validity:
            raise Refused

    def _fetch(self, uids: list[int], items: str, wanted: bytes, split: bool = True) -> dict[int, dict]:
        """The attributes of each uid that was answered with `wanted`, among other things."""
        if not uids:
            return {}
        self.conn.response("FETCH")
        try:
            typ, data = self.conn.uid("FETCH", ",".join(map(str, uids)), f"({items})")
        except (imaplib.IMAP4.error, OSError):
            self.ended = self.current, uids, wanted.startswith(b"BODY")
            raise
        if typ == "NO":
            # imaplib keeps what came before a NO apart from the answer.
            data = self.conn.response("FETCH")[1]
        elif typ != "OK":
            raise Refused
        asked = set(uids)
        found: dict[int, dict] = {}
        for parts, tail in responses(data):
            answer = attributes(parts, tail)
            uid = answer.get(b"UID")
            if isinstance(uid, bytes) and uid.isdigit() and int(uid) in asked and wanted in answer:
                found[int(uid)] = answer
        if typ == "NO" and split:
            # One message must not take the rest of its request with it.
            missing = [uid for uid in uids if uid not in found]
            if missing and len(uids) > 1:
                if self.refusals >= MAX_REFUSALS:
                    if len(missing) > 1:
                        self.unasked.update((self.current, uid) for uid in missing)
                    return found
                self.refusals += 1
                half = len(missing) // 2
                smaller = [missing] if len(missing) < len(uids) else [missing[:half], missing[half:]]
                for part in smaller:
                    found.update(self._fetch(part, items, wanted))
        return found

    def headers(self, folder: Folder, uids, alone=frozenset(), split: bool = True) -> Iterator[Header]:
        """The header fields of each uid the server answers. One it leaves out is not yielded.

        Those in `alone` are asked one per request. Without `split`, a refused request is not asked again in parts.
        """
        uids = sorted(uids)
        if not uids:
            return
        self._open(folder)
        fields = f"BODY.PEEK[HEADER.FIELDS ({' '.join(HEADER_FIELDS)})]"
        items = f"UID INTERNALDATE FLAGS RFC822.SIZE {'X-GM-LABELS ' if self.gmail else ''}{fields}"
        # The answer names the section without PEEK, in whatever case and quoting the server likes.
        for batch in [*chunks([uid for uid in uids if uid not in alone], BATCH), *([u] for u in uids if u in alone)]:
            answers = self._fetch(batch, items, b"INTERNALDATE", split)
            for uid, answer in sorted(answers.items()):
                header = self._header(folder, uid, answer)
                if header:
                    yield header

    def _header(self, folder: Folder, uid: int, answer: dict) -> Header | None:
        raw = next((value for key, value in answer.items() if key.startswith(b"BODY[HEADER")), None)
        try:
            at = moment(answer[b"INTERNALDATE"])
            flags = {flag.lower() for flag in answer[b"FLAGS"]}
            labels = {label.lower() for label in answer[b"X-GM-LABELS"]} if self.gmail else set()
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
        # An empty answer is a header the server could not give, not a message from nobody.
        if not (raw or b"").strip():
            return None
        size = answer.get(b"RFC822.SIZE")
        if isinstance(size, bytes) and size.isdigit():
            self.sizes[folder.name, uid] = int(size)
        draft = b"\\draft" in flags or not labels.isdisjoint((b"\\draft", b"\\drafts"))
        return Header(uid, at, folder.sent or b"\\sent" in labels, draft, raw)

    def bodies(self, folder: Folder, uids, alone=frozenset()) -> Iterator[tuple[int, bytes]]:
        """The first bytes of each message, in the order asked. One the server leaves out is not yielded.

        Those in `alone` are asked one per request.
        """
        uids = list(uids)
        if not uids:
            return
        self._open(folder)
        batch, total = [], 0
        for uid in uids:
            size = min(self.sizes.get((folder.name, uid), MAX_BYTES), MAX_BYTES)
            if batch and (uid in alone or batch[-1] in alone or total + size > MAX_REQUEST):
                yield from self._bodies(batch)
                batch, total = [], 0
            batch.append(uid)
            total += size
        yield from self._bodies(batch)

    def _bodies(self, uids: list[int]) -> Iterator[tuple[int, bytes]]:
        answers = self._fetch(uids, f"UID BODY.PEEK[]<0.{MAX_BYTES}>", b"BODY[]<0>")
        for uid in uids:
            # An empty or NIL body is a message the server could not give, not a message with nothing in it.
            if uid in answers and (body := answers[uid][b"BODY[]<0>"]):
                yield uid, body
