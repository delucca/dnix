"""Write wacli's WhatsApp archive as bilbo conversation files, one per chat and month.

The exported files are the only state: they keep the line order, the chat id first used and each line's `at` and `from`.
Nothing printed here may hold message text, a name, a JID or the name of an exported file.
"""
from __future__ import annotations

import argparse
import json
import os  # noqa: F401 (test_export.py patches export.os)
import random
import re
import subprocess
import sys
import traceback
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conversation-export"))
from conversation_file import MARKER, SUFFIX, Chatfile, encode, load, write  # noqa: E402
from redact import redact  # noqa: E402

SETTLE = timedelta(minutes=20)
HEARTBEAT_LIMIT = timedelta(hours=12)
CHECKS = 250
# WhatsApp allows "delete for everyone" for about two days.
DELETABLE = timedelta(days=3)
TIMEOUT = 300
NOT_FOUND = "sql: no rows in result set"
NOT_MESSAGES = ("", "Poll vote", "Poll option added")
JID = re.compile(r"[0-9A-Za-z][0-9A-Za-z._:-]{0,100}@[a-z.]{1,30}")
# The sender's client picks a message id, and it ends up on wacli's command line.
ID = re.compile(r"[0-9A-Za-z._:-]{1,128}")
NUMBER = re.compile(r"\+?[0-9][0-9 ()-]*")
JID_AS_NAME = re.compile(r"[0-9][0-9:.-]*@[a-z.]+")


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


def group_people(settings: argparse.Namespace, files: list[Chatfile], rows: list[Row]) -> dict[str, frozenset[str]]:
    """For each JID that is not a person of its own, all the JIDs of its person."""
    people: dict[str, frozenset[str]] = {}

    def join(one: str, other: str) -> None:
        merged = people.get(one, frozenset({one})) | people.get(other, frozenset({other}))
        people.update(dict.fromkeys(merged, merged))

    jids = {row.chat for row in rows} | {chat.chat for chat in files}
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
            held.setdefault((line["id"], datetime.fromisoformat(line["at"]).timestamp()), set()).add(chat.chat)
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
    for chat in files:
        chat.broken = chat.broken or not JID.fullmatch(chat.chat)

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

    skipped = {person(chat.chat) for chat in files if chat.broken}
    months = {(chat.chat, chat.part): chat for chat in files}
    # Where each id stands, and the header ids each person already has.
    index: dict[tuple[frozenset[str], str], list[tuple[Chatfile, int]]] = {}
    headers: dict[frozenset[str], set[str]] = {}
    for chat in files:
        headers.setdefault(person(chat.chat), set()).add(chat.chat)
        for number, (_, line) in enumerate(chat.lines):
            index.setdefault((person(chat.chat), line["id"]), []).append((chat, number))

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
                earlier = [chat for chat in files if chat.chat == target and not chat.broken]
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
        if not chat.broken and not real_name(chat.header["name"]) and (name := current_name(person(chat.chat))):
            chat.set_header({**chat.header, "name": name})

    written = 0
    for chat in files:
        if person(chat.chat) in skipped or (content := chat.content()) == chat.before:
            continue
        if len({line["id"] for _, line in chat.lines}) != len(chat.lines):
            skipped.add(person(chat.chat))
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
