"""Write wacli's WhatsApp archive as bilbo conversation files, one per chat and month.

The exported files are the only state: they keep the line order, the chat id first used and each line's `at` and `from`.
Nothing printed here may hold message text, a name, a JID or the name of an exported file.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import random
import re
import subprocess
import sys
import traceback
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SETTLE = timedelta(minutes=20)
HEARTBEAT_LIMIT = timedelta(hours=12)
CHECKS = 250
# WhatsApp allows "delete for everyone" for about two days.
DELETABLE = timedelta(days=3)
TIMEOUT = 300
SUFFIX = ".bilbo-conversation.jsonl"
MARKER = ".last-good-run"
NOT_FOUND = "sql: no rows in result set"
NOT_MESSAGES = ("", "Poll vote", "Poll option added")
JID = re.compile(r"[0-9A-Za-z][0-9A-Za-z._:-]{0,100}@[a-z.]{1,30}")
# The sender's client picks a message id, and it ends up on wacli's command line.
ID = re.compile(r"[0-9A-Za-z._:-]{1,128}")
NUMBER = re.compile(r"\+?[0-9][0-9 ()-]*")
JID_AS_NAME = re.compile(r"[0-9][0-9:.-]*@[a-z.]+")


# The secret filter. Strangers write its input, so every repeat that can backtrack is bounded.

REDACTED = "[redacted]"


def spaced(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern.replace(" ", r"\s{1,3}"))


SHAPES = re.compile(
    r"(?<![A-Za-z0-9_])(?:sk-[A-Za-z0-9_-]{16,200}|gh[pousr]_[A-Za-z0-9]{20,255}|github_pat_[A-Za-z0-9_]{20,255}"
    r"|AKIA[0-9A-Z]{16}|xox[a-z]-[A-Za-z0-9-]{10,250}"
    r"|eyJ[A-Za-z0-9_-]{4,2000}\.[A-Za-z0-9_-]{4,4000}\.[A-Za-z0-9_-]{4,1000})"
    # Not bounded, and linear: the first BEGIN takes all up to its END or the end of the text.
    r"|-----BEGIN [A-Z0-9 ]{0,40}-----[\s\S]*?(?:-----END [A-Z0-9 ]{0,40}-----|\Z)"
    r"|otpauth://\S{1,2000}"
)
URL = re.compile(r"(?P<scheme>https?://|www\.)(?P<host>[^\s<>\"/?#]{0,300})(?P<rest>[^\s<>\"]{0,4000})", re.IGNORECASE)
LINK_WORD = re.compile(r"token|reset|verify|magic|senha|redefinir|\bcode=[A-Za-z0-9_-]{16}", re.IGNORECASE)
OPAQUE = re.compile(r"[A-Za-z0-9_-]{16,}")
# After these, a value is a secret also without a digit.
LINK_VALUE = re.compile(r"(?:token|\bcode)=[A-Za-z0-9_-]{16}", re.IGNORECASE)

CODE = re.compile(
    r"(?<![^\W_]|-)(?:g-\d{4,8}|\d{3}[- ]\d{3}|\d{4,8}"
    r"|(?P<mixed>(?=[a-z0-9]{0,7}\d)(?=[a-z0-9]{0,7}[a-z])[a-z0-9]{6,8}))(?![^\W_]|-)"
)
CUE = spaced(
    r"codigo de (?:verificacao|acesso|seguranca|confirmacao|autenticacao|ativacao|login)"
    r"|seu codigo(?: \w{1,30}){0,3} e\b|(?:verification|security|login|access|one-time) code|\byour(?: \w{1,30}){0,3} code is\b"
    r"|\botp\b|\b2fa\b|\btoken\b"
)
WARNING = spaced(r"nao compartilhe|do not share")
SECRET_WORD = re.compile(r"\b(?:codigo|code|senha|pin|token)\b")
LABEL = re.compile(r"\b(?:codigo|code)\s{0,3}:\s{0,3}[*_~]{0,3}\Z")
NOT_CODE_BEFORE = re.compile(r"(?:[$€£] {0,2}|\d[.,/:])\Z")
NOT_CODE_AFTER = re.compile(r"[.,/:]\d| {0,2}(?:reais|brl|usd|eur)\b")
# No part of a phone number holds ". ", which ends the sentence of a code.
PHONE = re.compile(r"\+?\(?\d(?:(?:(?!\. )[ ().-]){0,2}\d){6,30}")

# WhatsApp writes bold, italics and struck text as *word*, _word_ and ~word~, and \b takes _ for a letter.
WORD_END = r"(?![^\W_])[*_~]{0,3}"
PASSWORD = r"(?<![^\W_])(?:senha|password|passwd|pwd|passcode|pin)" + WORD_END
PASSWORD_COLON = re.compile(
    PASSWORD + r"(?:[ \t]{1,3}[\w-]{1,40}){0,4}[*~]{0,3}[ \t]{0,3}[:=](?!//)[ \t]{0,3}\n?[ \t]{0,3}(?P<secret>[^\n]{1,1000})"
)
PASSWORD_SAYS = re.compile(PASSWORD + r"(?:\s{1,3}[\w-]{1,40}){0,4}?\s{1,3}(?:e|is)\s{1,3}(?P<secret>\S{1,200})")
UP_TO_SECRET = r"(?:[ \t]{1,3}[\w-]{1,40}){0,4}?(?:[ \t]{1,3}|[ \t]{0,3}\n[ \t]{0,3})"
PASSWORD_BARE = re.compile(PASSWORD + UP_TO_SECRET + r"(?P<secret>(?=\S{0,200}\d)\S{6,200})")
PIN_BARE = re.compile(
    r"(?<![^\W_])(?:senha|pin)" + WORD_END + UP_TO_SECRET + r"[*_~]{0,3}(?P<secret>\d{4,5})(?![^\W_]|[-.,/:]\d)"
)


# The characters bilbo drops when it shows a line, so one inside a word hides nothing from its reader.
UNSEEN = re.compile(
    r"(?<=\w)[\x00-\x08\x0e-\x1f\x7f-\x84\x86-\x9f\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    r"\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb"
    r"\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]+(?=\w)"
)


@functools.lru_cache(maxsize=4096)
def fold_char(char: str) -> str:
    base, *marks = unicodedata.normalize("NFKD", char)
    if all(map(unicodedata.combining, marks)):
        char = base
    return char.lower() if len(char.lower()) == 1 else char


def fold(text: str) -> str:
    """Without accents and case, one character for one, so a position here is the same in `text`."""
    return text.lower() if text.isascii() else "".join(map(fold_char, text))


def link_secrets(text: str):
    for url in URL.finditer(text):
        rest = url["rest"]
        opaque = LINK_VALUE.search(rest) or any(any(char.isdigit() for char in run) for run in OPAQUE.findall(rest))
        if opaque and LINK_WORD.search(url.group()):
            yield url.start("rest") + rest.startswith("/"), url.end()
            if "@" in url["host"]:
                yield url.start("host"), url.start("host") + url["host"].rindex("@")


def login_codes(text: str, folded: str):
    warned = WARNING.search(folded) and SECRET_WORD.search(folded)
    # A phone number clears what stands inside it, not what it starts with: a number often follows a code.
    in_phone = bytearray(len(folded))
    for phone in PHONE.finditer(folded):
        if phone.group().startswith("+") or sum(char.isdigit() for char in phone.group()) >= 10:
            first, last = phone.start() + 1, phone.end()
            in_phone[first:last] = bytes([1]) * (last - first)
    for code in CODE.finditer(folded):
        start, end = code.span()
        before = folded[max(0, start - 20):start]
        if code["mixed"] and not text[start:end].isupper():
            continue
        if NOT_CODE_BEFORE.search(before) or NOT_CODE_AFTER.match(folded, end):
            continue
        if in_phone[start]:
            continue
        near = folded[max(0, start - 80):end + 80]
        if LABEL.search(before) or CUE.search(near) or (warned and (WARNING.search(near) or SECRET_WORD.search(near))):
            yield start, end


def passwords(folded: str):
    for pattern in (PASSWORD_COLON, PASSWORD_SAYS, PASSWORD_BARE, PIN_BARE):
        for found in pattern.finditer(folded):
            secret = found["secret"]
            if secret.startswith(REDACTED):
                continue
            if pattern is PASSWORD_SAYS:
                core = secret.rstrip(".,;:!?…\"')]}")
                if len(core) < 4 or core.isalpha():
                    continue
            yield found.span("secret")


def redact(text: str) -> str:
    composed = UNSEEN.sub("", unicodedata.normalize("NFC", text))
    folded = fold(composed)
    spans = [found.span() for found in SHAPES.finditer(composed)]
    spans += [*link_secrets(composed), *login_codes(composed, folded), *passwords(folded)]
    if not spans:
        return text
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    pieces, done = [], 0
    for start, end in merged:
        pieces += composed[done:start], REDACTED
        done = end
    return "".join(pieces) + composed[done:]


# wacli


class Missing(Exception):
    """wacli holds no such message."""


class Failed(Exception):
    pass


def wacli(settings: argparse.Namespace, *args: str):
    argv = [settings.wacli, "--store", settings.store, "--read-only", "--json", f"--timeout={TIMEOUT}s", *args]
    done = subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=TIMEOUT + 10,
    )
    if done.returncode == 0:
        envelope = json.loads(done.stdout)
        if envelope["success"] is True:
            return envelope["data"]
    # A failed command prints its envelope on stderr.
    elif any(line.startswith(b"{") and json.loads(line).get("error") == NOT_FOUND for line in done.stderr.splitlines()):
        raise Missing
    raise Failed


# Rows and lines


def one_line(value: str) -> str:
    return " ".join(value.split())


def real_name(value: str) -> str:
    """The name on one line, or "" when it only stands in for one."""
    name = one_line(value)
    # wacli shows a phone it only knows masked, as +1∙∙∙67.
    number = NUMBER.fullmatch(name.replace("∙", ""))
    stands_in = name in ("", "-", "unknown") or number or JID_AS_NAME.fullmatch(name)
    return "" if stands_in else name


def is_lid(jid: str) -> bool:
    return jid.endswith("@lid")


def is_phone(jid: str) -> bool:
    return jid.endswith("@s.whatsapp.net")


def user_of(jid: str) -> str:
    return jid.partition("@")[0].partition(":")[0]


@dataclass
class Row:
    chat: str
    id: str
    at: datetime | None
    from_me: bool
    sender_jid: str
    sender_name: str
    chat_name: str
    text: str
    reply_to: str
    attachments: list[str]
    reaction: bool
    edited: bool
    redacted: bool


def read_row(row: dict, zone: ZoneInfo) -> Row:
    # Keys wacli always prints are read with [], so a renamed one fails the run instead of emptying every line.
    media, filename = row["MediaType"], row["Filename"]
    body, caption = row["Text"], row["MediaCaption"]
    if media == "audio" and body == "[Audio]":
        body = ""
    # wacli stores a caption under both keys, unless the message has a body of its own.
    parts = [body] if body.strip() == caption.strip() else [body, caption]
    original = "\n".join(filter(None, parts))
    text = redact(original)
    attachment = redact(filename) or media
    at = datetime.fromisoformat(row["Timestamp"])
    return Row(
        chat=row["ChatJID"],
        id=row["MsgID"],
        at=at.astimezone(zone) if at.timestamp() > 0 else None,
        from_me=row["FromMe"],
        sender_jid=row["SenderJID"],
        sender_name=row["SenderName"],
        chat_name=row["ChatName"],
        text=text,
        reply_to=row.get("quoted_msg_id", ""),
        attachments=[attachment] if attachment else [],
        reaction=bool(row["ReactionToID"]),
        edited=row["Edited"],
        redacted=text != original or (bool(filename) and attachment != filename),
    )


def chat_title(row: Row) -> str:
    # A group can be called "2027", while a bare number is no name for a person.
    shown = one_line(row.chat_name)
    return shown if row.chat.endswith("@g.us") and NUMBER.fullmatch(shown) else real_name(shown)


def sender(row: Row, me: str) -> str:
    if row.from_me:
        return me
    name = real_name(row.sender_name) or ("" if row.chat.endswith("@g.us") else real_name(row.chat_name))
    if name:
        return name
    if is_phone(row.sender_jid):
        return user_of(row.sender_jid)
    # The digits of a @lid are no phone number and are never written.
    shown = one_line(row.sender_name)
    lids = {user_of(jid) for jid in (row.sender_jid, row.chat) if is_lid(jid)}
    if NUMBER.fullmatch(shown) and re.sub(r"\D", "", shown) not in lids:
        return shown
    return "unknown"


def line_of(row: Row, me: str, old: dict | None = None) -> dict:
    content = {}
    if row.text:
        content["text"] = row.text
    if row.reply_to:
        content["reply_to"] = row.reply_to
    if row.attachments:
        content["attachments"] = row.attachments
    author = sender(row, me)
    # `from` outlives a renamed contact, but not the words: new ones may be another person's.
    if old and content == {key: old[key] for key in old.keys() - {"id", "at", "from"}}:
        if real_name(old["from"]) or not real_name(author):
            author = old["from"]
    return {"id": row.id, "at": old["at"] if old else row.at.isoformat(), "from": author, **content}


def encode(line: dict) -> str:
    return json.dumps(line, ensure_ascii=False, separators=(",", ":"))


# Files


@dataclass
class Chatfile:
    path: Path
    jid: str
    part: str
    header: dict = field(default_factory=dict)
    head: str = ""
    # Each message as its bytes on disk and what they say: a line nobody changed is written back as it was.
    lines: list[tuple[str, dict]] = field(default_factory=list)
    before: bytes = b""
    broken: bool = False

    def set_header(self, header: dict) -> None:
        self.header, self.head = header, encode(header)

    def content(self) -> bytes:
        return "".join(f"{line}\n" for line in (self.head, *(raw for raw, _ in self.lines))).encode()


def load(path: Path) -> Chatfile:
    jid, _, part = path.name.removesuffix(SUFFIX).rpartition(".")
    chat = Chatfile(path, jid, part, before=path.read_bytes())
    chat.broken = not chat.before.endswith(b"\n") or not JID.fullmatch(jid)
    # Not splitlines(): a message may hold U+2028, which ends no line of the file.
    for number, raw in enumerate(chat.before.split(b"\n")[:-1]):
        try:
            text = raw.decode()
            line = json.loads(text)
            if number == 0:
                if (line["id"], line["part"]) != (jid, part) or not isinstance(line["name"], str):
                    chat.broken = True
                chat.header, chat.head = line, text
            else:
                if not isinstance(line["id"], str) or not isinstance(line["from"], str):
                    raise TypeError
                datetime.fromisoformat(line["at"])
                chat.lines.append((text, line))
        except (ValueError, KeyError, TypeError):
            chat.broken = True
    return chat


def write(path: Path, data: bytes) -> None:
    temp = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with open(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(descriptor)
    os.replace(temp, path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def group_people(settings: argparse.Namespace, files: list[Chatfile], rows: list[Row]) -> dict[str, frozenset[str]]:
    """For each JID that is not a person of its own, all the JIDs of its person."""
    people: dict[str, frozenset[str]] = {}

    def join(one: str, other: str) -> None:
        merged = people.get(one, frozenset({one})) | people.get(other, frozenset({other}))
        people.update(dict.fromkeys(merged, merged))

    jids = {row.chat for row in rows} | {chat.jid for chat in files}
    lids = sorted(jid for jid in jids if is_lid(jid) and JID.fullmatch(jid))
    resolved = set()
    if lids:
        for found in wacli(settings, "contacts", "resolve", *lids):
            if found["resolved"]:
                join(found["input"], found["jid"])
                resolved.add(found["input"])
    # Which chats each message stands under, in the archive or in the files. The sender picks the id, and a
    # stranger who copies one does not know when the other message was sent, so the time has to agree too.
    held: dict[tuple[str, float], set[str]] = {}
    for row in rows:
        if row.at:
            held.setdefault((row.id, row.at.timestamp()), set()).add(row.chat)
    for chat in files:
        for _, line in chat.lines:
            held.setdefault((line["id"], datetime.fromisoformat(line["at"]).timestamp()), set()).add(chat.jid)
    # Only a received message ties: a broadcast puts the id of a sent one in every recipient's chat.
    phones: dict[str, set[str]] = {}
    sent = {row.id for row in rows if row.from_me}
    for received in {(row.id, row.at.timestamp()) for row in rows if row.at and row.id not in sent}:
        for lid in filter(is_lid, held[received]):
            phones.setdefault(lid, set()).update(filter(is_phone, held[received]))
    for lid, found in phones.items():
        # Two phone numbers are two people, so a @lid that points to both joins neither.
        if lid not in resolved and len(found) == 1:
            join(lid, *found)
    return people


def heartbeat_is_recent(store: Path, now: datetime) -> bool:
    try:
        return now - datetime.fromisoformat((store / "HEARTBEAT").read_text().strip()) < HEARTBEAT_LIMIT
    except (OSError, ValueError, TypeError):
        return False


def export(settings: argparse.Namespace, now: datetime, rng: random.Random) -> int:
    out, zone = Path(settings.out), ZoneInfo(settings.time_zone)
    for stale in out.glob(f".*{SUFFIX}.tmp"):
        stale.unlink()
    files = [load(path) for path in sorted(out.glob(f"*{SUFFIX}")) if not path.name.startswith(".")]

    data = wacli(settings, "messages", "export", "--limit=10000000")
    if data["page"]["has_more"] is not False:
        raise Failed
    rows = [read_row(row, zone) for row in data["messages"] or []]
    bad_jids = {row.chat for row in rows if not JID.fullmatch(row.chat)}
    rows = [row for row in rows if row.chat not in bad_jids]
    read = len(rows)
    rows = [row for row in rows if ID.fullmatch(row.id)]
    unusable = read - len(rows)
    # wacli 0.28.0 filed a contact's edit in a 1:1 chat under the account's own number, as sent by the account.
    received = {row.id for row in rows if not row.from_me}
    rows = [
        row
        for row in rows
        if not (row.from_me and row.edited and row.id in received and (is_phone(row.chat) or is_lid(row.chat)))
    ]

    people = group_people(settings, files, rows)

    def person(jid: str) -> frozenset[str]:
        return people.get(jid, frozenset({jid}))

    skipped = {person(chat.jid) for chat in files if chat.broken}
    months = {(chat.jid, chat.part): chat for chat in files}
    # Where each id stands, and the header ids each person already has.
    index: dict[tuple[frozenset[str], str], list[tuple[Chatfile, int]]] = {}
    headers: dict[frozenset[str], set[str]] = {}
    for chat in files:
        headers.setdefault(person(chat.jid), set()).add(chat.jid)
        for number, (_, line) in enumerate(chat.lines):
            index.setdefault((person(chat.jid), line["id"]), []).append((chat, number))

    names = {row.chat: name for row in rows if (name := chat_title(row))}

    def current_name(who: frozenset[str]) -> str:
        return next((names[jid] for jid in sorted(who, key=lambda jid: (not is_phone(jid), jid)) if jid in names), "")

    def change(chat: Chatfile, number: int, line: dict) -> bool:
        if chat.lines[number][1] == line:
            return False
        chat.lines[number] = (encode(line), line)
        return True

    added = changed = deleted = untimed = 0
    present: dict[tuple[frozenset[str], str], list[Row]] = {}
    for row in rows:
        present.setdefault((person(row.chat), row.id), []).append(row)
    for key, copies in present.items():
        who = key[0]
        if who in skipped:
            continue
        # An edit may reach only one of a person's chats, and the oldest copy says when it was sent.
        row = max(copies, key=lambda copy: (copy.edited, is_phone(copy.chat)))
        row = replace(row, at=min((copy.at for copy in copies if copy.at), default=None))
        if key in index:
            for chat, number in index[key]:
                old = chat.lines[number][1]
                # A deleted line never comes back, whatever the archive says later.
                if not old.get("deleted"):
                    changed += change(chat, number, line_of(row, settings.me, old))
            continue
        # What `wacli poll vote` stores. A contact who types the same has their own name.
        voted = row.from_me and row.sender_name == "me" and row.text.startswith("Voted: ")
        if row.reaction or voted or (row.text.strip() in NOT_MESSAGES and not row.attachments):
            continue
        if row.at is None:
            untimed += 1
            continue
        if now - row.at < SETTLE:
            continue
        # A person keeps the header id of their files; a new person takes the phone number.
        target = min(headers.get(who) or who, key=lambda jid: (not is_phone(jid), jid))
        month = row.at.strftime("%Y-%m")
        chat = months.get((target, month))
        if chat is None:
            name = current_name(who)
            if not name:
                earlier = [chat for chat in files if chat.jid == target and not chat.broken]
                phone = next((user_of(jid) for jid in sorted(who) if is_phone(jid)), "unknown")
                name = max(earlier, key=lambda chat: chat.part).header["name"] if earlier else phone
            chat = months[target, month] = Chatfile(out / f"{target}.{month}{SUFFIX}", target, month)
            chat.set_header({"bilbo_conversation": 1, "source": "whatsapp", "id": target, "name": name, "part": month})
            files.append(chat)
            headers.setdefault(who, set()).add(target)
        line = line_of(row, settings.me)
        chat.lines.append((encode(line), line))
        index[key] = [(chat, len(chat.lines) - 1)]
        added += 1

    # The lines to ask about: those no row stands for, and the recent ones whose rows are all under a @lid,
    # because until the next sync start their deletion may stand under the phone number.
    doubted = []
    for key, copies in index.items():
        who = key[0]
        live = [chat.lines[number][1] for chat, number in copies if not chat.lines[number][1].get("deleted")]
        if who in skipped or not live:
            continue
        at = max(datetime.fromisoformat(line["at"]) for line in live)
        found = present.get(key)
        lid_only = found and all(is_lid(row.chat) for row in found) and any(map(is_phone, who))
        if not found or (lid_only and now - at < DELETABLE):
            doubted.append((at, key))
    doubted.sort(key=lambda entry: entry[0], reverse=True)
    checked, rest = doubted[:CHECKS], doubted[CHECKS:]
    if rest:
        # A random place, so that in time every line gets its turn.
        first = rng.randrange(len(rest))
        checked += (rest[first:] + rest[:first])[:CHECKS]
    # Only `deleted_at` deletes a line: a message the archive no longer holds stays.
    for _, (who, mid) in checked:
        # wacli looks in the chat it is asked about first, then in the other one it knows for that person.
        for jid in sorted(who, key=lambda jid: (not is_phone(jid), jid)):
            try:
                found = wacli(settings, "messages", "show", f"--chat={jid}", f"--id={mid}")
            except Missing:
                continue
            if found.get("deleted_at"):
                for chat, number in index[who, mid]:
                    line = chat.lines[number][1]
                    if not line.get("deleted"):
                        deleted += change(chat, number, {"id": mid, "at": line["at"], "from": line["from"], "deleted": True})
            break

    for chat in files:
        # A name is replaced only when it is a number or "unknown", so this happens once.
        if not chat.broken and not real_name(chat.header["name"]) and (name := current_name(person(chat.jid))):
            chat.set_header({**chat.header, "name": name})

    written = 0
    for chat in files:
        if person(chat.jid) in skipped or (content := chat.content()) == chat.before:
            continue
        if len({line["id"] for _, line in chat.lines}) != len(chat.lines):
            skipped.add(person(chat.jid))
            continue
        write(chat.path, content)
        written += 1

    print(
        f"files written {written}, lines added {added}, changed {changed}, deleted {deleted}, "
        f"not checked {len(doubted) - len(checked)}, redacted {sum(row.redacted for row in rows)}, "
        f"without a time {untimed}, without a usable id {unusable}, chats skipped {len(skipped) + len(bad_jids)}"
    )
    if not heartbeat_is_recent(Path(settings.store), now):
        print("wacli's heartbeat is old or missing", file=sys.stderr)
        return 1
    if skipped or bad_jids:
        return 1
    (out / MARKER).touch()
    return 0


def main(argv: list[str] | None = None, now: datetime | None = None, rng: random.Random | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write wacli's archive as bilbo conversation files.")
    parser.add_argument("store", help="wacli's store folder")
    parser.add_argument("out", help="the folder of the conversation files")
    parser.add_argument("--wacli", default="wacli", help="the wacli command")
    parser.add_argument("--me", default="me", help="the author of the messages this account sent")
    parser.add_argument("--time-zone", required=True, help="the zone of the times and months, such as Europe/Lisbon")
    settings = parser.parse_args(argv)
    try:
        return export(settings, now or datetime.now(timezone.utc), rng or random.Random())
    except BaseException as error:
        # No message and no traceback: both can quote what was being read.
        line = [frame.lineno for frame in traceback.extract_tb(error.__traceback__) if frame.filename == __file__][-1]
        print(f"export failed: {type(error).__name__} at line {line}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
