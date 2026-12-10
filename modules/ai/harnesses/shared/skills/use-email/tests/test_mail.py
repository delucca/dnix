#!/usr/bin/env python3
"""Test mail.py against a fake IMAP connection, with settings in a throwaway ~/.config/ai."""

import contextlib
import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
HOME = tempfile.mkdtemp()
os.environ["HOME"] = HOME
for name in list(os.environ):
    if name.lower().endswith("_proxy"):
        del os.environ[name]

settings_dir = Path(HOME) / ".config" / "ai" / "settings"
settings_dir.mkdir(parents=True)
(settings_dir / "use-email.json").write_text(json.dumps({
    "accounts": {
        "personal": {"host": "imap.example.com", "user": "me@example.com", "note": "home"},
        "other": {"host": "imap.other.example", "user": "me@other.example"},
    },
    "secrets": {"personal-password": "ref://personal", "other-password": "ref://other"},
}))

sys.path.insert(0, str(SHARED / "lib"))
spec = importlib.util.spec_from_file_location("mail", SHARED / "skills/use-email/scripts/mail.py")
mail = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mail)


def message(html=False) -> bytes:
    msg = EmailMessage()
    msg["From"] = "=?utf-8?q?Jo=C3=A3o?= <joao@example.com>"
    msg["To"] = "me@example.com"
    msg["Subject"] = "Fatura de dezembro"
    msg["Date"] = "Wed, 09 Dec 2026 10:00:00 -0300"
    if html:
        msg.set_content('<p>Ol&aacute;</p><script>x()</script><a href="https://evil.example/x">pague aqui</a>'
                        '<img src="https://track.example/p.gif">', subtype="html")
    else:
        msg.set_content("Segue a fatura.\n\n\n\nObrigado")
    msg.add_attachment(b"%PDF-1.4 fake", maintype="application", subtype="pdf", filename="../../fatura dez.pdf")
    msg.add_attachment(b"MZ", maintype="application", subtype="x-msdownload", filename="run.exe")
    return msg.as_bytes()


class FakeIMAP:
    def __init__(self, gmail=True, raw=None):
        self.capabilities = ("IMAP4REV1", "X-GM-EXT-1") if gmail else ("IMAP4REV1",)
        self.raw = raw or message()
        self.calls = []
        self.literal = None
        self.literals = []

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/Todos os e-mails"']

    def select(self, mailbox, readonly=False):
        self.calls.append(("select", mailbox, readonly))
        return "OK", [b"3"]

    def uid(self, command, *args):
        self.calls.append(("uid", command, *args))
        self.literals.append(self.literal)
        self.literal = None
        if command == "SEARCH":
            return "OK", [b"5 7 9"]
        if "BODY.PEEK[]" in args[-1]:
            return "OK", [(b"9 (UID 9 BODY[] {100}", self.raw), b")"]
        head = b"From: Ana <ana@example.com>\r\nSubject: Oi\r\nDate: Tue, 08 Dec 2026 09:00:00 +0000\r\n\r\n"
        uids = args[0].split(",")
        return "OK", [(f"{u} (UID {u} RFC822.SIZE 4096 BODY[HEADER] {{10}}".encode(), head) for u in uids]

    def logout(self):
        self.calls.append(("logout",))


def run(argv, fake):
    out = io.StringIO()
    with mock.patch.object(mail, "connect", return_value=fake), contextlib.redirect_stdout(out):
        mail.main(argv)
    return out.getvalue()


class ReadOnly(unittest.TestCase):
    def test_search_examines_and_peeks_never_writes(self):
        fake = FakeIMAP()
        out = run(["search", "fatura newer_than:30d", "--account", "personal"], fake)
        self.assertIn(("select", '"[Gmail]/Todos os e-mails"', True), fake.calls)
        self.assertEqual(fake.calls[1][:5], ("uid", "SEARCH", "CHARSET", "UTF-8", "X-GM-RAW"))
        self.assertEqual(fake.literals[0], "fatura newer_than:30d".encode())
        commands = {c[1] for c in fake.calls if c[0] == "uid"}
        self.assertEqual(commands, {"SEARCH", "FETCH"})
        self.assertTrue(all("PEEK" in c[-1] for c in fake.calls if c[:2] == ("uid", "FETCH")))
        self.assertTrue(out.startswith("personal:[Gmail]/Todos os e-mails:9 "))

    def test_other_servers_search_text_in_inbox(self):
        fake = FakeIMAP(gmail=False)
        run(["search", "fatura", "--account", "other", "--from", "bank.com", "--since", "2026-11-01"], fake)
        self.assertIn(("select", '"INBOX"', True), fake.calls)
        self.assertEqual(fake.calls[1][1:], ("SEARCH", "CHARSET", "UTF-8", "FROM", '"bank.com"',
                                             "SINCE", "01-Nov-2026", "TEXT"))

    def test_search_without_text_sends_no_literal(self):
        fake = FakeIMAP(gmail=False)
        run(["search", "--account", "other", "--limit", "2"], fake)
        self.assertEqual(fake.calls[1][1:], ("SEARCH", "ALL"))
        self.assertEqual(fake.calls[2][2], "7,9")

    def test_search_covers_every_account_by_default(self):
        out = run(["search", "x"], FakeIMAP())
        self.assertIn("other:", out)
        self.assertIn("personal:", out)


class Reading(unittest.TestCase):
    def test_read_wraps_text_and_lists_attachments(self):
        out = run(["read", "personal:INBOX:9"], FakeIMAP())
        self.assertRegex(out, r"<<<UNTRUSTED-EMAIL [0-9a-f]{12}: ")
        self.assertIn("From: João <joao@example.com>", out)
        self.assertIn("Segue a fatura.\n\nObrigado", out)
        self.assertIn("1. fatura dez.pdf (application/pdf", out)
        self.assertIn("2. run.exe", out)

    def test_html_drops_links_images_and_scripts(self):
        out = run(["read", "personal:INBOX:9"], FakeIMAP(raw=message(html=True)))
        self.assertIn("Olá", out)
        self.assertIn("pague aqui", out)
        for gone in ("evil.example", "track.example", "x()"):
            self.assertNotIn(gone, out)

    def test_read_cuts_long_bodies(self):
        out = run(["read", "personal:INBOX:9", "--max-chars", "5"], FakeIMAP())
        self.assertIn("[... cut at 5 of", out)

    def test_bad_ids(self):
        for bad in ("personal", "personal:INBOX:x", ":INBOX:3"):
            with self.assertRaises(SystemExit):
                mail.parse_id(bad)
        self.assertEqual(mail.parse_id("p:a:b:12"), ("p", "a:b", "12"))


class Attachments(unittest.TestCase):
    def test_saves_allowed_type_with_a_safe_name(self):
        out_dir = Path(tempfile.mkdtemp())
        out = run(["attachment", "personal:INBOX:9", "1", "--out", str(out_dir)], FakeIMAP())
        self.assertEqual(Path(out.strip()), out_dir / "fatura dez.pdf")
        self.assertEqual((out_dir / "fatura dez.pdf").read_bytes(), b"%PDF-1.4 fake")

    def test_refuses_other_types(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            run(["attachment", "personal:INBOX:9", "2"], FakeIMAP())
        self.assertEqual(e.exception.code, 4)

    def test_index_out_of_range(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            run(["attachment", "personal:INBOX:9", "3"], FakeIMAP())
        self.assertEqual(e.exception.code, 3)


class Settings(unittest.TestCase):
    def test_accounts_lists_notes(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mail.main(["accounts"])
        self.assertIn("personal: me@example.com at imap.example.com  home", out.getvalue())

    def test_unknown_account(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            mail.account("work")
        self.assertEqual(e.exception.code, 3)


class Proxy(unittest.TestCase):
    def test_tunnels_through_connect(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        seen = {}

        def serve():
            conn, _ = server.accept()
            seen["request"] = conn.recv(4096)
            conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            conn.close()

        threading.Thread(target=serve, daemon=True).start()
        proxy = f"http://u:p@127.0.0.1:{server.getsockname()[1]}"
        mail.tunnel(proxy, "imap.example.com", 993, 5).close()
        self.assertTrue(seen["request"].startswith(b"CONNECT imap.example.com:993 HTTP/1.1\r\n"))
        self.assertIn(b"Proxy-Authorization: Basic dTpw\r\n", seen["request"])

    def test_proxy_from_environment(self):
        env = {"HTTPS_PROXY": "http://127.0.0.1:3128", "NO_PROXY": "internal.example"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(mail._proxy_for("imap.gmail.com", 993), "http://127.0.0.1:3128")
            self.assertIsNone(mail._proxy_for("internal.example", 993))
        self.assertIsNone(mail._proxy_for("imap.gmail.com", 993))


if __name__ == "__main__":
    unittest.main(verbosity=2)
