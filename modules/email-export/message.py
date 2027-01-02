"""Read one email from its bytes: what the export keeps of it, and whether it is login mail.

No network and no files. Strangers write the input, so every repeat that can backtrack is bounded.
"""
from __future__ import annotations

import binascii
import codecs
import re
import sys
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass, field, replace
from email.message import Message
from email.parser import BytesHeaderParser, BytesParser
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

# The unit runs `python3 -I`, which adds no folder to the path by itself.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "conversation-export"))
from redact import CUE, SECRET_WORD, SHAPES, UNSEEN, WARNING, fold, login_codes, redact, spaced  # noqa: E402

# What `envelope` reads, for whoever fetches headers alone.
HEADER_FIELDS = (
    "MESSAGE-ID", "IN-REPLY-TO", "REFERENCES", "FROM", "DATE", "SUBJECT", "LIST-ID", "LIST-UNSUBSCRIBE",
)
MAX_TEXT = 100_000
MAX_HTML = 1 << 20
MAX_HEADER = 20_000
MAX_NAMES = 20
MAX_LINKS = 500
MAX_PARTS_DEEP = 30
STUB = 300
REFERENCES = 50


@dataclass
class Sender:
    # Decoded, on one line, without < and >, so that it cannot pass for the address.
    name: str
    # Read from the header as it stands, before any decoding. "" when there is none to trust.
    address: str


@dataclass
class Envelope:
    id: str
    refs: list[str]
    sender: Sender
    date: str
    subject: str
    listed: bool


@dataclass
class Line:
    text: str
    quoted: bool
    # An attribution, a separator or the header block of a quoted message.
    heading: bool = False


@dataclass
class Content:
    lines: list[Line] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)
    # The text of the alternatives not shown. Only the login decision reads it.
    other: str = ""


# Bytes to text

SURROGATE = re.compile("[\ud800-\udfff]")
STRAY = re.compile("[\udc80-\udcff]")
# Read as UTF-8 first: mail often says one of these and holds UTF-8, or the other way round.
AS_UTF8 = {"utf-8", "ascii", "iso8859-1", "iso8859-15", "cp1252"}
# Quadratic on a long input, or able to spell any character from ASCII.
REFUSED = {"punycode", "idna", "unicode-escape", "raw-unicode-escape", "undefined"}


def decode(data: bytes, charset: str | None = None) -> str:
    try:
        name = codecs.lookup(charset or "utf-8").name
    except (LookupError, ValueError):
        name = "utf-8"
    if name not in AS_UTF8 | REFUSED:
        try:
            return SURROGATE.sub("\ufffd", data.decode(name, "replace")).removeprefix("\ufeff")
        except (LookupError, ValueError):
            pass
    text = data.decode("utf-8", "surrogateescape")
    text = STRAY.sub(lambda byte: bytes([ord(byte[0]) - 0xDC00]).decode("cp1252", "replace"), text)
    return text.removeprefix("\ufeff")


def one_line(value: str) -> str:
    return " ".join(value.split())


# Headers

ENCODED = re.compile(r"=\?([^?\s]{1,60})\?([bBqQ])\?(.{0,2000}?)\?=")
ID = re.compile(r"<([\x21-\x3b\x3d\x3f-\x7e]{1,400})>")
BARE_ID = re.compile(r"[\x21-\x3b\x3d\x3f-\x7e]{1,400}")
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"?|<[^<>]*>?|[(),]|[^"<>(),]+')
ADDRESS = re.compile(r"[^\s<>()\[\]\",;:\\@\x00]{1,64}@[^\s<>()\[\]\",;:\\@\x00]{1,255}")


def header(message: Message, name: str, limit: int = MAX_HEADER) -> str:
    for key, value in message.raw_items():
        if key.lower() == name:
            data = str(value)[:limit].encode("utf-8", "surrogateescape")
            return decode(data).replace("\r", "").replace("\n", "")
    return ""


def decode_words(value: str) -> str:
    """The RFC 2047 words of a header, read. Neighbours of one charset are joined first: a character may be split."""
    runs: list = []
    done = 0
    for word in ENCODED.finditer(value):
        try:
            data = word[3].encode()
            data = binascii.a2b_base64(data + b"==") if word[2] in "bB" else binascii.a2b_qp(data, header=True)
        except ValueError:
            continue
        charset = word[1].partition("*")[0].lower()
        between = value[done:word.start()]
        if between.strip() or not done:
            runs.append(between)
        if runs and isinstance(runs[-1], tuple) and runs[-1][0] == charset:
            runs[-1] = (charset, runs[-1][1] + data)
        else:
            runs.append((charset, data))
        done = word.end()
    runs.append(value[done:])
    return "".join(run if isinstance(run, str) else decode(run[1], run[0]) for run in runs)


def parse_sender(value: str) -> Sender:
    """The first mailbox of a From header. An encoded word is set aside first, so it can never give the address."""
    words: list[str] = []

    def hide(word: re.Match) -> str:
        words.append(word[0])
        return f"\x00{len(words) - 1}\x00"

    phrase: list[str] = []
    plain: list[str] = []
    comment: list[str] = []
    angle = inner = None
    depth = 0
    for token in TOKEN.findall(ENCODED.sub(hide, value.replace("\x00", ""))):
        if depth or token == "(":
            depth += (token == "(") - (token == ")")
            if token.startswith("<"):
                inner = token
            comment.append(token)
        elif token == ",":
            if angle is not None or any("@" in part for part in plain):
                break
            phrase.append(token)
        elif token.startswith("<"):
            # With two in one mailbox the last is the address, and the one before is part of the name.
            if angle is not None:
                phrase.append(angle)
            angle = token
        elif token.startswith('"'):
            closed = len(token) > 1 and token.endswith('"')
            phrase.append(re.sub(r"\\(.)", r"\1", token[1:-1] if closed else token[1:]))
        else:
            phrase.append(token)
            plain.append(token)
    angle = angle or inner
    if angle is not None:
        address = angle[1:].removesuffix(">").strip()
    else:
        found = [part for token in plain for part in token.split() if "@" in part]
        address = found[0] if len(found) == 1 else ""
    # isprintable passes the Hangul fillers, which show as nothing.
    if not (ADDRESS.fullmatch(address) and address.isprintable() and all(map(visible, address))):
        address = ""
    name = "".join(phrase)
    if angle is None and address:
        name = name.replace(address, "")
    name = name.strip() or "".join(comment).strip().removeprefix("(").removesuffix(")")
    name = re.sub("\x00(\\d+)\x00", lambda found: words[int(found[1])], name)
    return Sender(one_line(decode_words(name).replace("<", " ").replace(">", " "))[:500], address)


def envelope(raw: bytes) -> Envelope:
    message = BytesHeaderParser().parsebytes(raw)
    value = header(message, "message-id").strip()
    found = ID.findall(value)
    mid = found[0] if found else value if BARE_ID.fullmatch(value) else ""
    # The parent goes last, so that `reversed` walks from the nearest and the first stays the thread's root.
    refs = list(dict.fromkeys(ID.findall(header(message, "references", 10 * MAX_HEADER))))
    for parent in ID.findall(header(message, "in-reply-to"))[:1]:
        if parent not in refs[:1]:
            refs = [ref for ref in refs if ref != parent] + [parent]
    if len(refs) > REFERENCES + 1:
        refs = [refs[0], *refs[-REFERENCES:]]
    return Envelope(
        id=mid,
        refs=refs,
        sender=parse_sender(header(message, "from")),
        date=one_line(header(message, "date"))[:200],
        subject=one_line(decode_words(header(message, "subject")))[:2000],
        listed=any(key.lower() in ("list-id", "list-unsubscribe") for key in message.keys()),
    )


# HTML

BLOCKS = {
    "address", "article", "aside", "br", "caption", "center", "dd", "div", "dl", "dt", "fieldset", "figure", "footer",
    "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
    "table", "tbody", "tfoot", "thead", "tr", "ul",
}
UNREAD = {"script", "style", "template", "title"}
# Characters that show as nothing and are neither spaces nor marks.
BLANKS = "\u115f\u1160\u2800\u3164\uffa0"
NOT_A_LINK = ("#", "mailto:", "tel:", "cid:", "data:")


class Page(HTMLParser):
    """An HTML body as plain text, its blockquotes as lines that start with ">", and its link targets apart."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.links: list[str] = []
        self.parts: list[str] = []
        self.depth = self.unread = self.pre = 0

    def end_line(self) -> None:
        text = "".join(self.parts)
        self.parts = []
        for piece in text.split("\n") if self.pre else [text]:
            if visible(piece := one_line(piece)):
                self.lines.append("> " * min(self.depth, 20) + piece)

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = dict(attrs)
        if tag not in ("link", "base"):
            for target in (values.get("href"), values.get("action")):
                target = (target or "").strip()
                if target and not target.lower().startswith(NOT_A_LINK) and len(self.links) < MAX_LINKS:
                    self.links.append(target[:4000])
        if tag in UNREAD:
            self.unread += 1
        elif tag == "blockquote":
            self.end_line()
            self.depth += 1
        elif tag in BLOCKS:
            self.end_line()
            self.pre += tag == "pre"
        elif tag in ("td", "th"):
            self.parts.append(" ")
        elif tag == "img" and values.get("alt") and not self.unread:
            self.parts.append(f" {values['alt']} ")

    def handle_endtag(self, tag: str) -> None:
        if tag in UNREAD:
            self.unread = max(0, self.unread - 1)
        elif tag == "blockquote":
            self.end_line()
            self.depth = max(0, self.depth - 1)
        elif tag in BLOCKS:
            self.end_line()
            self.pre = max(0, self.pre - (tag == "pre"))
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.unread:
            self.parts.append(data)


def visible(line: str) -> bool:
    return any(not (char.isspace() or char in BLANKS or unicodedata.category(char) in ("Cc", "Cf", "Mn")) for char in line)


def read_html(source: str) -> tuple[str, list[str]]:
    source = source[:MAX_HTML]
    page = Page()
    try:
        page.feed(source)
        page.close()
        page.end_line()
    except (AssertionError, ValueError):
        # The parser gives up on some malformed declarations. The text still matters, its structure less.
        # Never a wider catch: the caller's time limit is raised through here.
        text = unescape(re.sub(r"<[^<>]{0,2000}>", "\n", source))
        return "\n".join(filter(None, map(one_line, text.split("\n")))), page.links
    return SURROGATE.sub("\ufffd", "\n".join(page.lines)), page.links


# Links

# Without the punctuation that ends the sentence around it.
URL = re.compile(r"(?:https?://|www\.)[^\s<>\"]*[^\s<>\"'.,;:!?)\]}]", re.IGNORECASE)
URL_PARTS = re.compile(r"(?P<scheme>https?://|www\.)(?P<host>[^/?#]*)(?P<path>[^?#]*)(?P<query>.*)", re.IGNORECASE)
SIGN_IN_WORD = re.compile(
    r"login|signin|sign-in|auth|verify|confirm|invite|convite|password|senha|token|reset|magic", re.IGNORECASE
)
OPAQUE = re.compile(r"[A-Za-z0-9_-]{16,}")
LONG_LINK = 150


def shorten(found: re.Match) -> str:
    """A link that carries a token or only tracks, cut to its host."""
    url = found[0]
    parts = URL_PARTS.match(url)
    rest = parts["path"] + parts["query"]
    if not (
        len(url) > LONG_LINK
        or any(re.search(r"\d", run) for run in OPAQUE.findall(parts["query"]))
        or (SIGN_IN_WORD.search(url) and OPAQUE.search(rest))
    ):
        return url
    return f"{parts['scheme']}{parts['host'].rpartition('@')[2]}/\u2026"


# Plain parts that are not plain

MARKUP_START = re.compile(
    r"\s{0,200}<(?:!--|(?:!doctype\s{1,5}html|html|head|body|meta|style|div|table|center)\b)", re.IGNORECASE
)
CLOSING_TAG = re.compile(
    r"</(?:html|head|body|style|div|table|tbody|tr|td|p|span|font|a|b|strong|h[1-6]|ul|li|center)\s{0,3}>", re.IGNORECASE
)
STYLESHEET = re.compile(
    r"^[ \t]{0,20}@(?:media|font-face|import)\b|!important\s{0,5}[;}]"
    r"|\A\s{0,200}[.#]?[\w-]{1,60}[^{}\n]{0,200}\{\s{0,5}[a-z-]{2,30}\s{0,5}:",
    re.MULTILINE,
)
CSS_BLOCK = re.compile(r"^[^{}\n]{0,200}\{([^{}]{0,4000})\}", re.MULTILINE)
DECLARATION = re.compile(r"[a-z-]{2,30}\s{0,5}:")
# With its semicolon only, so that "&copy=2" in a link stays.
ENTITY = re.compile(r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[a-zA-Z][a-zA-Z0-9]{1,31});")


def is_markup(text: str) -> bool:
    return bool(MARKUP_START.match(text)) or len(CLOSING_TAG.findall(text)) >= 3


def without_css(text: str) -> str:
    # Three times, for the rules inside an @media and then its empty shell.
    for _ in range(3):
        text = CSS_BLOCK.sub(lambda block: "" if DECLARATION.search(block[1]) or not block[1].strip() else block[0], text)
    return text


def unescape_lines(text: str) -> str:
    lines = []
    for line in text.split("\n"):
        read = ENTITY.sub(lambda entity: unescape(entity[0]), line)
        if visible(read) or (read == line and not read.strip()):
            lines.append(read)
    return "\n".join(lines)


# MIME


def file_name(part: Message) -> str:
    try:
        name = part.get_filename() or ""
        name = decode(name.encode("utf-8", "surrogateescape"))
    except (LookupError, ValueError, TypeError):
        # A name whose encoding cannot be read, which is not a reason to lose the message.
        return "unnamed"
    return one_line(decode_words(name[:2000]))[:200]


def read_part(part: Message, content: Content, unshown: list[str], deep: int) -> tuple[str, bool]:
    """The text a part shows, and whether it came from HTML."""
    kind = part.get_content_type()
    name = file_name(part)
    explicit = part.get_content_disposition() == "attachment"
    attached = explicit or bool(name) or kind == "message/rfc822"
    # A multipart sent as an attachment holds somebody else's text, so it is never opened.
    if part.get_content_maintype() == "multipart" and part.is_multipart() and not explicit:
        if deep >= MAX_PARTS_DEEP:
            return "", False
        found = [read_part(child, content, unshown, deep + 1) for child in part.get_payload()]
        found = [(text, html) for text, html in found if text.strip()]
        if kind != "multipart/alternative":
            return "\n".join(text for text, _ in found), any(html for _, html in found)
        plain = next((index for index, (_, html) in enumerate(found) if not html), None)
        rich = next((index for index in reversed(range(len(found))) if found[index][1]), None)
        chosen = plain if plain is not None else rich
        if plain is not None and rich is not None:
            # A stub that says to read the HTML. Links are not counted: a footer's would outweigh any short mail.
            short, long = (len(URL.sub("", found[index][0]).strip()) for index in (plain, rich))
            if short < STUB and long >= 3 * short:
                chosen = rich
        if chosen is None:
            return "", False
        unshown.extend(text for index, (text, _) in enumerate(found) if index != chosen)
        return found[chosen]
    if attached:
        if len(content.attachments) < MAX_NAMES:
            content.attachments.append(name or kind)
        return "", False
    # A multipart whose boundary never shows up is left as one string, which is still the mail's text.
    if kind not in ("text/plain", "text/html") and part.get_content_maintype() != "multipart":
        return "", False
    data = part.get_payload(decode=True) or b""
    try:
        charset = part.get_content_charset()
    except (LookupError, ValueError, TypeError):
        charset = None
    text = decode(data, charset).replace("\r\n", "\n").replace("\r", "\n")
    markup = kind == "text/html" or is_markup(text)
    links: list[str] = []
    if markup:
        text, links = read_html(text)
    text = text[:2 * MAX_TEXT]
    if STYLESHEET.search(text):
        text = without_css(text)
    if not markup:
        text = unescape_lines(text)
    if kind != "text/html":
        links += URL.findall(text)
    content.links += links[:MAX_LINKS - len(content.links)]
    return text, markup


# Quoted history

QUOTE = re.compile(r"(?:[ \t]{0,3}>){1,50}[ \t]?")
SEPARATOR = re.compile(
    r"\s{0,10}(?:-{2,40}\s{0,3}(?:original message|mensagem original)\s{0,3}-{2,40}|_{10,200})\s{0,10}", re.IGNORECASE
)
FIELD = re.compile(
    r"\s{0,10}\*{0,2}(?:(?P<start>from|de)|(?P<sent>sent|enviad[oa](?: em)?|date|data)|(?P<to>to|para|cc|cco|bcc)"
    r"|(?P<subject>subject|assunto)|(?P<more>reply-to|responder a|importance|importância|prioridade))"
    r"\*{0,2}\s{0,3}:",
    re.IGNORECASE,
)
ATTRIBUTION = re.compile(r"\b(?:wrote|escreveu)\s{0,3}:\*{0,2}\s{0,10}\Z", re.IGNORECASE)
OPENING = re.compile(r"\s{0,10}(?:on|em)\b", re.IGNORECASE)


def header_block(lines: list[Line], start: int) -> int:
    """Where the header block of a quoted message that starts here ends, or 0."""
    first = FIELD.match(lines[start].text)
    if not first or not first["start"]:
        return 0
    seen, last, end = set(), "", 0
    for index in range(start + 1, min(start + 12, len(lines))):
        text = lines[index].text
        if not text.strip():
            continue
        if found := FIELD.match(text):
            last = found.lastgroup
            seen.add(last)
        # A long list of recipients goes on in the next lines.
        elif not (last == "to" and "@" in text):
            break
        end = index + 1
    # Without a subject these are as likely the writer's own "De:", "Para:" and "Data:".
    return end if "subject" in seen and seen & {"sent", "to"} else 0


def opens_block(lines: list[Line], start: int) -> bool:
    """Whether the next line that says something, after `start`, opens a header block."""
    for index in range(start + 1, min(start + 5, len(lines))):
        if lines[index].text.strip():
            return bool(header_block(lines, index))
    return False


def mark(text: str) -> list[Line]:
    lines = []
    for raw in text.split("\n"):
        found = QUOTE.match(raw)
        lines.append(Line(raw[found.end():].rstrip() if found else raw.rstrip(), bool(found)))
    # Everything under an unmarked separator or header block belongs to the quoted message.
    history = False
    index = 0
    while index < len(lines):
        line = lines[index]
        separator = bool(SEPARATOR.fullmatch(line.text))
        # A rule of underscores alone is also how a writer parts a text.
        if separator and "_" in line.text:
            separator = opens_block(lines, index)
        end = index + 1 if separator else header_block(lines, index)
        if end:
            history = history or not line.quoted
            for each in lines[index:end]:
                each.heading = True
                each.quoted = each.quoted or history
            index = end
            continue
        line.quoted = line.quoted or history
        index += 1
    below = None
    for index in reversed(range(len(lines))):
        line = lines[index]
        if not line.text.strip():
            continue
        if below is not None and below.quoted and ATTRIBUTION.search(line.text):
            line.heading = True
            # A long attribution is wrapped, and its first line opens with "On" or "Em".
            if index and not OPENING.match(line.text) and OPENING.match(lines[index - 1].text):
                lines[index - 1].heading = True
        below = line
    return lines


def content(raw: bytes) -> Content:
    """Raises RecursionError on parts nested by the hundreds."""
    found = Content()
    unshown: list[str] = []
    text, _ = read_part(BytesParser().parsebytes(raw), found, unshown, 0)
    left = MAX_TEXT
    # The links were collected whole. Quotes are compared without links, so the cut changes no comparison.
    for line in mark(URL.sub(shorten, text.strip("\n")[:2 * MAX_TEXT])):
        if left <= 0:
            break
        line.text = line.text[:left]
        left -= len(line.text) + 1
        found.lines.append(line)
    found.other = "\n".join(unshown)[:MAX_TEXT]
    return found


# Login mail

# Words beside "code" whose code opens no account.
GOODS = (
    r"(?:rastre|pedido|order|track|desconto|discount|promo|cupom|coupon|voucher|produto|product|cliente|customer"
    r"|referencia|reference|barras|postal|indicacao|referral|convite|invite|reserva|booking|ingresso|localizador"
    r"|envio|shipping|entrega|delivery|check-?in|zip|area\b|item|sku|ticket|voo|flight|atendimento|protocolo|boleto"
    r"|compra|imovel|loja|swift)"
)
NAMING = rf"(?:(?!(?:[a-z]{{1,10}}-)?{GOODS})[\w-]{{1,30}} ){{0,3}}?"
# The codes of goods and places. A "PIN code" is one only beside a booking.
GOODS_CODE = spaced(
    rf"\b(?:codigo|code) (?:de |do |da |of |for )?(?:seu |sua |your )?{GOODS}\w{{0,10}}"
    rf"|\b{GOODS}\w{{0,10}}(?: (?:confirmation|reference))? (?:code|codigo)\b"
    r"|\bcodigo de confirmacao d[ao] (?:sua )?(?:reserva|compra)\b|\bzip ?code\b|\bcep\b"
    r"|(?P<pin>\bpin code\b)"
)
# The value that follows: with a digit, or letters in capitals.
GOODS_VALUE = re.compile(
    r"(?:\s{0,3}[:#=-]|\s{1,3}(?i:is|é|e|n[ºo]\.?)(?!\w))?[\s*_]{0,12}"
    r"(?:(?=[A-Za-z0-9./-]{0,40}\d)[A-Za-z0-9./-]{3,40}(?: [\d.]{2,20}){0,8}|[A-Z]{4,12}(?!\w))"
)
BOOKING = spaced(r"\b(?:booking|reservation|reserva|hotel|check(?:-| )?in|confirmation number|localizador)\b")
CODE_NAME = spaced(
    r"codigo (?:de )?(?:verificacao|acesso|seguranca|confirmacao|autenticacao|ativacao|login|recuperacao|uso unico"
    r"|unico|temporario)"
    r"|(?:verification|security|login|access|confirmation|authentication|activation|recovery|sign(?:-| )?in"
    r"|one(?:-| )?time) (?:code|pin|passcode|password)"
    r"|senha de uso unico|pin de acesso|codigo pin|\botp\b|\b2fa\b"
)
RESET = spaced(
    r"(?:reset|resetting|recover|recovering) (?:your |the |my |a )?(?:\w{1,30} ){0,2}?password"
    r"|password (?:reset|recovery)|(?:create|set|choose) (?:a |your )?new password"
    r"|(?:redefin|recupera)\w{0,8} (?:\w{1,30} ){0,3}?senha|senha (?:\w{1,30} ){0,2}?(?:redefinida|redefinicao)"
    r"|(?:crie|criar|cadastre|definir|defina) (?:uma |sua |a )?nova senha"
)
# A notice that it is done, which asks for nothing. "Sua senha precisa ser alterada" is not one.
CHANGED = spaced(
    r"\bsenha (?:(?!ser\b|sera\b)\w{1,30} ){0,3}?(?:foi|foram|acaba de ser) "
    r"(?:alterada|trocada|atualizada|redefinida|modificada|cadastrada|criada)\b"
    r"|\bsenha (?:alterada|trocada|atualizada|redefinida|modificada)\b(?! (?:em|a) cada)"
    r"|\b(?:alteracao|redefinicao|troca) de senha (?:foi )?(?:realizada|efetuada|concluida)\b"
    r"|\bvoce (?:alterou|redefiniu|trocou) (?:a )?sua senha\b"
    r"|\bpassword (?:\w{1,30} ){0,3}?(?:was|has been|have been|is now) (?:successfully )?(?:changed|updated|reset)\b"
    r"|\bpassword (?:changed|updated)\b|\bpassword (?:reset|change) (?:was )?successful"
    r"|\byou(?: have|'ve)? (?:successfully |recently )?(?:changed|updated|reset) your password\b"
)
# "Conta" is also a bill.
BILL = r"(?! d[ae] (?:luz|energia|agua|gas|telefone|internet|celular))"
CREATE = (
    r"\b(?:create|set up|set|choose|define) (?:your |a |my |the )?(?:(?:own|new|first|account|login) ){0,2}password\b"
    r"|\b(?:crie|criar|cadastre|cadastrar|defina|definir|escolha|configure) (?:agora )?(?:a |uma )?"
    r"(?:sua )?(?:(?:nova|primeira) )?senha\b(?! (?:forte|segura|dificil))"
)
CHANGE_PASSWORD = (
    r"(?:change|update) (?:your |the |my )?password\b"
    r"|(?:alterar|trocar|mudar|atualizar) (?:a |sua |a sua |minha )?senha\b"
)
# A new sign-in that is only told. Its button to change the password asks for nothing.
SIGNED_IN = spaced(
    r"\bnew (?:sign(?:-| )?in|log(?:-| )?in|device)\b|\bsigned in\b|\bnov[oa] (?:acesso|login|dispositivo|aparelho)\b"
)
# A link's own text, which plain text follows with the address.
BUTTON_END = r"(?: ?[\[(<]{0,2}url[\])>]{0,2})?\Z"
IMPERATIVE = r"\b(?:click|tap|use|press|follow|open|visit|clique|clica|toque|acesse|utilize|abra)\b"
LINK_THING = r"\b(?:link|button|botao|here|aqui|below|abaixo)\b"
# Signing in as the end of what is said: "to sign in and see the invoice" and "para entrar na reunião" are not it.
SIGN_IN = (
    r"(?:securely |safely )?(?:(?:sign|log)(?:-| )?in(?:to)?|continue signing in|access(?= your (?:\w{1,30} )?account\b)"
    r"|entrar|fazer (?:o )?login|se conectar|acessar(?= (?:a |sua |a sua )?conta\b))"
    r"(?=(?: (?:to |na |a |em )?(?:your |sua |a sua |the )?(?:\w{1,30} )?(?:account|conta)| to (?!see|view)\w{1,30}"
    r"| no (?:app|aplicativo))?(?: now| agora| below| abaixo)?"
    r"(?:\Z|[.!:;,)<]|\s{1,3}(?:[\[(<]|(?:clicando|clique|using|usando)\b)))"
)
# What asks the reader to get into an account through the link. Read one sentence at a time.
ACCESS = spaced(
    rf"{IMPERATIVE}[^.!?]{{0,40}}?{LINK_THING}[^.!?]{{0,40}}?\b(?:to|para) {SIGN_IN}"
    rf"|\b(?:to|para) {SIGN_IN}[^.!?]{{0,30}}?, (?:\w{{1,30}} )?{IMPERATIVE}[^.!?]{{0,40}}?{LINK_THING}"
    r"|\b(?:activate|verify|confirm|validate) (?:your |the |this |my )?(?:new )?(?:\w{1,30} )??"
    r"(?:account|registration|e-?mail(?: address)?)\b(?! (?:preferences|settings|subscription|statement|number|balance))"
    r"|\b(?:ative|ativar|confirme|confirmar|valide|validar) (?:a |o )?(?:sua |seu )?(?:(?:nova|novo) )?"
    rf"(?:conta\b{BILL}|cadastro|e-?mail\b|endereco de e-?mail)"
    r"|\b(?:verifique|verificar) (?:a )?(?:sua )?conta\b(?=\Z|[.!:;,]|\s{0,3}[\[(<]| (?:clicando|clique|no link|no botao|abaixo)\b)"
    r"|\b(?:finish|complete) (?:setting up|creating) your account\b"
    r"|\b(?:conclua|complete|finalize|termine) (?:o )?seu cadastro\b"
    r"(?=\Z|[.!:;,]|\s{0,3}[\[(<]| (?:clicando|clique|abaixo|no link|no botao)\b)"
    r"|\b(?:confirm|verify) (?:that )?(?:it's|it is) (?:really )?you\b"
    r"|\bconfirme que (?:este|esse) (?:e-?mail|endereco) (?:e seu|pertence a voce)\b"
    rf"|\b(?:here's|here is|segue|aqui esta) (?:\w{{1,30}} ){{0,2}}?link (?:to|para) {SIGN_IN}"
    rf"|\b(?:(?:sign|log)(?:-| )?in(?: to your account)? by (?:clicking|tapping|using)"
    rf"|(?:entre|acesse)(?: na)?(?: a)?(?: sua)? conta (?:clicando|usando))\b[^.!?]{{0,40}}?{LINK_THING}"
    rf"|{CREATE}"
)
# Changing a password is also what footers and advice speak of: only as what a link does.
CHANGE = spaced(
    rf"{IMPERATIVE}[^.!?]{{0,40}}?{LINK_THING}[^.!?]{{0,40}}?\b(?:to|para) (?:{CHANGE_PASSWORD})"
    rf"|\b(?:to|para) (?:{CHANGE_PASSWORD})[^.!?]{{0,30}}?, (?:\w{{1,30}} )?{IMPERATIVE}[^.!?]{{0,40}}?{LINK_THING}"
)
# Lines that are a heading or a button and nothing else.
OPENS_LINE = spaced(
    rf"\A(?:(?:ativacao|verificacao) (?:de|da sua) conta|account (?:activation|verification)"
    rf"|(?:click|tap) to (?:sign|log)(?:-| )?in|(?:clique|toque) para (?:entrar|fazer login)){BUTTON_END}"
)
CHANGE_LINE = spaced(rf"\A(?:{CHANGE_PASSWORD}){BUTTON_END}")
NEVER = re.compile(r"\b(?:never|nunca|jamais)\b")
BY_LINK = spaced(
    r"magic link|link magico|link de (?:acesso|login|entrada)|link para (?:entrar|acessar|fazer login|se conectar)"
    r"|(?:sign|log)(?:-| )?in link|link to (?:sign|log)(?:-| )?in"
    r"|(?:sign|log)(?:-| )?in (?:to (?:your )?\w{1,30} )?(?:with|using) (?:this|the|a) link"
    r"|(?:entrar|entre|acesse sua conta) (?:\w{1,30} ){0,3}?(?:com|por|pelo|atraves do|usando) (?:este |esse |o )?link"
    r"|(?:botao|button) (?:abaixo |below )?(?:para|to) (?:entrar|fazer login|(?:log|sign)(?:-| )?in)"
    r"|(?:click|tap) (?:below|this button) to (?:log|sign)(?:-| )?in"
    r"|(?:clique|toque) (?:abaixo|no botao(?: abaixo)?) para (?:entrar|fazer login)"
)
SUBJECT = (
    CODE_NAME,
    RESET,
    BY_LINK,
    spaced(
        r"forgot (?:your |my )?password|esquec\w{0,6} (?:a |sua |minha )?senha|nova senha|new password"
        r"|(?:temporary|temp|provisional) password|senha (?:temporaria|provisoria)"
        r"|two(?:-| )?factor|(?:two|2)(?:-| )?step|verificacao (?:em|de) (?:duas|2) etapas"
        r"|autenticacao (?:de|em) (?:dois|2) fatores"
        r"|(?:confirm|verify|validate|activate) (?:your |the )?(?:new )?(?:e-?mail|account)"
        r"|e-?mail (?:verification|confirmation)"
        r"|(?:confirm|verify|activate|complete) (?:your )?(?:sign(?:-| )?up|registration)"
        r"|(?:confirm\w{0,4}|verifi\w{0,5}|valid\w{0,4}|ativ\w{0,3}) (?:de |do |o |a )?(?:seu |sua )?(?:novo |nova )?"
        rf"(?:e-?mail|endereco de e-?mail|conta\b{BILL}|cadastro)"
    ),
    # Activation, and a first or changed password. "Como alterar sua senha" is help.
    spaced(
        r"(?:ativacao|verificacao|confirmacao|validacao) (?:de |da |do )?(?:sua |seu |a |o )?(?:(?:nova|novo) )?"
        rf"(?:conta\b{BILL}|cadastro)"
        r"|(?:account|registration) (?:activation|verification|confirmation)|activation (?:link|code|e-?mail)"
        r"|link (?:de|para) (?:ativacao|ativar)"
        r"|(?:activate|verify|confirm) (?:your |the )?(?:new )?(?:\w{1,30} ){0,2}?(?:account|registration)\b"
        r"|(?:finish|complete) (?:setting up|creating) your account"
        r"|(?:conclua|termine|finalize|complete) (?:de criar )?(?:o |a )?(?:seu |sua )?(?:cadastro|conta\b)"
        rf"|(?<!como\s)(?<!how\sto\s)(?:{CREATE}|\b(?:{CHANGE_PASSWORD})|\b(?:altere|troque|mude|atualize) sua senha\b)"
    ),
    re.compile(
        r"senha (?:de|para|do) (?:acesso|login)|senha para (?:acessar|entrar)"
        # A link and signing in, in any order: "link seguro para acessar", "to log in, use this link".
        r"|\A(?=.*\blink\b)(?=.*\b(?:acessar|entrar|acesso|login|(?:log|sign)(?:-| )?in)\b)"
        r"|(?:verify|confirm|validate|activate) your (?:\w{1,30} ){1,3}account\b"
        # Only where the subject opens: "please sign in to see your invoice" is no sign-in mail.
        r"|\A(?:(?:re|res|fwd?|enc) ?: ?){0,5}(?:(?:sign|log)(?:-| )?in (?:to|into)|entrar (?:no|na|em)) "
    ),
    re.compile(
        rf"\b(?:your|seu) {NAMING}(?:code|codigo)\b(?! (?:de |do |da )?{GOODS})|\b\d{{4,8}} (?:is|e) (?:o )?(?:your|seu)\b"
    ),
)
# The sentences that name a code and that the filter does not know, read over text with single spaces.
NAMED = re.compile(
    rf"\b(?:g-)?\d{{4,8}} (?:is|e) (?:o |a )?(?:your|seu|sua) {NAMING}(?:code|codigo|pin|senha)\b"
    rf"|\b(?:your|seu) {NAMING}(?:code|codigo)(?! (?:de |do |da )?{GOODS})(?: \w{{1,30}}){{0,3}}? ?(?:is |e |: ?|- ?)"
    r"(?:g-)?\d{4,8}\b"
    r"|\b(?:use|digite|informe|insira|enter|type) (?:o |the )?(?:codigo |code )?(?:g-)?\d{4,8} "
    r"(?:to (?:sign|log|verify|confirm)|para (?:entrar|acessar|confirmar|verificar|fazer login|validar))"
    r"|\b(?:digite|informe|insira|enter|type) (?:o |the )?(?:este |esse |this )?(?:code|codigo) ?:? ?(?:g-)?\d{4,8}\b"
    r"(?! (?:ao|para o|to the) (?:entregador|motorista|courier|driver))"
    r"|\b(?:codigo|code) (?:para|to) (?:entrar|acessar|fazer login|log ?in|sign ?in|verificar|confirmar) "
    r"(?:e |is |: ?)(?:g-)?\d{4,8}\b"
    r"|\b(?:chave de acesso|verification number|security number) (?:e |is |: ?)?\d{4,8}\b(?! ?\d)"
    r"|\b\d{4,8} (?:como (?:sua |a )?senha|as (?:your|the) (?:password|pin))\b"
    r"|\b(?:verify|confirm) your (?:identity|account|e-?mail|login) ?: ?\d{4,8}\b"
    r"|senha (?:temporaria|provisoria)|temporary password"
    r"|(?:senha de uso unico|one(?:-| )?time password) ?(?:(?:e|is) |: ?)\S"
    # A PIN only with its digits: mail about a card's PIN stays.
    r"|\b(?:one(?:-| )?time (?:pin|passcode|code)|pin de acesso|codigo pin|senha de uso unico) ?(?:(?:e|is) |: ?)"
    r"(?=[a-z0-9-]{0,20}\d)[a-z0-9-]{4}"
    # A new password that is told, not the footer that asks for one.
    r"|\b(?:sua nova senha|your new password)(?: de acesso)? (?:e|is) (?!<)\S"
    r"|\b(?:nova senha|new password)(?: de acesso)?: ?(?!<|clique|click)\S"
    r"|\b(?:nova senha|new password) (?!<)(?=\S{0,40}\d)\S{4}"
)
# A number that the reader is told to enter where one signs in: "Informe 482913 na tela de entrada."
SENTENCE = re.compile(r"[.!?](?=\s|\Z)|\n[ \t]*\n")
ENTER = re.compile(r"\b(?:informe|digite|insira|use|utilize|enter|type)\b")
NUMBER = re.compile(r"(?<![\w.,/:$€£-])(?<![$€£] )(?:\d{3}[ -]\d{3}|\d{4,8})(?!\w|[.,/:-]\d)")
SIGNING = re.compile(
    r"\btela de (?:entrada|login|acesso)\b|\blogin\b|\b(?:sign|log)(?:-| )?in\b"
    r"|\bpara (?:entrar|acessar)(?=\Z|[,;:]| (?:na |a |em )?(?:sua )?conta\b| no (?:app|aplicativo)\b)"
)
# In a subject, a code named and given: "Código Exemplo: 482913".
LABELLED = re.compile(r"\b(?:codigo|code)(?: \w{1,30}){0,2} ?: ?(?:g-)?\d{4,8}\b")
# Codes of letters alone, in capitals: in a subject after any word that labels them, in the text after the
# words that name a code in full.
LETTERED_SUBJECT = re.compile(
    r"(?i:\b(?:token|c[oó]digo|code|pin|senha)\b)(?: ?: ?| (?i:é|is) )(?=[A-Z0-9]{0,9}[A-Z])[A-Z0-9]{4,10}"
    r"(?=\Z| ?[.,;!|()\[\]–-])"
)
LETTERED_TEXT = re.compile(
    r"(?i:\bc[oó]digo de (?:confirma[cç][aã]o|verifica[cç][aã]o|acesso|seguran[cç]a)"
    r"|\b(?:verification|security|access) code)(?: ?: ?| (?i:é|is) )[A-Z]{5,10}\b(?! ?[A-ZÀ-Þ]{2})"
)
# Other names for a code, said as the filter knows it.
SYNONYMS = (
    (re.compile(r"\bc[oó]digo (?:de valida[cç][aã]o|para (?:confirmar|validar|assinar))\b", re.IGNORECASE),
     "código de confirmação"),
    (re.compile(r"\bvalidation code\b", re.IGNORECASE), "verification code"),
    (re.compile(r"\bc[oó]digo de (?:uso [uú]nico|[4-8] (?:d[ií]gitos|n[uú]meros|caracteres))", re.IGNORECASE),
     "código de verificação"),
    (re.compile(r"\bsingle[- ]use (?=(?:code|passcode|password|pin)\b)|\b[4-8][- ]digit (?=(?:code|passcode)\b)",
                re.IGNORECASE), "one-time "),
)
# The code that proves an invoice is real opens no account. Not "seu código", and not where one signs in.
INVOICE_CODE = re.compile(
    r"(?<!seu )\bc[oó]digo de (?:verifica[cç][aã]o|valida[cç][aã]o|autenticidade)\b", re.IGNORECASE
)
INVOICE = re.compile(
    r"\bnfs-?e\b|\bnf-?e\b|\bnota fiscal\b|\bdanfe\b|\bcnpj do prestador\b|\bprestador de servi[cç]os?\b",
    re.IGNORECASE,
)
SIGNS_IN = re.compile(
    r"\blogin\b|\bsenha\b|n[aã]o compartilhe|\bexpira|v[aá]lido por|para entrar|\bsua conta\b|\bseu acesso\b",
    re.IGNORECASE,
)
MONTH = (
    r"(?:jan(?:eiro|uary)?|fev(?:ereiro)?|feb(?:ruary)?|mar(?:[cç]o|ch)?|abr(?:il)?|apr(?:il)?|maio?|may|jun(?:ho|e)?"
    r"|jul(?:ho|y)?|ago(?:sto)?|aug(?:ust)?|set(?:embro)?|sep(?:t(?:ember)?)?|out(?:ubro)?|oct(?:ober)?"
    r"|nov(?:embro|ember)?|dez(?:embro)?|dec(?:ember)?)"
)
# The year of a date, which is four digits and no code.
DATE = re.compile(
    rf"\b{MONTH}\b\.?,?(?:\s{{1,3}}\d{{1,2}}(?:st|nd|rd|th)?,?)?(?:\s{{1,3}}(?:de|of))?\s{{1,3}}(?:19|20)\d\d\b"
    r"|(?:©|\(c\)|copyright)\s{0,3}(?:19|20)\d\d\b",
    re.IGNORECASE,
)

# A notice that tells what to do if it was not you, or how to, asks for no reset.
REQUESTED = re.compile(
    r"\b(?:received|recebemos)\b.{0,40}\b(?:request|solicitacao|pedido)\b.{0,60}\b(?:password|senha)\b"
    r"|\b(?:you(?: have|'ve)? requested|voce (?:solicitou|pediu))\b.{0,60}\b(?:password|senha)\b"
)
NOT_YOU = re.compile(
    r"\bif (?:you|this|it) (?:did not|didn't|have not|haven't|were not|weren't|was not|wasn't|do not|don't) "
    r"|\bse (?:voce )?nao |\bcaso (?:voce )?nao |\b(?:didn't|did not) (?:request|ask)|\bnao (?:foi voce|solicitou|reconhece)"
    r"|\bwasn't you|\bnot you\b"
)
HOW_TO = re.compile(
    r"\bhow to\b|\blearn how\b|\bsaiba como\b|\bcomo (?:redefinir|recuperar|alterar)\b"
    r"|\bif you (?:ever )?(?:forget|forgot)\b|\bse (?:voce )?esquecer|\bcaso (?:voce )?esqueca|\ba qualquer momento\b"
    r"|\bat any time\b|\bsempre que\b|\bwhenever\b|\bforgot (?:your )?password\?|\besqueceu (?:a |sua )?senha\?"
)
# A sentence ends at its mark, at a blank line, and where a new line opens with a capital.
STATEMENT = re.compile(r"(?<=[.!?])(?=\s)|\n[ \t]*\n|\n(?=[ \t]{0,10}[A-ZÀ-Þ])")
# A link in the text signs in only where the account or its expiry is said close by.
ACCOUNT = re.compile(r"\bsua conta\b|\byour account\b|\bexpira|\bexpires?\b|\buso unico\b|\bsingle(?:-| )use\b")
# In a short message these sign in with no word on the account or its expiry.
BY_LINK_ALONE = re.compile(
    r"\b(?:sign|log)(?:-| )?in (?:to (?:your )?\w{1,30} )?(?:with|using) (?:this|the|a) link\b"
    r"|\bentre usando (?:este |esse |o )?link\b"
)
# A code typed or laid out with gaps: "4 8 2 9 1 3", "48-29-13".
GAPPED = re.compile(
    r"(?<![^\W_])(?:[0-9A-Z](?:[ -][0-9A-Z]){3,7}|\d{2}(?:[ -]\d{2}){1,3}|\d{4} \d{4})(?![^\W_])"
)
LONE = re.compile(
    r"[Gg]-\d{4,8}|\d{4,8}|\d{3}[ -]\d{3}|(?=[A-Z-]{0,7}\d)(?:[A-Z0-9]{5,8}|[A-Z0-9]{3}-[A-Z0-9]{3})"
)
PASSCODE = re.compile("passcode")
# One cell of a code laid out a digit or a few to a line.
PIECE = re.compile(r"\d{1,3}|[A-Z]")
AROUND = " \t*_~`'\"|[](){}<>.,:;!=-–—•·\u00a0"
SPACES = re.compile(r"\s+")
# How far from a code alone on its line the words that make it one may stand.
NEAR_CUE = 300


def close_gaps(text: str) -> str:
    return GAPPED.sub(lambda found: re.sub("[ -]", "", found[0]) if re.search(r"\d", found[0]) else found[0], text)


def compose(text: str) -> str:
    return UNSEEN.sub("", unicodedata.normalize("NFC", text))


def says_a_code(text: str) -> bool:
    """A code that its own words give away, read as written, on one line, and with the gaps in it closed."""
    composed = compose(text)
    flat = SPACES.sub(" ", composed)
    for form in dict.fromkeys((composed, flat, close_gaps(flat))):
        folded = fold(form)
        if next(login_codes(form, folded), None) or NAMED.search(folded):
            return True
    return False


def told_to_enter(text: str) -> bool:
    for sentence in SENTENCE.split(compose(text)):
        folded = fold(SPACES.sub(" ", sentence).strip())
        for number in NUMBER.finditer(folded):
            # Text from HTML may hold no full stop for pages, so the three also have to stand close.
            near = folded[max(0, number.start() - 150):number.end() + 150]
            if ENTER.search(near) and SIGNING.search(near):
                return True
    return False


def drop_goods(text: str) -> str:
    """Without the codes of goods and places and their values, which open nothing."""
    folded = fold(text)
    pieces, done = [], 0
    for label in GOODS_CODE.finditer(folded):
        start, end = label.span()
        if start < done or label["pin"] and not BOOKING.search(folded, max(0, start - NEAR_CUE), end + NEAR_CUE):
            continue
        value = GOODS_VALUE.match(text, end)
        pieces += text[done:start], " "
        done = value.end() if value else end
    return "".join(pieces) + text[done:]


def prepare(text: str, invoiced: bool = False) -> str:
    """What the rules read: without the links, dates and invoice codes that only look like secrets."""

    def invoice_code(found: re.Match) -> str:
        near = found.string[max(0, found.start() - 200):found.end() + 200]
        if (invoiced or INVOICE.search(near)) and not SIGNS_IN.search(near):
            return "referência fiscal"
        return found[0]

    text = drop_goods(DATE.sub(" ", URL.sub("<url>", compose(text))))
    text = INVOICE_CODE.sub(invoice_code, text)
    for phrase, known in SYNONYMS:
        text = phrase.sub(known, text)
    return text


def asks_access(text: str, short: bool) -> bool:
    """Whether a sentence asks for a password to be reset or made, or for the account to be opened or activated."""
    whole = fold(SPACES.sub(" ", text))
    told = CHANGED.search(whole) or SIGNED_IN.search(whole)
    before = ""
    for sentence in STATEMENT.split(text):
        folded = fold(SPACES.sub(" ", sentence).strip()).replace("\u2019", "'")
        if not folded:
            continue
        if REQUESTED.search(folded):
            return True
        # "Não foi você?" and then "Redefina sua senha." is one advice in two sentences.
        advice = before.endswith("?") and (NOT_YOU.search(before) or HOW_TO.search(before))
        asked = CHANGED.sub(" ", folded)
        before = folded
        if advice or NOT_YOU.search(folded) or HOW_TO.search(folded):
            continue
        if RESET.search(asked):
            return True
        if NEVER.search(folded):
            continue
        if ACCESS.search(asked) or not told and CHANGE.search(asked):
            return True
    lines = [fold(line) for line in map(one_line, text.split("\n")) if line]
    # Only in a short message: a long one names these in its footer.
    change = short and not told and not NOT_YOU.search(whole.replace("\u2019", "'"))
    return any(OPENS_LINE.search(line) or change and CHANGE_LINE.search(line) for line in lines)


def offers_link(text: str, short: bool) -> bool:
    folded = fold(SPACES.sub(" ", text))
    if short and BY_LINK_ALONE.search(folded):
        return True
    return any(ACCOUNT.search(folded[max(0, found.start() - 150):found.end() + 150]) for found in BY_LINK.finditer(folded))


def lone_codes(lines: list[str]):
    """Where a line, or a run of short lines, holds a code and nothing else, counted in the joined lines."""
    run, first, at = "", 0, 0
    for line in [*lines, "end"]:
        here, at = at, at + len(line) + 1
        core = line.strip(AROUND)
        if not core:
            continue
        if LONE.fullmatch(core) or LONE.fullmatch(close_gaps(core)):
            yield here, at
        if PIECE.fullmatch(core):
            first = first if run else here
            run += core
            continue
        if len(run) >= 4 and LONE.fullmatch(run):
            yield first, here
        run = ""


def lone_code(subject: str, text: str, short: bool) -> bool:
    """Whether a code stands alone, with words in the subject or near it that make it one. `subject` is folded."""
    lines = list(filter(None, map(one_line, compose(text).split("\n"))))
    folded = fold("\n".join(lines))
    rules = [CUE, WARNING, CODE_NAME] + ([SECRET_WORD, PASSCODE] if short else [])
    anywhere = any(rule.search(subject) for rule in rules)
    cues = sorted(found.start() for rule in rules for found in rule.finditer(folded))
    for start, end in lone_codes(lines):
        nearest = bisect_left(cues, start - NEAR_CUE)
        if anywhere or nearest < len(cues) and cues[nearest] <= end + NEAR_CUE:
            return True
    return False


def login_rule(subject: str, content: Content) -> int:
    """Which of the four rules finds login mail, or 0."""
    shown = "\n".join(line.text for line in content.lines)
    raws = [text for text in (shown, content.other) if text.strip()] or [""]
    # A marker in the subject speaks for the whole mail, and one in the text only for what stands near it.
    invoiced = bool(INVOICE.search(subject))
    subject = prepare(subject, invoiced)
    folded_subject = fold(SPACES.sub(" ", subject))
    asked = CHANGED.sub(" ", folded_subject)
    if (
        any(rule.search(asked) for rule in SUBJECT)
        or LABELLED.search(folded_subject)
        or LETTERED_SUBJECT.search(subject)
    ):
        return 1
    texts = [prepare(text, invoiced) for text in raws]
    if any(
        says_a_code(f"{subject}\n{text}") or LETTERED_TEXT.search(SPACES.sub(" ", text)) for text in texts
    ) or any(map(told_to_enter, (subject, *texts))):
        return 2
    # The length as it was written: links cut away must not make a long mail a short one.
    if any(lone_code(folded_subject, text, len(raw) < 1500) for raw, text in zip(raws, texts)):
        return 3
    linked = content.links or any(URL.search(raw) for raw in raws)
    if linked and any(
        asks_access(text, len(raw) < 1500) or offers_link(text, len(raw) < 1500) for raw, text in zip(raws, texts)
    ):
        return 4
    return 0


def is_login_mail(subject: str, content: Content) -> bool:
    return login_rule(subject, content) != 0


# Own words

# Addresses and stand-ins for images, which clients rewrite as they quote.
NOT_WORDS = re.compile(r"(?:https?://|www\.|mailto:)[^\s<>\"]{0,4000}|\[(?:cid|image)[^\]\n]{0,200}\]", re.IGNORECASE)
WORD = re.compile(r"[^\W_]+")
# Plain text is wrapped near 76 columns, so a line shorter than this ended where its writer ended it.
WRAPPED = 50


def words(text: str) -> str:
    return " ".join(WORD.findall(unicodedata.normalize("NFC", NOT_WORDS.sub(" ", text)).casefold()))


def redacted_lines(content: Content) -> list[Line]:
    """The lines with their secrets gone and their marks kept. A block the filter takes whole is one line."""
    joined = "\n".join(line.text for line in content.lines)
    composed = compose(joined)
    taken: set[int] = set()
    # Only these shapes of the filter run over more than one line.
    for block in SHAPES.finditer(composed):
        first = composed.count("\n", 0, block.start())
        taken.update(range(first + 1, first + 1 + block[0].count("\n")))
    marks = [line for index, line in enumerate(content.lines) if index not in taken]
    if not marks:
        return []
    return [replace(line, text=text) for line, text in zip(marks, redact(joined).split("\n"), strict=True)]


def own_words(content: Content, earlier: list[str]) -> str:
    """The text without the history it quotes, where `earlier` holds the texts above it in the file.

    Redacted while the quotes still stand: a removed "senha:" must not leave its password bare.
    """
    lines = redacted_lines(content)
    texts = [line.text for line in lines]
    whole_lines = {words(line) for text in earlier for line in text.split("\n")}
    written = {line.removeprefix("> ").strip() for text in earlier for line in text.split("\n")}
    stream = f" {' | '.join(words(text) for text in earlier)} "

    gone = [False] * len(texts)
    # The words of the quoted line right above, when it went and is long enough to have been wrapped.
    above = ""
    for index, (line, text) in enumerate(zip(lines, texts)):
        said = words(text)
        if line.quoted and not line.heading and text.strip():
            if not said:
                gone[index] = text.strip() in written
            # A short line only as a whole one, so that a "sim" typed inside a quote stays. The exception is the
            # tail of a wrapped line, which goes on from it.
            elif len(said.replace(" ", "")) < 12:
                gone[index] = said in whole_lines or bool(above) and f" {above} {said} " in stream
            else:
                gone[index] = f" {said} " in stream
        above = said if gone[index] and len(text) >= WRAPPED else ""
    under = False
    for index in reversed(range(len(texts))):
        if lines[index].heading:
            gone[index] = under
        # A short line such as "Att," may stand in the file though the message under the heading does not.
        elif len(words(texts[index]).replace(" ", "")) >= 12:
            under = gone[index]
    kept: list[str] = []
    for line, text, removed in zip(lines, texts, gone):
        if removed:
            continue
        if not text.strip():
            if kept and kept[-1]:
                kept.append("")
        else:
            kept.append(f"> {text}" if line.quoted and not line.heading else text)
    return "\n".join(kept).strip()
