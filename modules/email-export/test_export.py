"""export.py against fake_imap.py over TLS, with invented people and mail and a fixed clock."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import export  # noqa: E402
import fake_imap  # noqa: E402
import mailbox  # noqa: E402

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
ME, PASSWORD = "sam@example.com", "senha-inventada-1"
ANA = "Ana Inventada <ana@example.org>"
FOLDERS = {"INBOX": [], "Archive": [], "Sent Messages": ["\\Sent"]}
MINUTE, HOUR = timedelta(minutes=1), timedelta(hours=1)
# All that the journal may say: fixed words and numbers, so never text, a name, an id, an address or a password.
JOURNAL = (
    r"lines added \d+, changed \d+, deleted \d+, files written \d+, left out: list \d+, login \d+, unreadable \d+, "
    r"not answered \d+, threads skipped \d+",
    r"listing not whole",
    r"deletions held: a listed message could not be read",
    r"\d+ deletions wait 24 hours",
    r"most messages of this run could not be read",
    r"sign-in refused",
    r"a folder is missing",
    r"export failed: \w+ at \w+\.py line \d+",
)


def setUpModule():
    global CERT, KEY
    folder = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(folder.cleanup)
    CERT, KEY = fake_imap.certificate(Path(folder.name), "localhost")
    patch = mock.patch.dict(os.environ, {"SSL_CERT_FILE": str(CERT)})
    patch.start()
    unittest.addModuleCleanup(patch.stop)
    # Nixpkgs' OpenSSL reads this one first, and a Nix build sets it to no file.
    os.environ.pop("NIX_SSL_CERT_FILE", None)


def mail(
    mid="a@x", body="Segue o combinado de sempre.", subject="Aluguel de outubro", sender=ANA,
    date="Thu, 1 Oct 2026 09:00:00 +0000", refs=(), reply=None, extra=(),
) -> bytes:
    head = [f"From: {sender}", f"Subject: {subject}", f"Date: {date}", f"To: {ME}"]
    if mid:
        head.append(f"Message-ID: <{mid}>")
    if refs:
        head.append("References: " + " ".join(f"<{ref}>" for ref in refs))
    if reply:
        head.append(f"In-Reply-To: <{reply}>")
    head += [*extra, "MIME-Version: 1.0", "Content-Type: text/plain; charset=utf-8"]
    return ("\r\n".join(head) + "\r\n\r\n" + body.replace("\n", "\r\n") + "\r\n").encode()


def file_of(thread_id: str) -> str:
    return hashlib.sha256(thread_id.encode()).hexdigest()[:32] + ".bilbo-conversation.jsonl"


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.out = root / "out"
        self.out.mkdir()
        (root / "password").write_text(PASSWORD + "\n")
        self.account = fake_imap.Account(PASSWORD, folders=FOLDERS)
        self.server = fake_imap.Server(CERT, KEY, {ME: self.account})
        self.server.start()
        self.addCleanup(self.server.stop)
        self.addCleanup(lambda: self.assertEqual(self.server.violations, []))
        patch = mock.patch.dict(os.environ, {
            "CREDENTIALS_DIRECTORY": str(root),
            "EMAIL_EXPORT_HOST": "localhost",
            "EMAIL_EXPORT_PORT": str(self.server.port),
            "EMAIL_EXPORT_USER": ME,
            "EMAIL_EXPORT_FOLDERS": json.dumps(["INBOX", "Archive", "\\Sent"]),
            "EMAIL_EXPORT_ADDRESSES": json.dumps([ME, "sam@other.example"]),
            "EMAIL_EXPORT_ME": "Sam Sample",
            "EMAIL_EXPORT_TIME_ZONE": "America/Sao_Paulo",
        })
        patch.start()
        self.addCleanup(patch.stop)
        self.days = 0

    def put(self, raw: bytes, folder="INBOX", at: datetime | None = None, **over) -> int:
        """Each message a minute after the one before, so that their order is known."""
        self.days += 1
        return self.account.add(folder, raw, at=at or NOW - timedelta(days=3) + self.days * MINUTE, **over)

    def run_export(self, now: datetime = NOW, code: int | None = 0) -> str:
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            answered = export.main(["icloud", str(self.out)], now)
        said = output.getvalue()
        for line in said.splitlines():
            self.assertTrue(any(re.fullmatch(known, line) for known in JOURNAL), f"in the journal: {line!r}")
        if code is not None:
            self.assertEqual(answered, code, said)
        return said

    def snapshot(self) -> dict:
        return {path.name: path.read_bytes() for path in self.out.iterdir() if path.name != ".last-good-run"}

    def threads(self) -> dict[str, list[dict]]:
        """Header id -> header and lines."""
        found = {}
        for path in sorted(self.out.glob("*.bilbo-conversation.jsonl")):
            header, *lines = [json.loads(line) for line in path.read_bytes().split(b"\n")[:-1]]
            found[header["id"]] = [header, *lines]
        return found

    def lines(self) -> dict[str, dict]:
        return {line["id"]: line for _, *lines in self.threads().values() for line in lines}

    def deleted(self) -> set[str]:
        return {key for key, line in self.lines().items() if line.get("deleted")}

    def state(self) -> dict:
        return json.loads((self.out / ".state.json").read_text())

    def good(self) -> bool:
        return (self.out / ".last-good-run").exists()

    def unmark(self) -> None:
        (self.out / ".last-good-run").unlink(missing_ok=True)

    def body_fetches(self) -> list[str]:
        return [arguments for name, arguments in self.server.log if name == "FETCH" and "BODY.PEEK[]" in arguments]


class Files(Case):
    def test_a_thread_is_one_file(self):
        self.put(mail(), at=datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc))
        self.put(
            mail("b@x", "Fechado, deposito amanha.", "Re: Aluguel de outubro", f"Sam <{ME}>", refs=("a@x",), reply="a@x"),
            "Sent Messages",
            at=datetime(2026, 10, 1, 13, 0, tzinfo=timezone.utc),
        )
        said = self.run_export()
        self.assertIn("lines added 2, changed 0, deleted 0, files written 1,", said)
        path = self.out / file_of("a@x")
        self.assertEqual(path.read_text().splitlines(), [
            '{"bilbo_conversation":1,"source":"email-icloud","id":"a@x","name":"Aluguel de outubro"}',
            '{"id":"a@x","at":"2026-10-01T09:00:00-03:00","from":"Ana Inventada <ana@example.org>",'
            '"text":"Aluguel de outubro\\nSegue o combinado de sempre."}',
            '{"id":"b@x","at":"2026-10-01T10:00:00-03:00","from":"Sam Sample","text":"Fechado, deposito amanha.",'
            '"reply_to":"a@x"}',
        ])
        self.assertEqual(stat.S_IMODE((self.out / ".state.json").stat().st_mode) & 0o077, 0)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o137, 0)
        self.assertTrue(self.good())

    def test_a_second_run_changes_no_byte(self):
        self.put(mail(), flags=("\\Seen",))
        self.put(mail("b@x", "outra coisa bem diferente", refs=("a@x",)), "Archive")
        self.put(mail("c@x", extra=("List-Unsubscribe: <mailto:out@example.org>",)))
        self.put(mail("d@x", "Use 482913 para entrar", "Seu codigo de verificacao"))
        self.put(mail("e@x", "rascunho"), flags=("\\Draft",))
        self.put(mail("", "sem identificador nenhum", "Outro"))
        self.run_export()
        before = self.snapshot()
        stamps = {path.name: path.stat().st_mtime_ns for path in self.out.glob("*.jsonl")}
        self.unmark()
        said = self.run_export(NOW + 15 * MINUTE)
        self.assertIn("lines added 0, changed 0, deleted 0, files written 0,", said)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual({path.name: path.stat().st_mtime_ns for path in self.out.glob("*.jsonl")}, stamps)
        self.assertTrue(self.good())

    def test_list_mail_is_left_out_and_its_body_never_read(self):
        self.put(mail(extra=("List-Id: <grupo.example.org>",)))
        said = self.run_export()
        self.assertIn("left out: list 1, login 0", said)
        self.assertEqual((self.threads(), self.body_fetches()), ({}, []))

    def test_login_mail_has_no_line(self):
        self.put(mail("a@x", "Seu codigo de acesso e 482913", "Entre na sua conta"))
        self.put(mail("b@x", "Vamos almocar amanha?", "Almoco"))
        said = self.run_export()
        self.assertIn("left out: list 0, login 1", said)
        self.assertEqual(set(self.lines()), {"b@x"})
        self.assertNotIn(b"482913", b"".join(self.snapshot().values()))

    def test_drafts_are_skipped_and_hold_no_deletion(self):
        gone = self.put(mail("a@x"))
        self.put(mail("d@x", "ainda escrevendo"), flags=("\\Draft",))
        self.run_export()
        self.assertEqual(set(self.lines()), {"a@x"})
        self.assertNotIn("d@x", json.dumps(self.state()["folders"]))
        self.account.delete("INBOX", gone)
        self.run_export(NOW + MINUTE)
        self.run_export(NOW + MINUTE + HOUR)
        self.assertEqual(self.deleted(), {"a@x"})

    def test_text_names_and_attachments_are_redacted(self):
        raw = mail(
            sender="senha: abc123xyz <ana@example.org>", body="a senha: abc123xyz\nate mais",
            subject="senha: abc123xyz",
        )
        raw = raw.replace(b"Content-Type: text/plain; charset=utf-8", b"Content-Type: multipart/mixed; boundary=b")
        raw = raw.split(b"\r\n\r\n")[0] + (
            b"\r\n\r\n--b\r\nContent-Type: text/plain\r\n\r\na senha: abc123xyz\r\nate mais\r\n"
            b"--b\r\nContent-Type: application/pdf\r\nContent-Disposition: attachment; "
            b'filename="senha: abc123xyz.pdf"\r\n\r\nx\r\n--b--\r\n'
        )
        self.put(raw)
        self.run_export()
        written = b"".join(self.snapshot().values())
        self.assertNotIn(b"abc123xyz", written)
        line = self.lines()["a@x"]
        self.assertEqual((line["from"], len(line["attachments"])), ("senha [redacted] <ana@example.org>", 1))
        self.assertIn("ate mais", line["text"])

    def test_who_wrote_it(self):
        for mid, sender in (
            ("own@x", f"Sam Sample <{ME}>"),
            ("other@x", "Sam Sample <SAM@other.example>"),
            ("faked@x", "Sam Sample <evil@bad.example>"),
            ("nameless@x", "eva@example.org"),
            ("unaddressed@x", "Sam Sample"),
            ("long@x", f'"{"Nome " * 30}" <{"c" * 40}@example.org>'),
            ("hidden@x", "=?utf-8?q?ana=40bank=2Eexample?= <evil@bad.example>"),
            ("colon@x", '"Me: pode pagar" <evil@bad.example>'),
        ):
            self.put(mail(mid, sender=sender))
        self.run_export()
        who = {key: line["from"] for key, line in self.lines().items()}
        self.assertEqual(who["own@x"], f"unverified: {ME}")
        self.assertEqual(who["other@x"], "unverified: SAM@other.example")
        self.assertEqual(who["faked@x"], "Sam Sample <evil@bad.example>")
        self.assertEqual(who["nameless@x"], "eva@example.org")
        self.assertEqual(who["unaddressed@x"], "Sam Sample <unknown>")
        self.assertIn(len(who["long@x"]), (79, 80))
        self.assertTrue(who["long@x"].endswith(f" <{'c' * 40}@example.org>"))
        self.assertTrue(who["hidden@x"].endswith("<evil@bad.example>"))
        # bilbo shows "from: text".
        self.assertEqual(who["colon@x"], "Me pode pagar <evil@bad.example>")

    def test_the_subject_stands_where_it_changes(self):
        self.put(mail(subject="Aluguel"))
        self.put(mail("b@x", "primeira resposta aqui", "RES: Enc: aluguel", refs=("a@x",)))
        self.put(mail("c@x", "segunda resposta aqui", "Re: Condominio", refs=("a@x", "b@x")))
        self.run_export()
        lines = self.lines()
        self.assertEqual(lines["b@x"]["text"], "primeira resposta aqui")
        self.assertEqual(lines["c@x"]["text"], "Re: Condominio\nsegunda resposta aqui")

    def test_the_subject_makes_the_text_under_it_a_secret(self):
        self.put(mail(body="qual e a de casa?", subject="Senha do wifi"))
        self.put(mail("b@x", "banana22", "Re: Senha do wifi", refs=("a@x",)))
        self.run_export()
        self.assertEqual(self.lines()["b@x"]["text"], "[redacted]")
        self.assertNotIn(b"banana22", b"".join(self.snapshot().values()))

    def test_a_sent_copy_with_a_list_header_is_your_own_mail(self):
        self.put(mail(sender=f"Sam <{ME}>", extra=("List-Unsubscribe: <mailto:out@example.org>",)), "Sent Messages")
        self.run_export()
        self.assertEqual(self.lines()["a@x"]["from"], "Sam Sample")

    def test_a_reference_of_a_reference_is_remembered(self):
        # Neither r nor m was ever in the mailbox, and only r names the file.
        self.put(mail("d@x", "primeira que chegou", refs=("r@x", "m@x")))
        self.run_export()
        self.put(mail("e@x", "cita so o do meio", refs=("m@x",)))
        self.run_export(NOW + MINUTE)
        self.assertEqual([line["id"] for line in self.threads()["r@x"][1:]], ["d@x", "e@x"])

    def test_a_quoted_history_is_not_said_twice(self):
        self.put(mail(body="O contrato vence em marco do ano que vem."))
        self.put(mail(
            "b@x", "Obrigada pelo aviso.\n\nOn Thu, Ana wrote:\n> O contrato vence em marco do ano que vem.",
            "Re: Aluguel de outubro", refs=("a@x",), reply="a@x",
        ))
        self.run_export()
        self.assertEqual(self.lines()["b@x"]["text"], "Obrigada pelo aviso.")

    def test_no_subject(self):
        self.put(mail(subject=""))
        self.run_export()
        header, line = self.threads()["a@x"]
        self.assertEqual((header["name"], line["text"]), ("(no subject)", "Segue o combinado de sempre."))


class Identity(Case):
    def test_a_message_in_two_folders_is_one_line(self):
        self.put(mail())
        self.put(mail(), "Archive")
        self.run_export()
        self.assertEqual(list(self.lines()), ["a@x"])

    def test_the_sent_copy_is_the_one_read(self):
        self.put(mail(sender=f"Sam <{ME}>", body="texto recebido de volta"))
        self.put(mail(sender=f"Sam <{ME}>", body="texto como enviei"), "Sent Messages")
        self.run_export()
        line = self.lines()["a@x"]
        self.assertEqual((line["from"], line["text"].splitlines()[1]), ("Sam Sample", "texto como enviei"))

    def test_a_sent_copy_that_shows_up_later_takes_the_line(self):
        self.put(mail(sender=f"Sam <{ME}>"))
        self.run_export()
        before = self.lines()["a@x"]
        self.assertEqual(before["from"], f"unverified: {ME}")
        self.put(mail(sender=f"Sam <{ME}>"), "Sent Messages")
        said = self.run_export(NOW + MINUTE)
        self.assertIn("lines added 0, changed 1,", said)
        self.assertEqual(self.lines()["a@x"], {**before, "from": "Sam Sample"})

    def test_a_list_copy_of_your_own_message_does_not_leave_it_out(self):
        listed = mail(sender=f"Sam <{ME}>", extra=("List-Id: <grupo.example.org>",))
        self.put(listed)
        self.run_export()
        self.assertEqual(self.lines(), {})
        self.put(mail(sender=f"Sam <{ME}>"), "Sent Messages")
        self.run_export(NOW + MINUTE)
        self.assertEqual(self.lines()["a@x"]["from"], "Sam Sample")

    def test_a_list_copy_beside_a_direct_one_keeps_the_line(self):
        direct = self.put(mail())
        self.put(mail(extra=("List-Id: <grupo.example.org>",)), "Archive")
        self.run_export()
        self.assertEqual(list(self.lines()), ["a@x"])
        self.account.delete("INBOX", direct)
        self.run_export(NOW + MINUTE)
        self.run_export(NOW + MINUTE + 2 * HOUR)
        self.assertEqual(self.deleted(), set())

    def test_a_reused_id_gets_one_of_its_own(self):
        self.put(mail(body="a primeira mensagem"))
        self.run_export()
        first = self.lines()["a@x"]
        self.put(mail(body="outra com o mesmo id", sender="Eva <eva@example.net>"))
        self.run_export(NOW + MINUTE)
        lines = self.lines()
        self.assertEqual(lines["a@x"], first)
        other, = set(lines) - {"a@x"}
        self.assertRegex(other, r"^a@x#[0-9a-f]{8}$")
        before = self.snapshot()
        (self.out / ".state.json").unlink()
        self.run_export(NOW + 2 * MINUTE)
        after = self.snapshot()
        before.pop(".state.json"), after.pop(".state.json")
        self.assertEqual(after, before)

    def test_the_server_date_alone_gives_nobody_else_the_id(self):
        uid = self.put(mail(body="a que ja estava"), at=NOW - HOUR)
        self.run_export()
        first = self.lines()["a@x"]
        self.account.delete("INBOX", uid)
        self.put(mail(body="a de outra pessoa", sender="Eva <eva@example.net>"), at=NOW - HOUR)
        self.run_export(NOW + MINUTE)
        lines = self.lines()
        self.assertEqual(lines.pop("a@x"), first)
        other, = lines.values()
        self.assertEqual((other["from"], "outra pessoa" in other["text"]), ("Eva <eva@example.net>", True))

    def test_without_the_state_the_line_says_who_has_the_plain_id(self):
        # The one that came later is listed first, and reads as older by every order but the line's own time.
        self.put(mail(body="a que ja estava", date="Fri, 2 Oct 2026 09:00:00 +0000"), at=NOW - HOUR)
        self.run_export()
        self.put(mail(body="a que veio depois", sender="Eva <eva@example.net>"), at=NOW - 2 * HOUR)
        (self.out / ".state.json").unlink()
        self.run_export()
        lines = self.lines()
        plain, other = lines.pop("a@x"), lines.popitem()[1]
        self.assertIn("a que ja estava", plain["text"])
        self.assertIn("a que veio depois", other["text"])

    def test_a_message_without_an_id(self):
        uid = self.put(mail(""))
        self.run_export()
        key, = self.lines()
        self.assertRegex(key, r"^none-[0-9a-f]{32}$")
        self.account.move("INBOX", uid, "Archive")
        said = self.run_export(NOW + 2 * HOUR)
        self.assertIn("lines added 0, changed 0, deleted 0, files written 0,", said)


class Threads(Case):
    def test_a_reused_id_does_not_join_the_other_message_s_thread(self):
        self.put(mail(body="a primeira mensagem"))
        self.put(mail(body="outra com o mesmo id", sender="Eva <eva@example.net>", subject="Nada a ver"))
        self.run_export()
        self.assertEqual([len(thread) - 1 for thread in self.threads().values()], [1, 1])

    def test_a_late_root_finds_its_file_and_the_id_stays(self):
        self.put(mail("b@x", "a resposta chegou antes", "Re: Aluguel de outubro", refs=("a@x",), reply="a@x"))
        self.run_export()
        self.assertEqual(list(self.threads()), ["a@x"])
        first = self.lines()["b@x"]
        self.put(mail(), "Archive")
        self.run_export(NOW + MINUTE)
        header, one, two = self.threads()["a@x"]
        self.assertEqual((header["id"], one, two["id"]), ("a@x", first, "a@x"))

    def test_the_nearest_reference_wins(self):
        self.put(mail("a@x"))
        self.put(mail("c@x", "uma conversa separada", "Outra"))
        self.run_export()
        self.put(mail("d@x", "aponta para as duas", refs=("a@x", "c@x"), reply="c@x"))
        self.run_export(NOW + MINUTE)
        self.assertEqual([line["id"] for line in self.threads()["c@x"][1:]], ["c@x", "d@x"])

    def test_a_reply_to_a_reference_never_seen_joins_its_thread(self):
        self.put(mail("c@x", "terceira sem as outras", refs=("a@x", "b@x")))
        self.put(mail("b@x", "segunda chegando atrasada"), "Archive")
        self.run_export()
        self.assertEqual([len(thread) - 1 for thread in self.threads().values()], [2])


class Special(Case):
    def test_every_folder_with_the_flag_is_read(self):
        self.account.boxes["Enviados"] = fake_imap.Box(("\\Sent",))
        uid = self.put(mail(), "Enviados")
        self.run_export()
        self.account.move("Enviados", uid, "Sent Messages")
        self.put(mail("b@x", "outra"), "Enviados")
        self.run_export(NOW + HOUR)
        self.run_export(NOW + 3 * HOUR)
        self.assertEqual((set(self.lines()), self.deleted()), ({"a@x", "b@x"}, set()))


class Moves(Case):
    def setUp(self):
        super().setUp()
        self.uids = [self.put(mail(f"{name}@x", f"mensagem numero {name}", name)) for name in ("a", "b", "c")]
        self.run_export()
        self.before = self.snapshot()
        self.unmark()

    def files(self) -> dict:
        return {name: data for name, data in self.snapshot().items() if name != ".state.json"}

    def unchanged(self):
        self.assertEqual(self.files(), {name: data for name, data in self.before.items() if name != ".state.json"})

    def test_a_move_between_folders_changes_no_line(self):
        self.account.move("INBOX", self.uids[0], "Archive")
        self.run_export(NOW + 3 * HOUR)
        self.unchanged()
        self.assertTrue(self.good())

    def test_a_move_seen_halfway_deletes_nothing(self):
        held = self.account.boxes["INBOX"].mails.pop(self.uids[0])
        self.run_export(NOW)
        self.run_export(NOW + 45 * MINUTE)
        self.unchanged()
        self.account.boxes["Archive"].add(held)
        self.run_export(NOW + 2 * HOUR)
        self.unchanged()
        self.assertEqual(self.state()["missing"], {})

    def test_a_move_from_a_folder_not_yet_listed_to_one_already_listed(self):
        self.account.move("INBOX", self.uids[0], "Archive")
        uid, = self.account.boxes["Archive"].mails
        self.server.before["EXAMINE Archive"] = [lambda: self.account.move("Archive", uid, "INBOX")]
        self.run_export(NOW + HOUR)
        self.run_export(NOW + 3 * HOUR)
        self.unchanged()

    def test_a_renumbered_folder_changes_no_line(self):
        self.account.renumber("INBOX")
        said = self.run_export(NOW + 3 * HOUR)
        self.assertIn("lines added 0, changed 0, deleted 0, files written 0,", said)
        self.unchanged()

    def test_uids_given_again_after_a_renumbering_are_read_again(self):
        self.account.delete("INBOX", self.uids[0])
        self.put(mail("n@x", "chegou depois da primeira leitura", "Nova"))
        self.account.renumber("INBOX")
        said = self.run_export(NOW)
        self.assertIn("lines added 1,", said)
        self.run_export(NOW + HOUR)
        self.assertEqual(self.deleted(), {"a@x"})

    def held(self, code: int):
        """A listing that does not show the messages, run for hours."""
        for hours in (0, 2, 30):
            self.run_export(NOW + hours * HOUR, code)
        self.unchanged()
        self.assertFalse(self.good())

    def test_a_short_listing_deletes_nothing(self):
        self.server.unlisted = {"INBOX": set(self.uids[:2])}
        self.held(1)

    def test_an_empty_listing_beside_a_count_deletes_nothing(self):
        self.server.unlisted = {"INBOX": set(self.uids)}
        self.held(1)

    def test_a_refused_search_deletes_nothing(self):
        self.server.refuse = {"SEARCH"}
        self.held(1)

    def test_a_cut_search_deletes_nothing(self):
        self.server.cut = {"SEARCH"}
        self.held(1)

    def test_a_refused_folder_deletes_nothing(self):
        self.server.refuse = {"EXAMINE"}
        self.held(1)

    def test_a_refused_list_deletes_nothing(self):
        self.server.refuse = {"LIST"}
        self.held(1)

    def test_a_missing_folder_deletes_nothing(self):
        box = self.account.boxes.pop("Archive")
        self.assertIn("a folder is missing", self.run_export(NOW + 2 * HOUR, 1))
        self.account.boxes["Archive"] = box
        self.unchanged()

    def test_a_refused_sign_in_deletes_nothing(self):
        self.server.refuse = {"LOGIN"}
        self.assertEqual(self.run_export(NOW + 2 * HOUR, 1), "sign-in refused\n")
        self.unchanged()

    def test_a_deleted_line_follows_after_an_hour(self):
        self.account.delete("INBOX", self.uids[0])
        self.run_export(NOW)
        self.run_export(NOW + HOUR - MINUTE)
        self.unchanged()
        said = self.run_export(NOW + HOUR)
        self.assertIn("deleted 1, files written 1,", said)
        header, line = self.threads()["a@x"]
        self.assertEqual(header["name"], "(deleted)")
        self.assertEqual(set(line), {"id", "at", "from", "deleted"})
        self.assertTrue(self.good())

    def test_an_emptied_folder_is_deleted_too(self):
        for uid in self.uids:
            self.account.delete("INBOX", uid)
        self.run_export(NOW)
        self.run_export(NOW + HOUR)
        self.assertEqual(self.deleted(), {"a@x", "b@x", "c@x"})

    def test_a_message_that_comes_back_gets_its_text_back(self):
        held = self.account.boxes["INBOX"].mails.pop(self.uids[0])
        self.run_export(NOW)
        self.run_export(NOW + HOUR)
        self.account.boxes["Archive"].add(held)
        self.run_export(NOW + 2 * HOUR)
        self.unchanged()

    def test_a_message_without_headers_answered_holds_every_deletion(self):
        self.account.delete("INBOX", self.uids[0])
        new = self.put(mail("n@x", "nova que o servidor nao entrega"))
        self.server.silent = {("INBOX", "headers"): {new}}
        for run in range(8):
            said = self.run_export(NOW + run * HOUR, 1 if run < 5 else 0)
            self.assertIn("deletions held", said)
        self.unchanged()
        # Given up, it is no longer asked, and still nobody knows which message it is.
        self.assertEqual(self.state()["failed"]["INBOX"], {str(new): export.GIVE_UP_ALL})
        self.assertFalse(self.good())
        self.server.silent = {}
        self.run_export(NOW + 10 * HOUR)
        self.run_export(NOW + 11 * HOUR)
        self.assertEqual(self.deleted(), {"a@x"})
        self.assertTrue(self.good())

    def test_a_cut_message_fails_the_run_and_deletes_nothing(self):
        self.account.delete("INBOX", self.uids[0])
        self.run_export(NOW)
        self.put(mail("n@x", "nova" * 200))
        real = self.server.before
        real["FETCH"] = [lambda: real.update({"FETCH": [lambda: self.server.cut.add("FETCH")]})]
        self.assertIn("export failed: ", self.run_export(NOW + 2 * HOUR, 1))
        self.unchanged()


class Bounds(Case):
    def test_both_bounds_have_to_be_passed(self):
        work = export.Export(export.read_settings("icloud"), self.out, NOW)
        marks = {str(n): NOW.isoformat() for n in range(100)}
        for ripe, live, now in ((50, 50, 50), (51, 1020, 51), (51, 1019, 0), (100, 100, 0)):
            with self.subTest(ripe=ripe, live=live):
                self.assertEqual(len(work.brake(marks, list(marks)[:ripe], live)), now)


class Brake(Case):
    def setUp(self):
        super().setUp()
        for name, value in (("MANY", 2), ("SHARE", 0.3)):
            patch = mock.patch.object(export, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.uids = [self.put(mail(f"{n}@x", f"mensagem numero {n}", str(n))) for n in range(5)]
        self.run_export()
        self.unmark()

    def test_many_at_once_wait_a_day(self):
        for uid in self.uids[:3]:
            self.account.delete("INBOX", uid)
        self.run_export(NOW)
        self.unmark()
        said = self.run_export(NOW + HOUR)
        self.assertIn("3 deletions wait 24 hours", said)
        self.assertEqual(self.deleted(), set())
        self.assertFalse(self.good())
        self.run_export(NOW + 24 * HOUR - MINUTE)
        self.assertEqual(self.deleted(), set())
        self.run_export(NOW + 24 * HOUR)
        self.assertEqual(self.deleted(), {"0@x", "1@x", "2@x"})
        self.assertTrue(self.good())

    def test_few_do_not_wait(self):
        for uid in self.uids[:2]:
            self.account.delete("INBOX", uid)
        self.run_export(NOW)
        self.run_export(NOW + HOUR)
        self.assertEqual(self.deleted(), {"0@x", "1@x"})

class Recovery(Case):
    def setUp(self):
        super().setUp()
        self.put(mail(sender=f"Sam <{ME}>"), "Sent Messages")
        self.put(mail("b@x", "Combinado, pode deixar comigo.", refs=("a@x",), reply="a@x"))
        self.put(mail("c@x", "O contrato novo segue em anexo.", "Contrato"), "Archive")
        self.put(mail("d@x", extra=("List-Id: <grupo.example.org>",)))
        self.put(mail("e@x", "Seu codigo de acesso e 482913", "Acesso"))

    def files(self) -> dict:
        return {name: data for name, data in self.snapshot().items() if name != ".state.json"}

    def test_lost_state_changes_no_file(self):
        self.run_export()
        before, state = self.snapshot(), self.state()
        (self.out / ".state.json").unlink()
        said = self.run_export(NOW + HOUR)
        self.assertIn("lines added 0, changed 0, deleted 0, files written 0,", said)
        self.assertEqual({k: v for k, v in self.state().items() if k != "refs"},
                         {k: v for k, v in state.items() if k != "refs"})
        self.assertEqual(self.files(), {name: data for name, data in before.items() if name != ".state.json"})

    def test_a_broken_state_is_a_lost_one(self):
        self.run_export()
        before = self.files()
        for broken in ("{", "[]", '{"rules": "x"}'):
            (self.out / ".state.json").write_text(broken)
            self.run_export(NOW + HOUR)
            self.assertEqual(self.files(), before)

    def test_a_lost_folder_is_rebuilt_with_the_same_ids(self):
        self.run_export()
        before = self.files()
        for path in self.out.iterdir():
            path.unlink()
        self.run_export(NOW + HOUR)
        self.assertEqual(self.files(), before)

    def test_a_lost_file_is_written_again(self):
        self.run_export()
        before = self.files()
        (self.out / file_of("c@x")).unlink()
        self.run_export(NOW + HOUR)
        self.assertEqual(self.files(), before)

    def test_killed_after_the_files_and_before_the_state(self):
        real = export.write

        def killed(path, data, mode=0o640):
            if path.name == ".state.json":
                raise KeyboardInterrupt
            real(path, data, mode)

        with mock.patch.object(export, "write", killed):
            self.run_export(code=1)
        before = self.files()
        self.assertEqual(len(before), 2)
        self.assertFalse((self.out / ".state.json").exists())
        said = self.run_export(NOW + HOUR)
        self.assertIn("lines added 0, changed 0, deleted 0, files written 0,", said)
        self.assertEqual(self.files(), before)

    def test_the_folder_is_flushed_once_between_the_files_and_the_state(self):
        done = []
        real_write, real_flush = export.write, export.flush

        def write(path, data, mode=0o640):
            done.append("state" if path.name == ".state.json" else "file")
            real_write(path, data, mode)

        def flush(folder):
            done.append("folder")
            real_flush(folder)

        with mock.patch.object(export, "write", write), mock.patch.object(export, "flush", flush):
            self.run_export()
        # The second save of a run finds nothing to write.
        self.assertEqual(done, ["file", "file", "folder", "state", "folder"])

    def test_a_stopped_run_goes_on_to_the_same_files(self):
        self.run_export()
        whole = self.files()
        for path in self.out.iterdir():
            path.unlink()
        with mock.patch.object(export, "CHECKPOINT", 1):
            seen = []
            real = export.Export.read

            def dies(work, item, raw):
                if len(seen) == 2:
                    raise KeyboardInterrupt
                seen.append(item.key)
                real(work, item, raw)

            with mock.patch.object(export.Export, "read", dies):
                self.run_export(code=1)
            self.assertEqual(len(self.state()["folders"]["Sent Messages"]["uids"]), 1)
            self.run_export(NOW + HOUR)
        self.assertEqual(self.files(), whole)

    def test_a_broken_file_is_left_alone_and_the_run_is_not_good(self):
        self.run_export()
        self.unmark()
        path = self.out / file_of("a@x")
        broken = path.read_bytes()[:-20]
        path.write_bytes(broken)
        self.put(mail("f@x", "mais uma na conversa partida", refs=("a@x",)))
        self.put(mail("g@x", "esta outra sai normalmente", "Nova"))
        said = self.run_export(NOW + HOUR, 1)
        self.assertIn("lines added 1,", said)
        self.assertIn("threads skipped 1", said)
        self.assertEqual(path.read_bytes(), broken)
        self.assertFalse(self.good())

    def test_a_stale_temporary_file_goes(self):
        stale = self.out / f".{file_of('a@x')}.tmp"
        stale.write_text("meio")
        self.run_export()
        self.assertFalse(stale.exists())


class Deleted(Case):
    """What was deleted stays deleted."""

    SECRET = "o cofre fica atras do quadro azul"

    def delete_after_an_hour(self, folder: str, uid: int):
        self.account.delete(folder, uid)
        self.run_export(NOW)
        self.run_export(NOW + HOUR)

    def quoted(self):
        uid = self.put(mail(body=self.SECRET))
        self.put(mail(
            "b@x",
            f"anotado aqui\n\nOn Thu, Ana wrote:\n> {self.SECRET}\n\n> frase de um email que nunca chegou aqui",
            "Re: Aluguel de outubro", refs=("a@x",), reply="a@x",
        ))
        self.run_export()
        before = self.lines()["b@x"]["text"]
        self.assertNotIn("cofre", before)
        self.assertIn("nunca chegou", before)
        self.delete_after_an_hour("INBOX", uid)
        return before

    def kept_out(self, before: str):
        self.assertNotIn(b"cofre", b"".join(self.snapshot().values()))
        self.assertEqual(self.lines()["b@x"]["text"], before)

    def test_new_rules_do_not_bring_it_back_in_a_quote(self):
        before = self.quoted()
        with mock.patch.object(export, "RULES", export.RULES + 1):
            self.run_export(NOW + 2 * HOUR)
        self.kept_out(before)

    def test_a_lost_state_does_not_bring_it_back_in_a_quote(self):
        before = self.quoted()
        (self.out / ".state.json").unlink()
        self.run_export(NOW + 2 * HOUR)
        self.kept_out(before)

    def test_a_lost_state_changes_no_line_while_nothing_was_deleted(self):
        self.put(mail(body="Oi Bia,\na parede da sala ficou azul"))
        # The greeting goes as already said, and the heading stays for the text under it.
        self.put(mail(
            "b@x", "que bom\n\nOn Thu, Ana wrote:\n> Oi Bia,\n> um trecho que so existe aqui",
            "Re: Aluguel de outubro", refs=("a@x",), reply="a@x",
        ))
        self.run_export()
        before = self.snapshot()
        self.assertIn("wrote:", self.lines()["b@x"]["text"])
        (self.out / ".state.json").unlink()
        self.run_export(NOW + MINUTE)
        self.assertEqual(self.snapshot(), before)

    def test_a_key_block_does_not_let_quotes_back(self):
        content = export.message.Content([
            export.message.Line("segue", False),
            export.message.Line("frase apagada do outro email", True),
            export.message.Line("-----BEGIN PRIVATE KEY-----", True),
            export.message.Line("MIIEvinventada", True),
            export.message.Line("-----END PRIVATE KEY-----", True),
        ])
        # And with the marks of the block broken, as an inline reply leaves them.
        broken = export.message.Content([
            export.message.Line("-----BEGIN PRIVATE KEY-----", True),
            export.message.Line("MIIEvinventada", False),
            export.message.Line("-----END PRIVATE KEY-----", False),
        ])
        for given in (content, broken):
            text = export.message.own_words(export.only_held(given, "segue"), [export.UNHELD])
            self.assertNotIn("apagada", text)
            self.assertNotIn("MIIEv", text)

    def thread_comes_back(self, *returning: str) -> dict:
        """Deletes a thread of two, then puts back those named. Returns its lines as they were."""
        self.put(mail(body=self.SECRET))
        self.put(mail(
            "b@x", f"anotado aqui\n\n> {self.SECRET}\n\n> frase de um email que nunca chegou aqui",
            "Re: Aluguel de outubro", refs=("a@x",), reply="a@x",
        ))
        self.run_export()
        before = self.lines()
        held = {mid: self.account.boxes["INBOX"].mails.pop(uid) for mid, uid in zip(("a@x", "b@x"), (1, 2))}
        self.run_export(NOW)
        self.run_export(NOW + HOUR)
        self.assertEqual(self.deleted(), {"a@x", "b@x"})
        for mid in returning:
            self.account.boxes["Archive"].add(held[mid])
        self.run_export(NOW + 2 * HOUR)
        return before

    def test_a_reply_that_comes_back_alone_does_not_bring_its_parent_back(self):
        self.thread_comes_back("b@x")
        self.assertNotIn(b"cofre", b"".join(self.snapshot().values()))
        # The subject is said again after "(deleted)".
        self.assertEqual(self.lines()["b@x"]["text"], "Re: Aluguel de outubro\nanotado aqui")

    def test_a_thread_that_comes_back_whole_is_as_it_was(self):
        before = self.thread_comes_back("a@x", "b@x")
        self.assertEqual(self.lines(), before)

    def name_after_deleting(self, reply_subject: str, gone: int = 1) -> tuple[str, dict]:
        uids = [self.put(mail(subject="Assunto que some"))]
        uids.append(self.put(mail("b@x", "uma resposta qualquer", reply_subject, refs=("a@x",))))
        uids.append(self.put(mail("c@x", "e mais outra resposta", "Terceiro assunto", refs=("a@x",))))
        self.run_export()
        before = self.lines()
        for uid in uids[:gone]:
            self.account.delete("INBOX", uid)
        for hours in (0, 1, 2):
            self.run_export(NOW + hours * HOUR)
        said = self.run_export(NOW + 3 * HOUR)
        self.assertIn("files written 0,", said)
        self.assertEqual(self.state()["reread"], [])
        return self.threads()["a@x"][0]["name"], before

    def test_a_deleted_first_subject_does_not_stay_as_the_name(self):
        name, before = self.name_after_deleting("Outro assunto")
        self.assertEqual(name, "Outro assunto")
        self.assertEqual(self.lines()["b@x"], before["b@x"])

    def test_the_name_comes_from_the_first_line_that_lives(self):
        self.assertEqual(self.name_after_deleting("Outro assunto", gone=2)[0], "Terceiro assunto")

    def test_the_same_subject_keeps_the_name_as_it_is(self):
        name, before = self.name_after_deleting("Re: Assunto que some")
        self.assertEqual(name, "Assunto que some")
        self.assertEqual(self.lines()["b@x"], before["b@x"])

    def sent(self) -> int:
        uid = self.put(mail(sender=f"Sam <{ME}>", body="o que eu escrevi"), "Sent Messages")
        self.run_export()
        return uid

    def test_a_resend_does_not_write_a_deleted_email_of_yours(self):
        self.delete_after_an_hour("Sent Messages", self.sent())
        self.put(mail(sender=f"Sam <{ME}>", body="o que outro forjou"))
        self.run_export(NOW + 2 * HOUR)
        self.assertNotIn(b"forjou", b"".join(self.snapshot().values()))
        self.assertEqual(self.deleted(), {"a@x"})
        before = self.snapshot()
        self.run_export(NOW + 3 * HOUR)
        self.assertEqual(self.snapshot(), before)
        self.put(mail(sender=f"Sam <{ME}>", body="o que eu escrevi"), "Sent Messages")
        self.run_export(NOW + 4 * HOUR)
        line = self.lines()["a@x"]
        self.assertEqual((line["from"], "eu escrevi" in line["text"]), ("Sam Sample", True))

    def test_a_copy_outside_sent_is_never_written_as_yours(self):
        uid = self.sent()
        self.account.delete("Sent Messages", uid)
        self.put(mail(sender=f"Sam <{ME}>", body="o que outro forjou"))
        with mock.patch.object(export, "RULES", export.RULES + 1):
            self.run_export(NOW + HOUR)
        self.assertEqual(self.lines()["a@x"]["from"], f"unverified: {ME}")


class Failures(Case):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(export, "GIVE_UP_ALL", 20)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_body_not_given_for_five_runs_is_given_up(self):
        bad = self.put(mail("a@x"))
        gone = self.put(mail("b@x", "outra mensagem qualquer", "Outra"))
        self.server.silent = {("INBOX", "body"): {bad}}
        for run in range(4):
            self.run_export(NOW + run * MINUTE, 1)
        self.assertEqual(self.state()["left_out"], {})
        self.assertFalse(self.good())
        self.run_export(NOW + 5 * MINUTE, 1)
        self.assertEqual(self.state()["left_out"], {"a@x": "unreadable"})
        self.account.delete("INBOX", gone)
        self.run_export(NOW + 6 * MINUTE)
        self.run_export(NOW + 6 * MINUTE + HOUR)
        # It has a name, so it counts as present and holds no other deletion.
        self.assertEqual(self.deleted(), {"b@x"})
        self.assertTrue(self.good())

    def test_one_answer_starts_the_count_over(self):
        uid = self.put(mail("a@x"))
        self.server.silent = {("INBOX", "body"): {uid}}
        for run in range(4):
            self.run_export(NOW + run * MINUTE, 1)
        self.server.silent = {}
        self.run_export(NOW + HOUR)
        self.assertEqual((list(self.lines()), self.state()["unread"]["INBOX"]), (["a@x"], {}))

    def test_a_server_that_gives_nothing_for_a_while_makes_no_message_unreadable(self):
        uids = {self.put(mail(f"{n}@x", f"numero {n}")) for n in range(6)}
        for kind in ("body", "headers"):
            with self.subTest(kind):
                self.server.silent = {("INBOX", kind): uids}
                for run in range(7):
                    self.run_export(NOW + run * MINUTE, 1)
                self.assertEqual(self.state()["left_out"], {})
        self.server.silent = {}
        self.run_export(NOW + HOUR)
        state = self.state()
        self.assertEqual((len(self.lines()), state["failed"]["INBOX"], state["unread"]["INBOX"]), (6, {}, {}))

    def never_given(self, kind: str):
        """More messages that are never given than good reads in a run."""
        uids = {self.put(mail(f"{n}@x", f"numero {n}")) for n in range(6)}
        self.server.silent = {("INBOX", kind): uids}
        for run in range(export.GIVE_UP_ALL - 1):
            self.run_export(NOW + run * MINUTE, 1)
        self.assertEqual(self.state()["left_out"], {})
        counts = self.state()["failed" if kind == "headers" else "unread"]["INBOX"]
        self.assertEqual(set(counts.values()), {export.GIVE_UP_ALL - 1})
        said = self.run_export(NOW + HOUR, 1)
        self.assertFalse(self.good())
        self.assertIn("most messages of this run could not be read", said)
        self.run_export(NOW + HOUR + MINUTE)
        return uids

    def test_bodies_never_given_are_given_up_in_the_end(self):
        self.never_given("body")
        self.assertTrue(self.good())
        self.assertEqual(set(self.state()["left_out"].values()), {"unreadable"})
        self.assertEqual(len(self.state()["left_out"]), 6)

    def test_headers_never_given_are_given_up_in_the_end(self):
        uids = self.never_given("headers")
        # Nobody knows which messages they are, so deletions stay held and the marker ages.
        self.assertFalse(self.good())
        self.assertEqual(self.state()["failed"]["INBOX"], {str(uid): export.GIVE_UP_ALL for uid in uids})

    def ends_the_connection(self, kind: str) -> int:
        """Runs until one is good, with a message at which the server hangs up."""
        self.put(mail("a@x", "antes dela"))
        bad = self.put(mail("b@x", "derruba a conexao"))
        self.put(mail("c@x", "depois dela"))
        self.server.cut_uids = {("INBOX", kind): {bad}}
        for run in range(export.GIVE_UP + 1):
            self.assertIn("export failed: ", self.run_export(NOW + run * MINUTE, 1))
        self.run_export(NOW + HOUR)
        self.assertEqual(set(self.lines()), {"a@x", "c@x"})
        self.server.log.clear()
        self.run_export(NOW + 2 * HOUR)
        return bad

    def test_a_body_that_ends_the_connection_is_passed_by(self):
        self.ends_the_connection("body")
        self.assertTrue(self.good())
        self.assertEqual(self.state()["left_out"], {"b@x": "unreadable"})
        self.assertEqual(self.body_fetches(), [])

    def fetched(self) -> list[str]:
        """The uids of each FETCH since the log was last cleared, which it clears."""
        found = [arguments.split()[0] for name, arguments in self.server.log if name == "FETCH"]
        self.server.log.clear()
        return found

    def test_headers_that_end_the_connection_are_asked_again_once_a_day(self):
        bad = self.ends_the_connection("headers")
        self.assertEqual(self.state()["failed"]["INBOX"], {str(bad): export.GIVE_UP_ALL})
        self.assertEqual(self.fetched(), [])
        self.assertFalse(self.good())
        self.put(mail("d@x", "chegou no dia seguinte"))
        said = self.run_export(NOW + 25 * HOUR)
        self.assertNotIn("export failed", said)
        # Last, when the rest is saved.
        self.assertEqual(self.fetched()[-1], str(bad))
        self.assertIn("d@x", self.lines())
        self.assertFalse(self.good())
        self.run_export(NOW + 26 * HOUR)
        self.assertEqual(self.fetched(), [])
        self.server.cut_uids = {}
        self.run_export(NOW + 50 * HOUR)
        self.assertEqual(self.fetched(), [str(bad)])
        self.run_export(NOW + 51 * HOUR)
        self.assertIn("b@x", self.lines())
        self.assertEqual(self.state()["hung"]["INBOX"], {})
        self.assertTrue(self.good())

    def test_missing_headers_and_missing_bodies_are_counted_apart(self):
        uid = self.put(mail("a@x"))
        self.server.silent = {("INBOX", "headers"): {uid}}
        for run in range(export.GIVE_UP - 1):
            self.run_export(NOW + run * MINUTE, 1)
        self.server.silent = {("INBOX", "body"): {uid}}
        self.run_export(NOW + HOUR, 1)
        self.assertEqual((self.state()["left_out"], self.state()["unread"]["INBOX"]), ({}, {str(uid): 1}))

    def test_a_connection_that_ends_on_headers_and_on_a_body_is_counted_apart(self):
        uid = self.put(mail("a@x"))
        self.server.cut_uids = {("INBOX", "headers"): {uid}}
        for run in range(export.GIVE_UP - 1):
            self.run_export(NOW + run * MINUTE, 1)
        self.server.cut_uids = {("INBOX", "body"): {uid}}
        self.run_export(NOW + HOUR, 1)
        self.assertEqual(self.state()["left_out"], {})
        self.server.cut_uids = {}
        self.run_export(NOW + 2 * HOUR)
        self.assertEqual(list(self.lines()), ["a@x"])

    def test_a_connection_that_ends_once_gives_nothing_up(self):
        for n in range(3):
            self.put(mail(f"{n}@x", f"numero {n}"))
        self.server.cut = {"FETCH"}
        self.run_export(NOW, 1)
        self.server.cut = set()
        self.run_export(NOW + MINUTE)
        self.assertEqual((len(self.lines()), self.state()["ended"]["INBOX"]), (3, {}))

    def test_what_was_never_asked_alone_is_not_counted(self):
        uids = {self.put(mail(f"{n}@x", f"numero {n}")) for n in range(6)}
        self.server.refused_uids = {("INBOX", "body"): uids}
        with mock.patch.object(mailbox, "MAX_REFUSALS", 0):
            for run in range(export.GIVE_UP_ALL + 1):
                self.run_export(NOW + run * MINUTE, 1)
        self.assertEqual((self.state()["left_out"], self.state()["unread"]["INBOX"]), ({}, {}))

    def test_a_long_row_of_refused_messages_takes_no_other_with_it(self):
        bad = {self.put(mail(f"ruim{n}@x", f"recusada {n}")) for n in range(12)}
        for n in range(3):
            self.put(mail(f"{n}@x", f"numero {n}"))
        self.server.refused_uids = {("INBOX", "body"): bad}
        with mock.patch.object(mailbox, "MAX_REFUSALS", 8):
            said = self.run_export(NOW, 1)
            self.assertIn("lines added 3,", said)
            for run in range(1, 60):
                if "not answered 0," in (said := self.run_export(NOW + run * MINUTE, None)):
                    break
                self.assertNotIn("export failed", said)
        self.assertEqual(len(self.state()["left_out"]), 12)
        self.run_export(NOW + HOUR)
        self.assertTrue(self.good())

    def test_a_message_that_raises_is_unreadable_and_never_printed(self):
        self.put(mail("a@x", "explode"))
        self.put(mail("b@x", "normal"))
        real = export.message.content

        def content(raw):
            if b"explode" in raw:
                raise ValueError("explode ana@example.org")
            return real(raw)

        with mock.patch.object(export.message, "content", content):
            said = self.run_export()
        self.assertIn("unreadable 1,", said)
        self.assertEqual(list(self.lines()), ["b@x"])
        self.assertTrue(self.good())

    def test_a_message_that_takes_too_long_is_unreadable(self):
        self.put(mail("a@x", "devagar"))
        self.put(mail("b@x", "normal"))
        real = export.message.is_login_mail

        def slow(subject, content):
            if any("devagar" in line.text for line in content.lines):
                try:
                    time.sleep(5)
                except Exception:
                    pass
            return real(subject, content)

        started = time.monotonic()
        with mock.patch.object(export, "SECONDS", 0.2), mock.patch.object(export.message, "is_login_mail", slow):
            said = self.run_export()
        self.assertLess(time.monotonic() - started, 4)
        self.assertIn("unreadable 1,", said)
        self.assertEqual(list(self.lines()), ["b@x"])

    def test_headers_that_take_too_long_are_unreadable(self):
        self.put(mail("a@x", "normal"))
        self.put(mail("b@x", "estranha"))
        real = export.message.envelope

        def envelope(raw):
            if b"<b@x>" in raw:
                time.sleep(5)
            return real(raw)

        started = time.monotonic()
        with mock.patch.object(export, "SECONDS", 0.2), mock.patch.object(export.message, "envelope", envelope):
            said = self.run_export()
        self.assertLess(time.monotonic() - started, 4)
        self.assertIn("deletions held", said)
        self.assertEqual(list(self.lines()), ["a@x"])

    def test_headers_that_cannot_be_parsed(self):
        self.put(mail("a@x", "normal"))
        real = export.message.envelope

        def envelope(raw):
            if b"<b@x>" in raw:
                raise RecursionError("b@x")
            return real(raw)

        self.put(mail("b@x", "estranha"))
        with mock.patch.object(export.message, "envelope", envelope):
            said = self.run_export()
        self.assertIn("deletions held", said)
        self.assertEqual(list(self.lines()), ["a@x"])
        # Given up at once, and it still holds the marker.
        self.run_export(NOW + HOUR)
        self.assertTrue(self.good())

    def test_most_messages_unreadable_is_not_a_good_run(self):
        for n in range(5):
            self.put(mail(f"{n}@x"))
        with mock.patch.object(export.message, "content", side_effect=ValueError):
            said = self.run_export()
        self.assertIn("most messages of this run could not be read", said)
        self.assertFalse(self.good())

    def test_an_unexpected_error_prints_only_its_type_and_place(self):
        self.put(mail())
        with mock.patch.object(mailbox.Mailbox, "folders", side_effect=KeyError("Aluguel ana@example.org")):
            said = self.run_export(code=1)
        self.assertRegex(said, r"^export failed: KeyError at export.py line \d+\n$")


class Rules(Case):
    def setUp(self):
        super().setUp()
        self.put(mail(sender="zebra <ana@example.org>", body="a primeira com zebra no meio", subject="Zebra solta"))
        self.put(mail("b@x", "uma resposta que nao muda", refs=("a@x",)))
        self.put(mail("c@x", "esta passa a ser de acesso", "Outra"))
        self.put(mail("d@x", "esta continua igual", "Mais uma"))
        self.gone = self.put(mail("e@x", "esta vai sumir da caixa", "Quinta"))
        self.run_export()
        self.before = self.snapshot()
        self.unmark()

    @contextlib.contextmanager
    def better(self):
        """A filter that got better: it hides one more word and leaves out one more kind of mail."""
        real_redact, real_own, real_login = export.redact, export.message.own_words, export.message.is_login_mail

        def redact(text):
            return re.sub("(?i)zebra", "[redacted]", real_redact(text))

        def login(subject, content):
            return any("de acesso" in line.text for line in content.lines) or real_login(subject, content)

        with mock.patch.object(export, "RULES", export.RULES + 1), mock.patch.object(export, "redact", redact), \
                mock.patch.object(export.message, "own_words", lambda *args: redact(real_own(*args))), \
                mock.patch.object(export.message, "is_login_mail", login):
            yield

    def test_only_what_differs_is_rewritten(self):
        before = self.lines()
        untouched = (self.out / file_of("d@x")).read_bytes()
        with self.better():
            said = self.run_export(NOW + HOUR)
            self.assertIn("changed 1, deleted 1,", said)
            lines = self.lines()
            self.assertEqual(
                lines["a@x"],
                {**before["a@x"], "text": "[redacted] solta\na primeira com [redacted] no meio"},
            )
            self.assertEqual(lines["b@x"], before["b@x"])
            self.assertEqual(self.deleted(), {"c@x"})
            self.assertEqual(self.threads()["a@x"][0]["name"], "[redacted] solta")
            self.assertEqual((self.out / file_of("d@x")).read_bytes(), untouched)
            self.assertEqual(self.state()["reread"], [])
            again = self.run_export(NOW + 2 * HOUR)
            self.assertIn("lines added 0, changed 0, deleted 0, files written 0,", again)

    def test_mail_that_the_new_rules_take_for_a_list(self):
        real = export.message.envelope

        def envelope(raw):
            found = real(raw)
            found.listed = found.id == "d@x"
            return found

        with mock.patch.object(export, "RULES", export.RULES + 1), \
                mock.patch.object(export.message, "envelope", envelope):
            self.run_export(NOW + HOUR)
        self.assertEqual(self.deleted(), {"d@x"})

    def test_deletions_by_rule_obey_the_brake(self):
        with self.better(), mock.patch.object(export, "MANY", 0), mock.patch.object(export, "SHARE", 0):
            said = self.run_export(NOW + HOUR)
            self.assertIn("1 deletions wait 24 hours", said)
            self.assertEqual(self.deleted(), set())
            self.assertFalse(self.good())
            self.run_export(NOW + 25 * HOUR)
            self.assertEqual(self.deleted(), {"c@x"})
            self.assertTrue(self.good())

    def test_a_read_that_fails_keeps_the_line(self):
        real = export.message.content

        def content(raw):
            if b"<a@x>" in raw:
                raise ValueError
            return real(raw)

        with self.better(), mock.patch.object(export.message, "content", content):
            self.run_export(NOW + HOUR)
            self.assertEqual(self.lines()["a@x"]["text"], "Zebra solta\na primeira com zebra no meio")
            self.assertEqual(self.deleted(), {"c@x"})
            self.assertEqual(self.state()["reread"], [])

    def test_no_deletion_before_every_line_was_read_again(self):
        uid, = [uid for uid, mail_ in self.account.boxes["INBOX"].mails.items() if b"<d@x>" in mail_.raw]
        self.server.silent = {("INBOX", "body"): {uid}}
        with self.better():
            self.run_export(NOW + HOUR, 1)
            self.assertEqual((self.deleted(), self.state()["reread"]), (set(), ["d@x"]))
            self.server.silent = {}
            self.run_export(NOW + 2 * HOUR)
            self.assertEqual(self.deleted(), {"c@x"})

    def test_a_message_that_is_gone_is_not_waited_for(self):
        self.account.delete("INBOX", self.gone)
        with self.better():
            self.run_export(NOW + HOUR)
            self.assertEqual(self.deleted(), {"c@x"})
            self.assertEqual(self.state()["reread"], ["e@x"])
            self.run_export(NOW + 2 * HOUR)
            self.assertEqual(self.deleted(), {"c@x", "e@x"})
            self.assertEqual(self.state()["reread"], [])

    def test_a_message_between_folders_is_read_again_when_it_turns_up(self):
        uid, = [uid for uid, held in self.account.boxes["INBOX"].mails.items() if b"Message-ID: <a@x>" in held.raw]
        held = self.account.boxes["INBOX"].mails.pop(uid)
        with self.better():
            self.run_export(NOW + HOUR)
            self.assertEqual((self.deleted(), self.state()["reread"]), ({"c@x"}, ["a@x"]))
            self.account.boxes["Archive"].add(held)
            self.run_export(NOW + HOUR + MINUTE)
        self.assertEqual(self.lines()["a@x"]["text"], "[redacted] solta\na primeira com [redacted] no meio")
        self.assertEqual(self.state()["reread"], [])

    def test_a_lost_state_loses_no_deletion_by_rule(self):
        with self.better(), mock.patch.object(export, "MANY", 0), mock.patch.object(export, "SHARE", 0):
            self.run_export(NOW + HOUR)
            (self.out / ".state.json").unlink()
            said = self.run_export(NOW + 2 * HOUR)
            self.assertIn("1 deletions wait 24 hours", said)
            self.run_export(NOW + 27 * HOUR)
        self.assertEqual(self.deleted(), {"c@x"})

    def test_a_state_of_other_rules_reads_everything_again(self):
        with self.better():
            self.run_export(NOW + HOUR)
        self.server.log.clear()
        self.run_export(NOW + 2 * HOUR)
        self.assertTrue(self.body_fetches())
        self.assertEqual((self.state()["rules"], self.state()["reread"]), (export.RULES, []))

    def test_rules_deletions_wait_for_a_line_whose_message_may_be_the_one_without_headers(self):
        uid, = [uid for uid, held in self.account.boxes["INBOX"].mails.items() if b"Message-ID: <a@x>" in held.raw]
        new = self.account.move("INBOX", uid, "Archive")
        self.server.silent = {("Archive", "headers"): {new}}
        with self.better():
            self.run_export(NOW + HOUR, 1)
            self.assertEqual((self.deleted(), self.state()["reread"]), (set(), ["a@x"]))
            self.server.silent = {}
            self.run_export(NOW + 2 * HOUR)
            self.assertEqual(self.deleted(), {"c@x"})

    def test_what_was_unreadable_is_tried_again(self):
        self.put(mail("f@x", "so as regras novas leem"))
        real = export.message.content

        def content(raw):
            if b"<f@x>" in raw:
                raise ValueError
            return real(raw)

        with mock.patch.object(export.message, "content", content):
            self.run_export(NOW + HOUR)
        self.assertEqual(self.state()["left_out"], {"f@x": "unreadable"})
        with mock.patch.object(export, "RULES", export.RULES + 1):
            self.run_export(NOW + 2 * HOUR)
        self.assertIn("f@x", self.lines())

    def test_a_from_read_differently_keeps_every_line(self):
        self.put(mail("b@x", "o mesmo id com outro autor", sender="Eva <eva@example.net>"))
        self.put(mail("", "sem identificador nenhum", "Outro"))
        self.run_export(NOW + HOUR)
        before = self.lines()
        real = export.message.envelope

        def envelope(raw):
            found = real(raw)
            found.sender = type(found.sender)(f"Sra {found.sender.name}", found.sender.address)
            return found

        with mock.patch.object(export, "RULES", export.RULES + 1), \
                mock.patch.object(export.message, "envelope", envelope):
            said = self.run_export(NOW + 2 * HOUR)
            self.assertIn("lines added 0, changed 0, deleted 0,", said)
            # And afterwards, when one with a reused id moves.
            other, = [uid for uid, held in self.account.boxes["INBOX"].mails.items() if b"outro autor" in held.raw]
            self.account.move("INBOX", other, "Archive")
            said = self.run_export(NOW + 4 * HOUR)
            self.assertIn("lines added 0, changed 0, deleted 0,", said)
        self.assertEqual(self.lines(), before)

    def test_a_stopped_second_reading_goes_on(self):
        with self.better(), mock.patch.object(export, "CHECKPOINT", 1):
            real, seen = export.Export.read, []

            def dies(work, item, raw):
                if len(seen) == 3:
                    raise KeyboardInterrupt
                seen.append(item.key)
                real(work, item, raw)

            with mock.patch.object(export.Export, "read", dies):
                self.run_export(NOW + HOUR, 1)
            self.assertEqual(self.state()["reread"], ["d@x", "e@x"])
            # Nothing is deleted before every line was read again.
            self.assertEqual(self.deleted(), set())
            self.run_export(NOW + 2 * HOUR)
            self.assertEqual(self.deleted(), {"c@x"})


if __name__ == "__main__":
    unittest.main()
