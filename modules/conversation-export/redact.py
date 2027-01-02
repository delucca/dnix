"""Replaces the secrets in a message's text. Every export of bilbo conversation files passes text and file names through it."""
from __future__ import annotations

import functools
import re
import unicodedata


# The secret filter. Strangers write its input, so every repeat that can backtrack is bounded.

REDACTED = "[redacted]"


def spaced(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern.replace(" ", r"\s{1,3}"))


SHAPES = re.compile(
    r"(?<![A-Za-z0-9_])(?:sk-[A-Za-z0-9_-]{16,200}|gh[pousr]_[A-Za-z0-9]{20,255}|github_pat_[A-Za-z0-9_]{20,255}"
    r"|AKIA[0-9A-Z]{16}|xox[a-z]-[A-Za-z0-9-]{10,250}"
    r"|eyJ[A-Za-z0-9_-]{4,2000}\.[A-Za-z0-9_-]{4,4000}\.[A-Za-z0-9_-]{4,1000})"
    # Not bounded, and linear: the first BEGIN takes all up to its END or the end of the text.
    r"|-----BEGIN [A-Z0-9 ]{0,40}-----[\s\S]*?(?:-----END [A-Z0-9 ]{0,40}-----|\Z)"
    r"|otpauth://\S+"
)
# The value in NAME_KEY=value, as an environment file writes it. Only names in capitals, so code such as sort_key=x stays.
ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9])[A-Z0-9_]{0,80}_(?:KEY|TOKEN|SECRET|PASSWORD)[*_~`]{0,3}(?:=(?![= \t])|[ \t]{1,3}=(?!=)[ \t]{0,3})"
    r"(?P<secret>\"[^\"\n]+\"|'[^'\n]+'|[\"'`]?[^\s\"'`]+)"
)
# The password in scheme://user:password@host.
USERINFO = re.compile(
    r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]{0,30}://[^\s/?#:<>\"]{0,300}:(?P<secret>[^\s/?#<>\"]+)@"
)
# Whoever holds a webhook's address can post through it.
WEBHOOK = re.compile(
    r"(?<![A-Za-z0-9-])(?:hooks\.slack\.com/|hooks\.zapier\.com/|hook\.[a-z0-9]{1,10}\.make\.com/"
    r"|discord(?:app)?\.com/api/(?:v\d{1,2}/)?webhooks/|[a-z0-9-]{1,63}\.webhook\.office\.com/"
    r"|outlook\.office(?:365)?\.com/webhook/|chat\.googleapis\.com/v1/spaces/|api\.telegram\.org/bot(?=\d)"
    r"|maker\.ifttt\.com/trigger/"
    # The addresses of Power Automate's flows, which Teams' webhooks are now.
    r"|(?:[a-z0-9-]{1,63}\.){1,5}logic\.azure\.com(?::443)?/workflows/"
    r"|(?:[a-z0-9-]{1,63}\.){1,5}environment\.api\.powerplatform\.com(?::443)?/powerautomate/)"
    r"(?P<secret>[^\s<>\"]+)",
    re.IGNORECASE,
)
URL = re.compile(r"(?P<scheme>https?://|www\.)(?P<host>[^\s<>\"/?#]{0,300})(?P<rest>[^\s<>\"]{0,4000})", re.IGNORECASE)
LINK_WORD = re.compile(r"token|reset|verify|magic|senha|redefinir|\bcode=[A-Za-z0-9_-]{16}", re.IGNORECASE)
OPAQUE = re.compile(r"[A-Za-z0-9_-]{16,}")
# After these, a value is a secret also without a digit.
LINK_VALUE = re.compile(r"(?:token|\bcode)=[A-Za-z0-9_-]{16}", re.IGNORECASE)

CODE = re.compile(
    r"(?<![^\W_]|-)(?:g-\d{4,8}|\d{3}[- ]\d{3}|\d{4,8}"
    r"|(?P<mixed>(?=[a-z0-9]{0,7}\d)(?=[a-z0-9]{0,7}[a-z])[a-z0-9]{6,8}))(?![^\W_]|-)"
)
CUE = spaced(
    r"codigo de (?:verificacao|acesso|seguranca|confirmacao|autenticacao|ativacao|login)"
    r"|seu codigo(?: \w{1,30}){0,3} e\b|(?:verification|security|login|access|one-time) code|\byour(?: \w{1,30}){0,3} code is\b"
    r"|\botp\b|\b2fa\b|\btoken\b"
)
WARNING = spaced(r"nao compartilhe|do not share")
SECRET_WORD = re.compile(r"\b(?:codigo|code|senha|pin|token)\b")
LABEL = re.compile(r"\b(?:codigo|code)\s{0,3}:\s{0,3}[*_~]{0,3}\Z")
NOT_CODE_BEFORE = re.compile(r"(?:[$€£] {0,2}|\d[.,/:])\Z")
NOT_CODE_AFTER = re.compile(r"[.,/:]\d| {0,2}(?:reais|brl|usd|eur)\b")
# No part of a phone number holds ". ", which ends the sentence of a code.
PHONE = re.compile(r"\+?\(?\d(?:(?:(?!\. )[ ().-]){0,2}\d){6,30}")

# WhatsApp writes bold, italics and struck text as *word*, _word_ and ~word~, and \b takes _ for a letter. ` marks code.
WORD_END = r"(?![^\W_])[*_~`]{0,3}"
PASSWORD = r"(?<![^\W_])(?:senha|password|passwd|pwd|passcode|pin)" + WORD_END
PASSWORD_COLON = re.compile(
    PASSWORD + r"(?:[ \t]{1,3}[\w-]{1,40}){0,4}[*~]{0,3}[ \t]{0,3}[:=](?!//)[ \t]{0,3}\n?[ \t]{0,3}(?P<secret>[^\n]{1,1000})"
)
PASSWORD_SAYS = re.compile(PASSWORD + r"(?:\s{1,3}[\w-]{1,40}){0,4}?\s{1,3}(?:e|is)\s{1,3}(?P<secret>\S{1,200})")
UP_TO_SECRET = r"(?:[ \t]{1,3}[\w-]{1,40}){0,4}?(?:[ \t]{1,3}|[ \t]{0,3}\n[ \t]{0,3})"
PASSWORD_BARE = re.compile(PASSWORD + UP_TO_SECRET + r"(?P<secret>(?=\S{0,200}\d)\S{6,200})")
PIN_BARE = re.compile(
    r"(?<![^\W_])(?:senha|pin)" + WORD_END + UP_TO_SECRET + r"[*_~]{0,3}(?P<secret>\d{4,5})(?![^\W_]|[-.,/:]\d)"
)


# The characters bilbo drops when it shows a line, so one inside a word hides nothing from its reader.
UNSEEN = re.compile(
    r"(?<=\w)[\x00-\x08\x0e-\x1f\x7f-\x84\x86-\x9f\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    r"\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb"
    r"\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]+(?=\w)"
)


@functools.lru_cache(maxsize=4096)
def fold_char(char: str) -> str:
    base, *marks = unicodedata.normalize("NFKD", char)
    if all(map(unicodedata.combining, marks)):
        char = base
    return char.lower() if len(char.lower()) == 1 else char


def fold(text: str) -> str:
    """Without accents and case, one character for one, so a position here is the same in `text`."""
    return text.lower() if text.isascii() else "".join(map(fold_char, text))


def shaped_secrets(text: str):
    for pattern in (ASSIGNMENT, USERINFO, WEBHOOK):
        for found in pattern.finditer(text):
            if not found["secret"].startswith(REDACTED):
                yield found.span("secret")


def link_secrets(text: str):
    for url in URL.finditer(text):
        rest = url["rest"]
        opaque = LINK_VALUE.search(rest) or any(any(char.isdigit() for char in run) for run in OPAQUE.findall(rest))
        if opaque and LINK_WORD.search(url.group()):
            yield url.start("rest") + rest.startswith("/"), url.end()
            if "@" in url["host"]:
                yield url.start("host"), url.start("host") + url["host"].rindex("@")


def login_codes(text: str, folded: str):
    warned = WARNING.search(folded) and SECRET_WORD.search(folded)
    # A phone number clears what stands inside it, not what it starts with: a number often follows a code.
    in_phone = bytearray(len(folded))
    for phone in PHONE.finditer(folded):
        if phone.group().startswith("+") or sum(char.isdigit() for char in phone.group()) >= 10:
            first, last = phone.start() + 1, phone.end()
            in_phone[first:last] = bytes([1]) * (last - first)
    for code in CODE.finditer(folded):
        start, end = code.span()
        before = folded[max(0, start - 20):start]
        if code["mixed"] and not text[start:end].isupper():
            continue
        if NOT_CODE_BEFORE.search(before) or NOT_CODE_AFTER.match(folded, end):
            continue
        if in_phone[start]:
            continue
        near = folded[max(0, start - 80):end + 80]
        if LABEL.search(before) or CUE.search(near) or (warned and (WARNING.search(near) or SECRET_WORD.search(near))):
            yield start, end


def passwords(folded: str):
    for pattern in (PASSWORD_COLON, PASSWORD_SAYS, PASSWORD_BARE, PIN_BARE):
        for found in pattern.finditer(folded):
            secret = found["secret"]
            if secret.startswith(REDACTED):
                continue
            if pattern is PASSWORD_SAYS:
                core = secret.rstrip(".,;:!?…\"')]}")
                if len(core) < 4 or core.isalpha():
                    continue
            yield found.span("secret")


def redact(text: str) -> str:
    composed = UNSEEN.sub("", unicodedata.normalize("NFC", text))
    folded = fold(composed)
    spans = [found.span() for found in SHAPES.finditer(composed)]
    spans += [*shaped_secrets(composed), *link_secrets(composed), *login_codes(composed, folded), *passwords(folded)]
    if not spans:
        return text
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    pieces, done = [], 0
    for start, end in merged:
        pieces += composed[done:start], REDACTED
        done = end
    return "".join(pieces) + composed[done:]
