"""A loopback stand-in for Linear's /oauth/token and /graphql, for the client's tests."""
from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CLIENT_ID = "fake-client-id-5d1e"
CLIENT_SECRET = "fake-client-secret-9b7c"
BASIC = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
VIEWER = {"viewer": {"name": "helper", "app": True}}
FILE = b"\xff\xd8\xff\xe0fake-jpeg"
NOT_AUTHENTICATED = {"errors": [{
    "message": "Authentication required, not authenticated",
    "extensions": {"code": "AUTHENTICATION_ERROR", "type": "authentication error", "userError": True},
}]}


class FakeLinear:
    """``replies`` holds ``(status, headers, body)`` answers that /graphql gives, in order, before its default.
    ``token_reply`` is a ``(status, body)`` or ``(status, body, headers)`` that /oauth/token gives instead of a token.
    """

    def __init__(self):
        self.requests: list[tuple[str, object, bytes]] = []
        self.issued: list[str] = []
        self.valid: set[str] = set()
        self.replies: list[tuple[int, dict, dict]] = []
        self.token_reply: tuple[int, dict] | None = None
        self.refuse_all = False
        self.expires_in = 2591999
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()

    def mint(self) -> str:
        token = f"fake-token-{len(self.issued) + 1}-c3a8"
        self.issued.append(token)
        self.valid.add(token)
        return token

    def paths(self) -> list[str]:
        return [path for path, _, _ in self.requests]

    def bearer(self, index: int = -1) -> str:
        return self.bearer_of([headers for path, headers, _ in self.requests if path == "/graphql"][index])

    def token(self, headers) -> tuple[int, dict, dict]:
        if self.token_reply:
            status, body, *headers = self.token_reply
            return status, (headers[0] if headers else {}), body
        if headers.get("Authorization") != BASIC:
            return 401, {}, {"error": "invalid_client", "error_description": "Client authentication failed"}
        return 200, {}, {"access_token": self.mint(), "token_type": "Bearer", "expires_in": self.expires_in,
                         "scope": "read write"}

    def graphql(self, headers) -> tuple[int, dict, dict]:
        if self.replies:
            return self.replies.pop(0)
        if self.refuse_all or self.bearer_of(headers) not in self.valid:
            return 401, {}, NOT_AUTHENTICATED
        return 200, {}, {"data": VIEWER}

    @staticmethod
    def bearer_of(headers) -> str:
        return (headers.get("Authorization") or "").removeprefix("Bearer ")


def _handler(fake: FakeLinear):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            fake.requests.append((self.path, self.headers, body))
            if self.path.startswith("/files/"):
                self.upload()
                return
            if self.path == "/oauth/token":
                status, headers, answer = fake.token(self.headers)
            elif self.path == "/graphql":
                status, headers, answer = fake.graphql(self.headers)
            else:
                status, headers, answer = 404, {}, {}
            data = json.dumps(answer).encode()
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST

        def upload(self):
            if self.path != "/files/door":
                status, kind, data = 404, "application/json", b"{}"
            elif not fake.refuse_all and fake.bearer_of(self.headers) in fake.valid:
                status, kind, data = 200, "image/jpeg", FILE
            else:
                status, kind, data = 401, "application/json", b"{}"
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    return Handler
