"""export.py against a fake tab of Slack's web client, with invented people and a fixed clock.

With SLACK_EXPORT_COMMAND set to the built command, that command also runs against a small fake of Chrome's debugger.
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import export  # noqa: E402
import slack_web  # noqa: E402

URL = "https://acme.enterprise.slack.com/"
ZONE = "America/Sao_Paulo"
# 12:00 in the zone.
NOW = datetime(2027, 3, 15, 15, 0, tzinfo=timezone.utc)
GENERAL, HELP, RANDOM = "C0GEN001", "C0HELP01", "C0RAND01"
DM, GROUP = "D0ANA001", "G0GRP001"
ANA, RUI, SAM = "U0ANA001", "U0RUI001", "U0SAM001"


def ts(days: float = 0, minutes: float = 60) -> str:
    """The ts of a message sent that long before NOW."""
    return f"{(NOW - timedelta(days=days, minutes=minutes)).timestamp():.6f}"


def said(at: str, text: str = "", user: str = ANA, root: str | None = None, **more) -> dict:
    message = {"type": "message", "ts": at, "user": user, "text": text or f"message {at}", **more}
    if root:
        message["thread_ts"] = root
    return message


class Slack:
    """The workspace: what each method answers, and every call made."""

    def __init__(self):
        self.workspace = "E0ACME01"
        self.users = {ANA: "Ana Inventada", RUI: "Rui Inventado", SAM: "Sam Sample"}
        self.chats: dict[str, dict] = {}
        self.calls: list[tuple[str, dict]] = []
        self.fault = lambda method, params: None
        self.page_size = 200

    def chat(self, cid: str, *messages: dict, kind: str = "channel", name: str = "", booted: bool = True, counted: bool = True,
             found: bool = False, **info) -> dict:
        info = {"id": cid, **info}
        if kind == "im":
            info |= {"is_im": True, "user": info.get("user", ANA)}
        else:
            info |= {"name": name or cid.lower(), "is_mpim": kind == "mpim"}
        self.chats[cid] = {"kind": kind, "info": info, "messages": list(messages), "booted": booted, "counted": counted, "found": found}
        return self.chats[cid]

    def post(self, cid: str, *messages: dict) -> None:
        self.chats[cid]["messages"] += messages

    def delete(self, cid: str, *stamps: str) -> None:
        chat = self.chats[cid]
        chat["messages"] = [message for message in chat["messages"] if message["ts"] not in stamps]

    def edit(self, cid: str, at: str, **more) -> None:
        next(message for message in self.chats[cid]["messages"] if message["ts"] == at).update(more)

    def asked(self, method: str) -> list[dict]:
        return [params for called, params in self.calls if called == method]

    def chats_asked(self) -> set[str]:
        return {params["channel"] for _, params in self.calls if "channel" in params}

    def answer(self, method: str, params: dict) -> dict:
        self.calls.append((method, params))
        faulty = self.fault(method, params)
        if faulty is not None:
            return faulty
        if method == "auth.test":
            grid = {"enterprise_id": self.workspace} if self.workspace else {}
            return {"ok": True, "user": "sam", "team_id": "T0ACME01", **grid}
        if method == "client.userBoot":
            booted = [chat for chat in self.chats.values() if chat["booted"]]
            return {"ok": True, "channels": [chat["info"] for chat in booted if chat["kind"] != "im"],
                    "ims": [chat["info"] for chat in booted if chat["kind"] == "im"]}
        if method == "client.counts":
            rows = {"channel": [], "mpim": [], "im": []}
            for cid, chat in self.chats.items():
                if chat["counted"]:
                    top = [message["ts"] for message in chat["messages"] if message.get("thread_ts", message["ts"]) == message["ts"]]
                    rows[chat["kind"]].append({"id": cid, "latest": chat.get("latest") or max(top, key=float, default="0000000000.000000")})
            return {"ok": True, "channels": rows["channel"], "mpims": rows["mpim"], "ims": rows["im"]}
        if method == "search.messages":
            found = [{"channel": {"id": cid}} for cid, chat in sorted(self.chats.items()) if chat["found"]]
            per, page = min(params["count"], self.page_size), params["page"]
            return {"ok": True, "messages": {"matches": found[(page - 1) * per:page * per],
                                             "paging": {"pages": max(1, -(-len(found) // per))}}}
        if method == "users.info":
            name = self.users.get(params["user"])
            return {"ok": True, "user": {"real_name": name}} if name else {"ok": False, "error": "user_not_found"}
        chat = self.chats.get(params["channel"])
        if chat is None:
            return {"ok": False, "error": "channel_not_found"}
        if method == "conversations.info":
            return {"ok": True, "channel": chat["info"]}
        messages = chat["messages"]
        replies = lambda root: [m for m in messages if m.get("thread_ts") == root and m["ts"] != root]
        within = lambda m: float(params.get("oldest", 0)) <= float(m["ts"]) <= float(params.get("latest", 1e12))

        def shown(message: dict) -> dict:
            under = replies(message["ts"])
            if not under:
                return dict(message)
            return {**message, "thread_ts": message["ts"], "reply_count": len(under),
                    "latest_reply": max((m["ts"] for m in under), key=float)}

        if method == "conversations.history":
            got = [shown(m) for m in messages
                   if within(m) and (m.get("thread_ts", m["ts"]) == m["ts"] or m.get("subtype") == "thread_broadcast")]
            got.sort(key=lambda m: -float(m["ts"]))
        else:
            root = [shown(m) for m in messages if m["ts"] == params["ts"]]
            got = root + [dict(m) for m in sorted(replies(params["ts"]), key=lambda m: float(m["ts"])) if within(m)]
            if not root and not replies(params["ts"]):
                return {"ok": False, "error": "thread_not_found"}
        per, start = min(params["limit"], self.page_size), int(params.get("cursor") or 0)
        answer = {"ok": True, "messages": got[start:start + per], "has_more": start + per < len(got)}
        if answer["has_more"]:
            answer["response_metadata"] = {"next_cursor": str(start + per)}
        return answer


class Tab:
    def __init__(self, slack: Slack):
        self.slack, self.closed = slack, False

    def api(self, method, params, url):
        if method not in slack_web.READS:
            raise AssertionError(f"{method} is not a read")
        if url != URL:
            return {"ok": False, "error": "no_session"}
        return self.slack.answer(method, params)

    def close(self):
        self.closed = True


class Clock:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.slack = Slack()

    def export(self, now: datetime = NOW, ignore=(), start: str = "2027-02-01", out: Path | None = None, open_tab=None) -> int:
        argv = [str(out or self.out), "--url", URL, "--name", "acme", "--start", start, "--time-zone", ZONE]
        for cid in ignore:
            argv += ["--ignore", cid]
        self.tabs, self.opened, self.clock = [], [], Clock()

        def tab(cdp, page, new_window):
            self.opened.append((cdp, page, new_window))
            self.tabs.append(Tab(self.slack))
            return self.tabs[-1]
        self.slack.calls = []
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = export.main(argv, open_tab=open_tab or tab, now=now, sleep=self.clock.sleep, clock=self.clock)
        self.stdout, self.stderr = stdout.getvalue(), stderr.getvalue()
        return code

    def path(self, cid: str = GENERAL, month: str = "2027-03") -> Path:
        return self.out / f"{cid}.{month}.bilbo-conversation.jsonl"

    def read(self, cid: str = GENERAL, month: str = "2027-03") -> list[dict]:
        return [json.loads(line) for line in self.path(cid, month).read_bytes().split(b"\n")[:-1]]

    def lines(self, cid: str = GENERAL, month: str = "2027-03") -> dict[str, dict]:
        return {line["id"]: line for line in self.read(cid, month)[1:]}

    def texts(self, cid: str = GENERAL, month: str = "2027-03") -> list[str | None]:
        return [line.get("text") for line in self.read(cid, month)[1:]]

    def deleted(self, cid: str = GENERAL, month: str = "2027-03") -> list[str]:
        return [at for at, line in self.lines(cid, month).items() if line.get("deleted")]

    def names(self) -> list[str]:
        return sorted(path.name for path in self.out.iterdir() if not path.name.startswith("."))

    def snapshot(self) -> dict:
        return {path.name: (path.read_bytes(), path.stat().st_mtime_ns)
                for path in self.out.iterdir() if path.name != ".names.json"}

    def age(self):
        """Puts the files, not the markers, in the past, so any rewrite shows in its time."""
        for name in self.names():
            os.utime(self.out / name, (1_000_000_000, 1_000_000_000))

    def marker(self) -> float | None:
        path = self.out / ".last-good-run"
        return path.stat().st_mtime if path.exists() else None


LATER = NOW + timedelta(hours=7)
TOMORROW = NOW + timedelta(hours=24)


class Files(Case):
    def test_the_bytes_of_a_file(self):
        root, reply = ts(minutes=65), ts(minutes=60)
        self.slack.chat(GENERAL, said(root, "the build is green"), said(reply, "thanks", RUI, root), name="general")
        self.assertEqual(self.export(), 0)
        at = datetime.fromtimestamp(float(root), timezone(timedelta(hours=-3))).replace(microsecond=0)
        self.assertEqual(
            self.path().read_text(),
            '{"bilbo_conversation":1,"source":"slack","id":"E0ACME01/C0GEN001","name":"#general (acme)","part":"2027-03"}\n'
            f'{{"id":"{root}","at":"{at.isoformat()}","from":"Ana Inventada","text":"the build is green"}}\n'
            f'{{"id":"{reply}","at":"{(at + timedelta(minutes=5)).isoformat()}","from":"Rui Inventado","text":"thanks",'
            f'"reply_to":"{root}"}}\n',
        )
        self.assertEqual(self.marker(), NOW.timestamp())

    def test_the_names_of_dms_and_group_dms(self):
        self.slack.chat(DM, said(ts()), kind="im", user=RUI)
        self.slack.chat(GROUP, said(ts()), kind="mpim", name="mpdm-ana--rui--sam-1")
        self.export()
        self.assertEqual(self.read(DM)[0]["name"], "Rui Inventado (acme)")
        self.assertEqual(self.read(GROUP)[0]["name"], "ana, rui (acme)")

    def test_a_new_month_takes_the_current_name_and_an_old_one_keeps_its_own(self):
        chat = self.slack.chat(GENERAL, said(ts(days=20)), name="general")
        self.export()
        chat["info"]["name"] = "announcements"
        self.slack.post(GENERAL, said(ts()))
        self.export(TOMORROW)
        self.assertEqual(self.read(month="2027-02")[0]["name"], "#general (acme)")
        self.assertEqual(self.read()[0]["name"], "#announcements (acme)")

    def test_a_new_line_goes_to_the_end_and_a_late_one_too(self):
        first, third, late = ts(minutes=300), ts(minutes=100), ts(minutes=200)
        self.slack.chat(GENERAL, said(third, "three"), said(first, "one"))
        self.export()
        self.slack.post(GENERAL, said(late, "two"))
        self.export(LATER)
        self.assertEqual(self.texts(), ["one", "three", "two"])

    def test_an_edit_changes_one_line_and_the_others_keep_their_bytes(self):
        a, b = ts(minutes=120), ts(minutes=100)
        self.slack.chat(GENERAL, said(a, "one"), said(b, "two"))
        self.export()
        spaced = self.path().read_text().replace('"text":"one"', '"text": "one"')
        self.path().write_text(spaced)
        self.slack.users[ANA] = "Ana Renamed"
        (self.out / ".names.json").unlink()
        self.slack.edit(GENERAL, b, text="two, fixed")
        self.export(LATER)
        self.assertEqual(self.path().read_text(), spaced.replace('"two"', '"two, fixed"'))
        self.assertIn("changed 1,", self.stdout)

    def test_a_second_run_with_no_change_rewrites_nothing(self):
        self.slack.chat(GENERAL, said(ts(), "senha: abc123"), said(ts(minutes=70)))
        self.export()
        self.age()
        before = {name: (self.out / name).stat().st_mtime_ns for name in self.names()}
        self.assertEqual(self.export(TOMORROW), 0)
        self.assertEqual({name: (self.out / name).stat().st_mtime_ns for name in self.names()}, before)
        self.assertIn("lines added 0, changed 0, deleted 0", self.stdout)

    def test_a_message_waits_until_it_is_20_minutes_old(self):
        young = ts(minutes=19)
        self.slack.chat(GENERAL, said(young, "young"))
        self.export()
        self.assertEqual(self.names(), [])
        self.export(NOW + timedelta(minutes=2))
        self.assertEqual(self.texts(), ["young"])

    def test_one_channel_id_in_two_workspaces_gives_two_ids(self):
        self.slack.chat(GENERAL, said(ts()))
        self.export()
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        self.slack.workspace = "E0BETA01"
        self.export(out=Path(other.name))
        there = json.loads((Path(other.name) / self.path().name).read_text().split("\n")[0])
        self.assertNotEqual(there["id"], self.read()[0]["id"])

    def test_a_workspace_with_no_grid_is_known_by_its_team_id(self):
        self.slack.workspace = None
        self.slack.chat(GENERAL, said(ts()))
        self.assertEqual(self.export(), 0, self.stderr)
        self.assertEqual(self.read()[0]["id"], f"T0ACME01/{GENERAL}")

    def test_the_files_of_another_workspace_stop_the_run(self):
        self.slack.chat(GENERAL, said(ts()))
        self.export()
        before = self.snapshot()
        self.slack.workspace = "E0BETA01"
        self.slack.post(GENERAL, said(ts(minutes=30)))
        self.assertEqual(self.export(TOMORROW), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual([method for method, _ in self.slack.calls], ["auth.test"])
        self.assertIn("other_workspace", self.stderr)

    def test_files_and_markers_are_0640_under_the_umask_of_the_unit(self):
        self.slack.chat(GENERAL, said(ts()))
        previous = os.umask(0o027)
        try:
            self.export()
        finally:
            os.umask(previous)
        written = [self.path(), *(self.out / name for name in (".names.json", ".lock", ".last-good-run", ".last-full-run"))]
        self.assertEqual([stat.S_IMODE(path.stat().st_mode) for path in written], [0o640] * 5)

    def test_a_second_run_in_a_folder_touches_nothing(self):
        self.slack.chat(GENERAL, said(ts()))
        stale = self.out / f".{self.path().name}.tmp"
        stale.write_text("half")
        with open(self.out / ".lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual(self.export(), 1)
        self.assertRegex(self.stderr, r"^export failed: Failure at export\.py line \d+, another_run\n$")
        self.assertEqual((self.opened, self.slack.calls), ([], []))
        self.assertTrue(stale.exists())
        self.assertEqual(self.export(), 0, self.stderr)

    def test_a_run_holds_its_folder_to_the_end(self):
        self.slack.chat(GENERAL, said(ts()))
        refused = []

        def second(method, params):
            with open(self.out / ".lock", "a") as other:
                # Even a shared lock is refused, so the run's own is exclusive.
                try:
                    fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    refused.append(method)
        self.slack.fault = second
        self.assertEqual(self.export(), 0, self.stderr)
        self.assertEqual(refused, [method for method, _ in self.slack.calls])

    def test_a_marker_from_a_clock_that_was_ahead_counts_as_missing(self):
        self.slack.chat(GENERAL, said(ts()))
        ahead = (NOW + timedelta(days=30)).timestamp()
        for name in (".last-good-run", ".last-full-run"):
            with self.subTest(name):
                self.export()
                os.utime(self.out / name, (ahead, ahead))
                self.assertEqual(self.export(LATER), 0, self.stderr)
                self.assertTrue(self.stdout.startswith("full run"), self.stdout)
                self.assertEqual(self.marker(), LATER.timestamp())

    def test_a_stale_temporary_file_is_removed(self):
        stale = self.out / f".{self.path().name}.tmp"
        stale.write_text("half")
        self.slack.chat(GENERAL, said(ts()))
        self.assertEqual(self.export(), 0)
        self.assertFalse(stale.exists())

    def test_a_name_is_asked_for_once(self):
        self.slack.chat(GENERAL, said(ts(minutes=80), "hi <@U0RUI001>"), said(ts(), "again <@U0RUI001>", RUI))
        self.export()
        self.assertEqual(sorted(params["user"] for params in self.slack.asked("users.info")), [ANA, RUI])
        self.slack.post(GENERAL, said(ts(minutes=30), "more", RUI))
        self.export(LATER)
        self.assertEqual(self.slack.asked("users.info"), [])
        (self.out / ".names.json").write_text("not json")
        self.export(TOMORROW)
        self.assertTrue(self.slack.asked("users.info"))


class Kinds(Case):
    def test_when_a_run_is_full_and_when_it_is_light(self):
        self.slack.chat(GENERAL, said(ts()))
        self.export()
        self.assertTrue(self.stdout.startswith("full run,"), self.stdout)
        self.export(LATER)
        self.assertTrue(self.stdout.startswith("light run,"), self.stdout)
        self.export(TOMORROW)
        self.assertTrue(self.stdout.startswith("full run,"), self.stdout)
        self.export(TOMORROW + timedelta(hours=1))
        (self.out / ".last-good-run").unlink()
        self.export(TOMORROW + timedelta(hours=2))
        self.assertTrue(self.stdout.startswith("full run,"), self.stdout)

    def test_the_windows_of_each_kind(self):
        self.slack.chat(GENERAL, said(ts()))
        self.export()
        full = self.slack.asked("conversations.history")[0]
        self.assertEqual((full["oldest"], full["latest"]), (ts(days=90, minutes=0), ts(minutes=20)))
        self.export(LATER)
        self.assertEqual(self.slack.asked("conversations.history")[0]["oldest"], f"{(NOW - timedelta(days=1)).timestamp():.6f}")

    def test_a_light_run_calls_nothing_for_a_chat_with_nothing_new(self):
        self.slack.chat(GENERAL, said(ts(days=5)))
        self.slack.chat(HELP, said(ts()))
        self.export()
        self.export(LATER)
        self.assertEqual(self.slack.chats_asked(), {HELP})

    def test_a_full_run_reads_every_chat_whatever_latest_says(self):
        chat = self.slack.chat(GENERAL)
        self.slack.chat(HELP, said(ts()))
        self.export()
        chat["latest"] = ts(days=200)
        self.slack.post(GENERAL, said(ts(minutes=30), "hidden from counts"))
        self.export(LATER)
        self.assertEqual(self.names(), [self.path(HELP).name])
        self.export(TOMORROW)
        self.assertEqual(self.texts(), ["hidden from counts"])

    def test_a_light_run_reads_a_chat_whose_newest_line_is_recent(self):
        last = ts(minutes=30)
        self.slack.chat(GENERAL, said(ts(days=5), "old"), said(last, "gone soon"))
        self.export()
        self.assertEqual(self.export(LATER), 0)
        self.slack.delete(GENERAL, last)
        # The newest message is gone, so the last time Slack counts falls back behind the window.
        self.export(LATER + timedelta(hours=1))
        self.assertEqual(self.deleted(), [last])

    def test_counts_is_asked_for_the_whole_organisation(self):
        self.slack.chat(GENERAL, said(ts()))
        self.export()
        self.assertEqual(self.slack.asked("client.counts"),
                         [{"thread_counts_by_channel": "true", "org_wide_aware": "true", "include_file_channels": "true"}])

    def test_a_group_dm_that_counts_leaves_out_is_read(self):
        self.slack.chat(GROUP, said(ts(days=5)), kind="mpim", name="mpdm-ana--sam-1", counted=False)
        self.export()
        self.slack.post(GROUP, said(ts(minutes=10), "new"))
        self.export(LATER)
        self.assertEqual(self.texts(GROUP)[-1], "new")
        self.assertIn("chats missing from client.counts 1,", self.stdout)

    def test_a_chat_only_counts_shows_gets_one_info_for_its_name(self):
        self.slack.chat(DM, said(ts()), kind="im", booted=False)
        self.export()
        self.assertEqual(self.read(DM)[0]["name"], "Ana Inventada (acme)")
        self.assertEqual(len(self.slack.asked("conversations.info")), 1)

    def test_a_channel_new_since_the_last_run_is_exported(self):
        self.slack.chat(GENERAL, said(ts()))
        self.export()
        self.slack.chat(HELP, said(ts(minutes=30), "joined"))
        self.export(LATER)
        self.assertEqual(self.texts(HELP), ["joined"])

    def test_after_a_long_gap_nothing_between_is_lost(self):
        root = ts(days=40)
        self.slack.chat(GENERAL, said(root, "root"), said(ts(days=39), "reply", root=root))
        self.export(NOW - timedelta(days=30), start="2027-01-01")
        self.slack.post(GENERAL, said(ts(days=28), "in the gap", root=root), said(ts(days=29), "also"))
        self.assertEqual(self.export(start="2027-01-01"), 0)
        self.assertIn("in the gap", self.texts(month="2027-02"))
        self.assertIn("also", self.texts(month="2027-02"))

    def test_a_gap_of_more_than_14_days_grows_the_thread_window(self):
        root = ts(days=45)
        self.slack.chat(GENERAL, said(root, "before the start"))
        self.export(NOW - timedelta(days=30))
        self.slack.post(GENERAL, said(ts(days=28), "in the gap", root=root))
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.texts(month="2027-01"), ["in the gap"])

    def test_a_gap_of_more_than_90_days_grows_the_history_window(self):
        self.slack.chat(GENERAL, said(ts(days=150), "first"))
        self.export(NOW - timedelta(days=120), start="2026-01-01")
        self.slack.post(GENERAL, said(ts(days=100), "in the gap"))
        self.export(start="2026-01-01")
        texts = [text for name in self.names() for text in self.texts(GENERAL, name.split(".")[1])]
        self.assertEqual(sorted(texts), ["first", "in the gap"])


class Threads(Case):
    def test_a_reply_goes_into_the_month_of_its_thread(self):
        root = ts(days=20)
        self.slack.chat(GENERAL, said(root, "root"), said(ts(), "march reply", root=root))
        self.export()
        self.assertEqual(self.texts(month="2027-02"), ["root", "march reply"])
        self.assertEqual(self.names(), [self.path(month="2027-02").name])

    def test_a_reply_also_sent_to_the_channel_stands_once(self):
        root, both = ts(minutes=90), ts()
        self.slack.chat(GENERAL, said(root, "root"), said(both, "to all", root=root, subtype="thread_broadcast"))
        self.export()
        lines = self.read()[1:]
        self.assertEqual([(line["id"], line.get("reply_to")) for line in lines], [(root, None), (both, root)])

    def test_a_broadcast_leads_to_a_thread_the_history_window_does_not_reach(self):
        root, both = ts(days=100), ts(minutes=-60)
        self.slack.chat(GENERAL, said(root, "ancient"))
        self.export(start="2026-12-31")
        self.slack.post(GENERAL, said(both, "to all", root=root, subtype="thread_broadcast"),
                        said(ts(minutes=-70), "under it", root=root))
        self.export(TOMORROW, start="2026-12-31")
        self.assertEqual(self.texts(month="2026-12"), ["to all", "under it"])

    def test_a_thread_older_than_the_start_gives_only_its_new_replies(self):
        root = ts(days=50)
        self.slack.chat(GENERAL, said(root, "before"), said(ts(days=45), "also before", root=root), said(ts(), "new", root=root))
        self.export(start="2027-03-01")
        lines = self.read(month="2027-01")[1:]
        self.assertEqual([(line["text"], line["reply_to"]) for line in lines], [("new", root)])
        self.assertEqual(self.names(), [self.path(month="2027-01").name])

    def test_a_late_reply_to_an_old_thread_is_read_within_a_day(self):
        root = ts(days=60)
        self.slack.chat(GENERAL, said(root, "root"), said(ts(days=59), "early", root=root))
        self.export(start="2027-01-01")
        self.slack.post(GENERAL, said(ts(minutes=-60), "late", root=root))
        self.export(LATER, start="2027-01-01")
        self.assertEqual(self.slack.asked("conversations.replies"), [])
        self.export(TOMORROW, start="2027-01-01")
        self.assertEqual(self.texts(month="2027-01"), ["root", "early", "late"])

    def test_an_edit_of_a_reply_is_taken_while_its_thread_is_under_14_days_quiet(self):
        root, reply = ts(days=30), ts(days=12)
        self.slack.chat(GENERAL, said(root, "root"), said(reply, "typo", root=root))
        self.export()
        self.slack.edit(GENERAL, reply, text="fixed")
        self.export(TOMORROW)
        self.assertEqual(self.texts(month="2027-02"), ["root", "fixed"])

    def test_a_thread_whose_last_reply_slack_does_not_date_is_read(self):
        root = ts(days=50)
        self.slack.chat(GENERAL, said(root, "before"), said(ts(), "new", root=root))
        self.slack.fault = lambda method, params: (
            {"ok": True, "messages": [{**said(root, "before"), "thread_ts": root, "reply_count": 1}], "has_more": False}
            if method == "conversations.history" else None
        )
        self.export(start="2027-03-01")
        self.assertEqual(self.texts(month="2027-01"), ["new"])

    def test_a_quiet_old_thread_is_not_read_again(self):
        root = ts(days=30)
        self.slack.chat(GENERAL, said(root), said(ts(days=29), root=root))
        self.export(start="2027-01-01")
        self.export(TOMORROW, start="2027-01-01")
        self.assertEqual(self.slack.asked("conversations.replies"), [])

    def test_a_thread_whose_replies_the_files_do_not_all_hold_is_read(self):
        root = ts(days=30)
        self.slack.chat(GENERAL, said(root, "root"))
        self.export(start="2027-01-01")
        self.slack.post(GENERAL, said(ts(days=29), "missed", root=root))
        self.export(TOMORROW, start="2027-01-01")
        self.assertEqual(self.texts(month="2027-02"), ["root", "missed"])

    def test_the_replies_of_a_thread_may_take_pages(self):
        root = ts(minutes=100)
        self.slack.chat(GENERAL, said(root, "0"), *(said(ts(minutes=90 - n), str(n), root=root) for n in range(1, 6)))
        self.slack.page_size = 2
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.texts(), ["0", "1", "2", "3", "4", "5"])


class Deletions(Case):
    def setUp(self):
        super().setUp()
        self.a, self.b, self.c = ts(minutes=130), ts(minutes=120), ts(minutes=110)
        self.slack.chat(GENERAL, said(self.a, "a"), said(self.b, "b"), said(self.c, "c"))

    def test_a_deleted_message_leaves_its_line_without_the_text(self):
        self.export()
        before = self.path().read_text().split("\n")
        self.slack.delete(GENERAL, self.b)
        self.assertEqual(self.export(LATER), 0)
        after = self.path().read_text().split("\n")
        self.assertEqual(after[:2] + after[3:], before[:2] + before[3:])
        kept = json.loads(before[2])
        self.assertEqual(json.loads(after[2]), {"id": self.b, "at": kept["at"], "from": "Ana Inventada", "deleted": True})
        self.assertIn("deleted 1,", self.stdout)

    def test_a_deleted_line_never_comes_back(self):
        self.export()
        message = self.slack.chats[GENERAL]["messages"][1]
        self.slack.delete(GENERAL, self.b)
        self.export(LATER)
        self.slack.post(GENERAL, message)
        self.export(TOMORROW)
        self.assertEqual(self.texts(), ["a", None, "c"])

    def test_a_tombstone_is_a_deletion(self):
        self.export()
        self.slack.edit(GENERAL, self.b, subtype="tombstone", text="This message was deleted.")
        self.export(LATER)
        self.assertEqual(self.deleted(), [self.b])

    def test_a_second_look_that_finds_the_message_keeps_it(self):
        self.export()

        def gap(method, params):
            if method == "conversations.history" and params["oldest"] != self.b:
                rest = [said(self.a, "a"), said(self.c, "c")]
                return {"ok": True, "messages": rest, "has_more": False}
        self.slack.fault = gap
        self.assertEqual(self.export(LATER), 0)
        self.assertEqual(self.texts(), ["a", "b", "c"])
        second = self.slack.asked("conversations.history")[1]
        self.assertEqual((second["oldest"], second["latest"], second["inclusive"]), (self.b, self.b, "true"))

    def test_an_answer_that_stops_short_deletes_nothing(self):
        self.export()
        self.slack.delete(GENERAL, self.b)
        first = {"ok": True, "messages": [said(self.c, "c")], "has_more": True, "response_metadata": {"next_cursor": "1"}}
        for name, second in (
            ("page 2 fails", {"ok": False, "error": "internal_error"}),
            ("page 2 has no messages", {"ok": True, "has_more": False}),
            ("no cursor", {"ok": True, "messages": [], "has_more": True, "response_metadata": {"next_cursor": ""}}),
            ("no metadata", {"ok": True, "messages": [], "has_more": True}),
            ("no has_more", {"ok": True, "messages": []}),
            ("the same cursor", first),
        ):
            with self.subTest(name):
                before = self.snapshot()
                self.slack.fault = lambda method, params: (
                    (second if params.get("cursor") else first) if method == "conversations.history" else None
                )
                self.assertEqual(self.export(TOMORROW), 1)
                self.assertEqual(self.snapshot(), before)
                self.assertIn(f"chat {GENERAL} failed", self.stderr)

    def test_a_second_look_that_fails_deletes_nothing(self):
        self.export()
        self.slack.delete(GENERAL, self.b)
        self.slack.post(GENERAL, said(ts(minutes=30), "new"))
        before = self.snapshot()
        self.slack.fault = lambda method, params: (
            {"ok": False, "error": "internal_error"}
            if method == "conversations.history" and params["oldest"] == self.b else None
        )
        self.assertEqual(self.export(LATER), 1)
        self.assertEqual(self.snapshot(), before)

    def nothing(self, cid: str):
        """Every history of the chat comes back empty, a look for one message too."""
        return lambda method, params: (
            {"ok": True, "messages": [], "has_more": False}
            if method == "conversations.history" and params["channel"] == cid else None
        )

    def test_an_empty_history_for_lines_the_files_hold_fails_the_chat(self):
        self.export()
        before = self.snapshot()
        self.slack.fault = self.nothing(GENERAL)
        self.assertEqual(self.export(LATER), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("empty_answer", self.stderr)

    def test_the_lines_of_any_age_count_against_an_empty_history(self):
        old = [said(ts(days=20, minutes=100 - n)) for n in range(20)]
        self.slack.chat(HELP, *old, said(ts(minutes=50)), said(ts(minutes=40)))
        self.export()
        before = self.snapshot()
        self.slack.fault = self.nothing(HELP)
        self.assertEqual(self.export(TOMORROW), 1)
        self.assertEqual(self.snapshot(), before)

    def test_two_lines_an_empty_answer_lacks_are_asked_for_and_kept(self):
        self.slack.delete(GENERAL, self.c)
        self.export()
        self.slack.fault = lambda method, params: (
            {"ok": True, "messages": [], "has_more": False}
            if method == "conversations.history" and params["oldest"] != params["latest"] else None
        )
        self.assertEqual(self.export(LATER), 0, self.stderr)
        self.assertEqual(self.texts(), ["a", "b"])

    def test_a_dm_whose_only_three_messages_are_deleted_fails_until_a_new_one(self):
        stamps = [ts(minutes=100 - n) for n in range(3)]
        self.slack.chat(DM, *(said(at) for at in stamps), kind="im")
        self.export()
        self.slack.delete(DM, *stamps)
        before = self.snapshot()
        self.assertEqual(self.export(LATER), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn(f"chat {DM} failed: ", self.stderr)
        self.slack.post(DM, said(ts(minutes=30), "new"))
        self.assertEqual(self.export(TOMORROW), 0, self.stderr)
        self.assertEqual(self.deleted(DM), stamps)
        self.assertEqual(self.texts(DM)[-1], "new")

    def test_deleting_the_files_ends_the_failure_of_an_emptied_chat(self):
        self.export()
        self.slack.delete(GENERAL, self.a, self.b, self.c)
        self.assertEqual(self.export(LATER), 1)
        self.path().unlink()
        self.assertEqual(self.export(LATER), 0, self.stderr)

    def test_a_deleted_thread_of_a_message_and_two_replies(self):
        stamps = [ts(minutes=100), ts(minutes=50), ts(minutes=40)]
        root = stamps[0]
        self.slack.post(GENERAL, said(root, "root"), *(said(at, "reply", root=root) for at in stamps[1:]))
        self.export()
        self.slack.delete(GENERAL, *stamps)
        self.slack.post(GENERAL, said(ts(minutes=30), "new"))
        self.assertEqual(self.export(TOMORROW), 0, self.stderr)
        self.assertEqual(self.deleted(), stamps)
        self.assertEqual(self.texts()[-1], "new")

    def test_an_empty_thread_whose_first_message_is_still_shown_fails_the_chat(self):
        root = ts(minutes=100)
        self.slack.post(GENERAL, said(root, "root"), *(said(ts(minutes=50 - n), "reply", root=root) for n in range(2)))
        self.export()
        before = self.snapshot()
        self.slack.fault = lambda method, params: (
            {"ok": False, "error": "thread_not_found"} if method == "conversations.replies" else None
        )
        self.assertEqual(self.export(TOMORROW), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("empty_answer", self.stderr)

    def test_an_empty_thread_older_than_the_window_that_a_broadcast_leads_to_fails_the_chat(self):
        root = ts(days=3)
        self.slack.chat(GENERAL, said(root, "root"), *(said(ts(days=3, minutes=50 - n), "reply", root=root) for n in range(2)))
        self.export()
        before = self.snapshot()
        # The message of its own makes the light run read the chat.
        self.slack.post(GENERAL, said(ts(minutes=-50), "new"),
                        said(ts(minutes=-60), "to all", root=root, subtype="thread_broadcast"))
        self.slack.fault = lambda method, params: (
            {"ok": True, "messages": [], "has_more": False} if method == "conversations.replies" else None
        )
        self.assertEqual(self.export(LATER), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("empty_answer", self.stderr)

    def test_a_message_that_another_answer_shows_is_not_deleted(self):
        root, reply, sent = ts(minutes=100), ts(minutes=50), ts(minutes=40)
        self.slack.post(GENERAL, said(root, "root"), said(reply, "reply", root=root),
                        said(sent, "to all", root=root, subtype="thread_broadcast"))
        self.export()
        # The thread leaves out the reply that the history shows.
        self.slack.fault = lambda method, params: (
            {"ok": True, "has_more": False, "messages": [said(root, "root"), said(reply, "reply", root=root)]}
            if method == "conversations.replies" else None
        )
        self.assertEqual(self.export(TOMORROW), 0, self.stderr)
        self.assertEqual(self.deleted(), [])
        # No second look: one would spend the run's budget on a message already seen.
        self.assertEqual([params for params in self.slack.asked("conversations.replies") if "oldest" in params], [])

    def test_a_first_message_that_the_second_look_for_a_reply_shows_is_kept(self):
        root, reply, gone = ts(minutes=100), ts(minutes=50), ts(minutes=40)
        self.slack.post(GENERAL, said(root, "root"), said(reply, "reply", root=root), said(gone, "gone", root=root))
        self.export()
        self.slack.delete(GENERAL, gone)

        def partial(method, params):
            if method == "conversations.history":
                return {"ok": True, "has_more": False, "messages": [said(self.a, "a"), said(self.b, "b"), said(self.c, "c")]}
            if method == "conversations.replies" and "oldest" not in params:
                return {"ok": True, "has_more": False, "messages": [said(reply, "reply", root=root)]}
        self.slack.fault = partial
        self.assertEqual(self.export(TOMORROW), 0, self.stderr)
        self.assertEqual(self.deleted(), [gone])
        self.assertEqual([params["oldest"] for _, params in self.slack.calls
                          if "oldest" in params and params["oldest"] == params.get("latest")], [gone])

    def test_a_thread_answer_of_the_first_message_alone_fails_the_chat(self):
        root = ts(minutes=100)
        self.slack.post(GENERAL, said(root, "root"), said(ts(minutes=60), "one", root=root), said(ts(minutes=50), "two", root=root),
                        said(ts(minutes=40), "three", root=root, subtype="thread_broadcast"))
        self.export()
        before = self.snapshot()
        self.slack.fault = lambda method, params: (
            {"ok": True, "has_more": False, "messages": [said(root, "root", reply_count=3)]}
            if method == "conversations.replies" else None
        )
        self.assertEqual(self.export(TOMORROW), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("empty_answer", self.stderr)

    def test_two_of_two_lines_can_be_gone(self):
        self.slack.delete(GENERAL, self.c)
        self.export()
        self.slack.delete(GENERAL, self.a, self.b)
        self.assertEqual(self.export(LATER), 0)
        self.assertEqual(self.deleted(), [self.a, self.b])

    def test_only_20_second_looks_a_run(self):
        many = [said(ts(minutes=600 - n), str(n)) for n in range(25)]
        self.slack.post(GENERAL, *many)
        self.export()
        self.slack.delete(GENERAL, *(message["ts"] for message in many[:21]))
        self.assertEqual(self.export(LATER), 0)
        self.assertEqual(self.deleted(), [message["ts"] for message in many[1:21]])
        self.assertIn("deleted 20, not checked 1,", self.stdout)
        self.export(TOMORROW)
        self.assertEqual(len(self.deleted()), 21)

    def test_only_lines_of_the_last_14_days_are_judged(self):
        old, recent = ts(days=15), ts(days=12)
        self.slack.post(GENERAL, said(old, "old"), said(recent, "recent"))
        self.export()
        self.slack.delete(GENERAL, old, recent)
        self.assertEqual(self.export(TOMORROW), 0)
        self.assertEqual(self.deleted(), [recent])
        self.assertEqual(self.texts(month="2027-02"), ["old"])

    def test_a_thread_that_was_not_read_is_not_judged(self):
        root, gone, last = ts(days=5), ts(minutes=50), ts(minutes=40)
        self.slack.post(GENERAL, said(root, "root"), said(gone, "gone", root=root), said(last, "stays", root=root))
        self.export()
        self.slack.delete(GENERAL, gone)
        # The light run's history does not reach the root.
        self.assertEqual(self.export(LATER), 0)
        self.assertEqual(self.slack.asked("conversations.replies"), [])
        self.assertEqual(self.deleted(), [])
        self.export(TOMORROW)
        self.assertEqual(self.deleted(), [gone])
        self.assertTrue(all(params["channel"] == GENERAL for params in self.slack.asked("conversations.replies")))

    def test_a_history_never_answers_for_a_reply(self):
        root = ts(days=5)
        self.slack.post(GENERAL, said(root, "root"), *(said(ts(minutes=50 - n), f"reply {n}", root=root) for n in range(3)))
        self.export()
        self.assertEqual(self.export(LATER), 0, self.stderr)
        self.assertEqual(self.slack.asked("conversations.replies"), [])
        self.assertEqual(self.deleted(), [])

    def test_a_light_run_doubts_only_lines_inside_its_window(self):
        self.slack.post(GENERAL, said(ts(days=5), "older"), said(ts(days=4), "older"), said(ts(days=3), "older"))
        self.export()
        self.assertEqual(self.export(LATER), 0, self.stderr)
        self.assertEqual(len(self.slack.asked("conversations.history")), 1)

    def test_a_deleted_reply_of_a_thread_older_than_the_start(self):
        root, gone = ts(days=40), ts(days=3)
        self.slack.post(GENERAL, said(root, "before"), said(ts(days=5), "kept", root=root), said(gone, "gone", root=root))
        self.export(start="2027-03-01")
        self.slack.delete(GENERAL, gone)
        self.export(TOMORROW, start="2027-03-01")
        self.assertEqual(self.deleted(month="2027-02"), [gone])

    def test_the_newest_reply_gone_leads_to_a_thread_nothing_else_does(self):
        root, gone = ts(days=40), ts(days=3)
        self.slack.post(GENERAL, said(root, "before"), said(ts(days=20), "kept", root=root), said(gone, "gone", root=root))
        self.export(start="2027-02-20")
        self.slack.delete(GENERAL, gone)
        self.export(TOMORROW, start="2027-02-20")
        self.assertEqual(self.deleted(month="2027-02"), [gone])

    def test_a_reply_is_looked_at_again_in_its_thread(self):
        root, gone = ts(minutes=100), ts(minutes=40)
        self.slack.post(GENERAL, said(root, "root"), said(gone, "gone", root=root, subtype="thread_broadcast"))
        self.export()
        self.slack.delete(GENERAL, gone)
        self.export(LATER)
        self.assertEqual(self.deleted(), [gone])
        self.assertEqual([params.get("oldest") for params in self.slack.asked("conversations.replies")], [None, gone])
        self.assertNotIn(gone, [params["oldest"] for params in self.slack.asked("conversations.history")])

    def test_a_thread_deleted_with_its_first_message(self):
        root, reply = ts(minutes=100), ts(minutes=40)
        self.slack.post(GENERAL, said(root, "root"), said(reply, "reply", root=root))
        self.export()
        self.slack.delete(GENERAL, root, reply)
        self.assertEqual(self.export(TOMORROW), 0)
        self.assertEqual(self.deleted(), [root, reply])


class Ignored(Case):
    def setUp(self):
        super().setUp()
        root = ts(minutes=90)
        self.slack.chat(GENERAL, said(ts()), name="general")
        self.slack.chat(RANDOM, said(root, "noise"), said(ts(), "noise under", root=root), name="random-noise")

    def test_an_ignored_channel_is_never_named(self):
        self.slack.chats[RANDOM]["found"] = True
        self.assertEqual(self.export(ignore=[RANDOM]), 0)
        self.slack.post(RANDOM, said(ts(minutes=30)))
        for now in (NOW, LATER, TOMORROW):
            self.export(now, ignore=[RANDOM])
            self.assertNotIn(RANDOM, json.dumps(self.slack.calls))
        self.assertEqual(self.names(), [self.path().name])
        self.assertIn("chats ignored 1, ignored ids that match nothing 0,", self.stdout)

    def test_an_ignored_group_dm_that_counts_leaves_out_is_not_called(self):
        self.slack.chat(GROUP, said(ts()), kind="mpim", name="mpdm-ana--sam-1", counted=False)
        self.export(ignore=[GROUP])
        self.assertNotIn(GROUP, json.dumps(self.slack.calls))
        self.export(LATER, ignore=[GROUP])
        self.assertNotIn(GROUP, json.dumps(self.slack.calls))
        self.assertFalse(self.path(GROUP).exists())

    def test_a_chat_that_goes_on_the_list_keeps_its_files(self):
        self.export()
        self.path(RANDOM).write_bytes(self.path(RANDOM).read_bytes() + b"not json\n")
        stray = self.out / f"{RANDOM}.2027-01.bilbo-conversation.jsonl"
        stray.write_bytes(self.path(RANDOM).read_bytes().replace(b"E0ACME01", b"E0BETA01"))
        before = (self.path(RANDOM).read_bytes(), self.path(RANDOM).stat().st_mtime_ns, stray.read_bytes())
        self.slack.delete(RANDOM, *(message["ts"] for message in self.slack.chats[RANDOM]["messages"]))
        self.assertEqual(self.export(TOMORROW, ignore=[RANDOM]), 0)
        self.assertEqual((self.path(RANDOM).read_bytes(), self.path(RANDOM).stat().st_mtime_ns, stray.read_bytes()), before)
        self.assertNotIn(RANDOM, json.dumps(self.slack.calls))
        self.assertEqual(self.marker(), TOMORROW.timestamp())

    def test_an_id_that_matches_no_chat_is_counted_and_not_printed(self):
        self.assertEqual(self.export(ignore=["C0LEFT01"]), 0)
        self.assertIn("chats ignored 0, ignored ids that match nothing 1,", self.stdout)
        self.assertNotIn("C0LEFT01", self.stdout + self.stderr)
        self.assertIsNotNone(self.marker())

    def test_a_chat_only_its_files_or_the_search_show_is_a_match(self):
        self.export()
        del self.slack.chats[RANDOM]
        self.slack.chat(DM, said(ts()), kind="im", booted=False, counted=False, found=True)
        self.assertEqual(self.export(TOMORROW, ignore=[RANDOM, DM]), 0)
        self.assertIn("chats ignored 2, ignored ids that match nothing 0,", self.stdout)
        self.assertNotIn(DM, json.dumps(self.slack.calls))

    def test_a_mention_of_an_ignored_channel_does_not_name_it(self):
        self.slack.post(GENERAL, said(ts(minutes=30), "see <#C0RAND01|secretplans> and <#C0OTHER1|design>"))
        self.export(ignore=[RANDOM])
        self.assertIn("see #channel and #design", self.texts())

    def test_a_mention_of_an_ignored_channel_asks_nothing_about_it(self):
        self.slack.post(GENERAL, said(ts(minutes=30), "see <#C0RAND01> and <#C0GEN001|>"))
        self.export(ignore=[RANDOM])
        self.assertIn("see #channel and #general", self.texts())
        self.assertNotIn(RANDOM, json.dumps(self.slack.calls))


class Unlisted(Case):
    def test_search_finds_a_chat_that_neither_list_shows(self):
        self.slack.chat(GENERAL, said(ts()))
        self.slack.chat(DM, said(ts(minutes=30), "psst"), kind="im", booted=False, counted=False, found=True)
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.texts(DM), ["psst"])
        self.assertEqual([params["query"] for params in self.slack.asked("search.messages")],
                         ["to:me after:2027-02-13", "from:me after:2027-02-13"])
        self.slack.post(DM, said(ts(minutes=25), "again"))
        self.export(LATER)
        self.assertEqual(self.texts(DM), ["psst", "again"])
        self.assertEqual([params["query"] for params in self.slack.asked("search.messages")],
                         ["to:me after:2027-03-14", "from:me after:2027-03-14"])

    def test_the_search_goes_back_to_the_day_before_the_start_on_the_first_run(self):
        self.export(start="2027-03-10")
        self.slack.chat(GENERAL, said(ts()))
        self.export(start="2027-03-10")
        self.assertEqual(self.slack.asked("search.messages")[0]["query"], "to:me after:2027-03-09")

    def test_the_search_takes_all_its_pages(self):
        for number in range(3):
            self.slack.chat(f"D0ANA00{number}", said(ts()), kind="im", booted=False, counted=False, found=True)
        self.slack.chat(GENERAL, said(ts()))
        self.slack.page_size = 2
        self.export()
        self.assertEqual(len(self.names()), 4)

    def test_a_channel_the_account_is_not_in_is_left_out(self):
        self.slack.chat(GENERAL, said(ts()))
        self.slack.chat(HELP, said(ts()), booted=False, counted=False, found=True, is_member=False)
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.names(), [self.path().name])
        self.assertEqual(self.slack.chats_asked(), {GENERAL, HELP})
        self.assertEqual([method for method, params in self.slack.calls if params.get("channel") == HELP], ["conversations.info"])

    def test_a_chat_with_files_that_no_list_shows_stays_in_the_full_run(self):
        self.slack.chat(GENERAL, said(ts()))
        chat = self.slack.chat(DM, said(ts(days=5), "first"), kind="im")
        self.export()
        chat.update(booted=False, counted=False)
        self.slack.post(DM, said(ts(minutes=-60), "second"))
        self.export(TOMORROW)
        self.assertEqual(self.texts(DM), ["first", "second"])

    def test_one_that_no_longer_answers_is_counted_not_failed(self):
        self.slack.chat(GENERAL, said(ts()))
        self.slack.chat(DM, said(ts()), kind="im")
        self.export()
        before = self.path(DM).read_bytes()
        del self.slack.chats[DM]
        for error in ("channel_not_found", "not_in_channel"):
            with self.subTest(error):
                self.slack.fault = lambda method, params: (
                    {"ok": False, "error": error} if params.get("channel") == DM else None
                )
                (self.out / ".last-full-run").unlink()
                self.assertEqual(self.export(TOMORROW), 0)
                self.assertIn("gone 1,", self.stdout)
                self.assertEqual(self.path(DM).read_bytes(), before)
                self.assertEqual(self.marker(), TOMORROW.timestamp())

    def test_a_dm_only_the_search_shows_that_does_not_answer_fails(self):
        self.slack.chat(GENERAL, said(ts()))
        self.slack.chat(DM, said(ts()), kind="im", booted=False, counted=False, found=True)
        self.slack.fault = lambda method, params: (
            {"ok": False, "error": "channel_not_found"} if params.get("channel") == DM else None
        )
        self.assertEqual(self.export(), 1)
        self.assertIsNone(self.marker())
        self.assertIn(f"chat {DM} failed: ", self.stderr)

    def test_a_listed_chat_that_does_not_answer_fails(self):
        self.slack.chat(GENERAL, said(ts()))
        self.slack.fault = lambda method, params: (
            {"ok": False, "error": "channel_not_found"} if method == "conversations.history" else None
        )
        self.assertEqual(self.export(), 1)
        self.assertIsNone(self.marker())


class Failures(Case):
    def setUp(self):
        super().setUp()
        self.slack.chat(GENERAL, said(ts()))
        self.slack.chat(HELP, said(ts()))

    def failing(self, method: str, answer: dict, channel: str | None = None):
        self.slack.fault = lambda called, params: (
            answer if called == method and (channel is None or params.get("channel") == channel) else None
        )

    def test_a_run_that_stops_moves_no_marker_and_changes_no_file(self):
        self.export()
        self.slack.post(GENERAL, said(ts(minutes=30), "new"))
        before = self.snapshot()
        for method, answer, shown in (
            ("auth.test", {"ok": False, "error": "invalid_auth"}, "SignedOut at export.py"),
            ("client.counts", {"ok": False, "error": "token_revoked"}, ", token_revoked"),
            ("client.userBoot", {"ok": False, "error": "ratelimited"}, ", ratelimited"),
            ("client.counts", {"ok": True, "channels": [], "ims": []}, "KeyError at export.py"),
            ("client.userBoot", {"ok": True, "channels": []}, "KeyError at export.py"),
            ("conversations.history", {"ok": False, "error": "invalid_auth"}, ", invalid_auth"),
            ("conversations.history", {"ok": False, "error": "ratelimited"}, ", ratelimited"),
            ("search.messages", {"ok": False, "error": "account_inactive"}, ", account_inactive"),
        ):
            with self.subTest(method=method, answer=answer):
                self.failing(method, answer)
                self.assertEqual(self.export(TOMORROW), 1)
                self.assertEqual(self.snapshot(), before)
                self.assertTrue(self.stderr.startswith("export failed: "), self.stderr)
                self.assertIn(shown, self.stderr)
                self.assertTrue(self.tabs[0].closed)

    def test_signed_out_is_asked_once(self):
        self.failing("auth.test", {"ok": False, "error": "invalid_auth"})
        self.assertEqual(self.export(), 1)
        self.assertEqual(len(self.slack.calls), 1)
        self.failing("conversations.history", {"ok": False, "error": "not_authed"})
        self.assertEqual(self.export(), 1)
        self.assertEqual(len(self.slack.asked("conversations.history")), 1)

    def test_no_chat_at_all_fails(self):
        self.slack.chats = {}
        self.assertEqual(self.export(), 1)
        self.assertIn("no_chats", self.stderr)
        self.assertIsNone(self.marker())

    def test_the_token_may_come_late_and_a_missing_one_fails(self):
        left = [3]

        def late(method, params):
            if method == "auth.test" and left[0]:
                left[0] -= 1
                return {"ok": False, "error": "no_session"}
        self.slack.fault = late
        self.assertEqual(self.export(), 0)
        self.failing("auth.test", {"ok": False, "error": "no_session"})
        self.assertEqual(self.export(), 1)
        self.assertIn("SignedOut at export.py", self.stderr)
        self.assertIn(", no_session", self.stderr)
        self.assertEqual(sum(self.clock.sleeps), 20)

    def test_chrome_is_waited_for(self):
        tries = []

        def late(cdp, page, new_window):
            tries.append(page)
            if len(tries) < 10:
                raise export.Unavailable("not yet")
            return Tab(self.slack)
        self.assertEqual(self.export(open_tab=late), 0)
        self.assertEqual(len(tries), 10)

    def test_chrome_down_fails_after_two_minutes(self):
        def down(cdp, page, new_window):
            raise export.Unavailable("Zefirina")
        self.assertEqual(self.export(open_tab=down), 1)
        self.assertEqual(sum(self.clock.sleeps), 120)
        self.assertRegex(self.stderr, r"^export failed: Unavailable at \w+\.py line \d+\n$")
        self.assertIsNone(self.marker())

    def test_the_tab_is_a_new_window_on_a_page_that_starts_no_client(self):
        self.export()
        self.assertEqual(self.opened, [("http://127.0.0.1:9222", "https://app.slack.com/robots.txt", True)])
        self.assertTrue(self.tabs[0].closed)

    def test_an_interrupt_closes_the_tab(self):
        def stop(method, params):
            if method == "conversations.history":
                raise KeyboardInterrupt
        self.slack.fault = stop
        self.assertEqual(self.export(), 1)
        self.assertTrue(self.tabs[0].closed)
        self.assertIn("KeyboardInterrupt", self.stderr)
        self.assertIsNone(self.marker())

    def test_one_chat_fails_and_the_others_are_written(self):
        self.export()
        self.slack.post(GENERAL, said(ts(minutes=30), "new"))
        self.slack.post(HELP, said(ts(minutes=30), "new"))
        before = self.path().read_bytes()
        marker, full = self.marker(), (self.out / ".last-full-run").stat().st_mtime
        for answer, shown in (({"ok": False, "error": "internal_error"}, ", internal_error"),
                              ({"ok": True, "has_more": False}, "KeyError at export.py")):
            with self.subTest(shown):
                self.failing("conversations.history", answer, GENERAL)
                self.assertEqual(self.export(TOMORROW), 1)
                self.assertEqual(self.path().read_bytes(), before)
                self.assertIn("new", self.texts(HELP))
                self.assertIn(f"chat {GENERAL} failed: ", self.stderr)
                self.assertIn(shown, self.stderr)
                self.assertIn("chats failed 1", self.stdout)
                self.assertEqual((self.marker(), (self.out / ".last-full-run").stat().st_mtime), (marker, full))

    def test_a_message_without_text_or_anything_else_fails_its_chat(self):
        del self.slack.chats[GENERAL]["messages"][0]["text"]
        self.assertEqual(self.export(), 1)
        self.assertFalse(self.path().exists())
        self.assertTrue(self.path(HELP).exists())

    def test_a_failed_thread_leaves_the_whole_chat_as_it_was(self):
        root = self.slack.chats[GENERAL]["messages"][0]["ts"]
        self.export()
        self.slack.post(GENERAL, said(ts(minutes=30), "new"), said(ts(minutes=25), "under", root=root))
        before = self.path().read_bytes()
        self.failing("conversations.replies", {"ok": False, "error": "internal_error"})
        self.assertEqual(self.export(TOMORROW), 1)
        self.assertEqual(self.path().read_bytes(), before)

    def test_a_broken_file_skips_its_chat(self):
        self.export()
        header, line = self.path().read_bytes().split(b"\n")[:2]
        for broken in (b"", header, header + b"\nnot json\n", header + b'\n{"id":"1"}\n', header + b"\n" + line + b"\n" + line + b"\n",
                       header + b"\n" + line.replace(b'"id":"', b'"id":"x') + b"\n",
                       header.replace(b"C0GEN001", b"C0HELP01") + b"\n" + line + b"\n"):
            with self.subTest(broken=broken):
                self.path().write_bytes(broken)
                self.slack.post(HELP, said(ts(minutes=30), f"after {len(broken)}"))
                (self.out / ".last-good-run").unlink(missing_ok=True)
                self.assertEqual(self.export(), 1)
                self.assertEqual(self.path().read_bytes(), broken)
                self.assertNotIn(GENERAL, self.slack.chats_asked())
                self.assertIn(f"chat {GENERAL} failed: a broken file", self.stderr)
                self.assertIn(f"after {len(broken)}", self.texts(HELP))
                self.assertIsNone(self.marker())

    def test_a_name_that_cannot_be_read_fails_the_chat_and_is_not_written(self):
        self.slack.post(GENERAL, said(ts(minutes=30), "from rui", RUI))
        self.slack.fault = lambda method, params: (
            {"ok": False, "error": "internal_error"} if params == {"user": RUI} else None
        )
        self.assertEqual(self.export(), 1)
        self.assertFalse(self.path().exists())
        self.assertNotIn(RUI, (self.out / ".names.json").read_text())
        self.slack.fault = lambda method, params: None
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.lines()[next(reversed(self.lines()))]["from"], "Rui Inventado")

    def test_a_person_slack_does_not_know_is_written_by_id(self):
        self.slack.post(GENERAL, said(ts(minutes=30), "who", "U0GONE01"))
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.read()[-1]["from"], "U0GONE01")

    def test_a_person_slack_does_not_show_is_written_by_id(self):
        self.slack.post(GENERAL, said(ts(minutes=30), "who", RUI))
        self.slack.fault = lambda method, params: (
            {"ok": False, "error": "user_not_visible"} if params == {"user": RUI} else None
        )
        self.assertEqual(self.export(), 0, self.stderr)
        self.assertEqual(self.read()[-1]["from"], RUI)

    def test_a_rate_limit_stops_the_run_and_the_chats_done_stay(self):
        self.failing("conversations.history", {"ok": False, "error": "ratelimited"}, HELP)
        self.assertEqual(self.export(), 1)
        self.assertTrue(self.path().exists())
        self.assertFalse(self.path(HELP).exists())
        self.assertIsNone(self.marker())

    def test_a_search_that_fails_exports_the_rest_and_keeps_the_marker_back(self):
        self.failing("search.messages", {"ok": False, "error": "internal_error"})
        self.assertEqual(self.export(), 1)
        self.assertEqual(len(self.names()), 2)
        self.assertIn("search failed: ", self.stderr)
        self.assertIsNone(self.marker())

    def test_a_network_error_is_tried_again(self):
        left = [2]

        def flaky(method, params):
            if method == "conversations.history" and left[0]:
                left[0] -= 1
                return {"ok": False, "error": "page_error"}
        self.slack.fault = flaky
        self.assertEqual(self.export(), 0)
        self.assertEqual(len(self.slack.asked("conversations.history")), 4)
        self.failing("auth.test", {"ok": False, "error": "page_error"})
        self.assertEqual(self.export(), 1)
        self.assertIn("Failure at export.py", self.stderr)
        self.assertIn(", page_error", self.stderr)

    def test_the_calls_are_paced_and_counted(self):
        self.export()
        self.assertEqual(self.clock.sleeps, [1.5] * (len(self.slack.calls) - 1))
        self.assertIn(f"calls {len(self.slack.calls)},", self.stdout)


class Text(Case):
    def written(self, *messages: dict, **chat) -> list[dict]:
        self.slack.chat(GENERAL, *messages, **chat)
        self.assertEqual(self.export(), 0, self.stderr)
        return self.read()[1:] if self.names() else []

    def test_markup_becomes_plain_words(self):
        texts = (
            ("hi <@U0RUI001> and <@U0RUI001|rui>", "hi @Rui Inventado and @Rui Inventado"),
            ("<#C0OTHER1|design> <#C0OTHER1>", "#design #channel"),
            ("<!here> <!channel|channel> <!subteam^S0TEAM01|@designers> <!subteam^S0TEAM01>", "@here @channel @designers @group"),
            ("<!date^1800000000^{date}|Jan 15> <!everyone>", "Jan 15 @everyone"),
            ("<https://example.org/a|the page> <https://example.org/b>", "the page <https://example.org/a> https://example.org/b"),
            ("<http://example.org|example.org> <mailto:ana@example.org|ana@example.org>", "http://example.org ana@example.org"),
            ("a &lt;b&gt; &amp;amp; c &amp;lt;", "a <b> &amp; c &lt;"),
            ("half \ud83d of it, whole \ud83c\udf31", "half \ufffd of it, whole \U0001f331"),
        )
        lines = self.written(*(said(ts(minutes=100 - n), text) for n, (text, _) in enumerate(texts)))
        self.assertEqual([line["text"] for line in lines], [shown for _, shown in texts])

    def test_the_filter_covers_text_link_labels_and_file_names(self):
        lines = self.written(said(ts(), "senha: abc123"),
                             said(ts(minutes=50), "<https://example.org/x|API_KEY=abcdefgh>"),
                             said(ts(minutes=40), "see", files=[{"name": "password=hunter22.png"}]))
        self.assertEqual(lines[0]["text"], "senha: [redacted]")
        self.assertNotIn("abcdefgh", lines[1]["text"])
        self.assertEqual(lines[2]["attachments"], ["password=[redacted]"])
        self.assertIn("redacted 3,", self.stdout)

    def test_bots_shares_and_files(self):
        lines = self.written(
            said(ts(minutes=90), "x", attachments=[{"fallback": "unfurled page"}]),
            {"ts": ts(minutes=80), "subtype": "bot_message", "bot_id": "B0BOT001", "username": "ci",
             "text": "", "attachments": [{"fallback": "build failed"}, {"text": "on main"}]},
            said(ts(minutes=70), "look at this", attachments=[{"is_share": True, "fallback": "what someone said"}]),
            {"ts": ts(minutes=60), "user": ANA, "files": [{"title": "notes.pdf"}, {"mode": "tombstone"}, {"mode": "hidden_by_limit"}]},
            {"ts": ts(minutes=50), "bot_id": "B0BOT001", "text": "by a bot", "bot_profile": {"name": "deploys"},
             "attachments": [{"fallback": "with details"}]},
            {"ts": ts(minutes=45), "bot_id": "B0BOT001", "text": "as a person", "username": "Ana Inventada"},
            {"ts": ts(minutes=43), "bot_id": "B0BOT001", "text": "by no name"},
            {"ts": ts(minutes=40), "user": ANA, "text": ""},
        )
        self.assertEqual(
            [(line["from"], line.get("text"), line.get("attachments")) for line in lines],
            [("Ana Inventada", "x", None),
             ("ci (app)", "build failed\non main", None),
             ("Ana Inventada", "look at this\nwhat someone said", None),
             ("Ana Inventada", None, ["notes.pdf", "file"]),
             ("deploys (app)", "by a bot\nwith details", None),
             ("Ana Inventada (app)", "as a person", None),
             ("B0BOT001", "by no name", None)],
        )

    def test_system_messages_are_left_out(self):
        kinds = ("channel_join", "channel_leave", "channel_topic", "group_join", "pinned_item", "bot_add", "tombstone")
        lines = self.written(said(ts(), "kept", subtype="me_message"),
                             *(said(ts(minutes=100 + n), kind, subtype=kind) for n, kind in enumerate(kinds)))
        self.assertEqual([line["text"] for line in lines], ["kept"])

    def test_no_output_holds_a_text_a_name_an_address_or_an_id(self):
        words = ["abobrinha", "Zefirina", "Quaresma", "berinjela", "acme", "slack.com", "U0ZEF001", "E0ACME01", "D0ZEF001",
                 "bilbo-conv"]
        self.slack.users["U0ZEF001"] = "Zefirina Quaresma"
        self.slack.chat(GENERAL, said(ts(), "abobrinha", "U0ZEF001"), name="berinjela")
        self.slack.chat("D0ZEF001", said(ts(), "abobrinha", "U0ZEF001"), kind="im", user="U0ZEF001")

        def quiet(code: int, **more):
            self.assertEqual(self.export(**more), code)
            said_out = self.stdout + self.stderr
            for word in words:
                self.assertNotIn(word, said_out)
            self.assertNotIn("Traceback", said_out)

        quiet(0, ignore=["C0ZEF001"])
        for answer in ({"ok": False, "error": "abobrinha Zefirina"}, {"ok": False, "error": URL},
                       {"ok": True, "has_more": False, "messages": [{"ts": "berinjela"}]},
                       {"ok": True, "has_more": False, "messages": "abobrinha"}):
            with self.subTest(answer=answer):
                self.slack.fault = lambda method, params: answer if method == "conversations.history" else None
                self.assertEqual(self.export(TOMORROW), 1)
                for line in self.stderr.splitlines():
                    self.assertRegex(line, rf"^chat ({GENERAL}|D0ZEF001) failed: \w+ at (export|slack_web)\.py line \d+$")
        self.slack.fault = lambda method, params: None
        with mock.patch.object(export, "load", side_effect=RuntimeError("abobrinha Zefirina")):
            quiet(1)
        self.assertRegex(self.stderr, r"^export failed: RuntimeError at export\.py line \d+\n$")


class Fake:
    """Chrome's debugger as far as the command needs it, with a Slack behind its page."""

    def __init__(self, slack: Slack):
        from websockets.sync.server import serve
        self.slack, self.targets, self.closed = slack, [], []
        self.server = serve(self.handle, "127.0.0.1", 0, process_request=self.http)
        self.port = self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def http(self, connection, request):
        if request.path == "/json/version":
            url = f"ws://127.0.0.1:{self.port}/devtools/browser/x"
            return connection.respond(200, json.dumps({"webSocketDebuggerUrl": url}))
        return None

    def handle(self, connection):
        for raw in connection:
            call = json.loads(raw)
            method, params, result = call["method"], call["params"], {}
            if method == "Target.createTarget":
                self.targets.append(params)
                result = {"targetId": "tab"}
            elif method == "Target.closeTarget":
                self.closed.append(params["targetId"])
            elif method == "Runtime.evaluate":
                inside = params["expression"].removeprefix(slack_web.API_JS).strip()[1:-1]
                asked, sent, url, reads = json.loads(f"[{inside}]")
                value = self.slack.answer(asked, sent) if asked in reads else {"ok": False, "error": "refused"}
                result = {"result": {"value": value}}
            connection.send(json.dumps({"id": call["id"], "result": result}))


@unittest.skipUnless(os.environ.get("SLACK_EXPORT_COMMAND"), "SLACK_EXPORT_COMMAND is not set")
class BuiltCommand(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)

    def run_command(self, *more: str) -> subprocess.CompletedProcess:
        command = [os.environ["SLACK_EXPORT_COMMAND"], str(self.out), *more]
        return subprocess.run(command, capture_output=True, text=True, timeout=120)

    def test_it_exports_through_a_debugger(self):
        slack = Slack()
        at = f"{datetime.now(timezone.utc).timestamp() - 3600:.6f}"
        slack.chat(GENERAL, said(at, "from the built command"), name="general")
        fake = Fake(slack)
        self.addCleanup(fake.server.shutdown)
        done = self.run_command("--chrome", f"http://127.0.0.1:{fake.port}")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([path.read_text().count("from the built command") for path in self.out.glob("*.jsonl")], [1])
        self.assertTrue((self.out / ".last-good-run").exists())
        self.assertEqual(fake.targets, [{"url": "https://app.slack.com/robots.txt", "newWindow": True}])
        self.assertEqual(fake.closed, ["tab"])
        self.assertNotIn("C0RAND01", json.dumps(slack.calls))

    def test_a_dead_port_fails_without_a_marker(self):
        done = self.run_command("--chrome", "http://127.0.0.1:1", "--chrome-wait", "0")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stderr, r"^export failed: Unavailable at slack_web\.py line \d+\n$")
        self.assertEqual([path.name for path in self.out.iterdir()], [".lock"])


if __name__ == "__main__":
    unittest.main()
