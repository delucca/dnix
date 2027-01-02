"""mailbox.py against fake_imap.py over TLS, with invented mail."""
from __future__ import annotations

import imaplib
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fake_imap  # noqa: E402
import mailbox  # noqa: E402

ME, PASSWORD = "sam@example.com", "senha-inventada-1"
AT = datetime(2026, 10, 1, 9, 0, 0, tzinfo=timezone(timedelta(hours=-3)))
FOLDERS = {"INBOX": [], "Archive": [], "Sent Messages": ["\\Sent"]}


def setUpModule():
    global CERT, KEY
    folder = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(folder.cleanup)
    CERT, KEY = fake_imap.certificate(Path(folder.name), "localhost", "127.0.0.1")
    patch = mock.patch.dict(os.environ, {"SSL_CERT_FILE": str(CERT)})
    patch.start()
    unittest.addModuleCleanup(patch.stop)
    # Nixpkgs' OpenSSL reads this one first, and a Nix build sets it to no file.
    os.environ.pop("NIX_SSL_CERT_FILE", None)


def mail(mid: str, body: str = "oi") -> bytes:
    return (
        f"Message-ID: <{mid}>\r\nFrom: Ana <ana@example.org>\r\nSubject: s\r\nX-Other: no\r\n\r\n{body}\r\n"
    ).encode()


class Case(unittest.TestCase):
    def setUp(self):
        self.account = fake_imap.Account(PASSWORD, folders=FOLDERS)
        self.server = fake_imap.Server(CERT, KEY, {ME: self.account})
        self.server.start()
        self.addCleanup(self.server.stop)
        self.addCleanup(lambda: self.assertEqual(self.server.violations, []))

    def open(self, folders=("INBOX", "Archive", "\\Sent"), password=PASSWORD) -> mailbox.Mailbox:
        box = mailbox.Mailbox("localhost", self.server.port, ME, password, list(folders))
        self.addCleanup(box.close)
        return box

    def fetches(self) -> list[str]:
        return [arguments for command, arguments in self.server.log if command == "FETCH"]


class Listing(Case):
    def test_folders_by_name_and_by_flag(self):
        first = self.account.add("INBOX", mail("a@x"))
        self.account.add("Sent Messages", mail("b@x"))
        inbox, archive, sent = self.open(("inbox", "Archive", "\\Sent")).folders()
        self.assertEqual(
            (inbox.name, inbox.sent, inbox.validity, inbox.uids, inbox.whole), ("INBOX", False, 1, {first}, True)
        )
        self.assertEqual((archive.name, archive.uids, archive.whole), ("Archive", frozenset(), True))
        self.assertEqual((sent.name, sent.sent, len(sent.uids)), ("Sent Messages", True, 1))

    def test_a_folder_named_twice_is_listed_once(self):
        self.assertEqual([folder.name for folder in self.open(("\\Sent", "Sent Messages")).folders()], ["Sent Messages"])

    def test_a_missing_folder_fails(self):
        for wanted in ("Gone", "\\All"):
            with self.subTest(wanted), self.assertRaises(mailbox.FolderMissing):
                self.open(("INBOX", wanted)).folders()

    def test_no_folder_at_all_fails(self):
        with self.assertRaises(mailbox.FolderMissing):
            self.open(()).folders()

    def test_a_short_listing_is_not_whole(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x")) for n in range(3)]
        self.server.unlisted = {"INBOX": {uids[1]}}
        inbox = self.open(("INBOX",)).folders()[0]
        self.assertEqual((inbox.uids, inbox.whole), ({uids[0], uids[2]}, False))

    def test_a_listing_of_nothing_beside_a_count_is_not_whole(self):
        self.server.unlisted = {"INBOX": {self.account.add("INBOX", mail("a@x"))}}
        self.assertFalse(self.open(("INBOX",)).folders()[0].whole)

    def test_a_refused_search_is_not_whole(self):
        self.account.add("INBOX", mail("a@x"))
        self.server.refuse = {"SEARCH"}
        inbox = self.open(("INBOX",)).folders()[0]
        self.assertEqual((inbox.uids, inbox.whole), (frozenset(), False))

    def test_a_cut_search_fails(self):
        for number in range(20):
            self.account.add("INBOX", mail(f"{number}@x"))
        self.server.cut = {"SEARCH"}
        with self.assertRaises((imaplib.IMAP4.error, OSError)):
            self.open(("INBOX",)).folders()

    def test_a_refused_examine_fails(self):
        self.server.refuse = {"EXAMINE"}
        with self.assertRaises(mailbox.Refused):
            self.open(("INBOX",)).folders()

    def test_an_expunge_during_the_listing_is_not_whole(self):
        box = self.open(("INBOX",))
        real = box.conn.uid

        def with_expunge(*args):
            answer = real(*args)
            box.conn.untagged_responses["EXPUNGE"] = [b"1"]
            return answer

        box.conn.uid = with_expunge
        self.assertFalse(box.folders()[0].whole)

    def test_a_wrong_password_says_nothing_of_the_server(self):
        with self.assertRaises(mailbox.SignInRefused) as raised:
            self.open(password="errada-2")
        self.assertEqual(str(raised.exception), "")

    def test_a_certificate_of_an_unknown_authority_is_refused(self):
        with mock.patch.dict(os.environ), self.assertRaises(ssl.SSLCertVerificationError):
            del os.environ["SSL_CERT_FILE"]
            self.open()


class Fetching(Case):
    def test_headers_read_attributes_on_both_sides(self):
        plain = self.account.add("INBOX", mail("a@x"), at=AT)
        draft = self.account.add("INBOX", mail("b@x"), at=AT, flags=("\\Draft", "\\Seen"))
        box = self.open(("INBOX", "\\Sent"))
        inbox = box.folders()[0]
        first, second = box.headers(inbox, [draft, plain])
        self.assertEqual((first.uid, first.at, first.sent, first.draft), (plain, AT, False, False))
        self.assertEqual((second.uid, second.draft), (draft, True))
        self.assertIn(b"Message-ID: <a@x>", first.raw)
        self.assertNotIn(b"X-Other", first.raw)
        self.assertNotIn(b"oi", first.raw)

    def test_the_folder_says_sent(self):
        uid = self.account.add("Sent Messages", mail("a@x"))
        box = self.open(("\\Sent",))
        self.assertTrue(next(box.headers(box.folders()[0], [uid])).sent)

    def test_gmail_labels_say_sent_and_draft(self):
        self.account.gmail = True
        self.account.boxes["[Gmail]/Todos os e-mails"] = fake_imap.Box(("\\All",))
        add = lambda labels: self.account.add("[Gmail]/Todos os e-mails", mail("a@x"), labels=labels)
        uids = [
            add(("\\Inbox", "Meu [x] (y)")), add(("\\Sent", "a \"b\"")), add(("\\Draft",)), add(("\\Drafts",)),
        ]
        box = self.open(("\\All",))
        found = list(box.headers(box.folders()[0], uids))
        self.assertEqual([(one.sent, one.draft) for one in found],
                         [(False, False), (True, False), (False, True), (False, True)])

    def test_gmail_labels_sent_in_quotes(self):
        self.account.gmail = self.server.quote_labels = True
        uids = [
            self.account.add("INBOX", mail("a@x"), labels=("\\Sent",)),
            self.account.add("INBOX", mail("b@x"), labels=("\\Draft", "Meu \"x\"")),
        ]
        box = self.open(("INBOX",))
        found = list(box.headers(box.folders()[0], uids))
        self.assertEqual([(one.sent, one.draft) for one in found], [(True, False), (False, True)])

    def test_an_empty_header_answer_is_no_answer(self):
        uid = self.account.add("INBOX", b"X-Other: nada\r\n\r\noi\r\n")
        box = self.open(("INBOX",))
        self.assertEqual(list(box.headers(box.folders()[0], [uid])), [])

    def test_a_uid_that_is_not_answered_is_not_yielded(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x")) for n in range(3)]
        self.server.silent = {("INBOX", "headers"): {uids[1]}, ("INBOX", "body"): {uids[2]}}
        box = self.open(("INBOX",))
        inbox = box.folders()[0]
        self.assertEqual([one.uid for one in box.headers(inbox, uids)], [uids[0], uids[2]])
        self.assertEqual([uid for uid, _ in box.bodies(inbox, uids)], [uids[0], uids[1]])

    def test_one_refused_message_does_not_take_the_others(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x")) for n in range(9)]
        self.server.refused_uids = {("INBOX", "headers"): {uids[4]}, ("INBOX", "body"): {uids[0]}}
        box = self.open(("INBOX",))
        inbox = box.folders()[0]
        self.assertEqual([one.uid for one in box.headers(inbox, uids)], uids[:4] + uids[5:])
        # What came before the NO is kept: only the one left out is asked again.
        self.assertEqual([arguments.split()[0] for arguments in self.fetches()], ["1,2,3,4,5,6,7,8,9", "5"])
        self.assertEqual([uid for uid, _ in box.bodies(inbox, uids)], uids[1:])

    def test_those_asked_alone_have_a_request_each(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x")) for n in range(5)]
        box = self.open(("INBOX",))
        inbox = box.folders()[0]
        list(box.headers(inbox, uids, alone={uids[1]}))
        self.assertEqual([arguments.split()[0] for arguments in self.fetches()], ["1,3,4,5", "2"])
        self.server.log.clear()
        self.assertEqual([uid for uid, _ in box.bodies(inbox, uids, alone={uids[1], uids[2]})], uids)
        self.assertEqual([arguments.split()[0] for arguments in self.fetches()], ["1", "2", "3", "4,5"])

    def test_a_connection_that_ends_says_what_was_asked(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x")) for n in range(3)]
        for kind, read in (("headers", mailbox.Mailbox.headers), ("body", mailbox.Mailbox.bodies)):
            self.server.cut_uids = {("INBOX", kind): {uids[1]}}
            box = self.open(("INBOX",))
            with self.subTest(kind), self.assertRaises((imaplib.IMAP4.error, OSError)):
                list(read(box, box.folders()[0], uids))
            self.assertEqual(box.ended, ("INBOX", uids, kind == "body"))

    def test_without_split_a_refused_request_is_asked_once(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x")) for n in range(5)]
        self.server.refused_uids = {("INBOX", "headers"): {uids[1], uids[2]}}
        box = self.open(("INBOX",))
        found = list(box.headers(box.folders()[0], uids, split=False))
        self.assertEqual([one.uid for one in found], [uids[0], uids[3], uids[4]])
        self.assertEqual((len(self.fetches()), box.unasked), (1, set()))

    def test_a_server_that_refuses_everything_is_not_asked_for_ever(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x")) for n in range(200)]
        box = self.open(("INBOX",))
        inbox = box.folders()[0]
        self.server.refuse = {"FETCH"}
        self.assertEqual(list(box.headers(inbox, uids)), [])
        self.assertEqual(len(self.fetches()), 2 * mailbox.MAX_REFUSALS + 1)
        self.assertTrue(box.unasked)
        # The next request is still asked, once.
        self.server.log.clear()
        self.assertEqual(list(box.headers(inbox, uids[:9])), [])
        self.assertEqual(len(self.fetches()), 1)

    def test_bodies_come_in_the_order_asked_and_cut_at_the_limit(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x", "y" * 500)) for n in range(3)]
        box = self.open(("INBOX",))
        with mock.patch.object(mailbox, "MAX_BYTES", 100):
            found = list(box.bodies(box.folders()[0], [uids[2], uids[0]]))
        self.assertEqual([uid for uid, _ in found], [uids[2], uids[0]])
        self.assertEqual({len(raw) for _, raw in found}, {100})

    def test_a_request_holds_no_more_than_the_limit(self):
        uids = [self.account.add("INBOX", mail(f"{n}@x", "y" * 400)) for n in range(5)]
        box = self.open(("INBOX",))
        inbox = box.folders()[0]
        list(box.headers(inbox, uids))
        with mock.patch.object(mailbox, "MAX_REQUEST", 1100):
            list(box.bodies(inbox, uids))
        asked = [arguments.split()[0] for arguments in self.fetches() if "BODY.PEEK[]" in arguments]
        self.assertEqual(asked, ["1,2", "3,4", "5"])

    def test_an_empty_body_is_no_answer(self):
        uid = self.account.add("INBOX", b"")
        box = self.open(("INBOX",))
        self.assertEqual(list(box.bodies(box.folders()[0], [uid])), [])

    def test_a_folder_renumbered_after_its_listing_fails(self):
        uid = self.account.add("INBOX", mail("a@x"))
        box = self.open(("INBOX", "Archive"))
        inbox = box.folders()[0]
        self.account.renumber("INBOX")
        with self.assertRaises(mailbox.Refused):
            list(box.headers(inbox, [uid]))

    def test_a_cut_message_fails(self):
        uid = self.account.add("INBOX", mail("a@x", "y" * 500))
        box = self.open(("INBOX",))
        inbox = box.folders()[0]
        self.server.cut = {"FETCH"}
        with self.assertRaises((imaplib.IMAP4.error, OSError)):
            list(box.bodies(inbox, [uid]))


class ReadOnly(Case):
    def test_the_server_counts_every_command_that_could_change_a_mailbox(self):
        self.account.add("INBOX", mail("a@x"))
        box = self.open(("INBOX",))
        box.folders()
        for name, *arguments in (
            ("SELECT", "INBOX"), ("CREATE", "x"), ("DELETE", "x"), ("EXPUNGE",), ("CLOSE",), ("APPEND", "INBOX"),
            ("UID", "STORE", "1", "+FLAGS", "(\\Seen)"), ("UID", "COPY", "1", "Archive"),
            ("UID", "MOVE", "1", "Archive"), ("UID", "EXPUNGE", "1"), ("STORE", "1", "+FLAGS", "(\\Seen)"),
            ("UID", "FETCH", "1", "(BODY[])"), ("UID", "FETCH", "1", "(RFC822)"), ("UID", "FETCH", "1", "BODY[TEXT]"),
        ):
            with self.subTest(name, arguments=arguments):
                before = len(self.server.violations)
                box.conn.send(f"Z {' '.join((name, *arguments))}\r\n".encode())
                while not box.conn.readline().startswith(b"Z "):
                    pass
                self.assertEqual(len(self.server.violations), before + 1)
        self.server.violations.clear()


class Program(unittest.TestCase):
    """The server as the other repository's VM test runs it: its mail in folders."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "mail" / "INBOX").mkdir(parents=True)
        (self.root / "mail" / "[Gmail]_All Mail").mkdir()
        config = self.root / "config.json"
        config.write_text(
            '{"%s": {"password": "%s", "gmail": true, "root": "%s", "folders": {"INBOX": [], '
            '"[Gmail]/All Mail": ["\\\\All"]}}}' % (ME, PASSWORD, self.root / "mail")
        )
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.process = subprocess.Popen(
            [sys.executable, str(HERE / "fake_imap.py"), "serve", "--cert", str(CERT), "--key", str(KEY),
             "--port", str(self.port), str(config)],
            stderr=subprocess.PIPE,
        )
        self.addCleanup(self.process.wait)
        self.addCleanup(self.process.stderr.close)
        self.addCleanup(self.process.kill)
        until = time.monotonic() + 20
        while True:
            try:
                socket.create_connection(("127.0.0.1", self.port), 1).close()
                break
            except OSError:
                self.assertLess(time.monotonic(), until)
                time.sleep(0.05)

    def listing(self) -> dict:
        box = mailbox.Mailbox("localhost", self.port, ME, PASSWORD, ["INBOX", "\\All"])
        self.addCleanup(box.close)
        return {folder.name: (box, folder) for folder in box.folders()}

    def test_moved_and_deleted_files_and_faults(self):
        inbox, everything = self.root / "mail" / "INBOX", self.root / "mail" / "[Gmail]_All Mail"
        (inbox / "a.eml").write_bytes(
            b"X-Fake-Date: 2026-10-01T09:00:00-03:00\nX-Fake-Labels: \\Sent\nMessage-ID: <a@x>\n\noi\n"
        )
        box, folder = self.listing()["INBOX"]
        header = next(box.headers(folder, folder.uids))
        self.assertEqual((header.at, header.sent, header.raw), (AT, True, b"Message-ID: <a@x>\r\n\r\n"))
        self.assertEqual(self.listing()["INBOX"][1].uids, folder.uids)
        (inbox / "a.eml").rename(everything / "a.eml")
        moved = self.listing()
        self.assertEqual((moved["INBOX"][1].uids, len(moved["[Gmail]/All Mail"][1].uids)), (frozenset(), 1))
        (self.root / "mail" / ".fault").write_text("refuse SEARCH\n")
        self.assertFalse(self.listing()["INBOX"][1].whole)
        (self.root / "mail" / ".fault").write_text("refuse LOGIN\n")
        with self.assertRaises(mailbox.SignInRefused):
            self.listing()
        (self.root / "mail" / ".fault").unlink()
        (everything / "a.eml").unlink()
        self.assertEqual(self.listing()["[Gmail]/All Mail"][1].uids, frozenset())

    def test_it_ends_on_a_command_that_could_change_a_mailbox(self):
        box = self.listing()["INBOX"][0]
        with self.assertRaises((imaplib.IMAP4.error, OSError)):
            box.conn.select("INBOX")
        self.assertEqual(self.process.wait(10), 1)
        self.assertIn(b"violation: SELECT", self.process.stderr.read())


if __name__ == "__main__":
    unittest.main()
