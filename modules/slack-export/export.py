"""Write the chats of one Slack workspace as bilbo conversation files, one per chat and month.

It calls Slack's read methods from a tab of its own on a page of app.slack.com that runs no script, so Slack's client never
starts and nothing is marked read. The exported files and two markers are the only state; .names.json is a cache.
Nothing printed here may hold message text, a name, an address or an id, except the id of a chat that failed.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import re
import sys
import time
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "conversation-export"), str(ROOT / "ai" / "shared" / "lib")]
from conversation_file import MARKER, SUFFIX, Chatfile, encode, load, write  # noqa: E402
from redact import redact  # noqa: E402
from slack_web import DEBUG_CHROME, SIGNED_OUT, Client, Failure, SignedOut, Unavailable, WebTab  # noqa: E402

PAGE = "https://app.slack.com/robots.txt"
FULL_MARKER = ".last-full-run"
NAMES = ".names.json"
LOCK = ".lock"
SETTLE = timedelta(minutes=20)
FULL_AFTER = timedelta(hours=20)
FULL_HISTORY = timedelta(days=90)
THREADS = timedelta(days=14)
OVERLAP = timedelta(days=1)
JUDGED = timedelta(days=14)
SEARCHED = timedelta(days=30)
CHECKS = 20
# An empty answer for this many held lines or more is taken for a wrong one.
ALL_GONE = 3
# Slack documents about 50 calls a minute.
PAUSE = 1.5
CHROME_WAIT = 120
SESSION_WAIT = 20
PAGE_SIZE = 200
CHAT_ID = re.compile(r"[CDG][A-Z0-9]{6,}")
TS = re.compile(r"\d{1,12}\.\d{1,6}")
MONTH = re.compile(r"\d{4}-\d{2}")
CODE = re.compile(r"[a-z_]{1,40}|http_\d{3}")
MARKUP = re.compile(r"<([^<>]*)>")
USER = re.compile(r"@[UW][A-Z0-9]+")
# The answers for a chat with files that no list shows, when it was left or removed.
GONE = {"channel_not_found", "not_in_channel"}
SYSTEM = frozenset(
    [f"{kind}_{what}" for kind in ("channel", "group") for what in ("join", "leave", "topic", "purpose", "name", "archive", "unarchive")]
    + ["channel_convert_to_private", "channel_convert_to_public", "channel_posting_permissions", "pinned_item", "unpinned_item",
       "bot_add", "bot_remove", "bot_enable", "bot_disable", "tombstone"]
)


def clean(text: str) -> str:
    """Half of an emoji is not UTF-8, and bilbo refuses a file that holds one."""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def one_line(text: str) -> str:
    return " ".join(clean(text).split())


def stamp(seconds: float) -> str:
    return f"{seconds:.6f}"


class Paced:
    """The tab, one call at a time with a fixed pause, and a count of them."""

    def __init__(self, tab, sleep):
        self.tab, self.sleep, self.calls = tab, sleep, 1

    def api(self, method: str, params: dict, url: str) -> dict:
        self.sleep(PAUSE)
        self.calls += 1
        return self.tab.api(method, params, url)


class Names:
    def __init__(self, path: Path, client: Client):
        self.path, self.client, self.changed = path, client, False
        try:
            self.users = {key: value for key, value in json.loads(path.read_bytes()).items() if isinstance(value, str)}
        except (OSError, ValueError, AttributeError):
            self.users = {}

    def user(self, uid: str) -> str:
        if uid not in self.users:
            try:
                found = self.client.call("users.info", user=uid)["user"]
                profile = found.get("profile") or {}
                name = found.get("real_name") or profile.get("real_name") or profile.get("display_name") or found.get("name")
            except Failure as error:
                # Any other error would write the id as a name for good.
                if error.reason not in ("user_not_found", "user_not_visible"):
                    raise
                name = uid
            self.users[uid] = one_line(name or "") or uid
            self.changed = True
        return self.users[uid]

    def save(self) -> None:
        if self.changed:
            write(self.path, clean(json.dumps(self.users, ensure_ascii=False)).encode())
            self.changed = False


@dataclass
class Run:
    client: Client
    names: Names
    zone: ZoneInfo
    out: Path
    workspace: str
    label: str
    me: str
    # The channels by id, for a mention that comes without a name.
    channels: dict[str, str]
    ignored: set[str]
    # All in seconds since the epoch.
    now: float
    start: float
    oldest: float
    replies_since: float
    latest: float
    checks: int = 0

    def local(self, ts: str) -> datetime:
        return datetime.fromtimestamp(float(ts), self.zone).replace(microsecond=0)


def pages(client: Client, method: str, **params) -> list[dict]:
    """Every message of a history or a thread. Unlike read-slack's pager, an answer that stops short raises."""
    messages, cursors, cursor = [], set(), None
    while True:
        answer = client.call(method, limit=PAGE_SIZE, cursor=cursor, inclusive="true", **params)
        messages += answer["messages"]
        if answer["has_more"] is False:
            return messages
        cursor = answer["response_metadata"]["next_cursor"]
        if not cursor or cursor in cursors:
            raise Failure(f"{method} stopped short", "short_read")
        cursors.add(cursor)


def thread(client: Client, chat: str, root: str, **span) -> list[dict]:
    try:
        return pages(client, "conversations.replies", channel=chat, ts=root, **span)
    except Failure as error:
        if error.reason != "thread_not_found":
            raise
        return []


def alive(messages: list[dict]) -> set[str]:
    return {message["ts"] for message in messages if message.get("subtype") != "tombstone"}


def second_look(client: Client, chat: str, ts: str, root: str | None) -> set[str]:
    """Looks once more for one message, a reply only in its thread, which the history does not hold."""
    if root:
        found = thread(client, chat, root, oldest=ts, latest=ts)
    else:
        found = pages(client, "conversations.history", channel=chat, oldest=ts, latest=ts)
    return alive(found)


def threads_to_read(run: Run, history: list[dict], replies: dict[str, list[str]]) -> set[str]:
    """`replies` are the live replies the files hold, by the ts of their thread."""
    roots, top = set(), set()
    for message in history:
        ts, root = message["ts"], message.get("thread_ts")
        if root and root != ts:
            # A reply that was also sent to the channel.
            if float(ts) >= run.replies_since:
                roots.add(root)
            continue
        top.add(ts)
        count, last = message.get("reply_count", 0), message.get("latest_reply")
        held = replies.get(ts, [])
        if (
            (count and (not last or float(last) >= run.replies_since))
            # The newest reply the files hold is gone.
            or any(float(reply) > float(last or 0) for reply in held)
            # Only a thread that began after the start has all its replies in the files.
            or (float(ts) >= run.start and count != len(held))
        ):
            roots.add(ts)
    # A thread whose first message is gone too, which no message of the history leads to.
    for root, held in replies.items():
        if root not in top and run.oldest <= float(root) <= run.latest and any(float(ts) >= run.now - JUDGED.total_seconds() for ts in held):
            roots.add(root)
    return roots


def plain(run: Run, text: str) -> str:
    """Slack's markup as the words a reader sees."""

    def shown(found: re.Match[str]) -> str:
        body, _, label = found[1].partition("|")
        if USER.fullmatch(body):
            return "@" + run.names.user(body[1:])
        if body.startswith("#"):
            # The label of an ignored channel is its name.
            return "#channel" if body[1:] in run.ignored else "#" + (label or run.channels.get(body[1:]) or "channel")
        if body.startswith("!"):
            word = body[1:].partition("^")[0]
            if word in ("here", "channel", "everyone"):
                return "@" + word
            return label or "@group"
        body = body.removeprefix("mailto:")
        if not label or label in (body, body.partition("//")[2].rstrip("/")):
            return body
        return f"{label} <{body}>"

    return MARKUP.sub(shown, text).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def render(run: Run, message: dict) -> tuple[dict, bool]:
    """What a line says, and whether the filter hid a part of it."""
    attached, files = message.get("attachments") or [], message.get("files") or []
    said = message.get("text")
    if said is None:
        if not (attached or files or message.get("blocks")):
            raise KeyError("text")
        said = ""
    # Bots often say it all in an attachment, and so does a shared message.
    quoted = [
        item.get("fallback") or item.get("text") or item.get("title")
        for item in attached
        if not said.strip() or item.get("is_share") or message.get("bot_id")
    ]
    original = plain(run, clean("\n".join(part for part in (said, *quoted) if part and part.strip())))
    text = redact(original)
    names = [one_line(file.get("name") or file.get("title") or "") or "file" for file in files if file.get("mode") != "tombstone"]
    attachments = [redact(name) for name in names]
    content = {}
    if text:
        content["text"] = text
    root = message.get("thread_ts")
    if root and root != message["ts"]:
        content["reply_to"] = root
    if attachments:
        content["attachments"] = attachments
    return content, text != original or attachments != names


def author(run: Run, message: dict) -> str:
    if message.get("user"):
        return run.names.user(message["user"])
    bot = message.get("bot_profile") or {}
    name = one_line(message.get("username") or bot.get("name") or "")
    # An app can post under a person's name.
    return f"{name} (app)" if name else one_line(message.get("bot_id") or "") or "unknown"


def title(run: Run, chat: str, files: list[Chatfile], info: dict | None) -> str:
    """The header name of a new file."""
    if info is None and files:
        return max(files, key=lambda file: file.part).header["name"]
    if info is None:
        info = run.client.call("conversations.info", channel=chat)["channel"]
    if info.get("is_im") or chat.startswith("D"):
        name = run.names.user(info["user"])
    elif info.get("is_mpim"):
        # Slack names a group DM mpdm-ana--rui--sam-1.
        handles = re.sub(r"^mpdm-|-\d+$", "", info["name"]).split("--")
        name = ", ".join(handle for handle in handles if handle != run.me) or "group"
    else:
        name = "#" + info["name"]
    return f"{one_line(name)} ({run.label})"


def read_chat(run: Run, chat: str, files: list[Chatfile], info: dict | None) -> Counter:
    """Reads all of one chat, then writes its files: a read that fails leaves each of them as it was."""
    counts: Counter = Counter()
    files = list(files)
    where = {line["id"]: (file, number) for file in files for number, (_, line) in enumerate(file.lines)}

    def line_of(ts: str) -> dict:
        file, number = where[ts]
        return file.lines[number][1]

    def change(ts: str, line: dict) -> bool:
        file, number = where[ts]
        if file.lines[number][1] == line:
            return False
        file.lines[number] = (encode(line), line)
        return True

    live = {ts: line_of(ts) for ts in where if not line_of(ts).get("deleted")}
    replies: dict[str, list[str]] = {}
    for ts, line in live.items():
        if "reply_to" in line:
            replies.setdefault(line["reply_to"], []).append(ts)

    history = pages(run.client, "conversations.history", channel=chat, oldest=stamp(run.oldest), latest=stamp(run.latest))
    # Each answer, the thread it is of, and the live lines it should hold.
    answers = [(history, None, [ts for ts, line in live.items() if "reply_to" not in line and run.oldest <= float(ts) <= run.latest])]
    for root in sorted(threads_to_read(run, history, replies)):
        expected = [ts for ts in (root, *replies.get(root, [])) if ts in live and float(ts) <= run.latest]
        answers.append((thread(run.client, chat, root), root, expected))

    doubted: dict[str, str | None] = {}
    messages: dict[str, dict] = {}
    judged_since = run.now - JUDGED.total_seconds()
    # What one answer shows is not deleted, whatever another one lacks.
    shown = set().union(*(alive(found) for found, _, _ in answers))
    for found, root, expected in answers:
        messages.update((message["ts"], message) for message in found if float(message["ts"]) <= run.latest)
        # A second look cannot tell: it comes back empty too. A deleted thread is one the history no longer shows.
        empty = not found and len(expected) >= ALL_GONE and (root is None or any(root in (message["ts"], message.get("thread_ts")) for message in history))
        # Nor is a thread's first message alone an answer, while it counts replies.
        cut = found and all(message["ts"] == root for message in found) and found[0].get("reply_count", 0) > 0
        if empty or cut:
            raise Failure("an empty answer", "empty_answer")
        doubted.update((ts, root) for ts in expected if ts not in shown and float(ts) >= judged_since)

    name = None
    for ts in sorted(messages, key=float):
        message = messages[ts]
        if not TS.fullmatch(ts):
            raise ValueError("a ts")
        if message.get("subtype") in SYSTEM or (ts not in where and float(ts) < run.start):
            continue
        content, redacted = render(run, message)
        counts["redacted"] += redacted
        if ts in where:
            old = line_of(ts)
            # A deleted line never comes back.
            if not old.get("deleted"):
                counts["changed"] += change(ts, {"id": ts, "at": old["at"], "from": old["from"], **content})
        elif content.keys() - {"reply_to"}:
            # A reply goes where its thread began, so that bilbo can quote it.
            month = run.local(message.get("thread_ts") or ts).strftime("%Y-%m")
            file = next((file for file in files if file.part == month), None)
            if file is None:
                name = name or title(run, chat, files, info)
                file = Chatfile(run.out / f"{chat}.{month}{SUFFIX}", chat, month)
                file.set_header(
                    {"bilbo_conversation": 1, "source": "slack", "id": f"{run.workspace}/{chat}", "name": name, "part": month}
                )
                files.append(file)
            line = {"id": ts, "at": run.local(ts).isoformat(), "from": author(run, message), **content}
            where[ts] = file, len(file.lines)
            file.lines.append((encode(line), line))
            counts["added"] += 1

    looked: set[str] = set()
    for ts in sorted(doubted, key=float, reverse=True):
        # The second look for a reply also shows its thread's first message.
        if ts in looked:
            continue
        if run.checks >= CHECKS:
            counts["unchecked"] += 1
            continue
        run.checks += 1
        looked |= second_look(run.client, chat, ts, doubted[ts])
        if ts not in looked:
            old = line_of(ts)
            counts["deleted"] += change(ts, {"id": ts, "at": old["at"], "from": old["from"], "deleted": True})

    for file in files:
        if (data := file.content()) != file.before:
            write(file.path, data)
    return counts


def open_page(settings: argparse.Namespace, open_tab, sleep, clock):
    # After a start of the machine the export can be up before Chrome.
    end = clock() + settings.chrome_wait
    while True:
        try:
            return open_tab(settings.chrome, page=PAGE, new_window=True)
        except Unavailable:
            if clock() >= end:
                raise
            sleep(2)


def signed_in(client: Client, sleep, clock) -> dict:
    end = clock() + SESSION_WAIT
    while True:
        answer = client.ask("auth.test", {})
        if answer.get("ok"):
            return answer
        error = answer.get("error") or ""
        # The page says no_session by itself, without a request, and it may still be loading.
        if error != "no_session" or clock() >= end:
            raise (SignedOut if error in SIGNED_OUT else Failure)("auth.test failed", error)
        sleep(1)


def read_files(out: Path, workspace: str, ignored: set[str]) -> tuple[dict[str, list[Chatfile]], set[str]]:
    """The files by chat, and the ignored chats that have files, which are never opened."""
    files: dict[str, list[Chatfile]] = {}
    unread: set[str] = set()
    for path in sorted(out.glob(f"*{SUFFIX}")):
        if path.name.startswith("."):
            continue
        chat = path.name.removesuffix(SUFFIX).rpartition(".")[0]
        if chat in ignored:
            unread.add(chat)
            continue
        file = load(path, f"{workspace}/")
        other, slash, _ = str(file.header.get("id", "")).partition("/")
        if slash and other != workspace:
            raise Failure("the files are of another workspace", "other_workspace")
        ids = [line["id"] for _, line in file.lines]
        if not (MONTH.fullmatch(file.part) and all(map(TS.fullmatch, ids)) and len(set(ids)) == len(ids)):
            file.broken = True
        files.setdefault(chat, []).append(file)
    return files, unread


def list_chats(client: Client) -> tuple[dict[str, dict], dict[str, str | None]]:
    """The chats of client.userBoot, and the last time of each chat of client.counts."""
    boot = client.call("client.userBoot", flannel_api_ver="4")
    # Without org_wide_aware a Grid may answer for less than the whole organisation.
    counts = client.call("client.counts", thread_counts_by_channel="true", org_wide_aware="true", include_file_channels="true")
    chats = [*boot["channels"], *boot["ims"], *(boot.get("groups") or []), *(boot.get("mpims") or [])]
    return (
        {chat["id"]: chat for chat in chats},
        {chat["id"]: chat.get("latest") for kind in ("channels", "mpims", "ims") for chat in counts[kind]},
    )


def search_chats(client: Client, since: date) -> set[str]:
    """The chats with a message to or from the account, which finds those that neither list shows."""
    found = set()
    for who in ("to:me", "from:me"):
        page = last = 1
        while page <= last:
            answer = client.call("search.messages", query=f"{who} after:{since}", sort="timestamp", count=100, page=page)["messages"]
            found |= {match["channel"]["id"] for match in answer["matches"]}
            last = answer["paging"]["pages"]
            page += 1
    return found


def describe(error: BaseException) -> str:
    """The type, the place and Slack's code of an error. Never its message, which can quote what was read."""
    frames = traceback.extract_tb(error.__traceback__)
    frame = ([frame for frame in frames if Path(frame.filename).resolve().is_relative_to(ROOT)] or frames)[-1]
    code = error.reason if isinstance(error, Failure) else ""
    said = f"{type(error).__name__} at {Path(frame.filename).name} line {frame.lineno}"
    return f"{said}, {code}" if CODE.fullmatch(code) else said


# What an answer that changed shape raises.
BROKEN = (Failure, LookupError, TypeError, ValueError, AttributeError)


def stops_the_run(error: BaseException) -> bool:
    return isinstance(error, (SignedOut, Unavailable)) or getattr(error, "reason", "") == "ratelimited"


def marked(path: Path, now: float) -> float | None:
    try:
        at = path.stat().st_mtime
    except FileNotFoundError:
        return None
    # A marker of a clock that was ahead would keep every run light until its date.
    return at if at <= now else None


def lock(out: Path):
    """Holds the folder until closed: a second run would remove or rename this one's temporary files."""
    handle = open(out / LOCK, "a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise Failure("another run holds the folder", "another_run") from None
    return handle


def export(settings: argparse.Namespace, tab, now: datetime, sleep, clock) -> int:
    out, zone = Path(settings.out), ZoneInfo(settings.time_zone)
    first = Client(tab, settings.url, sleep)
    auth = signed_in(first, sleep, clock)
    workspace = auth.get("enterprise_id") or auth["team_id"]
    ignored = set(settings.ignore)
    files, unread = read_files(out, workspace, ignored)
    for stale in out.glob(".*.tmp"):
        stale.unlink()

    paced = Paced(tab, sleep)
    client = Client(paced, settings.url, sleep)
    listed, counted = list_chats(client)
    if not listed and not counted:
        raise Failure("Slack lists no chat", "no_chats")

    now_s = now.timestamp()
    start = datetime(settings.start.year, settings.start.month, settings.start.day, tzinfo=zone).timestamp()
    last_good, last_full = marked(out / MARKER, now_s), marked(out / FULL_MARKER, now_s)
    full = last_good is None or last_full is None or now_s - last_full > FULL_AFTER.total_seconds()
    # Where a gap in the runs makes a window longer than it is by itself.
    since = start if last_good is None else last_good - OVERLAP.total_seconds()
    oldest = min(now_s - FULL_HISTORY.total_seconds(), since) if full else since
    replies_since = max(start, min(now_s - THREADS.total_seconds(), since) if full else since)

    found, searched = set(), True
    day = max((start if last_good is None else last_good) - OVERLAP.total_seconds(), now_s - SEARCHED.total_seconds())
    try:
        found = search_chats(client, datetime.fromtimestamp(day, zone).date())
    except BROKEN as error:
        if stops_the_run(error):
            raise
        print(f"search failed: {describe(error)}", file=sys.stderr)
        searched = False

    seen = set(listed) | set(counted) | found | set(files) | unread
    chats = seen - ignored
    run = Run(
        client=client,
        names=Names(out / NAMES, client),
        zone=zone,
        out=out,
        workspace=workspace,
        label=settings.name,
        me=auth.get("user", ""),
        ignored=ignored,
        channels={
            chat: info["name"]
            for chat, info in listed.items()
            if chat not in ignored and info.get("name") and not info.get("is_mpim")
        },
        now=now_s,
        start=start,
        oldest=oldest,
        replies_since=replies_since,
        latest=now_s - SETTLE.total_seconds(),
    )

    totals: Counter = Counter()
    failed = 0
    for chat in sorted(chats):
        if not CHAT_ID.fullmatch(chat):
            failed += 1
            continue
        mine = files.get(chat, [])
        if any(file.broken for file in mine):
            print(f"chat {chat} failed: a broken file", file=sys.stderr)
            failed += 1
            continue
        on_a_list = chat in listed or chat in counted
        if not full:
            # Without a last time, as for most group DMs, only a read can tell.
            unknown = (on_a_list or chat in found) and not counted.get(chat)
            newest = max((float(line["id"]) for file in mine for _, line in file.lines), default=0)
            if not (unknown or float(counted.get(chat) or 0) >= oldest or newest >= oldest):
                continue
        try:
            info = listed.get(chat)
            # A search also finds what was said in a channel the account is not in.
            if not on_a_list and not mine and not chat.startswith("D"):
                info = client.call("conversations.info", channel=chat)["channel"]
                if info.get("is_member") is False:
                    totals["gone"] += 1
                    continue
            totals += read_chat(run, chat, mine, info)
            totals["read"] += 1
        except BROKEN as error:
            if stops_the_run(error):
                raise
            # With no file, its messages would be missed under a good marker.
            if not on_a_list and mine and getattr(error, "reason", "") in GONE:
                totals["gone"] += 1
                continue
            print(f"chat {chat} failed: {describe(error)}", file=sys.stderr)
            failed += 1
        finally:
            run.names.save()

    print(
        f"{'full' if full else 'light'} run, calls {paced.calls}, chats read {totals['read']}, "
        f"chats missing from client.counts {len(chats - set(counted))}, chats ignored {len(seen & ignored)}, "
        f"ignored ids that match nothing {len(ignored - seen)}, gone {totals['gone']}, lines added {totals['added']}, "
        f"changed {totals['changed']}, deleted {totals['deleted']}, not checked {totals['unchecked']}, "
        f"redacted {totals['redacted']}, chats failed {failed}"
    )
    if failed or not searched:
        return 1
    for marker in (MARKER, *([FULL_MARKER] if full else [])):
        (out / marker).touch()
        os.utime(out / marker, (now_s, now_s))
    return 0


def main(argv: list[str] | None = None, open_tab=WebTab, now: datetime | None = None, sleep=time.sleep, clock=time.monotonic) -> int:
    parser = argparse.ArgumentParser(description="Write a Slack workspace as bilbo conversation files.")
    parser.add_argument("out", help="the folder of the conversation files")
    parser.add_argument("--url", required=True, help="the workspace's https://<name>.slack.com/ address")
    parser.add_argument("--name", required=True, help="what the chats' names end with")
    parser.add_argument("--start", required=True, type=date.fromisoformat, help="messages sent before this day are left out")
    parser.add_argument("--time-zone", required=True, help="the zone of the times and months, such as Europe/Lisbon")
    parser.add_argument("--ignore", action="append", default=[], help="the id of a chat that is not exported")
    parser.add_argument("--chrome", default=DEBUG_CHROME, help="the address of Chrome's debugger")
    parser.add_argument("--chrome-wait", type=float, default=CHROME_WAIT, help="the seconds to wait for Chrome")
    settings = parser.parse_args(argv)
    # A library's log could quote an answer.
    logging.disable()
    try:
        with lock(Path(settings.out)):
            tab = open_page(settings, open_tab, sleep, clock)
            try:
                return export(settings, tab, now or datetime.now(timezone.utc), sleep, clock)
            finally:
                try:
                    tab.close()
                except Exception:
                    print("the tab could not be closed", file=sys.stderr)
    except BaseException as error:
        print(f"export failed: {describe(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
