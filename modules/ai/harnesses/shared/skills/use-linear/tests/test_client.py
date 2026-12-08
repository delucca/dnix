#!/usr/bin/env python3
"""Test linear_client against a loopback fake of Linear, with a fake secret reader in a throwaway ~/.config/ai."""

import contextlib
import importlib
import io
import json
import os
from pathlib import Path
import shlex
import socket
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.parse

sys.dont_write_bytecode = True
COMMON = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
sys.argv = sys.argv[:1]
for name in list(os.environ):
    if name.lower().endswith("_proxy"):
        del os.environ[name]
# Without any proxy variable, macOS's urllib falls back to the system's proxy settings.
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"
sys.path.insert(0, str(COMMON / "lib"))
sys.path.insert(0, str(COMMON / "skills/use-linear/scripts"))
sys.path.insert(0, str(COMMON / "skills/use-linear/tests"))
import credential  # noqa: E402
import linear_client  # noqa: E402
from fake_linear import BASIC, CLIENT_ID, CLIENT_SECRET, FILE, VIEWER, FakeLinear  # noqa: E402

ID_REF = "op://test/Linear/client_id"
SECRET_REF = "op://test/Linear/client_secret"
READER = """#!/bin/sh
echo "$1" >> {runs}
case "$1" in
  {id_ref}) echo {client_id} ;;
  {secret_ref}) echo {client_secret} ;;
  *) echo "no such item: $1" >&2; exit 3 ;;
esac
"""
SCOPES = ["write", "read", "app:mentionable"]
DAY = 86400


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.runs = root / "runs"
        self.reader = root / "reader"
        self.reader.write_text(READER.format(
            runs=shlex.quote(str(self.runs)), id_ref=ID_REF, secret_ref=SECRET_REF,
            client_id=CLIENT_ID, client_secret=CLIENT_SECRET))
        self.reader.chmod(0o755)
        credential.AI_DIR = root / "ai"
        (credential.AI_DIR / "settings").mkdir(parents=True)
        self.use_reader(self.reader)
        self.configure(scopes=SCOPES)
        self.state = root / "state" / "use-linear"
        self.fake = FakeLinear().__enter__()
        self.addCleanup(self.fake.__exit__)
        self.out = io.StringIO()
        self.new_run()

    def tearDown(self):
        seen = self.out.getvalue()
        for secret in [CLIENT_SECRET, BASIC.split()[1], *self.fake.issued]:
            self.assertNotIn(secret, seen, "a secret or a token was printed")

    def use_reader(self, reader):
        (credential.AI_DIR / "secrets.json").write_text(json.dumps({"readCommand": [str(reader)]}))

    def configure(self, **settings):
        settings.setdefault("secrets", {"clientId": ID_REF, "clientSecret": SECRET_REF})
        (credential.AI_DIR / "settings" / "use-linear.json").write_text(json.dumps(settings))

    def new_run(self):
        """A new process: nothing held in memory, only what is on disk."""
        importlib.reload(linear_client)
        linear_client.API = self.fake.url
        linear_client.UPLOADS = self.fake.url
        linear_client.STATE_DIR = self.state

    def call(self, document="query Viewer { viewer { name app } }", variables=None):
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.out):
            return linear_client.graphql(document, variables)

    def failure(self):
        with self.assertRaises(linear_client.LinearError) as caught:
            self.call()
        self.out.write(caught.exception.message)
        return caught.exception

    def reader_runs(self) -> int:
        return len(self.runs.read_text().splitlines()) if self.runs.exists() else 0

    def asks(self) -> int:
        return self.fake.paths().count("/oauth/token")

    def kept(self) -> dict:
        return json.loads((self.state / "token.json").read_text())

    def keep(self, **changes):
        (self.state / "token.json").write_text(json.dumps({**self.kept(), **changes}))


class TokenTest(ClientTest):
    def test_token_request_and_query(self):
        data = self.call("query One($id: String!) { issue(id: $id) { title } }", {"id": "ENG-12"})
        self.assertEqual(data, VIEWER)
        self.assertEqual(self.fake.paths(), ["/oauth/token", "/graphql"])
        path, headers, body = self.fake.requests[0]
        self.assertEqual(headers["Authorization"], BASIC)
        self.assertEqual(headers["Content-Type"], "application/x-www-form-urlencoded")
        self.assertEqual(headers["User-Agent"], "use-linear")
        self.assertEqual(urllib.parse.parse_qs(body.decode()),
                         {"grant_type": ["client_credentials"], "scope": ["write,read,app:mentionable"]})
        _, headers, body = self.fake.requests[1]
        self.assertEqual(headers["Authorization"], f"Bearer {self.fake.issued[0]}")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["User-Agent"], "use-linear")
        self.assertEqual(json.loads(body), {"query": "query One($id: String!) { issue(id: $id) { title } }",
                                            "variables": {"id": "ENG-12"}})

    def test_a_kept_token_reads_no_secret(self):
        self.call()
        self.assertEqual(self.reader_runs(), 2)
        asked, expiry = linear_client.token_state()
        self.assertTrue(asked)
        self.assertAlmostEqual(expiry, time.time() + self.fake.expires_in, delta=60)
        self.new_run()
        self.assertEqual(linear_client.token_state(), (False, None))
        self.call()
        self.call()
        self.assertEqual(self.asks(), 1)
        self.assertEqual(self.reader_runs(), 2)
        self.assertEqual(linear_client.token_state(), (False, expiry))

    def test_the_file_is_the_users_alone(self):
        self.call()
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.state / "token.json").stat().st_mode), 0o600)
        kept = self.kept()
        self.assertEqual(set(kept), {"asked", "access_token", "expires_at"})
        self.assertEqual(kept["access_token"], self.fake.issued[0])
        self.assertAlmostEqual(kept["expires_at"], time.time() + self.fake.expires_in, delta=60)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), ["token.json"])

    def test_an_open_folder_is_closed(self):
        self.state.mkdir(parents=True)
        self.state.chmod(0o755)
        self.call()
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)

    def test_a_mode_that_cannot_change_still_keeps_the_token(self):
        self.state.mkdir(parents=True)
        with mock.patch.object(linear_client.os, "chmod", side_effect=PermissionError(1, "Operation not permitted")):
            self.call()
        self.assertNotIn("could not be kept", self.out.getvalue())
        self.assertEqual(self.kept()["access_token"], self.fake.issued[0])
        self.new_run()
        self.call()
        self.assertEqual(self.asks(), 1)

    def test_five_days_left_keeps_it_and_fewer_renew_it(self):
        self.call()
        self.keep(expires_at=time.time() + 5 * DAY + 3600)
        self.new_run()
        self.call()
        self.assertEqual(self.asks(), 1)
        self.keep(expires_at=time.time() + 5 * DAY - 3600)
        self.new_run()
        self.call()
        self.assertEqual(self.asks(), 2)
        self.assertEqual(self.fake.bearer(), self.fake.issued[1])
        self.assertEqual(self.kept()["access_token"], self.fake.issued[1])
        self.assertTrue(linear_client.token_state()[0])

    def test_a_failed_renewal_with_time_left_uses_the_kept_token(self):
        self.call()
        self.keep(expires_at=time.time() + 2 * DAY)
        self.fake.token_reply = (400, {"error": "invalid_client", "error_description": "Client authentication failed"})
        self.new_run()
        self.assertEqual(self.call(), VIEWER)
        self.assertEqual(self.fake.bearer(), self.fake.issued[0])
        self.assertIn("use-linear: warning: no new token (Linear gave no token (HTTP 400): invalid_client: "
                      "Client authentication failed), so the kept one is used until", self.out.getvalue())
        self.assertEqual(linear_client.token_state()[0], False)

    def test_a_failed_vault_with_time_left_uses_the_kept_token(self):
        self.call()
        self.keep(expires_at=time.time() + 2 * DAY)
        broken = Path(self.tmp.name) / "broken"
        broken.write_text("#!/bin/sh\necho 'vault locked' >&2\nexit 1\n")
        broken.chmod(0o755)
        self.use_reader(broken)
        self.new_run()
        self.assertEqual(self.call(), VIEWER)
        self.assertEqual(self.asks(), 1)
        self.assertIn("use-linear: warning: no new token (Failed to read Linear client id", self.out.getvalue())

    def test_a_failed_renewal_without_time_left_fails(self):
        self.call()
        self.keep(expires_at=time.time() - 60)
        self.fake.token_reply = (400, {"error": "invalid_client"})
        self.new_run()
        error = self.failure()
        self.assertEqual((error.kind, error.message), ("auth", "Linear gave no token (HTTP 400): invalid_client"))

    def test_a_vault_failure_is_an_auth_error(self):
        self.configure(scopes=SCOPES, secrets={"clientId": ID_REF, "clientSecret": "op://test/Linear/gone"})
        error = self.failure()
        self.assertEqual(error.kind, "auth")
        self.assertIn("Failed to read Linear client secret from op://test/Linear/gone", error.message)
        self.assertEqual(self.fake.paths(), [])

    def test_a_token_asked_with_other_settings_is_ignored(self):
        other = self.fake.mint()
        self.state.mkdir(parents=True)
        (self.state / "token.json").write_text(
            json.dumps({"asked": "another application", "access_token": other, "expires_at": time.time() + 20 * DAY}))
        self.call()
        self.assertEqual(self.asks(), 1)
        self.assertEqual(self.fake.bearer(), self.fake.issued[1])
        self.assertEqual(self.kept()["access_token"], self.fake.issued[1])
        self.assertNotEqual(self.kept()["asked"], "another application")

    def test_other_scopes_are_another_token(self):
        self.call()
        self.configure(scopes=["read"])
        self.new_run()
        self.call()
        self.assertEqual(self.asks(), 2)

    def test_an_unwritable_folder_still_answers(self):
        self.state.mkdir(parents=True)
        self.state.chmod(0o500)
        self.addCleanup(self.state.chmod, 0o700)
        if os.access(self.state, os.W_OK):
            self.skipTest("this user writes any folder")
        self.assertEqual(self.call(), VIEWER)
        self.assertEqual(self.call(), VIEWER)
        self.assertEqual(self.asks(), 1)
        self.assertIn(f"use-linear: the token could not be kept in {self.state}, "
                      "so the next call asks Linear for another\n", self.out.getvalue())


class RefusedTokenTest(ClientTest):
    def test_a_401_asks_one_token_and_repeats_the_call_once(self):
        self.call()
        self.fake.valid.discard(self.fake.issued[0])
        self.new_run()
        self.assertEqual(self.call(), VIEWER)
        self.assertEqual(self.fake.paths(), ["/oauth/token", "/graphql", "/graphql", "/oauth/token", "/graphql"])
        self.assertEqual(self.kept()["access_token"], self.fake.issued[1])

    def test_an_authentication_error_in_a_200_does_the_same(self):
        self.call()
        self.fake.replies.append((200, {}, {"errors": [{"message": "Token expired",
                                                        "extensions": {"code": "AUTHENTICATION_ERROR"}}]}))
        self.assertEqual(self.call(), VIEWER)
        self.assertEqual(self.fake.paths(), ["/oauth/token", "/graphql", "/graphql", "/oauth/token", "/graphql"])

    def test_refused_twice_is_an_auth_error(self):
        self.fake.refuse_all = True
        error = self.failure()
        self.assertEqual((error.kind, error.message), ("auth", "Linear refuses the token it just gave"))
        self.assertEqual(self.fake.paths(), ["/oauth/token", "/graphql", "/oauth/token", "/graphql"])

    def test_after_a_401_a_newer_token_in_the_file_is_used(self):
        self.call()
        newer = self.fake.mint()
        self.keep(access_token=newer)
        self.fake.valid.discard(self.fake.issued[0])
        self.assertEqual(self.call(), VIEWER)
        self.assertEqual(self.asks(), 1)
        self.assertEqual(self.fake.bearer(), newer)


class DownloadTest(ClientTest):
    def fetch(self, path="/files/door"):
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.out):
            return linear_client.download(self.fake.url + path)

    def test_a_file_comes_with_its_type(self):
        self.assertEqual(self.fetch(), (FILE, "image/jpeg"))
        self.assertEqual(self.fake.paths(), ["/oauth/token", "/files/door"])

    def test_a_dead_kept_token_is_renewed_once(self):
        self.call()
        self.fake.valid.discard(self.fake.issued[0])
        self.new_run()
        self.assertEqual(self.fetch(), (FILE, "image/jpeg"))
        self.assertEqual(self.asks(), 2)
        self.assertEqual(self.kept()["access_token"], self.fake.issued[1])

    def test_refused_twice_is_an_auth_error(self):
        self.fake.refuse_all = True
        with self.assertRaises(linear_client.LinearError) as caught:
            self.fetch()
        self.assertEqual(caught.exception.kind, "auth")

    def test_a_missing_file_is_not_found(self):
        with self.assertRaises(linear_client.LinearError) as caught:
            self.fetch("/files/other")
        self.assertEqual(caught.exception.kind, "not_found")

    def test_another_host_gets_no_token(self):
        with self.assertRaises(linear_client.LinearError) as caught:
            linear_client.download("https://example.com/files/door")
        self.assertEqual(caught.exception.kind, "refused")
        self.assertEqual(self.fake.paths(), [])


class FailureTest(ClientTest):
    def setUp(self):
        super().setUp()
        self.call()

    def answer(self, status, body, headers=None):
        self.fake.replies.append((status, headers or {}, body))
        error = self.failure()
        self.assertEqual(self.fake.paths().count("/graphql"), 2, "a failed request was repeated")
        return error

    def test_429(self):
        reset = time.time() + 3600
        error = self.answer(429, {"errors": [{"message": "Rate limit exceeded", "extensions": {"code": "RATELIMITED"}}]},
                            {"X-RateLimit-Requests-Reset": str(int(reset * 1000))})
        self.assertEqual((error.kind, error.message), (
            "limit", f"Linear's rate limit is reached. It resets at {time.strftime('%H:%M', time.localtime(reset))}."))

    def test_ratelimited_code_with_retry_after(self):
        error = self.answer(400, {"errors": [{"message": "Rate limit exceeded", "extensions": {"code": "RATELIMITED"}}]},
                            {"Retry-After": "120"})
        self.assertEqual(error.kind, "limit")
        self.assertRegex(error.message, r"^Linear's rate limit is reached\. It resets at \d\d:\d\d\.$")

    def test_500(self):
        error = self.answer(500, {})
        self.assertEqual((error.kind, error.message), ("unreachable", "Linear answered 500"))

    def test_entity_not_found(self):
        error = self.answer(200, {"data": None, "errors": [{
            "message": "Entity not found: Issue",
            "extensions": {"code": "INPUT_ERROR", "userError": True,
                           "userPresentableMessage": "Could not find referenced Issue."}}]})
        self.assertEqual((error.kind, error.message), ("not_found", "no issue"))

    def test_a_user_error(self):
        error = self.answer(200, {"data": None, "errors": [{
            "message": "Argument Validation Error",
            "extensions": {"code": "INPUT_ERROR", "userError": True,
                           "userPresentableMessage": "The project must include the issue's team"}}]})
        self.assertEqual((error.kind, error.message), ("refused", "Linear refused: The project must include the issue's team"))

    def test_errors_beside_data_fail(self):
        error = self.answer(200, {"data": {"viewer": None}, "errors": [{"message": "Something broke",
                                                                         "extensions": {"code": "INTERNAL_ERROR"}}]})
        self.assertEqual((error.kind, error.message), ("failed", "Something broke"))

    def test_an_answer_without_data_fails(self):
        error = self.answer(403, {})
        self.assertEqual((error.kind, error.message), ("failed", "Linear answered 403 without data"))


class RedirectTest(ClientTest):
    def setUp(self):
        super().setUp()
        self.elsewhere = FakeLinear().__enter__()
        self.addCleanup(self.elsewhere.__exit__)
        self.away = {"Location": f"{self.elsewhere.url}/collected"}

    def test_the_token_request_is_not_redirected(self):
        self.fake.token_reply = (302, {}, self.away)
        error = self.failure()
        self.assertEqual((error.kind, error.message), ("auth", "Linear gave no token (HTTP 302)"))
        self.assertEqual(self.elsewhere.requests, [])

    def test_a_query_is_not_redirected(self):
        self.call()
        for status in (301, 302, 303):
            self.fake.replies.append((status, self.away, {}))
            error = self.failure()
            self.assertEqual((error.kind, error.message), ("failed", f"Linear answered {status} without data"))
        self.assertEqual(self.elsewhere.requests, [])


class UnreachableTest(ClientTest):
    def test_a_refused_connection(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            linear_client.API = f"http://127.0.0.1:{probe.getsockname()[1]}"
        error = self.failure()
        self.assertEqual(error.kind, "unreachable")
        self.assertRegex(error.message, r"^Linear cannot be reached: .*refused")

    def test_a_timeout(self):
        with socket.socket() as silent:
            silent.bind(("127.0.0.1", 0))
            silent.listen(1)
            linear_client.API = f"http://127.0.0.1:{silent.getsockname()[1]}"
            linear_client.TIMEOUT = 0.3
            started = time.monotonic()
            error = self.failure()
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual((error.kind, error.message), ("unreachable", "Linear cannot be reached: timed out"))


class SettingsTest(ClientTest):
    MISSING = ("use-linear: set dnix.ai.skills.use-linear.settings.scopes "
               "to the scopes every process of this application asks for.")

    def test_scopes_are_required(self):
        for scopes in (None, [], "read,write", ["read", 1], ["read", ""]):
            with self.subTest(scopes=scopes):
                self.configure(**({} if scopes is None else {"scopes": scopes}))
                with self.assertRaises(SystemExit) as caught:
                    linear_client.settings()
                self.assertEqual(caught.exception.code, self.MISSING)
                with self.assertRaises(SystemExit):
                    self.call()
        self.assertEqual(self.fake.paths(), [])

    def test_settings(self):
        self.assertEqual(linear_client.settings(), linear_client.Settings(tuple(SCOPES), ()))
        self.configure(scopes=SCOPES, refuse={"labelGroups": ["one", "two"]})
        self.assertEqual(linear_client.settings().label_groups, ("one", "two"))
        self.configure(scopes=SCOPES, refuse={"labelGroups": "one"})
        with self.assertRaises(SystemExit) as caught:
            linear_client.settings()
        self.assertIn("settings.refuse.labelGroups", caught.exception.code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
