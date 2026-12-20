"""Linear's GraphQL API as the configured application: its settings, its kept token and one call."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import credential  # noqa: E402

SKILL = "use-linear"
API = "https://api.linear.app"
UPLOADS = "https://uploads.linear.app"
STATE_DIR = Path.home() / ".local" / "state" / SKILL
RENEW_BEFORE = 5 * 86400
TIMEOUT = 30

_held: dict | None = None
_asked_now = False


class LinearError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass(frozen=True)
class Settings:
    scopes: tuple[str, ...]
    label_groups: tuple[str, ...]


def settings() -> Settings:
    return _settings(credential.settings(SKILL))


def _settings(raw: dict) -> Settings:
    scopes = raw.get("scopes")
    if not _names(scopes):
        sys.exit(f"{SKILL}: set dnix.ai.skills.{SKILL}.settings.scopes "
                 "to the scopes every process of this application asks for.")
    groups = (raw.get("refuse") or {}).get("labelGroups", [])
    if groups != [] and not _names(groups):
        sys.exit(f"{SKILL}: set dnix.ai.skills.{SKILL}.settings.refuse.labelGroups to a list of label group names.")
    return Settings(tuple(scopes), tuple(groups))


def _names(value) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v for v in value)


def token_state() -> tuple[bool, float | None]:
    return _asked_now, _held["expires_at"] if _held else None


def graphql(document: str, variables: dict | None = None) -> dict:
    raw = credential.settings(SKILL)
    scopes = _settings(raw).scopes
    asked = _fingerprint(raw, scopes)
    token = _token(scopes, asked)
    status, headers, answer = _query(token, document, variables)
    # Only a refused token repeats a request: a mutation sent twice is done twice.
    if _token_refused(status, answer):
        token = _after_refusal(token, scopes, asked)
        status, headers, answer = _query(token, document, variables)
        if _token_refused(status, answer):
            raise LinearError("auth", "Linear refuses the token it just gave")
    return _data(status, headers, answer)


def download(url: str) -> tuple[bytes, str]:
    """A file uploaded to Linear, by its link, with its content type."""
    if not url.startswith(UPLOADS + "/"):
        raise LinearError("refused", f"only a file on {UPLOADS} is read with the token")
    raw = credential.settings(SKILL)
    scopes = _settings(raw).scopes
    asked = _fingerprint(raw, scopes)
    token = _token(scopes, asked)
    status, headers, body = _get(url, token)
    if status == 401:
        token = _after_refusal(token, scopes, asked)
        status, headers, body = _get(url, token)
        if status == 401:
            raise LinearError("auth", "Linear refuses the token it just gave")
    _raise_for_limits(status, headers, {})
    if status in (403, 404):
        raise LinearError("not_found", f"no file at {url}, or not one this application may read")
    if status != 200:
        raise LinearError("failed", f"Linear answered {status} for the file")
    return body, headers.get("Content-Type") or ""


def _fingerprint(raw: dict, scopes: tuple[str, ...]) -> str:
    # From the references and not the values, so that finding a kept token reads nothing from the vault.
    refs = raw.get("secrets") or {}
    text = "\n".join([str(refs.get("clientId")), str(refs.get("clientSecret")), ",".join(scopes)])
    return hashlib.sha256(text.encode()).hexdigest()


def _token(scopes: tuple[str, ...], asked: str) -> dict:
    global _held
    if _held and _held["asked"] == asked:
        return _held
    kept = _kept(asked)
    now = time.time()
    if kept and kept["expires_at"] - now > RENEW_BEFORE:
        _held = kept
        return _held
    try:
        _held = _ask(scopes, asked)
    except LinearError as error:
        if not kept or kept["expires_at"] <= now:
            raise
        until = time.strftime("%Y-%m-%d %H:%M", time.localtime(kept["expires_at"]))
        print(f"{SKILL}: warning: no new token ({error.message}), so the kept one is used until {until}",
              file=sys.stderr)
        _held = kept
    return _held


def _after_refusal(refused: dict, scopes: tuple[str, ...], asked: str) -> dict:
    global _held
    kept = _kept(asked)
    if kept and kept["access_token"] != refused["access_token"] and kept["expires_at"] > time.time():
        _held = kept
    else:
        _held = _ask(scopes, asked)
    return _held


def _kept(asked: str) -> dict | None:
    try:
        kept = json.loads((STATE_DIR / "token.json").read_text())
    except (OSError, ValueError):
        return None
    if (isinstance(kept, dict) and kept.get("asked") == asked
            and isinstance(kept.get("access_token"), str) and kept["access_token"]
            and isinstance(kept.get("expires_at"), (int, float))):
        return kept
    return None


def _ask(scopes: tuple[str, ...], asked: str) -> dict:
    global _asked_now
    client_id = _secret("clientId", "Linear client id")
    client_secret = _secret("clientSecret", "Linear client secret")
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    form = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": ",".join(scopes)}).encode()
    status, headers, answer = _post(f"{API}/oauth/token", form, {
        "Authorization": f"Basic {basic}",
        "Content-Type": "application/x-www-form-urlencoded",
    })
    _raise_for_limits(status, headers, answer)
    token, lasts = answer.get("access_token"), answer.get("expires_in")
    if status != 200 or not isinstance(token, str) or not token or not isinstance(lasts, (int, float)):
        said = ": ".join(str(answer[key]) for key in ("error", "error_description") if answer.get(key))
        raise LinearError("auth", f"Linear gave no token (HTTP {status})" + (f": {said}" if said else ""))
    fresh = {"asked": asked, "access_token": token, "expires_at": time.time() + lasts}
    _keep(fresh)
    _asked_now = True
    return fresh


def _secret(key: str, label: str) -> str:
    try:
        return credential.read(SKILL, key, label=label)
    except SystemExit as stop:
        raise LinearError("auth", str(stop.code)) from None


def _keep(token: dict) -> None:
    # Every session of the machine reads this file: a new file renamed over it is never seen half written.
    fresh = STATE_DIR / f".token.{os.getpid()}.{time.time_ns()}"
    try:
        STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(STATE_DIR, STATE_DIR.stat().st_mode & 0o700)
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
            json.dump(token, out)
        os.replace(fresh, STATE_DIR / "token.json")
    except OSError:
        with contextlib.suppress(OSError):
            fresh.unlink(missing_ok=True)
        print(f"{SKILL}: the token could not be kept in {STATE_DIR}, so the next call asks Linear for another",
              file=sys.stderr)


def _query(token: dict, document: str, variables: dict | None):
    body = json.dumps({"query": document, "variables": variables or {}}).encode()
    return _post(f"{API}/graphql", body, {
        "Authorization": f"Bearer {token['access_token']}",
        "Content-Type": "application/json",
    })


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def _get(url: str, token: dict):
    request = urllib.request.Request(url, headers={"User-Agent": SKILL,
                                                   "Authorization": f"Bearer {token['access_token']}"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as reply:
            return reply.status, reply.headers, reply.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, b""
    except (OSError, http.client.HTTPException) as error:
        reason = getattr(error, "reason", None) or error
        raise LinearError("unreachable", f"Linear cannot be reached: {reason}") from None


def _post(url: str, body: bytes, headers: dict[str, str]):
    request = urllib.request.Request(url, data=body, method="POST", headers={"User-Agent": SKILL, **headers})
    # The default handlers, so HTTPS_PROXY is honoured with CONNECT and the proxy resolves the name: the only
    # way out of a sandbox. Only a redirect is refused, since urllib would send the Authorization header along.
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as reply:
            return reply.status, reply.headers, _parse(reply.read())
    except urllib.error.HTTPError as error:
        try:
            raw = error.read()
        except (OSError, http.client.HTTPException):
            raw = b""
        return error.code, error.headers, _parse(raw)
    except (OSError, http.client.HTTPException) as error:
        reason = getattr(error, "reason", None) or error
        raise LinearError("unreachable", f"Linear cannot be reached: {reason}") from None


def _parse(raw: bytes) -> dict:
    try:
        answer = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return answer if isinstance(answer, dict) else {}


def _errors(answer: dict) -> list[dict]:
    errors = answer.get("errors")
    return [error for error in errors if isinstance(error, dict)] if isinstance(errors, list) else []


def _codes(answer: dict) -> list:
    return [(error.get("extensions") or {}).get("code") for error in _errors(answer)]


def _token_refused(status: int, answer: dict) -> bool:
    return status == 401 or "AUTHENTICATION_ERROR" in _codes(answer)


def _raise_for_limits(status: int, headers, answer: dict) -> None:
    if status == 429 or "RATELIMITED" in _codes(answer):
        raise LinearError("limit", "Linear's rate limit is reached." + _reset(headers))
    if status >= 500:
        raise LinearError("unreachable", f"Linear answered {status}")


def _reset(headers) -> str:
    try:
        at = time.time() + float(headers.get("Retry-After"))
    except (TypeError, ValueError):
        try:
            at = float(headers.get("X-RateLimit-Requests-Reset")) / 1000
        except (TypeError, ValueError):
            return ""
    return f" It resets at {time.strftime('%H:%M', time.localtime(at))}."


def _data(status: int, headers, answer: dict) -> dict:
    _raise_for_limits(status, headers, answer)
    errors = _errors(answer)
    for error in errors:
        message = str(error.get("message") or "")
        if message.startswith("Entity not found"):
            entity = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", message.partition(":")[2].strip()).lower()
            raise LinearError("not_found", f"no {entity}" if entity else "Linear found nothing by that id")
    for error in errors:
        extensions = error.get("extensions") or {}
        if extensions.get("userError") is True:
            said = extensions.get("userPresentableMessage") or error.get("message")
            raise LinearError("refused", f"Linear refused: {said}")
    if errors:
        raise LinearError("failed", str(errors[0].get("message") or f"Linear answered {status} with an error"))
    data = answer.get("data")
    if status != 200 or not isinstance(data, dict):
        raise LinearError("failed", f"Linear answered {status} without data")
    return data
