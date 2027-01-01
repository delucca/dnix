"""export.py against a fake wacli that answers as wacli 0.31.0 does, with invented people and a fixed clock."""
from __future__ import annotations

import contextlib
import io
import json
import os
import random
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import export  # noqa: E402

FAKE = r'''
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
assert args[0] == "--store" and args[2:4] == ["--read-only", "--json"] and args[4].startswith("--timeout="), args
store, args = Path(args[1]), args[5:]
fake = json.loads((store / "fake.json").read_text())
command = args[1]

def answer(data):
    print(json.dumps({"success": True, "data": data, "error": None}))
    sys.exit(0)

def refuse(error):
    print(json.dumps({"success": False, "data": None, "error": error}), file=sys.stderr)
    sys.exit(1)

if command in fake["fail"]:
    refuse(fake["fail"][command])
if command in fake["raw"]:
    print(fake["raw"][command])
elif command == "export":
    assert args == ["messages", "export", "--limit=10000000"], args
    rows = [row for row in fake["messages"] if "deleted_at" not in row and not row.get("hidden")]
    rows.sort(key=lambda row: row["Timestamp"])
    answer({"messages": rows or None, "page": {"has_more": fake["has_more"], "next_cursor": None}})
elif command == "resolve":
    answer([
        {"input": lid, "lid": lid, "resolved": lid in fake["resolve"]}
        | ({"jid": fake["resolve"][lid]} if lid in fake["resolve"] else {})
        for lid in args[2:]
    ])
elif command == "show":
    chat, mid = args[2].removeprefix("--chat="), args[3].removeprefix("--id=")
    with (store / "shown").open("a") as log:
        log.write(mid + "\n")
    both = dict(fake["resolve"]) | {phone: lid for lid, phone in fake["resolve"].items()}
    for jid in (chat, both.get(chat)):
        for row in fake["messages"]:
            if row["MsgID"] == mid and row["ChatJID"] == jid:
                answer(row)
    refuse("sql: no rows in result set")
'''

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
ANA = "15550100001@s.whatsapp.net"
ANA_LID = "900000000001@lid"
BIA = "15550100002@s.whatsapp.net"
GROUP = "120363000000000001@g.us"


def row(mid: str, chat: str = ANA, text: str = "", ago: float = 60, **over) -> dict:
    """An export row with the keys wacli always prints; `ago` is in minutes before NOW."""
    found = {
        "ChatJID": chat,
        "ChatName": "Ana Inventada",
        "MsgID": mid,
        "SenderJID": chat,
        "SenderName": "Ana",
        "Timestamp": (NOW - timedelta(minutes=ago)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "FromMe": False,
        "Text": text,
        "MediaType": "",
        "MediaCaption": "",
        "Filename": "",
        "ReactionToID": "",
        "Edited": False,
    }
    found.update(over)
    return found


def gone(found: dict) -> dict:
    return {**found, "deleted_at": "2026-10-15T11:00:00Z"}


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.store, self.out, self.wacli = root / "store", root / "out", root / "wacli"
        self.store.mkdir()
        self.out.mkdir()
        self.wacli.write_text(f"#!{sys.executable}\n{FAKE}")
        self.wacli.chmod(0o755)
        self.heartbeat(NOW - timedelta(minutes=5))

    def heartbeat(self, at: datetime):
        (self.store / "HEARTBEAT").write_text(at.strftime("%Y-%m-%dT%H:%M:%S.123456789Z") + "\n")

    def archive(self, *rows: dict, resolve=None, fail=None, raw=None, has_more=False):
        fake = {"messages": rows, "resolve": resolve or {}, "fail": fail or {}, "raw": raw or {}, "has_more": has_more}
        (self.store / "fake.json").write_text(json.dumps(fake))

    def export(self, now: datetime = NOW, rng: random.Random | None = None) -> int:
        argv = [str(self.store), str(self.out), "--wacli", str(self.wacli), "--me", "Sam Sample"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = export.main([*argv, "--time-zone", "America/Sao_Paulo"], now=now, rng=rng)
        self.stdout, self.stderr = out.getvalue(), err.getvalue()
        return code

    def names(self) -> list[str]:
        return sorted(path.name for path in self.out.iterdir() if not path.name.startswith("."))

    def path(self, jid: str = ANA, month: str = "2026-10") -> Path:
        return self.out / f"{jid}.{month}.bilbo-conversation.jsonl"

    def read(self, jid: str = ANA, month: str = "2026-10") -> list[dict]:
        return [json.loads(line) for line in self.path(jid, month).read_bytes().split(b"\n")[:-1]]

    def lines(self, jid: str = ANA, month: str = "2026-10") -> list[dict]:
        return self.read(jid, month)[1:]

    def ids(self, jid: str = ANA, month: str = "2026-10") -> list[str]:
        return [line["id"] for line in self.lines(jid, month)]

    def snapshot(self) -> dict:
        return {name: ((self.out / name).read_bytes(), (self.out / name).stat().st_mtime_ns) for name in self.names()}

    def age(self):
        """Puts every file in the past, so any rewrite shows in its time."""
        for path in self.out.iterdir():
            os.utime(path, (1_000_000_000, 1_000_000_000))


class Files(Case):
    def test_the_bytes_of_a_file(self):
        self.archive(row("A1", text="oi"), row("A2", text="tchau", ago=59, FromMe=True, quoted_msg_id="A1"))
        self.assertEqual(self.export(), 0)
        self.assertEqual(
            self.path().read_text(),
            '{"bilbo_conversation":1,"source":"whatsapp","id":"15550100001@s.whatsapp.net",'
            '"name":"Ana Inventada","part":"2026-10"}\n'
            '{"id":"A1","at":"2026-10-15T08:00:00-03:00","from":"Ana","text":"oi"}\n'
            '{"id":"A2","at":"2026-10-15T08:01:00-03:00","from":"Sam Sample","text":"tchau","reply_to":"A1"}\n',
        )

    def test_a_second_run_changes_no_byte_and_no_time(self):
        self.archive(row("A1", text="senha: abc123"), row("G1", GROUP, "oi", ChatName="Horta"))
        self.export()
        self.age()
        before = self.snapshot()
        self.assertEqual(self.export(NOW + timedelta(hours=1)), 0)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("files written 0,", self.stdout)

    def test_a_late_message_goes_to_the_end_of_its_month(self):
        self.archive(row("A1", text="um", ago=100), row("A2", text="dois", ago=50))
        self.export()
        self.archive(row("A1", text="um", ago=100), row("A2", text="dois", ago=50), row("A0", text="atrasada", ago=200))
        self.export()
        self.assertEqual(self.ids(), ["A1", "A2", "A0"])

    def test_an_edit_takes_the_current_author_and_keeps_at_while_other_lines_keep_theirs(self):
        self.archive(row("A1", text="um"), row("A2", text="dois", ago=50))
        self.export()
        before = self.path().read_text().split("\n")
        renamed = {"SenderName": "Ana Nova", "ChatName": "Ana Nova"}
        moved = row("A2", text="dois, corrigido", ago=49, **renamed)
        self.archive(row("A1", text="um", **renamed), moved)
        self.assertEqual(self.export(), 0)
        after = self.path().read_text().split("\n")
        self.assertEqual(after[:2], before[:2])
        self.assertEqual(
            json.loads(after[2]),
            {"id": "A2", "at": "2026-10-15T08:10:00-03:00", "from": "Ana Nova", "text": "dois, corrigido"},
        )

    def test_a_line_nobody_changed_keeps_its_own_bytes(self):
        self.archive(row("A1", text="um"), row("A2", text="dois", ago=50))
        self.export()
        spaced = self.path().read_text().replace('"from":"Ana","text":"um"', '"from": "Ana", "text": "um"')
        self.path().write_text(spaced)
        self.archive(row("A1", text="um"), row("A2", text="dois!", ago=50))
        self.export()
        self.assertEqual(self.path().read_text(), spaced.replace('"dois"', '"dois!"'))

    def test_a_young_message_waits_and_one_deleted_before_that_never_gets_a_line(self):
        young = row("A1", text="fica", ago=19), row("A2", text="some", ago=19)
        self.archive(*young)
        self.export()
        self.assertEqual(self.names(), [])
        self.archive(young[0], gone(young[1]))
        self.export(NOW + timedelta(minutes=2))
        self.assertEqual(self.ids(), ["A1"])

    def test_an_edit_of_an_exported_line_does_not_wait(self):
        self.archive(row("A1", text="um", ago=25))
        self.export()
        self.archive(row("A1", text="dois", ago=1))
        self.export()
        self.assertEqual(self.lines()[0]["text"], "dois")

    def test_the_month_is_the_local_one(self):
        self.archive(row("A1", text="oi", Timestamp="2026-10-01T02:30:00Z"))
        self.export()
        self.assertEqual(self.names(), [self.path(month="2026-09").name])
        self.assertEqual(self.lines(month="2026-09")[0]["at"], "2026-09-30T23:30:00-03:00")
        self.assertEqual(self.read(month="2026-09")[0]["part"], "2026-09")

    def test_a_message_without_a_time_is_left_out_and_counted(self):
        self.archive(row("A1", text="quando?", Timestamp="0001-01-01T00:00:00Z"), row("A2", text="agora"))
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.ids(), ["A2"])
        self.assertIn("without a time 1,", self.stdout)

    def test_what_bilbo_would_refuse(self):
        self.archive(
            row("A1", text="meia carinha \x01\x00 e\u2028outra", SenderName="", ChatName=""),
            row("A2", GROUP, "oi", ago=50, SenderName="", SenderJID=ANA_LID, ChatName=""),
        )
        self.assertEqual(self.export(), 0)
        line = self.lines()[0]
        self.assertEqual(line["text"], "meia carinha \x01\x00 e\u2028outra")
        self.assertEqual(line["from"], "15550100001")
        self.assertEqual(self.lines(GROUP)[0]["from"], "unknown")
        self.assertEqual(self.read(GROUP)[0]["name"], "unknown")
        self.export()
        self.assertIn("files written 0,", self.stdout)

    def test_what_goes_in(self):
        self.archive(
            row("R1", text="gostei", ago=90, ReactionToID="T1"),
            row("P1", text="Poll: onde?", ago=89),
            row("P2", text="Poll vote", ago=88),
            row("P3", text="Poll option added", ago=87),
            row("S1", ago=86),
            row("V1", text="[Audio]", ago=85, MediaType="audio"),
            row("I1", text="olha", ago=84, MediaType="image", MediaCaption="olha"),
            row("D1", ago=83, MediaType="document", Filename="convite.pdf"),
            row("K1", ago=82, MediaType="sticker"),
            row("T1", text="corpo do modelo", ago=81, MediaType="image", DisplayText="botão", Buttons=[{"id": "x"}]),
        )
        self.export()
        found = {line["id"]: (line.get("text"), line.get("attachments")) for line in self.lines()}
        self.assertEqual(
            found,
            {
                "P1": ("Poll: onde?", None),
                "V1": (None, ["audio"]),
                "I1": ("olha", ["image"]),
                "D1": (None, ["convite.pdf"]),
                "K1": (None, ["sticker"]),
                "T1": ("corpo do modelo", ["image"]),
            },
        )

    def test_a_body_and_a_different_caption_are_both_written(self):
        media = {"MediaType": "image"}
        self.archive(
            row("B1", text="Fatura pronta\n[Obrigado]", ago=90, MediaType="document", MediaCaption="o anexo", Filename="a.pdf"),
            row("B2", text="a mesma ", ago=80, MediaCaption="a mesma", **media),
            row("B3", text="[Audio]", ago=70, MediaType="audio", MediaCaption="a legenda"),
            row("B4", ago=60, MediaType="location", MediaCaption="Praça"),
        )
        self.export()
        self.assertEqual(
            [line["text"] for line in self.lines()],
            ["Fatura pronta\n[Obrigado]\no anexo", "a mesma ", "a legenda", "Praça"],
        )

    def test_a_vote_sent_with_wacli_stays_out(self):
        self.archive(
            row("V1", text="Voted: sushi", ago=90, FromMe=True, SenderName="me", SenderJID=""),
            row("V2", text="Voted: yes", ago=80),
            row("V3", text="Voted: no", ago=70, FromMe=True, SenderName="Sam"),
        )
        self.export()
        self.assertEqual(self.ids(), ["V2", "V3"])

    def test_an_id_that_no_command_line_should_carry_is_counted_and_left_out(self):
        bad = ("", "A\0B", "A B", "A" * 129)
        self.archive(*(row(mid, text="um") for mid in bad), row("A" * 128, text="dois"))
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.ids(), ["A" * 128])
        self.assertIn("without a usable id 4,", self.stdout)

    def test_a_contacts_edit_filed_under_the_own_number_is_not_the_accounts(self):
        own = "15550100009@s.whatsapp.net"
        theirs = row("E1", text="o original", ago=90)
        filed = row("E1", own, "o texto novo", ago=80, FromMe=True, Edited=True)
        self.archive(theirs, filed)
        self.export()
        self.assertEqual(self.names(), [self.path().name])
        # An edit of the account's own message, and one in a group, are what they say.
        self.archive(
            theirs,
            row("M1", BIA, "editei", ago=70, FromMe=True, Edited=True),
            row("E1", GROUP, "no grupo", ago=60, FromMe=True, Edited=True),
        )
        self.export()
        self.assertEqual((self.ids(BIA), self.ids(GROUP)), (["M1"], ["E1"]))

    def test_a_masked_phone_is_no_name(self):
        masked = "+1\u2219\u2219\u22194567"
        self.archive(row("M1", BIA, "oi", SenderName=masked, ChatName=masked))
        self.export()
        self.assertEqual((self.lines(BIA)[0]["from"], self.read(BIA)[0]["name"]), ("15550100002", "15550100002"))
        self.archive(row("M1", BIA, "oi", SenderName="Bia", ChatName="Bia"))
        self.export()
        self.assertEqual((self.lines(BIA)[0]["from"], self.read(BIA)[0]["name"]), ("Bia", "Bia"))

    def test_a_time_that_does_not_parse_fails_the_run(self):
        self.archive(row("A1", text="um", Timestamp="ontem"))
        self.assertEqual(self.export(), 1)
        self.assertEqual(self.names(), [])

    def test_the_filter_covers_captions_and_file_names(self):
        self.archive(
            row("A1", MediaType="image", MediaCaption="senha: abc123", Filename="password=hunter22.png"),
        )
        self.export()
        line = self.lines()[0]
        self.assertEqual((line["text"], line["attachments"]), ("senha: [redacted]", ["password=[redacted]"]))
        self.assertIn("redacted 1,", self.stdout)

    def test_files_are_0640_under_the_umask_of_the_unit(self):
        self.archive(row("A1", text="oi"))
        previous = os.umask(0o027)
        try:
            self.export()
        finally:
            os.umask(previous)
        for path in (self.path(), self.out / ".last-good-run"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640, path.name)

    def test_a_failed_rename_leaves_the_old_file_whole_and_the_next_run_cleans_up(self):
        self.archive(row("A1", text="um"))
        self.export()
        before = self.path().read_bytes()
        self.archive(row("A1", text="um, editado"))
        with mock.patch.object(export.os, "replace", side_effect=OSError("no room")):
            self.assertEqual(self.export(), 1)
        self.assertEqual(self.path().read_bytes(), before)
        self.assertEqual(len(list(self.out.glob(".*.tmp"))), 1)
        self.assertEqual(self.export(), 0)
        self.assertEqual(list(self.out.glob(".*.tmp")), [])
        self.assertEqual(self.lines()[0]["text"], "um, editado")


class Names(Case):
    def test_a_number_or_unknown_is_replaced_once(self):
        number = {"SenderName": "+1 555 0100", "ChatName": "15550100001@s.whatsapp.net"}
        self.archive(row("A1", text="um", **number), row("G1", GROUP, "oi", SenderName="", SenderJID=ANA_LID))
        self.export()
        self.assertEqual(self.lines()[0]["from"], "15550100001")
        self.assertEqual(self.read()[0]["name"], "15550100001")
        self.assertEqual(self.lines(GROUP)[0]["from"], "unknown")
        for name in ("Ana Inventada", "Ana Depois"):
            self.archive(
                row("A1", text="um", SenderName=name, ChatName=name),
                row("G1", GROUP, "oi", SenderName=name, SenderJID=ANA_LID),
            )
            self.export()
            self.assertEqual(self.lines()[0]["from"], "Ana Inventada")
            self.assertEqual(self.read()[0]["name"], "Ana Inventada")
            self.assertEqual(self.lines(GROUP)[0]["from"], "Ana Inventada")

    def test_a_new_month_takes_the_current_name_and_an_old_one_keeps_its_own(self):
        september = row("A1", text="um", Timestamp="2026-09-10T12:00:00Z", ChatName="Horta")
        self.archive({**september, "ChatJID": GROUP})
        self.export()
        self.archive(
            {**september, "ChatJID": GROUP, "ChatName": "Pomar"},
            row("A2", GROUP, "dois", ChatName="Pomar"),
        )
        self.export()
        self.assertEqual(self.read(GROUP, "2026-09")[0]["name"], "Horta")
        self.assertEqual(self.read(GROUP)[0]["name"], "Pomar")

    def test_a_group_may_be_called_by_a_number_and_a_new_month_keeps_a_known_name(self):
        september = row("A1", GROUP, "um", Timestamp="2026-09-10T12:00:00Z", ChatName="2027")
        self.archive(september)
        self.export()
        self.assertEqual(self.read(GROUP, "2026-09")[0]["name"], "2027")
        # The archive forgets the name, so the new month takes the one the files have.
        self.archive({**september, "ChatName": GROUP}, row("A2", GROUP, "dois", ChatName=GROUP))
        self.export()
        self.assertEqual(self.read(GROUP)[0]["name"], "2027")

    def test_the_digits_of_a_lid_are_never_a_name(self):
        digits = ANA_LID.partition("@")[0]
        self.archive(row("A1", ANA_LID, "oi", SenderName=digits, ChatName=ANA_LID))
        self.export()
        self.assertEqual(self.lines(ANA_LID)[0]["from"], "unknown")
        self.assertEqual(self.read(ANA_LID)[0]["name"], "unknown")


class Deletions(Case):
    def test_only_deleted_at_deletes_a_line(self):
        kept = [row(mid, text=mid, ago=ago) for mid, ago in (("A1", 90), ("A2", 80), ("A3", 70), ("A4", 60))]
        self.archive(*kept)
        self.export()
        live = {**kept[2], "hidden": True}
        self.archive(kept[0], gone(kept[1]), live)
        self.assertEqual(self.export(), 0)
        self.assertEqual(
            self.lines()[1], {"id": "A2", "at": "2026-10-15T07:40:00-03:00", "from": "Ana", "deleted": True}
        )
        self.assertEqual([line.get("text") for line in self.lines()], ["A1", None, "A3", "A4"])
        self.assertIn("deleted 1,", self.stdout)
        self.archive(*kept)
        self.export()
        self.assertTrue(self.lines()[1]["deleted"])
        self.assertNotIn("text", self.lines()[1])

    def test_any_other_error_from_show_fails_the_run_before_writing(self):
        self.archive(row("A1", text="um"), row("A2", text="dois", ago=50))
        self.export()
        before = self.snapshot()
        self.archive(row("A2", text="dois, editado", ago=50), fail={"show": "database is locked"})
        self.assertEqual(self.export(), 1)
        self.assertEqual(self.snapshot(), before)

    def test_a_run_checks_the_newest_and_a_window_that_starts_anywhere(self):
        self.archive(*(row(f"A{n}", text="oi", ago=100 - n) for n in range(5)))
        self.export()
        self.archive()
        rng = mock.Mock(spec=random.Random)
        rng.randrange.return_value = 2
        with mock.patch.object(export, "CHECKS", 2):
            self.export(rng=rng)
        # The newest two, then two from the random place among the other three, round its end.
        self.assertEqual((self.store / "shown").read_text().split(), ["A4", "A3", "A0", "A2"])
        rng.randrange.assert_called_once_with(3)
        self.assertIn("not checked 1,", self.stdout)

    def test_show_asks_the_other_chat_of_the_person(self):
        phone, lid = row("A1", text="um", ago=90), row("L1", ANA_LID, "dois", ago=80)
        self.archive(phone, lid, row("L2", ANA_LID, "três", ago=70), resolve={ANA_LID: ANA})
        self.export()
        self.assertEqual(self.ids(), ["A1", "L1", "L2"])
        self.archive(phone, gone(lid), row("L2", ANA_LID, "três", ago=70))
        self.export()
        self.assertTrue(self.lines()[1]["deleted"])


    def test_a_recent_deletion_under_the_phone_reaches_a_line_still_live_under_the_lid(self):
        # Both sort before the phone number, so asking in the order of the ids would ask the @lid first.
        lid, stray = "100000000001@lid", "100000000002@lid"
        old, new = row("L0", lid, "velha", ago=60 * 24 * 4), row("L1", lid, "nova", ago=60 * 24 * 2)
        rows = [old, new, row("A1", ANA, "fica", ago=80), row("S1", stray, "outra", ago=70)]
        self.archive(*rows, resolve={lid: ANA})
        self.export()
        (self.store / "shown").unlink()
        self.archive(*rows, gone({**old, "ChatJID": ANA}), gone({**new, "ChatJID": ANA}), resolve={lid: ANA})
        self.assertEqual(self.export(), 0)
        self.assertEqual({line["id"]: "deleted" in line for line in self.lines()}, {"L0": False, "L1": True, "A1": False})
        self.assertEqual((self.store / "shown").read_text().split(), ["L1"])


class People(Case):
    def test_a_lid_chat_that_moves_to_its_phone_number_keeps_its_file(self):
        self.archive(row("L1", ANA_LID, "um", ago=90))
        self.export()
        self.assertEqual(self.names(), [self.path(ANA_LID).name])
        self.archive(row("L1", ANA, "um", ago=90), row("A2", ANA, "dois"), resolve={ANA_LID: ANA})
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.names(), [self.path(ANA_LID).name])
        self.assertEqual(self.ids(ANA_LID), ["L1", "A2"])

    def test_the_same_move_without_a_mapping_is_tied_by_the_ids(self):
        self.archive(row("L1", ANA_LID, "um", ago=90))
        self.export()
        self.archive(row("L1", ANA, "um", ago=90), row("A2", ANA, "dois"))
        self.export()
        self.assertEqual(self.names(), [self.path(ANA_LID).name])
        self.assertEqual(self.ids(ANA_LID), ["L1", "A2"])

    def test_resolved_then_unresolved_then_moved(self):
        self.archive(row("L1", ANA_LID, "um", ago=90), resolve={ANA_LID: ANA})
        self.export()
        self.assertEqual(self.names(), [self.path().name])
        for chat in (ANA_LID, ANA):
            self.archive(row("L1", chat, "um", ago=90), row("A2", chat, "dois"))
            self.assertEqual(self.export(), 0)
            self.assertEqual(self.names(), [self.path().name])
            self.assertEqual(self.ids(), ["L1", "A2"])

    def test_two_headers_keep_their_lines_and_new_ones_go_to_the_phone(self):
        old = row("L1", ANA_LID, "um", ago=90), row("A1", ANA, "dois", ago=80)
        self.archive(*old)
        self.export()
        self.assertEqual(len(self.names()), 2)
        self.archive(*old, row("L2", ANA_LID, "três"), resolve={ANA_LID: ANA})
        self.export()
        self.assertEqual(self.ids(ANA_LID), ["L1"])
        self.assertEqual(self.ids(), ["A1", "L2"])

    def test_rows_that_move_after_both_chats_have_files_are_not_appended_again(self):
        self.archive(row("L1", ANA_LID, "um", ago=90), row("A1", ANA, "dois", ago=80))
        self.export()
        self.assertEqual(len(self.names()), 2)
        self.archive(row("L1", ANA, "um", ago=90), row("A1", ANA, "dois", ago=80), row("A2", ANA, "três"))
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.ids(ANA_LID), ["L1"])
        self.assertEqual(self.ids(), ["A1", "A2"])

    def test_an_id_under_both_chats_of_the_archive_ties_them_without_a_mapping(self):
        self.archive(row("X1", ANA_LID, "um"), row("X1", ANA, "um"))
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.names(), [self.path().name])
        self.assertEqual(self.ids(), ["X1"])

    def apart(self, mine: bool):
        """One id under a @lid and two phone numbers stays in three conversations, and so does what follows."""
        rows = [row("X1", chat, "aviso", ago=90, FromMe=mine) for chat in (ANA, BIA, ANA_LID)]
        self.archive(*rows)
        self.export()
        self.archive(*rows, row("L2", ANA_LID, "dois"))
        self.export()
        self.assertEqual((self.ids(ANA_LID), self.ids(ANA), self.ids(BIA)), (["X1", "L2"], ["X1"], ["X1"]))

    def test_a_sent_id_under_two_phones_and_a_lid_is_three_people(self):
        self.apart(mine=True)

    def test_a_received_id_under_a_lid_and_two_phones_leaves_the_lid_alone(self):
        self.apart(mine=False)

    def test_a_broadcast_copy_deleted_under_the_lid_ties_nobody(self):
        copies = [row("X1", chat, "aviso", ago=90, FromMe=True) for chat in (ANA, ANA_LID)]
        self.archive(*copies)
        self.export()
        self.archive(copies[0], gone(copies[1]))
        self.export()
        self.archive(copies[0], gone(copies[1]), row("L2", ANA_LID, "dois"))
        self.export()
        self.assertEqual((self.ids(ANA_LID), self.ids(ANA)), (["X1", "L2"], ["X1"]))
        self.assertTrue(self.lines(ANA_LID)[0]["deleted"])

    def test_a_mapping_wins_over_ids_that_point_elsewhere(self):
        lid, phone = row("L1", ANA_LID, "um", ago=90), row("A1", ANA, "dois", ago=80)
        self.archive(lid, phone)
        self.export()
        moved = {**lid, "ChatJID": BIA}
        self.archive(moved, phone, row("L2", ANA_LID, "três"), resolve={ANA_LID: ANA})
        self.export()
        self.assertEqual((self.ids(ANA_LID), self.ids(ANA), self.ids(BIA)), (["L1"], ["A1", "L2"], ["L1"]))

    def test_an_id_that_was_also_sent_ties_nobody(self):
        self.archive(row("X1", ANA_LID, "um"), row("X1", ANA, "um", FromMe=True))
        self.export()
        self.assertEqual(self.names(), [self.path().name, self.path(ANA_LID).name])

    def test_a_lid_known_only_from_the_files_is_joined_by_its_mapping(self):
        self.archive(row("L1", ANA_LID, "um", ago=90))
        self.export()
        self.archive(row("A2", ANA, "dois"), resolve={ANA_LID: ANA})
        self.export()
        self.assertEqual(self.names(), [self.path(ANA_LID).name])
        self.assertEqual(self.ids(ANA_LID), ["L1", "A2"])

    def test_the_edited_copy_wins_then_the_phones_and_the_oldest_gives_the_time(self):
        mapping = {ANA_LID: ANA}
        old, new = row("L1", ANA_LID, "velho", ago=90), row("L1", ANA, "novo", ago=60, Edited=True)
        self.archive(old, new, row("L2", ANA_LID, "do lid", ago=50), row("L2", ANA, "do telefone", ago=40), resolve=mapping)
        self.export()
        self.assertEqual(
            [(line["text"], line["at"][11:16]) for line in self.lines()], [("novo", "07:30"), ("do telefone", "08:10")]
        )
        newer = {**old, "Text": "mais novo", "Edited": True}
        self.archive(newer, {**new, "Edited": False}, resolve=mapping)
        self.export()
        self.assertEqual(self.lines()[0]["text"], "mais novo")

    def test_an_edit_and_a_deletion_reach_every_copy_of_an_id(self):
        other = "900000000002@lid"
        copies = [row("X1", chat, "velho", ago=90) for chat in (ANA_LID, other)]
        self.archive(*copies)
        self.export()
        mapping = {ANA_LID: ANA, other: ANA}
        self.archive(*({**copy, "Text": "novo"} for copy in copies), resolve=mapping)
        self.export()
        self.assertEqual([self.lines(chat)[0]["text"] for chat in (ANA_LID, other)], ["novo", "novo"])
        self.archive(*(gone(copy) for copy in copies), resolve=mapping)
        self.export()
        self.assertEqual([self.lines(chat)[0].get("deleted") for chat in (ANA_LID, other)], [True, True])
        self.assertIn("deleted 2,", self.stdout)

    def test_an_id_copied_at_another_time_ties_nobody(self):
        theirs = row("X1", ANA, "um", ago=90)
        self.archive(theirs)
        self.export()
        self.archive(theirs, row("X1", ANA_LID, "de um estranho", ago=60))
        self.export()
        self.assertEqual(self.names(), [self.path().name, self.path(ANA_LID).name])

    def test_one_id_live_under_both_chats_of_a_person_stands_once(self):
        self.archive(row("X1", ANA_LID, "um"), row("X1", ANA, "um"), resolve={ANA_LID: ANA})
        self.assertEqual(self.export(), 0)
        self.assertEqual(self.ids(), ["X1"])

    def test_two_phone_numbers_that_share_an_id_are_two_people(self):
        self.archive(row("X1", ANA, "aviso", ago=90, FromMe=True))
        self.export()
        self.archive(row("X1", ANA, "aviso", ago=90, FromMe=True), row("X1", BIA, "aviso", ago=90, FromMe=True))
        self.export()
        self.assertEqual(self.names(), [self.path(ANA).name, self.path(BIA).name])

    def test_a_group_is_never_joined(self):
        self.archive(row("X1", ANA_LID, "um", ago=90))
        self.export()
        self.archive(row("X1", ANA_LID, "um", ago=90), row("X1", GROUP, "um", ago=90), row("G2", GROUP, "dois"))
        self.export()
        self.assertEqual(self.ids(GROUP), ["X1", "G2"])
        self.assertEqual(self.ids(ANA_LID), ["X1"])


class Failures(Case):
    def test_a_run_that_cannot_read_the_whole_archive_writes_nothing(self):
        self.archive(row("A1", text="um"))
        self.export()
        before = self.snapshot()
        (self.out / ".last-good-run").unlink()
        new = [row("A1", text="editado"), row("B1", BIA, "novo")]
        missing = {key: value for key, value in new[1].items() if key != "Text"}
        for problem in (
            {"has_more": True},
            {"raw": {"export": '{"success": true, "data": '}},
            {"fail": {"export": "boom"}},
            {"raw": {"export": '{"success":true,"data":{"page":{"has_more":false}}}'}},
            {"fail": {"resolve": "boom"}},
        ):
            with self.subTest(problem=problem):
                self.archive(*new, row("L1", ANA_LID, "x"), **problem)
                self.assertEqual(self.export(), 1)
                self.assertEqual(self.snapshot(), before)
        self.archive(new[0], missing)
        self.assertEqual(self.export(), 1)
        self.assertIn("KeyError", self.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.out / ".last-good-run").exists())

    def test_one_bad_chat_does_not_stop_the_others(self):
        self.archive(row("A1", text="um"), row("B1", BIA, "um"))
        self.export()
        (self.out / ".last-good-run").unlink()
        header = self.path().read_bytes().split(b"\n")[0]
        for broken in (b"", header + b"\nnot json\n", header + b'\n{"id":"A1"}\n', header):
            with self.subTest(broken=broken):
                self.path().write_bytes(broken)
                self.archive(row("A1", text="um"), row("A2", text="dois"), row("B1", BIA, "editado " + str(len(broken))))
                self.assertEqual(self.export(), 1)
                self.assertEqual(self.path().read_bytes(), broken)
                self.assertEqual(self.lines(BIA)[0]["text"], "editado " + str(len(broken)))
                self.assertEqual(self.names(), [self.path(ANA).name, self.path(BIA).name])
                self.assertIn("chats skipped 1", self.stdout)
                self.assertFalse((self.out / ".last-good-run").exists())

    def test_a_chat_with_a_broken_file_gets_no_file_under_its_other_id(self):
        self.archive(row("A1", text="um", ago=90), resolve={ANA_LID: ANA})
        self.export()
        broken = self.path().read_bytes() + b"not json\n"
        self.path().write_bytes(broken)
        self.archive(row("A1", ANA_LID, "um", ago=90), row("L2", ANA_LID, "dois"))
        self.assertEqual(self.export(), 1)
        self.assertEqual(self.names(), [self.path().name])
        self.assertEqual(self.path().read_bytes(), broken)

    def test_a_jid_that_cannot_name_a_file_skips_its_chat(self):
        self.archive(row("A1", "../../x@lid", "um"), row("B1", BIA, "um"))
        self.assertEqual(self.export(), 1)
        self.assertEqual(self.names(), [self.path(BIA).name])
        self.assertEqual(sorted(path.name for path in self.out.parent.iterdir()), ["out", "store", "wacli"])
        self.assertFalse((self.out / ".last-good-run").exists())

    def test_a_file_that_holds_an_id_twice_is_not_rewritten(self):
        self.archive(row("A1", text="um"), row("B1", BIA, "um"))
        self.export()
        (self.out / ".last-good-run").unlink()
        twice = self.path().read_bytes() + self.path().read_bytes().split(b"\n")[1] + b"\n"
        self.path().write_bytes(twice)
        self.archive(row("A1", text="um"), row("A2", text="dois"), row("B1", BIA, "editado"))
        self.assertEqual(self.export(), 1)
        self.assertEqual(self.path().read_bytes(), twice)
        self.assertEqual(self.lines(BIA)[0]["text"], "editado")
        self.assertFalse((self.out / ".last-good-run").exists())

    def test_an_old_heartbeat_exports_and_fails_without_the_marker(self):
        marker = self.out / ".last-good-run"
        self.archive(row("A1", text="um"))
        self.heartbeat(NOW - timedelta(hours=11))
        self.assertEqual(self.export(), 0)
        os.utime(marker, (1_000_000_000, 1_000_000_000))
        self.heartbeat(NOW - timedelta(hours=13))
        self.archive(row("A1", text="um"), row("A2", text="dois"))
        self.assertEqual(self.export(), 1)
        self.assertEqual(self.ids(), ["A1", "A2"])
        self.assertEqual(marker.stat().st_mtime, 1_000_000_000)
        (self.store / "HEARTBEAT").unlink()
        self.assertEqual(self.export(), 1)

    def test_a_heartbeat_that_cannot_be_read_is_not_alive(self):
        self.archive(row("A1", text="um"))
        (self.store / "HEARTBEAT").write_text("ok\n")
        self.assertEqual(self.export(datetime.now(timezone.utc)), 1)
        self.assertFalse((self.out / ".last-good-run").exists())

    def test_a_failed_run_as_a_process_exits_1(self):
        self.archive(fail={"export": "boom"})
        argv = [sys.executable, "-I", export.__file__, str(self.store), str(self.out), "--wacli", str(self.wacli)]
        done = subprocess.run([*argv, "--time-zone", "UTC"], capture_output=True)
        self.assertEqual(done.returncode, 1)

    def test_output_holds_nothing_of_the_archive(self):
        secrets = ["abobrinha", "Zefirina", "Quaresma", "15550177777", "900000000077", "MSGID77", "berinjela", "bilbo-conv"]
        jid = "15550177777@s.whatsapp.net"
        named = {"ChatName": "Zefirina Quaresma", "SenderName": "Zefirina"}
        good = row("MSGID77", jid, "abobrinha", ago=90, **named)

        def quiet(code: int, **archive):
            self.archive(*archive.pop("rows", [good]), **archive)
            self.assertEqual(self.export(), code)
            for word in secrets:
                self.assertNotIn(word, self.stdout + self.stderr)
            self.assertNotIn("Traceback", self.stderr)

        quiet(0)
        quiet(1, fail={"export": "abobrinha Zefirina"})
        quiet(1, raw={"export": "abobrinha"})
        quiet(1, rows=[{**good, "Text": 77, "Filename": "berinjela"}])
        self.assertIn("AttributeError at line ", self.stderr)
        quiet(1, rows=[good, row("MSGID78", "berinjela 900000000077", "x")])
        self.heartbeat(NOW - timedelta(days=2))
        quiet(1)
        self.path(jid).write_text("berinjela\n")
        quiet(1)
        with mock.patch.object(export, "load", side_effect=RuntimeError("abobrinha 15550177777")):
            quiet(1)
        self.assertRegex(self.stderr, r"^export failed: RuntimeError at line \d+\n$")


class Filter(unittest.TestCase):
    def assert_redacted(self, text: str, expected: str):
        self.assertEqual(export.redact(text), expected)
        self.assertEqual(export.redact(expected), expected)

    def test_login_codes(self):
        for text, expected in (
            ("Seu código de verificação é 482913", "Seu código de verificação é [redacted]"),
            ("G-482913 is your verification code", "[redacted] is your verification code"),
            ("Your code is 482 913. Do not share it", "Your code is [redacted]. Do not share it"),
            ("Use 123-456 como código de segurança.", "Use [redacted] como código de segurança."),
            ("SEU CÓDIGO DE ACESSO: 4821", "SEU CÓDIGO DE ACESSO: [redacted]"),
            ("seu código do banco é 482913", "seu código do banco é [redacted]"),
            ("código: 4821", "código: [redacted]"),
            ("code: AB12CD", "code: [redacted]"),
            ("Não compartilhe este código. 482913", "Não compartilhe este código. [redacted]"),
            ("Do not share this PIN with anyone: 9931", "Do not share this PIN with anyone: [redacted]"),
            ("OTP 552901 válido por 5 minutos", "OTP [redacted] válido por 5 minutos"),
            ("token 88421177", "token [redacted]"),
            ("2FA: X7K29QPA", "2FA: [redacted]"),
            ("Seu código de verificação é _482913_", "Seu código de verificação é _[redacted]_"),
            ("código: _4821_", "código: _[redacted]_"),
            ("Seu código de verificação é 482\u200b913", "Seu código de verificação é [redacted]"),
            ("Your Uber code is 1234. Never share this code.", "Your Uber code is [redacted]. Never share this code."),
            ("Código de acesso: 4821 (11) 98765-4321", "Código de acesso: [redacted] (11) 98765-4321"),
            ("Conta 0000123456. 482913 é o seu código de acesso", "Conta 0000123456. [redacted] é o seu código de acesso"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_passwords(self):
        for text, expected in (
            ("senha do wifi: banana#22", "senha do wifi: [redacted]"),
            ("a senha é Gato2024!", "a senha é [redacted]"),
            ("my password is hunter#two", "my password is [redacted]"),
            ("Senha:\nmelancia\nbeijo", "Senha:\n[redacted]\nbeijo"),
            ("PIN = 12 34\noutra linha", "PIN = [redacted]\noutra linha"),
            ("senha do portão 482913 ok", "senha do portão [redacted] ok"),
            # A second pass must not read the marker as the password and eat the comma.
            ("OTP: minha senha é 123 456, viu", "OTP: minha senha é [redacted], viu"),
            ("PIN 4821", "PIN [redacted]"),
            ("se\u00adnha: banana22", "senha: [redacted]"),
            ("senha 4821.", "senha [redacted]."),
            ("senha do portão 4821", "senha do portão [redacted]"),
            ("*Senha*: banana22", "*Senha*: [redacted]"),
            ("*Senha do wifi*: banana22", "*Senha do wifi*: [redacted]"),
            ("_pin_ *4821*", "_pin_ [redacted]"),
            ("~senha~ é Gato2024!", "~senha~ é [redacted]"),
            ("DB_PASSWORD=hunter22", "DB_PASSWORD=[redacted]"),
            ("Senha\nbanana22", "Senha\n[redacted]"),
            ("senha do wifi\n4821", "senha do wifi\n[redacted]"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_links_and_known_shapes(self):
        ghp = "ghp_" + "a1B2" * 9
        jwt = "eyJhbGciOi.eyJzdWIiOiIx.c2lnbmF0dXJl"
        pem = "-----BEGIN PRIVATE KEY-----\nMIIBVgIBADANBg\n-----END PRIVATE KEY-----"
        for text, expected in (
            (
                "entra: https://example.org/reset?token=a8f3k2m9q1z7x5c3v agora",
                "entra: https://example.org/[redacted] agora",
            ),
            ("https://sam:pw@example.org/verify/0123456789abcdef", "https://[redacted]@example.org/[redacted]"),
            (f"toma {ghp}", "toma [redacted]"),
            ("github_pat_" + "x9_" * 10, "[redacted]"),
            ("chave sk-" + "proj-" + "Z9" * 12, "chave [redacted]"),
            ("AKIA" + "ABCD1234" * 2, "[redacted]"),
            ("xoxb-" + "123456789012-abcdef", "[redacted]"),
            (f"bearer {jwt}", "bearer [redacted]"),
            (f"{pem}\ndepois", "[redacted]\ndepois"),
            ("otpauth://totp/x?secret=JBSWY3DP", "[redacted]"),
            ("https://app.example.com/login?code=8f3k2m9q1z7x5c3v", "https://app.example.com/[redacted]"),
            ("https://example.org/reset?token=qwertyuiopasdfgh", "https://example.org/[redacted]"),
            ("https://example.org/in?code=QwErTyUiOpAsDfGh", "https://example.org/[redacted]"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_what_stays(self):
        for text in (
            "chego às 1430",
            "R$ 1234,00",
            "código de rastreio BR123456789BR",
            "código do produto 12345",
            "CEP 01310-100",
            "a senha é a mesma",
            "minha senha é 45",
            "+1 202 555-0143",
            "reunião em 12/03/2027",
            "https://example.org/login",
            "seu código de acesso chega em 2027-01-01 às 14:30, por R$ 1234 ou 5000 reais",
            "OTP: ligue para +1 202 555 0143",
            "forgot your password? https://example.org/help",
            "verification code: ask at the desk",
            "your code is in the box at sala12",
            "task-force-of-the-neighbourhood",
            "https://example.org/shop?code=PROMO10",
            "spinning 4821 metres",
            "pala\u200bvra sem segredo",
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, text)

    def test_folding_keeps_positions(self):
        text = "Straße İSTANBUL 🌱 ½ Ａ１ ﬁm"
        self.assertEqual(len(export.fold(text)), len(text))
        self.assert_redacted("ß İ 🌱 senha é Gato2024 🌱", "ß İ 🌱 senha é [redacted] 🌱")
        # Typed with combining marks, as some keyboards send it.
        self.assert_redacted("co\u0301digo de verificac\u0327a\u0303o 482913", "código de verificação [redacted]")
        self.assertEqual(export.redact("co\u0301digo"), "co\u0301digo")

    def test_hostile_text_does_not_stall(self):
        started = time.monotonic()
        for text in ("senha " * 3000, "a" * 50_000, "1 " * 20_000, "eyJ" + "a" * 50_000, "code 1234 " * 3000,
                     "http://" * 3000, "-----BEGIN X-----" * 3000, "senha " + " " * 50_000):
            export.redact(text)
        self.assertLess(time.monotonic() - started, 30)

    def test_a_very_long_text_takes_no_time_to_speak_of(self):
        for text in (
            "+1234567;1234;" * 45_000,
            "+1234567;" * 30_000 + "1234;" * 70_000,
            "otp 1234 " * 70_000,
            "a" + "\u3164\u200b" * 300_000,
        ):
            started = time.monotonic()
            export.redact(text[:594_000])
            self.assertLess(time.monotonic() - started, 2, text[:20])


if __name__ == "__main__":
    unittest.main()
