#!/usr/bin/env python3
"""Test mail.py against a fake IMAP connection, with settings in a throwaway ~/.config/ai."""

import atexit
import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
HOME = tempfile.mkdtemp()
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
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


class FailingFake(FakeIMAP):
    def __init__(self, search=None, logout=None, **kw):
        super().__init__(**kw)
        self.search_answer = search
        self.logout_error = logout

    def uid(self, command, *args):
        if self.search_answer is not None and command == "SEARCH":
            if isinstance(self.search_answer, Exception):
                raise self.search_answer
            return self.search_answer
        return super().uid(command, *args)

    def logout(self):
        if self.logout_error:
            raise self.logout_error
        super().logout()


def search_with(connects, argv=("search", "x")):
    """Run a search with connect() answering per account: a fake, or an exception to raise."""
    asked = []

    def connect(name):
        asked.append(name)
        answer = connects.get(name, SystemExit(3))
        if isinstance(answer, BaseException):
            raise answer
        return answer

    out, err = io.StringIO(), io.StringIO()
    code = None
    with mock.patch.object(mail, "connect", side_effect=connect), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            mail.main(list(argv))
        except SystemExit as e:
            code = e.code
    return out.getvalue(), err.getvalue(), code, asked


class SearchFailures(unittest.TestCase):
    def test_one_failing_account_does_not_end_the_search(self):
        out, _, code, _ = search_with({"personal": FakeIMAP(), "other": SystemExit(1)})
        self.assertIn("personal:", out)
        self.assertIsNone(code)

    def test_the_secret_reader_s_message_is_printed(self):
        out, err, code, _ = search_with({
            "personal": FakeIMAP(), "other": SystemExit("the other app password unavailable: no reader")})
        self.assertIn("the other app password unavailable: no reader", err)
        self.assertIn("personal:", out)
        self.assertIsNone(code)

    def test_search_exits_1_when_every_account_fails(self):
        _, _, code, asked = search_with({"personal": SystemExit(1), "other": SystemExit(1)})
        self.assertEqual(code, 1)
        self.assertEqual(sorted(asked), ["other", "personal"])

    def test_a_failed_search_counts_as_a_failure(self):
        fakes = {n: FailingFake(search=("NO", [b"x"])) for n in ("personal", "other")}
        out, _, code, _ = search_with(fakes)
        self.assertEqual(code, 1)
        self.assertIn("personal: search failed", out)
        self.assertIn("other: search failed", out)

    def test_a_socket_error_is_a_failure_not_a_traceback(self):
        fakes = {n: FailingFake(search=OSError("reset")) for n in ("personal", "other")}
        out, _, code, _ = search_with(fakes)
        self.assertEqual(code, 1)
        self.assertIn("personal: search failed: reset", out)

    def test_a_failed_fetch_counts_as_a_failure(self):
        class NoFetch(FakeIMAP):
            def uid(self, command, *args):
                if command == "FETCH":
                    return "NO", [b"nope"]
                return super().uid(command, *args)

        out, _, code, _ = search_with({"personal": NoFetch(), "other": NoFetch()})
        self.assertEqual(code, 1)
        self.assertNotIn("nothing found", out)
        self.assertIn("personal: search failed", out)
        out, _, code, _ = search_with({"personal": NoFetch(), "other": FakeIMAP()})
        self.assertIsNone(code)
        self.assertIn("personal: search failed", out)
        self.assertIn("other:", out)

    def test_a_logout_that_fails_loses_nothing(self):
        out, _, code, _ = search_with({
            "personal": FailingFake(logout=OSError("gone")), "other": FailingFake(logout=OSError("gone"))})
        self.assertIn("personal:", out)
        self.assertIsNone(code)

    def test_a_missing_account_or_folder_exits_3(self):
        _, _, code, _ = search_with({}, ("search", "x", "--account", "nope"))
        self.assertEqual(code, 3)

        class NoFolder(FakeIMAP):
            def select(self, mailbox, readonly=False):
                return "NO", [b"no such folder"]

        _, _, code, _ = search_with({"personal": NoFolder()}, ("search", "x", "--account", "personal", "--folder", "Gone"))
        self.assertEqual(code, 3)

    def test_a_bad_date_exits_2_before_any_sign_in(self):
        _, _, code, asked = search_with({"personal": FakeIMAP(), "other": FakeIMAP()}, ("search", "--since", "tomorrow"))
        self.assertEqual(code, 2)
        self.assertEqual(asked, [])


def openssl(*args, cwd):
    subprocess.run(["openssl", *args], cwd=cwd, check=True, capture_output=True)


class Handshake(unittest.TestCase):
    """Real TLS handshakes against a local peer that speaks enough IMAP to take a LOGIN."""

    @classmethod
    def setUpClass(cls):
        if shutil.which("openssl") is None:
            raise AssertionError("openssl is not on PATH: these tests need it")
        cls.dir = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        for ca in ("ca1", "ca2"):
            openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{ca}.key", "-out", f"{ca}.pem",
                    "-days", "2", "-subj", f"/CN={ca}",
                    "-addext", "basicConstraints=critical,CA:TRUE",
                    "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                    "-addext", "subjectKeyIdentifier=hash", cwd=cls.dir)
        for host in ("localhost", "other.example"):
            (cls.dir / f"{host}.ext").write_text(
                f"subjectAltName=DNS:{host}\nbasicConstraints=critical,CA:FALSE\n"
                "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
                "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n")
            openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{host}.key", "-out", f"{host}.csr",
                    "-subj", f"/CN={host}", cwd=cls.dir)
            openssl("x509", "-req", "-in", f"{host}.csr", "-CA", "ca1.pem", "-CAkey", "ca1.key", "-CAcreateserial",
                    "-out", f"{host}.pem", "-days", "2", "-extfile", f"{host}.ext", cwd=cls.dir)

    def setUp(self):
        self.received = []

    def serve(self, host):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.dir / f"{host}.pem", self.dir / f"{host}.key")
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        self.addCleanup(listener.close)

        def session(raw):
            try:
                with context.wrap_socket(raw, server_side=True) as conn:
                    conn.sendall(b"* OK ready\r\n")
                    for line in conn.makefile("rb"):
                        text = line.decode().strip()
                        self.received.append(text)
                        tag, _, command = text.partition(" ")
                        if command.startswith("CAPABILITY"):
                            conn.sendall(b"* CAPABILITY IMAP4rev1\r\n")
                        conn.sendall(f"{tag} OK done\r\n".encode())
                        if command.startswith("LOGOUT"):
                            break
            except (OSError, ssl.SSLError):
                pass

        def loop():
            while True:
                try:
                    raw, _ = listener.accept()
                except OSError:
                    return
                threading.Thread(target=session, args=(raw,), daemon=True).start()

        threading.Thread(target=loop, daemon=True).start()
        return listener.getsockname()[1]

    def relay(self, target):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        self.addCleanup(listener.close)

        def pump(a, b):
            try:
                while data := a.recv(4096):
                    b.sendall(data)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    with contextlib.suppress(OSError):
                        s.shutdown(socket.SHUT_RDWR)

        def session(client):
            request = b""
            while b"\r\n\r\n" not in request:
                request += client.recv(4096)
            upstream = socket.create_connection(("127.0.0.1", target))
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            threading.Thread(target=pump, args=(upstream, client), daemon=True).start()
            pump(client, upstream)

        def loop():
            while True:
                try:
                    client, _ = listener.accept()
                except OSError:
                    return
                threading.Thread(target=session, args=(client,), daemon=True).start()

        threading.Thread(target=loop, daemon=True).start()
        return listener.getsockname()[1]

    def sign_in(self, cert_host, ca, proxy=False, bundles=None, extra_env=None, bare=False):
        port = self.serve(cert_host)
        env = {} if bare else {"SSL_CERT_FILE": str(ca), "NIX_SSL_CERT_FILE": str(ca)}
        env.update(extra_env or {})
        if proxy:
            env["HTTPS_PROXY"] = f"http://127.0.0.1:{self.relay(port)}"
        acct = {"host": "localhost", "port": port, "user": "u"}
        err = io.StringIO()
        patches = [mock.patch.dict(os.environ, env), mock.patch.object(mail, "account", return_value=acct),
                   mock.patch.object(mail.credential, "read", return_value="pw")]
        if bundles is not None:
            patches.append(mock.patch.object(mail, "CA_BUNDLES", bundles, create=True))
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                conn = mail.connect("personal")
            except SystemExit as e:
                return e.code, err.getvalue()
        conn.logout()
        return None, err.getvalue()

    def logged_in(self):
        return any(" LOGIN " in line for line in self.received)

    def assert_trusted(self, **kw):
        code, err = self.sign_in(**kw)
        self.assertIsNone(code, err)
        self.assertTrue(self.logged_in())

    def assert_refused(self, **kw):
        code, err = self.sign_in(**kw)
        self.assertEqual(code, 1)
        self.assertIn("certificate", err)
        self.assertFalse(self.logged_in())

    def test_trusted_direct(self):
        self.assert_trusted(cert_host="localhost", ca=self.dir / "ca1.pem")

    def test_unknown_ca_direct(self):
        self.assert_refused(cert_host="localhost", ca=self.dir / "ca2.pem")

    def test_wrong_name_direct(self):
        self.assert_refused(cert_host="other.example", ca=self.dir / "ca1.pem")

    def test_trusted_through_a_proxy(self):
        self.assert_trusted(cert_host="localhost", ca=self.dir / "ca1.pem", proxy=True)

    def test_unknown_ca_through_a_proxy(self):
        self.assert_refused(cert_host="localhost", ca=self.dir / "ca2.pem", proxy=True)

    def test_wrong_name_through_a_proxy(self):
        self.assert_refused(cert_host="other.example", ca=self.dir / "ca1.pem", proxy=True)

    def cert_dir(self, *cas, hashed=True, crl=False):
        path = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, path, ignore_errors=True)
        for ca in cas:
            name = f"{ca}.pem"
            if hashed:
                digest = subprocess.run(["openssl", "x509", "-hash", "-noout", "-in", self.dir / name],
                                        check=True, capture_output=True, text=True).stdout.strip()
                name = f"{digest}.{'r0' if crl else '0'}"
            shutil.copy(self.dir / f"{ca}.pem", path / name)
        return path

    def sign_in_by_default(self, capath, bundle, ca="ca1", env=None):
        """No SSL_CERT_* set: the build's own default capath is `capath` and finds no CA beyond it."""
        bare = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        bare.check_hostname = True
        bare.verify_mode = ssl.CERT_REQUIRED
        paths = ssl.DefaultVerifyPaths(None, str(capath), "SSL_CERT_FILE", None, "SSL_CERT_DIR", None)
        with mock.patch.object(mail.ssl, "create_default_context", return_value=bare), \
                mock.patch.object(mail.ssl, "get_default_verify_paths", return_value=paths), \
                mock.patch.dict(os.environ, clear=False):
            os.environ.pop("SSL_CERT_FILE", None)
            os.environ.pop("SSL_CERT_DIR", None)
            os.environ.pop("NIX_SSL_CERT_FILE", None)
            os.environ.update(env or {})
            return self.sign_in(cert_host="localhost", ca=None, bundles=(str(self.dir / f"{bundle}.pem"),), bare=True)

    def test_a_default_capath_of_unhashed_files_does_not_hide_the_bundle(self):
        code, err = self.sign_in_by_default(self.cert_dir("ca2", hashed=False), "ca1")
        self.assertIsNone(code, err)

    def test_a_default_capath_holding_only_crl_entries_does_not_hide_the_bundle(self):
        code, err = self.sign_in_by_default(self.cert_dir("ca2", crl=True), "ca1")
        self.assertIsNone(code, err)

    def test_a_default_capath_of_hashed_certificates_is_not_replaced_by_a_bundle(self):
        code, err = self.sign_in_by_default(self.cert_dir("ca2"), "ca1")
        self.assertEqual(code, 1)

    def test_a_distribution_bundle_is_still_checked(self):
        code, err = self.sign_in_by_default(self.cert_dir(), "ca2")
        self.assertEqual(code, 1)
        self.assertIn("certificate", err)

    def test_each_trust_variable_alone_stops_the_fallback_even_when_empty(self):
        for name in ("SSL_CERT_DIR", "SSL_CERT_FILE", "NIX_SSL_CERT_FILE"):
            for value in ("", "/dev/null"):
                with self.subTest(name=name, value=value):
                    code, err = self.sign_in_by_default(self.cert_dir("ca2", hashed=False), "ca1", env={name: value})
                    self.assertEqual(code, 1, err)

    def test_an_explicit_empty_trust_is_not_widened(self):
        for extra in ({"SSL_CERT_FILE": "/dev/null", "SSL_CERT_DIR": str(self.cert_dir("ca2", hashed=False))},
                      {"SSL_CERT_FILE": "/dev/null", "SSL_CERT_DIR": str(self.cert_dir())},
                      {"SSL_CERT_FILE": "/dev/null"}):
            with self.subTest(extra=extra):
                self.assert_refused(cert_host="localhost", ca=self.dir / "ca1.pem", bundles=(str(self.dir / "ca1.pem"),),
                                    extra_env={"NIX_SSL_CERT_FILE": "/dev/null", **extra})

    def test_every_directory_of_a_list_is_respected(self):
        listed = os.pathsep.join([str(self.cert_dir()), str(self.cert_dir("ca2"))])
        self.assert_refused(cert_host="localhost", ca=self.dir / "missing.pem", bundles=(str(self.dir / "ca1.pem"),),
                            extra_env={"SSL_CERT_DIR": listed})
        listed = os.pathsep.join([str(self.cert_dir()), str(self.cert_dir("ca1"))])
        self.assert_trusted(cert_host="localhost", ca=self.dir / "missing.pem", bundles=(str(self.dir / "ca2.pem"),),
                            extra_env={"SSL_CERT_DIR": listed})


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
        self.addCleanup(shutil.rmtree, out_dir, ignore_errors=True)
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
