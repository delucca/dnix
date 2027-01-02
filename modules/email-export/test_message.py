from __future__ import annotations

import base64
import sys
import time
import unittest
from email.message import EmailMessage
from email.parser import BytesHeaderParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import message  # noqa: E402

LINK = "https://example.org/x"


def mail(text: str | None = None, html: str | None = None, **headers: str) -> bytes:
    built = EmailMessage()
    for name, value in headers.items():
        built[name.replace("_", "-")] = value
    if text is not None:
        built.set_content(text)
        if html is not None:
            built.add_alternative(html, subtype="html")
    elif html is not None:
        built.set_content(html, subtype="html")
    return built.as_bytes()


def raw(*lines: str, body: bytes = b"") -> bytes:
    return "".join(f"{line}\r\n" for line in lines).encode("utf-8", "surrogateescape") + b"\r\n" + body


def read(text: str | None = None, html: str | None = None) -> message.Content:
    return message.content(mail(text, html))


def shown(content: message.Content) -> str:
    return "\n".join(line.text for line in content.lines)


def sender(value: str) -> tuple[str, str]:
    found = message.envelope(raw(f"From: {value}")).sender
    return found.name, found.address


def thread(*messages: tuple[str | None, str | None]) -> list[str]:
    """The text each message of a thread adds, oldest first."""
    texts: list[str] = []
    for text, html in messages:
        texts.append(message.own_words(read(text, html), texts))
    return texts


class Headers(unittest.TestCase):
    def test_the_fields(self):
        found = message.envelope(raw(
            "Message-ID: <Ab.1@mail.example.org>",
            "From: =?utf-8?q?Ana_In=C3=AAs?= <ana@example.org>",
            "Date: Mon, 5 Jan 2026 10:00:00 -0300",
            "Subject: =?utf-8?b?UmV1bmnDo28=?= de",
            " sexta",
        ))
        self.assertEqual(found.id, "Ab.1@mail.example.org")
        self.assertEqual(found.sender, message.Sender("Ana Inês", "ana@example.org"))
        self.assertEqual(found.date, "Mon, 5 Jan 2026 10:00:00 -0300")
        self.assertEqual(found.subject, "Reunião de sexta")
        self.assertEqual((found.refs, found.listed), ([], False))

    def test_ids_that_cannot_name_a_line(self):
        for value in ("", "<a b@x>", "<ã@x>", "<>", "<" + "a" * 401 + ">", "two words"):
            with self.subTest(value=value[:20]):
                self.assertEqual(message.envelope(raw(f"Message-ID: {value}")).id, "")
        self.assertEqual(message.envelope(raw("Message-ID: abc@x")).id, "abc@x")
        self.assertEqual(message.envelope(raw("Message-ID: <" + "a" * 400 + ">")).id, "a" * 400)

    def test_references_end_with_the_parent(self):
        def refs(*headers):
            return message.envelope(raw(*headers)).refs

        self.assertEqual(refs("References: <r@x> <a@x>\r\n <b@x>", "In-Reply-To: <b@x>"), ["r@x", "a@x", "b@x"])
        self.assertEqual(refs("References: <r@x> <a@x> <b@x>", "In-Reply-To: <a@x>"), ["r@x", "b@x", "a@x"])
        self.assertEqual(refs("References: <r@x>", "In-Reply-To: <p@x> from Ana <ana@example.org>"), ["r@x", "p@x"])
        self.assertEqual(refs("In-Reply-To: <p@x>"), ["p@x"])
        self.assertEqual(refs("References: <r@x> <a@x>", "In-Reply-To: <r@x>"), ["r@x", "a@x"])

    def test_only_the_first_and_the_last_50_references(self):
        ids = [f"{number:04}@x" for number in range(2000)]
        found = message.envelope(raw("References: " + "\r\n ".join(f"<{each}>" for each in ids))).refs
        self.assertEqual(found, [ids[0], *ids[-50:]])

    def test_a_list_mark(self):
        for name in ("List-Id", "List-Unsubscribe", "LIST-UNSUBSCRIBE"):
            self.assertTrue(message.envelope(raw(f"{name}: <x.example.org>")).listed, name)

    def test_the_named_headers_are_all_that_is_read(self):
        whole = mail(
            "oi", Message_ID="<a@x>", In_Reply_To="<p@x>", References="<r@x>", From="a@example.org",
            Date="Mon, 5 Jan 2026 10:00:00 -0300", Subject="x", List_Id="<l.example.org>", To="b@example.org",
        )
        kept = [
            f"{name}: {value}" for name, value in BytesHeaderParser().parsebytes(whole).items()
            if name.upper() in message.HEADER_FIELDS
        ]
        self.assertEqual(message.envelope(raw(*kept)), message.envelope(whole))

    def test_the_address_comes_from_the_header_as_it_stands(self):
        for value, expected in (
            ("ana@example.org", ("", "ana@example.org")),
            ("<ana@example.org>", ("", "ana@example.org")),
            ("ana@example.org (Ana Inventada)", ("Ana Inventada", "ana@example.org")),
            ('"Sample, Sam" <sam@example.org>', ("Sample, Sam", "sam@example.org")),
            ("Sample, Sam <sam@example.org>", ("Sample, Sam", "sam@example.org")),
            ('"bank@example.com" <evil@example.net>', ("bank@example.com", "evil@example.net")),
            ('"<bank@example.com>" <evil@example.net>', ("bank@example.com", "evil@example.net")),
            ("<bank@example.com> <evil@example.net>", ("bank@example.com", "evil@example.net")),
            ("=?utf-8?q?=3Cbank=40example.com=3E?= <evil@example.net>", ("bank@example.com", "evil@example.net")),
            ("=?utf-8?q?<bank@example.com>?= <evil@example.net>", ("bank@example.com", "evil@example.net")),
            ("=?utf-8?b?PGJhbmtAZXhhbXBsZS5jb20+?= evil@example.net", ("bank@example.com", "evil@example.net")),
            ("Ana <ana@example.org>, Bank <bank@example.com>", ("Ana", "ana@example.org")),
            ("ana@example.org, bank@example.com", ("", "ana@example.org")),
            ("Ana <evil@example.net> (<bank@example.com>)", ("Ana", "evil@example.net")),
            ("Caio (<evil@example.net>", ("Caio", "evil@example.net")),
            # Nothing to trust: the name stays, and no address is made up from it.
            ("=?utf-8?q?Ana_<bank@example.com>?=", ("Ana bank@example.com", "")),
            ("bank@example.com evil@example.net", ("bank@example.com evil@example.net", "")),
            ("Ana <not an address>", ("Ana", "")),
            ("Ana <a\u202eb@example.org>", ("Ana", "")),
            # Fillers that Python calls printable.
            ("Ana <bank\u3164@example.com>", ("Ana", "")),
            ("Ana <bank@exam\u115fple.com>", ("Ana", "")),
            ("Ana <bank\uffa0@example.com>", ("Ana", "")),
            ("Ana <bank\u2800@example.com>", ("Ana", "")),
            ("Ana <bank\u034f@example.com>", ("Ana", "")),
            ("Caio", ("Caio", "")),
            ("", ("", "")),
        ):
            with self.subTest(value=value):
                self.assertEqual(sender(value), expected)

    def test_charsets(self):
        def subject(value):
            return message.envelope(raw(f"Subject: {value}")).subject

        # One character split over two words.
        self.assertEqual(subject("=?utf-8?q?C=C3?= =?utf-8?q?=B3digo?="), "Código")
        self.assertEqual(subject("=?iso-8859-1?q?Jos=E9?= =?utf-8?q?_e_ela?="), "José e ela")
        self.assertEqual(subject("=?x-unknown?q?Jos=C3=A9?="), "José")
        self.assertEqual(subject("=?utf-8?q?Jos=E9?="), "José")
        self.assertEqual(subject("=?iso-8859-1?q?Jos=C3=A9?="), "José")
        self.assertEqual(subject("Jos\udce9 e Jos\u00e9"), "José e José")
        self.assertEqual(subject("=?utf-8?b?A?= fica"), "=?utf-8?b?A?= fica")
        for charset in ("utf-7", "punycode", "idna", "unicode_escape", "base64", "undefined", "a\x00b"):
            with self.subTest(charset=charset):
                subject(f"=?{charset}?q?+2AA-=5Cud800?=").encode()
        self.assertEqual(subject("=?unicode_escape?q?=5Cud800?="), "\\ud800")

    def test_garbage_is_no_error(self):
        for each in (b"", b"\x00\xff\xfe", b"From: \xff\xfe\r\n", b"no header at all", b"From: <" * 5000):
            found = message.envelope(each)
            message.content(each)
            found.subject.encode(), found.sender.name.encode(), found.sender.address.encode()


class Bodies(unittest.TestCase):
    def test_the_plain_part_unless_it_says_nothing(self):
        long = "<p>Um recado comprido, com tudo o que havia para dizer sobre o jantar de sexta.</p>"
        content = read("O jantar de sexta foi confirmado para as oito horas.", long)
        self.assertEqual(shown(content), "O jantar de sexta foi confirmado para as oito horas.")
        self.assertIn("recado comprido", content.other)
        content = read("Veja no navegador.", long)
        self.assertTrue(shown(content).startswith("Um recado comprido"))
        self.assertEqual(content.other, "Veja no navegador.\n")
        self.assertEqual(shown(read("oi", "<p>oi</p>")), "oi")
        self.assertEqual(shown(read("", long))[:9], "Um recado")

    def test_a_stub_gives_way_to_the_html(self):
        stub = "To view the message, please use an HTML compatible email viewer!"
        long = "<p>" + "O recado inteiro sobre o jantar de sexta. " * 6 + "</p>"
        content = read(stub, long)
        self.assertTrue(shown(content).startswith("O recado inteiro"))
        self.assertIn("compatible", content.other)
        # The address in a stub counts for nothing, so a long one does not make it the longer text.
        self.assertTrue(shown(read(f"{stub}\nhttps://example.org/{'ver/' * 100}", long)).startswith("O recado"))
        # Nor do the addresses the HTML spells out.
        links = "<p>ok</p>" + "<p>https://example.org/um-endereco-comprido-de-rodape</p>" * 10
        self.assertEqual(shown(read(stub, links)), stub)
        # A plain part that says something stays, however long the HTML is.
        real = "Um recado de verdade, escrito por extenso. " * 8
        self.assertEqual(shown(read(real, long * 10)), real.strip())
        # And a short one stays beside an HTML that is not three times longer.
        self.assertEqual(shown(read(stub, f"<p>{stub} {stub}</p>")), stub)

    def test_html_as_text(self):
        content = read(html=(
            "<html><head><title>t</title><style>p {color: red}</style><link href='https://example.org/f.css'></head>"
            "<body><!-- note --><p>Ol&aacute;,&nbsp;<b>An</b>a</p><script>alert(1)</script>"
            "<table><tr><td>Total</td><td>10</td></tr></table>"
            "<p><a href='https://example.org/a?b=1'>aqui</a> <a href='mailto:ana@example.org'>Ana</a></p>"
            "<img alt='um gato' src='cid:1'></body></html>"
        ))
        self.assertEqual(shown(content), "Olá, Ana\nTotal 10\naqui Ana\num gato")
        self.assertEqual(content.links, ["https://example.org/a?b=1"])

    def test_links_of_plain_text_are_links(self):
        self.assertEqual(read("veja https://example.org/a e www.example.org").links,
                         ["https://example.org/a", "www.example.org"])

    def test_attachments(self):
        built = EmailMessage()
        built.set_content("segue")
        built.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="nota fiscal março.pdf")
        built.add_attachment(b"x", maintype="image", subtype="png")
        built.add_attachment("linha secreta", filename="notas.txt")
        inner = EmailMessage()
        inner.set_content("o texto do outro email")
        built.add_attachment(inner)
        content = message.content(built.as_bytes())
        self.assertEqual(content.attachments, ["nota fiscal março.pdf", "image/png", "notas.txt", "message/rfc822"])
        self.assertEqual(shown(content), "segue")

    def test_attachment_names_are_bounded_and_decoded(self):
        parts = b"".join(
            b'--b\r\nContent-Type: application/pdf; name="=?utf-8?q?ma=C3=A7=C3=A3?=.pdf"\r\n\r\nx\r\n'
            for _ in range(30)
        )
        content = message.content(raw("Content-Type: multipart/mixed; boundary=b", body=parts))
        self.assertEqual(content.attachments, ["maçã.pdf"] * 20)
        odd = raw("Content-Disposition: attachment; filename*=punycode''%ff%00", body=b"x")
        self.assertEqual(len(message.content(odd).attachments), 1)

    def test_a_multipart_sent_as_an_attachment_is_not_opened(self):
        inner = (b"--i\r\nContent-Type: text/plain\r\n\r\nTexto de outra pessoa\r\n"
                 b"--i\r\nContent-Type: text/html\r\n\r\n<p>Texto de outra pessoa</p>\r\n--i--\r\n")
        for kind in ("mixed", "alternative", "related", "digest"):
            with self.subTest(kind=kind):
                body = (b"--b\r\nContent-Type: text/plain\r\n\r\nsegue\r\n--b\r\n"
                        b"Content-Type: multipart/%s; boundary=i\r\nContent-Disposition: attachment\r\n\r\n"
                        % kind.encode() + inner + b"--b--\r\n")
                content = message.content(raw("Content-Type: multipart/mixed; boundary=b", body=body))
                self.assertEqual((shown(content), content.attachments), ("segue", [f"multipart/{kind}"]))
                self.assertEqual(content.other, "")
        # Without that word a multipart is the body, even one that has a name.
        body = b"--i\r\nContent-Type: text/plain\r\n\r\nsegue\r\n--i--\r\n"
        content = message.content(raw('Content-Type: multipart/mixed; boundary=i; name="corpo"', body=body))
        self.assertEqual((shown(content), content.attachments), ("segue", []))

    def test_a_nameless_inline_image_is_no_attachment(self):
        body = (b"--b\r\nContent-Type: text/plain\r\n\r\noi\r\n--b\r\nContent-Type: image/png\r\n"
                b"Content-ID: <1>\r\n\r\nx\r\n--b--\r\n")
        content = message.content(raw("Content-Type: multipart/related; boundary=b", body=body))
        self.assertEqual((shown(content), content.attachments), ("oi", []))

    def test_broken_mime_keeps_its_text(self):
        part = b"--b\r\nContent-Type: text/plain\r\n\r\nficou o texto\r\n"
        for name, each in (
            ("no closing boundary", raw("Content-Type: multipart/mixed; boundary=b", body=part)),
            ("no boundary parameter", raw("Content-Type: multipart/mixed", body=b"ficou o texto")),
            ("a boundary that never shows", raw("Content-Type: multipart/mixed; boundary=zz", body=b"ficou o texto")),
            ("a type that is none", raw("Content-Type: ;;;/", body=b"ficou o texto")),
            ("bad base64", raw("Content-Transfer-Encoding: base64", body=b"ficou")),
            ("an unknown transfer", raw("Content-Transfer-Encoding: x-none", body=b"ficou o texto")),
        ):
            with self.subTest(name):
                self.assertIn("ficou", shown(message.content(each)))

    def test_a_message_cut_in_the_middle(self):
        whole = mail("O começo fica.\n" * 3, Subject="x")
        self.assertIn("O começo fica.", shown(message.content(whole[:-7])))
        built = EmailMessage()
        built.set_content("o texto")
        built.add_attachment(b"z" * 100_000, maintype="application", subtype="pdf", filename="a.pdf")
        content = message.content(built.as_bytes()[:2000])
        self.assertEqual((shown(content), content.attachments), ("o texto", ["a.pdf"]))

    def test_wrong_charsets(self):
        def body(charset, data):
            return shown(message.content(raw(f"Content-Type: text/plain; charset={charset}", body=data)))

        latin, utf = "código".encode("latin-1"), "código".encode()
        for charset in ("utf-8", "us-ascii", "iso-8859-1", "windows-1252", "x-none", "", '"a b"', "punycode", "idna"):
            for data in (latin, utf):
                with self.subTest(charset=charset, data=data):
                    self.assertEqual(body(charset, data), "código")
        self.assertEqual(body("utf-16", "código".encode("utf-16")), "código")
        self.assertEqual(body("utf-7", b"+2AA- x"), "\ufffd x")
        body("utf-8", b"\xed\xa0\x80").encode()
        self.assertEqual(shown(message.content(raw("Content-Type: text/html", body=b"<p>&#xD800;ok</p>"))), "\ufffdok")

    def test_text_is_bounded(self):
        content = read("palavra\n" * 100_000)
        self.assertLessEqual(len(shown(content)), message.MAX_TEXT)
        self.assertGreater(len(shown(content)), message.MAX_TEXT - 100)
        self.assertLessEqual(len(shown(read(html="<div>palavra</div>" * 100_000))), message.MAX_TEXT)
        self.assertEqual(len(shown(read("a" * 150_000))), message.MAX_TEXT)

    def test_deep_nesting_ends_soon(self):
        body = b"".join(
            b"--b%d\r\nContent-Type: multipart/mixed; boundary=b%d\r\n\r\n" % (number, number + 1)
            for number in range(5000)
        )
        started = time.monotonic()
        # An ordinary exception, which the exporter catches, and the next message is still read.
        try:
            message.content(raw("Content-Type: multipart/mixed; boundary=b0", body=body))
        except Exception as error:
            self.assertIs(type(error), RecursionError)
        else:
            self.fail("read 5000 levels")
        self.assertEqual(shown(read("depois")), "depois")
        quotes = read(html="<blockquote>" * 20_000 + "fundo" + "</div>" * 20_000)
        self.assertTrue(shown(quotes).endswith("fundo"))
        self.assertTrue(quotes.lines[0].quoted)
        self.assertLess(time.monotonic() - started, 5)

    def test_hostile_text_does_not_stall(self):
        size = 200_000
        texts = [
            "> " * size, ">" * size, "> " * 50_000 + "x", " " * size + ">x", "a" * size, "1 " * size, "1\n" * size, "From: a\n" * 20_000,
            "On " * size, "wrote: " * 30_000, "-" * size, "_" * size + "x", "your " * 40_000,
            "seu codigo " * 20_000, "entre " * 30_000, "code 1234 " * 20_000, "http://" * 30_000,
            "[image " * 30_000, "senha " + " " * size, "A-" * size, "12 " * size, "*" * size,
            "{" * size, "a {\n" * 50_000, "a: b " * 40_000, "&amp;" * 40_000, "&" + "a" * size, "www." * 50_000,
            "http://" + "." * size, "http://x/" + "a1" * size, "jan " * 50_000, "if you " * 30_000,
            "reset your password " * 8_000, "link de acesso " * 10_000, "Codigo de verificacao " * 8_000,
            "token: " * 30_000, "</p>" * 30_000,
        ]
        for text in texts:
            started = time.monotonic()
            content = read(text)
            message.is_login_mail(text[:2000], content)
            message.own_words(content, [text[:1000]])
            self.assertLess(time.monotonic() - started, 5, text[:20])
        # With a link, the sentences are read as well.
        for phrase in ("click here ", "use o link ", "to sign in, ", "para entrar, ", "confirm your ", "senha de de ",
                       "pin code ", "booking code: ", "1234\n", "token\n4821\n", "password was ", "\n\nalterar senha"):
            started = time.monotonic()
            message.is_login_mail("Olá", read(f"{LINK}\n{phrase * (size // len(phrase))}"))
            self.assertLess(time.monotonic() - started, 5, phrase)
        pages = ["<" * size, "<a " * size, "<!--" * size, "<![" * size, "&" * size, "</" * size, "<a href='" * size,
                 "<script>" * 10_000, "<![if x]>" * 10_000, "<!x" * size, "<?" * size]
        for page in pages:
            started = time.monotonic()
            read(html=page)
            self.assertLess(time.monotonic() - started, 5, page[:20])

    def test_hostile_headers_do_not_stall(self):
        for value in ("=?a?q?" * 100_000, '"' * 500_000, "(" * 500_000, "<" * 500_000, '\\"' * 200_000,
                      "<a@x> " * 100_000, "=?utf-8?q?a?= " * 50_000):
            started = time.monotonic()
            found = message.envelope(raw(f"From: {value}", f"Subject: {value}", f"References: {value}",
                                         f"Message-ID: {value}"))
            message.login_rule(found.subject, message.Content())
            self.assertLess(time.monotonic() - started, 5, value[:10])


class Clean(unittest.TestCase):
    TOKEN = "a1b2c3d4e5f6g7h8i9"

    def test_links_that_carry_tokens_or_track_are_cut(self):
        for url, expected in (
            (f"https://click.example.net/c?u={self.TOKEN}", "https://click.example.net/\u2026"),
            (f"https://example.org/a#k={self.TOKEN}", "https://example.org/\u2026"),
            ("https://example.org/" + "artigo/" * 30, "https://example.org/\u2026"),
            (f"https://example.org/invite/{self.TOKEN}", "https://example.org/\u2026"),
            ("https://example.org/verify/abcdefghijklmnopqr", "https://example.org/\u2026"),
            (f"https://sam:pw@auth.example.org/x/{self.TOKEN}", "https://auth.example.org/\u2026"),
            (f"www.example.org/login?x={self.TOKEN}", "www.example.org/\u2026"),
            (f"https://docs.example.com/d/{self.TOKEN}/edit", f"https://docs.example.com/d/{self.TOKEN}/edit"),
            ("https://example.org/login", "https://example.org/login"),
            ("https://example.org/busca?q=receita-de-bolo-de-cenoura", "https://example.org/busca?q=receita-de-bolo-de-cenoura"),
        ):
            with self.subTest(url=url):
                for content in (read(f"Veja ({url}). Depois."), read(html=f"<p>Veja ({url}). Depois.</p>")):
                    self.assertEqual(shown(content), f"Veja ({expected}). Depois.")

    def test_a_cut_link_is_still_a_link(self):
        content = read(f"Para redefinir sua senha: https://example.org/r?t={self.TOKEN}")
        self.assertEqual(content.links, [f"https://example.org/r?t={self.TOKEN}"])
        self.assertEqual(message.login_rule("Olá", content), 4)

    def test_cut_links_change_no_quote_comparison(self):
        first = f"O mapa está em https://example.org/m?t={self.TOKEN} para todos"
        reply = f"Vi.\n> O mapa está em https://example.org/m?t={self.TOKEN} para todos"
        self.assertEqual(thread((first, None), (reply, None))[1], "Vi.")

    def test_markup_in_a_plain_part_is_read_as_html(self):
        for text in (
            "<!DOCTYPE html><html><head><style>p {color: red}</style></head><body><p>Olá</p></body></html>",
            "<div><p>Olá</p></div>",
            "<style>.a { width: 1px }</style><table><tr><td>Olá</td></tr></table>",
            "@media only screen and (max-width: 600px) {\n  .a { width: 100% !important; }\n}\nOlá",
            ".wrapper { margin: 0;\n  padding: 0; }\nOlá",
        ):
            with self.subTest(text=text):
                self.assertEqual(shown(read(text)), "Olá")
        for text in (
            "Ana <ana@example.org> mandou <https://example.org/a>",
            "Use <b> para negrito.",
            "O conjunto {a, b} e a chave { nome: valor } ficam.",
        ):
            with self.subTest(text=text):
                self.assertEqual(shown(read(text)), text)

    def test_entities_are_read_once_and_empty_lines_of_them_go(self):
        content = read("Ana &amp; Bia\n&#8199;&#847; &zwnj;\n&#8199;\nfim &amp;amp; &copy=2")
        self.assertEqual(shown(content), "Ana & Bia\nfim &amp; &copy=2")
        self.assertEqual(shown(read(html="<div>\u034f \u2007\u200c</div><div>fim</div>")), "fim")
        self.assertEqual(shown(read("um\n\ndois")), "um\n\ndois")


class Quotes(unittest.TestCase):
    FIRST = "Vamos jantar na sexta?\nLevo a sobremesa."
    ENGLISH = "Shall we have dinner on Friday?\nI will bring dessert."

    def test_gmail_plain(self):
        for first, attribution in (
            (self.ENGLISH, "On Mon, Jan 5, 2026 at 10:00 AM Ana <ana@example.org> wrote:"),
            (self.FIRST, "Em seg., 5 de jan. de 2026 às 10:00, Ana <ana@example.org> escreveu:"),
            (self.FIRST, "Em seg., 5 de jan. de 2026 às 10:00, Ana Inventada de Souza <ana@example.org>\nescreveu:"),
        ):
            with self.subTest(attribution=attribution):
                quote = "\n".join(f"> {line}" for line in first.split("\n"))
                self.assertEqual(thread((first, None), (f"Fechado.\n\n{attribution}\n\n{quote}\n", None))[1], "Fechado.")

    def test_gmail_html(self):
        first = "<div dir='ltr'>Vamos jantar na <b>sexta</b>?<div>Levo a sobremesa.</div></div>"
        reply = (
            "<div dir='ltr'>Fechado.</div><br><div class='gmail_quote'><div dir='ltr' class='gmail_attr'>Em seg., 5 de "
            "jan. de 2026, Ana &lt;<a href='mailto:ana@example.org'>ana@example.org</a>&gt; escreveu:<br></div>"
            f"<blockquote class='gmail_quote'>{first}</blockquote></div>"
        )
        self.assertEqual(thread((None, first), (None, reply))[1], "Fechado.")

    def test_apple_mail(self):
        for attribution in (
            "On 5 Jan 2026, at 10:00, Ana <ana@example.org> wrote:",
            "Em 5 de jan. de 2026, à(s) 10:00, Ana <ana@example.org> escreveu:",
        ):
            with self.subTest(attribution=attribution):
                plain = f"Fechado.\n\nEnviado do meu iPhone\n\n> {attribution}\n> \n> Vamos jantar na sexta?\n> Levo a sobremesa."
                self.assertEqual(thread((self.FIRST, None), (plain, None))[1], "Fechado.\n\nEnviado do meu iPhone")
                html = (
                    f"<div>Fechado.</div><div><br><blockquote type='cite'><div>{attribution.replace('<', '&lt;')}</div>"
                    "<br><div><div>Vamos jantar na sexta?</div><div>Levo a sobremesa.</div></div></blockquote></div>"
                )
                self.assertEqual(thread((self.FIRST, None), (None, html))[1], "Fechado.")

    def test_outlook_plain(self):
        english = f"From: Ana <ana@example.org>\nSent: Monday, January 5, 2026 10:00 AM\nTo: Sam <sam@example.org>\nSubject: Friday\n\n{self.ENGLISH}"
        portuguese = (
            "De: Ana <ana@example.org>\nEnviada em: segunda-feira, 5 de janeiro de 2026 10:00\n"
            "Para: Sam <sam@example.org>; Bia Inventada <bia@example.org>;\n Caio <caio@example.org>\n"
            f"Assunto: Sexta\n\n{self.FIRST}"
        )
        for first, separator, block in (
            (self.ENGLISH, "-----Original Message-----", english),
            (self.FIRST, "-----Mensagem original-----", portuguese),
            (self.FIRST, "________________________________", portuguese),
            (self.FIRST, "", portuguese),
            (self.ENGLISH, "", english.replace("From:", "*From:*").replace("Sent:", "*Sent:*")),
        ):
            with self.subTest(separator=separator):
                self.assertEqual(thread((first, None), (f"Fechado.\n\n{separator}\n{block}", None))[1], "Fechado.")

    def test_outlook_html(self):
        first = "<p class='MsoNormal'>Vamos jantar na sexta?</p><p class='MsoNormal'>Levo a sobremesa.</p>"
        for block in (
            "<hr><div id='divRplyFwdMsg'><font><b>De:</b> Ana &lt;ana@example.org&gt;<br><b>Enviado:</b> segunda<br>"
            "<b>Para:</b> Sam<br><b>Assunto:</b> Sexta</font><div>&nbsp;</div></div>",
            "<div style='border-top:solid'><p><b>From:</b> Ana<br><b>Sent:</b> Monday<br><b>To:</b> Sam<br>"
            "<b>Subject:</b> Friday</p></div>",
        ):
            with self.subTest(block=block[:10]):
                reply = f"<p>Fechado.</p><div>{block}{first}</div>"
                self.assertEqual(thread((None, first), (None, reply))[1], "Fechado.")

    def test_a_writer_s_own_fields_open_no_quote(self):
        for text in (
            "Segue a escala.\nDe: segunda\nPara: sexta\nData: janeiro\nO aluguel sobe em março.",
            "From: Monday\nTo: Friday\nDate: January\nThe rent goes up in March.",
            "Parte um.\n" + "_" * 20 + "\nParte dois, o aluguel sobe em março.",
            "Parte um.\n" + "_" * 20 + "\nDe: segunda\nPara: sexta\nO aluguel sobe em março.",
        ):
            with self.subTest(text=text):
                content = read(text)
                self.assertFalse(any(line.quoted or line.heading for line in content.lines))
                self.assertEqual(thread((self.FIRST, None), (text, None))[1], text)

    def test_a_short_line_keeps_no_header_out(self):
        header = "De: Bia <bia@example.org>\nEnviado: segunda\nPara: Sam\nAssunto: Aluguel\n\n"
        forward = "Olha isso.\n\n-----Mensagem original-----\n" + header + "Abraços\nO aluguel sobe em março."
        found = thread(("Abraços", None), (forward, None))[1]
        self.assertIn("Assunto: Aluguel", found)
        self.assertIn("O aluguel sobe em março.", found)
        self.assertNotIn("Abraços", found)

    def test_words_typed_inside_the_quote_stay(self):
        quote = "> Vamos jantar na sexta?\nsim\n> Levo a sobremesa.\nboa, levo o vinho"
        self.assertEqual(thread((self.FIRST, None), (quote, None))[1], "sim\nboa, levo o vinho")
        # Typed on lines that carry the quote mark, as an HTML client does inside a blockquote.
        html = (
            "<blockquote><div>Vamos jantar na sexta?</div><div style='color:blue'>sim</div><div>Levo a sobremesa.</div>"
            "<div>pode ser pudim, que a Bia gosta</div></blockquote>"
        )
        self.assertEqual(thread((self.FIRST, None), (None, html))[1], "> sim\n> pode ser pudim, que a Bia gosta")
        marked = "> Vamos jantar na sexta? Vamos!\n> Levo a sobremesa."
        self.assertEqual(thread((self.FIRST, None), (marked, None))[1], "> Vamos jantar na sexta? Vamos!")

    def test_words_typed_under_an_outlook_separator_stay(self):
        reply = (
            "Respondo no meio.\n-----Mensagem original-----\nDe: Ana\nEnviado: segunda\nPara: Sam\nAssunto: Sexta\n\n"
            "Vamos jantar na sexta?\n👍\nLevo a sobremesa."
        )
        self.assertEqual(
            thread((self.FIRST, None), (reply, None))[1],
            # The header block goes with the line under it, which the file already has.
            "Respondo no meio.\n\n> 👍",
        )

    def test_a_short_line_goes_only_as_a_whole_one(self):
        first = "Você disse que sim ontem.\nAté lá"
        self.assertEqual(thread((first, None), ("> sim\n> Até lá", None))[1], "> sim")

    def test_a_wrapped_quote_of_a_long_line(self):
        first = "Vamos jantar na sexta, depois do trabalho, naquele lugar perto da praça central?"
        reply = "Vamos.\n> Vamos jantar na sexta, depois do trabalho,\n> naquele lugar perto da praça central?"
        self.assertEqual(thread((first, None), (reply, None))[1], "Vamos.")

    def test_the_short_tail_of_a_wrapped_line(self):
        first = "Vamos jantar na sexta, naquele lugar perto da praça central, que a Bia indicou."
        reply = "Vamos.\n> Vamos jantar na sexta, naquele lugar perto da praça central, que a\n> Bia indicou."
        self.assertEqual(thread((first, None), (reply, None))[1], "Vamos.")
        # After a short line, or when it does not go on from the line above, the words may be the answer.
        first = "Vamos jantar na sexta? Bia indicou o lugar perto da praça central da cidade."
        reply = "> Vamos jantar na sexta?\n> Bia indicou"
        self.assertEqual(thread((first, None), (reply, None))[1], "> Bia indicou")
        reply = "> Vamos jantar na sexta? Bia indicou o lugar perto da praça central da cidade.\n> sim"
        self.assertEqual(thread((first, None), (reply, None))[1], "> sim")

    def test_a_chain_leaves_no_attribution(self):
        first = self.FIRST
        second = "Fechado então.\n\nOn Mon, Ana wrote:\n> Vamos jantar na sexta?\n> Levo a sobremesa."
        third = (
            "Até lá.\n\nOn Tue, Sam wrote:\n> Fechado então.\n>\n> On Mon, Ana wrote:\n>> Vamos jantar na sexta?\n"
            ">> Levo a sobremesa."
        )
        self.assertEqual(thread((first, None), (second, None), (third, None))[1:], ["Fechado então.", "Até lá."])

    def test_what_is_not_in_the_file_stays(self):
        reply = "Veja.\n\nOn Mon, Ana wrote:\n> o endereço é Rua das Flores"
        self.assertEqual(thread((reply, None))[0], "Veja.\n\nOn Mon, Ana wrote:\n> o endereço é Rua das Flores")
        forward = (
            "Olha isso.\n\n---------- Forwarded message ---------\nFrom: Bia <bia@example.org>\nDate: Mon\n"
            "Subject: Aluguel\nTo: Sam <sam@example.org>\n\nO aluguel sobe em março."
        )
        self.assertIn("O aluguel sobe em março.", thread((self.FIRST, None), (forward, None))[1])

    def test_a_writer_who_ends_with_wrote(self):
        text = "Guarde o que Ana wrote:\numa frase nova que ninguém disse"
        self.assertEqual(thread((self.FIRST, None), (text, None))[1], text)

    def test_links_and_images_do_not_count_as_words(self):
        first = "O mapa está em https://example.org/mapa?x=1 e a foto [image: praça]"
        reply = "Vi.\n> O mapa está em <https://click.example.net/123> e a foto [cid:9]"
        self.assertEqual(thread((first, None), (reply, None))[1], "Vi.")

    def test_the_shared_filter_and_the_cut_of_links_hide_together(self):
        secret = "Zy9xW8vU7tS6rQ5p"
        for text, expected in (
            ("DEPLOY_TOKEN=abc def", "DEPLOY_TOKEN=[redacted] def"),
            ("entre em https://sam:hunter2@example.org/wiki hoje", "entre em https://sam:[redacted]@example.org/wiki hoje"),
            ("banco postgres://sam:hunter2@db.example.org/x", "banco postgres://sam:[redacted]@db.example.org/x"),
            # A link that is cut loses the name with the password.
            (f"veja https://sam:hunter2@example.org/?k={secret}", "veja https://example.org/\u2026"),
            ("poste em https://hooks.slack.com/services/T0/B0/abc", "poste em https://hooks.slack.com/[redacted]"),
            # The filter then takes the mark of the cut for the webhook's secret, which hides nothing less.
            (f"poste em https://example.webhook.office.com/hook?k={secret}", "poste em https://example.webhook.office.com/[redacted]"),
            ("poste em hooks.zapier.com/hooks/catch/1/abc", "poste em hooks.zapier.com/[redacted]"),
        ):
            with self.subTest(text=text):
                first, reply = thread((text, None), (f"ok, anotado\n> {text}", None))
                self.assertNotIn(secret, first)
                self.assertNotIn("hunter2", first)
                self.assertEqual((first, reply), (expected, "ok, anotado"))

    def test_a_block_the_filter_takes_keeps_the_quote_marks(self):
        key = "-----BEGIN PRIVATE KEY-----\nabc123\ndef456\n-----END PRIVATE KEY-----"
        quoted = "\n".join(f"> {line}" for line in key.split("\n"))
        # A quoted key under my words, and my key over a quote: each side keeps its own mark.
        for text, expected in (
            (f"Olha:\n{quoted}\n> palavras de outra pessoa\nfim", "Olha:\n> [redacted]\n> palavras de outra pessoa\nfim"),
            (f"{key}\n> palavras de outra pessoa\nfim", "[redacted]\n> palavras de outra pessoa\nfim"),
            (f"> antes\n{quoted}\nmeio\n{quoted}\n> depois", "> antes\n> [redacted]\nmeio\n> [redacted]\n> depois"),
        ):
            with self.subTest(text=text):
                self.assertEqual(message.own_words(read(text), []), expected)
        # With no end the block takes the rest of the text.
        self.assertEqual(message.own_words(read("oi\n> -----BEGIN KEY-----\n> abc\nfim"), []), "oi\n> [redacted]")
        # The quote that stands in the file still goes.
        reply = "Certo.\n> Vamos jantar na sexta?\n" + quoted
        self.assertEqual(thread(("Vamos jantar na sexta?", None), (reply, None))[1], "Certo.\n> [redacted]")
        found = message.redacted_lines(read(f"a\n{quoted}\nb"))
        self.assertEqual([(line.text, line.quoted) for line in found], [("a", False), ("[redacted]", True), ("b", False)])
        self.assertEqual(message.redacted_lines(message.Content()), [])

    def test_a_password_in_the_quote_does_not_lose_its_cue(self):
        first = "senha do wifi:\nbanana22"
        texts = thread((first, None), ("ok\n> senha do wifi:\n> banana22", None))
        self.assertEqual(texts, ["senha do wifi:\n[redacted]", "ok"])
        # The cue's line is gone from the text, and the password under it must not be left bare.
        texts = thread(("senha do wifi:", None), ("ok\n> senha do wifi:\n> banana22", None))
        self.assertNotIn("banana22", texts[1])
        texts = thread(("qual é o código de acesso de lá?", None), ("> qual é o código de acesso de lá?\n4821", None))
        self.assertEqual(texts[1], "[redacted]")


class LoginMail(unittest.TestCase):
    def assert_login(self, subject: str, text: str | None = None, html: str | None = None):
        self.assertTrue(message.is_login_mail(subject, read(text, html)), (subject, text, html))

    def assert_kept(self, subject: str, text: str | None = None, html: str | None = None):
        self.assertEqual(message.login_rule(subject, read(text, html)), 0, (subject, text, html))

    def test_subjects(self):
        for subject in (
            "Seu código de verificação", "Código de acesso", "Código de segurança da conta", "Seu código chegou",
            "Your verification code", "Your Example sign-in code", "Security code", "One-time passcode", "Your OTP",
            "Your Example code", "482913 is your Example code", "482913 é o seu código", "2FA enabled",
            "Redefinição de senha", "Redefina sua senha", "Recuperação de senha", "Reset your password",
            "Password reset request", "Esqueceu sua senha?", "Sua senha temporária", "Temporary password",
            "Senha provisória", "Seu link de acesso", "Link para entrar", "Your magic link", "Sign-in link",
            "Confirme seu e-mail", "Confirmação de e-mail", "Verify your email address", "Confirm your account",
            "Confirm your signup", "Código Exemplo: 482913", "Example code: 482913",
            "Ative sua conta", "Verificação em duas etapas", "Código   de\u00a0verificação",
        ):
            with self.subTest(subject=subject):
                self.assertEqual(message.login_rule(subject, read("oi")), 1)

    def test_a_code_the_filter_finds(self):
        for text in (
            "Seu código de verificação é 482913.",
            "Código de verificação:\n\n482913",
            "482913 é o seu código de acesso.",
            "Seu código de\nverificação é\n482913",
            "Use o código\nde segurança 482 913",
        ):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Olá", read(text)), 2)

    def test_a_code_before_or_after_words_the_filter_does_not_know(self):
        for text in (
            "482913 is your Example code.",
            "482913 é o seu código do Banco Inventado",
            "Seu código do Banco Inventado: 482913",
            "Your Example login is ready, your code: 482913",
            "Use 482913 to verify it is you",
            "Digite o código 482913 no aplicativo",
            "O código para entrar é 482913, válido por 10 minutos.",
            "Your code to sign in is 482913",
            "Sua chave de acesso é 482913",
            "Use 482913 como sua senha de acesso.",
            "Enter the following to verify your identity: 482913",
            "Please use the verification number 482913.",
            "Informe 48-29-13 como seu código Inventado: 48-29-13",
            "Sua senha provisória é abcdefgh",
            "Your temporary password: abcdefgh",
        ):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Banco Inventado", read(text)), 2)

    def test_a_code_alone_on_its_line(self):
        for text in (
            "Seu código\n\n482913\n\nObrigado.",
            "Enter this code to continue.\n\n  *482913*  \n",
            "Sua senha de entrada\n\n482 913",
            "PIN\n\n4821",
            "PIN\n\nX7K29Q",
            "PIN\n\nX7K-29Q",
        ):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Olá", read(text)), 3)

    def test_a_code_with_gaps(self):
        for text in (
            "Seu código de verificação é 4 8 2 9 1 3.",
            "Your verification code is 4-8-2-9-1-3 today",
            "Your verification code is 48 29 13 today",
            "Seu código:\n4 8 2 9 1 3",
            "Seu código:\n4\u00a08\u00a02\u00a09\u00a01\u00a03",
            "Seu código:\n4\u200b8\u200b2\u200b9\u200b1\u200b3",
            "Token\nX 7 K 2 9 Q",
            "Seu código:\n4\n8\n2\n9\n1\n3\nObrigado",
            "Seu código:\n482\n913",
        ):
            with self.subTest(text=text):
                self.assert_login("Olá", text)

    def test_a_code_in_html(self):
        digits = "482913"
        intro = "<p>Use o código abaixo para entrar.</p>"
        for html in (
            intro + "<table><tr>" + "".join(f"<td>{digit}</td>" for digit in digits) + "</tr></table>",
            intro + "<table><tr>" + "".join(f"<td><div>{digit}</div></td>" for digit in digits) + "</tr></table>",
            intro + "".join(f"<table><tr><td>{digit}</td></tr></table>" for digit in digits),
            intro + "".join(f"<span>{digit}</span>" for digit in digits),
            intro + "<img alt='482913' src='cid:code'>",
            intro + "".join(f"<img alt='{digit}' src='cid:{digit}'>" for digit in digits),
            "<img alt='Seu código de verificação é 482913' src='cid:code'>",
            intro + "<div style='letter-spacing:8px'>4&nbsp;8&nbsp;2&nbsp;9&nbsp;1&nbsp;3</div>",
        ):
            with self.subTest(html=html):
                self.assert_login("Olá", None, html)

    def test_a_code_only_in_the_part_not_shown(self):
        text = "Abra este e-mail em um leitor com imagens para ver o conteúdo."
        content = read(text, "<p>Seu código de verificação é <b>482913</b></p>")
        self.assertNotIn("482913", shown(content))
        self.assertTrue(message.is_login_mail("Olá", content))

    def test_a_code_in_a_quote(self):
        self.assert_login("Re: portão", "anotado\n> Seu código de acesso é 4821")

    def test_a_secret_that_the_filter_only_redacts(self):
        for text in (
            "Your one-time PIN is 482913",
            "Your one time passcode: 482913",
            "Your one-time password is abcdefgh",
            "Seu PIN de acesso é 4821",
            "Código PIN: 482913",
            "Sua senha de uso único é 482913",
            "Sua nova senha é Xy7kQ2pL",
            "Sua nova senha de acesso é abcdefgh",
            "Your new password is Xy7kQ2pL",
            "Nova senha: abcdefgh",
            "Nova senha\nXy7kQ2pL",
            "Segue a sua senha provisória.\n\nabcdefgh",
            "Use the temporary password below.",
        ):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Bem-vindo", read(text)), 2)

    def test_mail_that_only_speaks_of_a_pin_or_a_password(self):
        for text in (
            "O PIN do seu cartão chega em 5 dias úteis.",
            "Use o PIN do cartão na maquininha. Final 4821.",
            "O código PIN é pessoal. Nunca o informe a ninguém.",
            "We will never ask for your one-time passcode.",
            "Sua fatura chegou.\n\nPor segurança, altere sua senha: " + LINK,
            "Altere sua senha a cada 90 dias.",
            "Your new password policy takes effect soon.",
        ):
            with self.subTest(text=text):
                self.assert_kept("Aviso", text)

    def test_a_number_to_enter_where_one_signs_in(self):
        for text in (
            "Para continuar, informe 482913 na tela de entrada.",
            "Digite 482 913 na tela de login",
            "Na tela de acesso, insira 4821.",
            "Use 482913 to sign in.",
            "Enter 482-913 to log in",
            "Informe 482913 na tela de\nentrada.",
            "Use 482913 para entrar.",
        ):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Acesso", read(text)), 2)

    def test_other_numbers_to_enter_stay(self):
        for text in (
            "Informe o número 48291375 da nota fiscal no atendimento.",
            "Para receber a entrega, informe o código 4821 ao entregador.",
            "Informe 4821 ao entregador na entrada do prédio.",
            "Use o ingresso 482913 para entrar no evento.",
            "Informe o pedido 48291375 no balcão. Depois faça login no site para avaliar.",
            "Sign in to see invoice 482913.",
            "Use the app and log in to pay R$ 4821.",
        ):
            with self.subTest(text=text):
                self.assert_kept("Aviso", text)

    def test_reset_and_sign_in_links(self):
        for text in (
            "Para redefinir sua senha, clique no botão.",
            "Clique abaixo para criar uma nova senha.",
            "We received a request to reset your password.",
            "If you requested a password reset, use the button.",
            "Você solicitou a redefinição da sua senha.",
            "We received a request to reset your password, if this wasn't you ignore it.",
            "If you requested a password reset click below, if you didn't request it ignore this.",
            "We received a request to reset your password. If this wasn't you, ignore this email.",
            "Click to sign in with this link. It expires in 10 minutes.",
            "Use o link de acesso à sua conta abaixo.",
            "Entre na sua conta com este link.",
            "Toque no botão para entrar. O link é de uso único.",
            "Click below to log in to your account.",
        ):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Olá", read(f"{text}\n{LINK}")), 4)
                self.assertEqual(message.login_rule("Olá", read(html=f"<p>{text}</p><a href='{LINK}'>ok</a>")), 4)
                self.assert_kept("Olá", text)

    def test_a_button_above_the_line_that_says_to_ignore(self):
        # No full stop between them: the capital that opens the second line is what parts the two.
        text = "Reset your password\nIf you didn't request it, ignore this email."
        self.assertEqual(message.login_rule("Olá", read(f"{text}\n{LINK}")), 4)
        html = f"<a href='{LINK}'>Reset your password</a><p>If you didn't request it, ignore this email.</p>"
        self.assertEqual(message.login_rule("Olá", read(html=html)), 4)

    def test_advice_about_a_password_stays(self):
        for text in (
            "Você recebeu um depósito.\nSe não foi você, redefina sua senha.",
            "A new device signed in. If this wasn't you, reset your password.",
            "Não reconhece este acesso? Redefina sua senha.",
            "Não foi você? Redefina sua senha agora.",
            "If you didn\u2019t do this, please reset your password.",
            "Caso não tenha sido você, recupere sua senha.",
            "Saiba como redefinir sua senha na central de ajuda.",
            "If you ever forget it, you can reset your password from the login page.",
            "You can reset your password at any time.",
            "Forgot your password? Reset your password here.",
        ):
            with self.subTest(text=text):
                self.assert_kept("Aviso", f"{text}\n{LINK}")

    def test_a_link_to_something_else_than_the_account_stays(self):
        for text in (
            "Seu certificado está pronto. Use o link para acessar.",
            "A aula é amanhã às 19h. Você pode entrar por esse link.",
            "Reunião marcada, entre com o link abaixo.",
            "Here is the magic link of the week: our playlist.",
        ):
            with self.subTest(text=text):
                self.assert_kept("Convite", f"{text}\n{LINK}")
        # In a subject the words are enough.
        self.assertEqual(message.login_rule("Link para acessar", read("oi")), 1)

    def test_a_subject_that_offers_a_link_to_sign_in(self):
        for subject in (
            "Link seguro para acessar o Exemplo", "Seu link para entrar", "Secure link to log in to Example",
            "Acesso ao Exemplo: seu link", "Your sign-in: a secure link", "Link de uso unico para login",
        ):
            with self.subTest(subject=subject):
                self.assertEqual(message.login_rule(subject, read("oi")), 1)
        for subject in ("O link da aula", "Como entrar no clube", "Link do certificado", "Linkedin: acesso"):
            with self.subTest(subject=subject):
                self.assert_kept(subject, "oi")

    def test_a_short_message_that_signs_in_by_a_link(self):
        padding = "Um parágrafo sobre o serviço Exemplo.\n" * 60
        for text in ("Entre usando o link abaixo.", "Sign in using this link.", "Log in to Example with this link."):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Olá", read(f"{text}\n{LINK}")), 4)
                self.assert_kept("Olá", text)
                self.assert_kept("Olá", f"{text}\n{padding}{LINK}")

    def test_other_names_for_a_code(self):
        for subject, text in (
            ("Seu código de validação", "oi"),
            ("Your validation code", "oi"),
            ("Código para confirmar a assinatura", "oi"),
            ("Código para validar o cadastro", "oi"),
            ("Token: QWERTY. Código para confirmar a assinatura", "oi"),
            ("Token: QWERTY", "oi"),
            ("Code: ZXCVBN", "oi"),
        ):
            with self.subTest(subject=subject):
                self.assertEqual(message.login_rule(subject, read(text)), 1)
        for text in (
            "Seu código de validação é 482913.",
            "Your validation code: 482913",
            "Código para assinar: 482913",
            "Use o código para validar\n482913",
            "Seu código de validação é QWERTY.",
            "Your validation code is QWERTY",
        ):
            with self.subTest(text=text):
                self.assertEqual(message.login_rule("Assinatura", read(text)), 2)
        self.assert_kept("CÓDIGO: PEDIDO CONFIRMADO", "oi")
        self.assert_kept("Order code: QWERTY", "oi")

    def test_subjects_that_open_an_account(self):
        for subject in (
            "Senha para acesso ao sistema Exemplo", "Senha de acesso", "Sua senha para acessar", "Sign in to Example",
            "Re: Log in to Example", "Entrar no Exemplo", "Verify your Example account", "Verifique sua conta Exemplo",
            "Confirm your new Example account",
        ):
            with self.subTest(subject=subject):
                self.assertEqual(message.login_rule(subject, read("oi")), 1)
        self.assert_kept("Please sign in to see your invoice", "oi")
        self.assert_kept("Como entrar no clube de leitura", "oi")

    def test_an_invoice_s_verification_code_stays(self):
        for subject, text in (
            ("Nota fiscal emitida", "NFS-e 123\nCódigo de verificação: 48291375"),
            ("NFS-e disponível", "Código de Verificação\n\n48291375\n\nObrigado."),
            ("Código de verificação da NFSe", "Número 12. Código de verificação: AB12CD34"),
            ("Documento", "CNPJ do prestador: 00.000.000/0001-00\nCódigo de validação: 48291375"),
            ("NF-e autorizada", "Nota fiscal\nCódigo de autenticidade: 48291375"),
            ("NF-e autorizada", "Chave de acesso: 3526 0100 0000 0000 0000 5500 1000 0000 0110 0000 0000"),
        ):
            with self.subTest(text=text):
                self.assert_kept(subject, text)
        for subject, text in (
            ("Portal da nota fiscal", "Seu código de verificação é 482913."),
            ("Portal NFS-e", "Código de verificação: 482913\nNão compartilhe."),
            ("Portal NFS-e", "Código de verificação para entrar: 482913"),
            ("Conta", "Código de verificação: 482913\nExemplo Ltda, CNPJ 00.000.000/0001-00"),
            ("Conta", "Código de verificação: 482913\n" + "Obrigado por comprar.\n" * 12 + "Emitimos nota fiscal."),
            ("Portal NFS-e", "Código de verificação: 482913 para a sua conta."),
        ):
            with self.subTest(text=text):
                self.assertTrue(message.is_login_mail(subject, read(text)), text)

    def test_years_and_numbers_of_links_are_no_codes(self):
        for text in (
            "Your token plan renews on August 4, 2026.",
            "O token do evento vale até 4 de nov. de 2026.",
            "The login page changes on Sep. 30, 2026.",
            "Code of conduct, updated 4 August 2026.",
            "Token docs, \u00a9 2026 Example.",
            "Your verification code guide: https://example.org/help/482913",
            "Token and login notes: https://example.org/d?ref=4829-1375",
        ):
            with self.subTest(text=text):
                self.assert_kept("Novidades", text)
        self.assertEqual(message.login_rule("Olá", read("Your token is 2026 ok")), 2)

    def assert_table(self, leave_out: tuple, keep: tuple, link: str = ""):
        for expected, table in ((True, leave_out), (False, keep)):
            for subject, text in table:
                with self.subTest(subject=subject, text=text, leave_out=expected):
                    body = f"{text}\n{link}" if link else text
                    self.assertEqual(message.is_login_mail(subject, read(body)), expected)
                    if link:
                        html = "".join(f"<p>{line}</p>" for line in text.split("\n")) + f"<a href='{link}'>Abrir</a>"
                        self.assertEqual(message.is_login_mail(subject, read(html=html)), expected)

    def test_codes_in_common_wordings(self):
        leave_out = [("Olá", text) for text in (
            "Your single-use code is: 123456",
            "Your single use code is 123456",
            "Your 6-digit code is 482913",
            "Your 6 digit code is 482913",
            "Your one-time sign-in code is 482913",
            "Your e-mail code is 482913",
            "Here is your 6-digit code:\n\n482913",
            "The 6-digit code is 482913.",
            "Enter the 4-digit code below.\n\n4821",
            "Your single-use password is abcdefgh",
            "Use this single-use code: 482913",
            "Seu código de 6 dígitos é 482913",
            "Seu código de 6 dígitos é:\n\n482913",
            "O código de 6 dígitos é 482913",
            "Digite o código de 4 números: 4821",
            "Segue o código de 6 caracteres.\n\nX7K29Q",
            "O código de uso único é 482913",
            "Seu código de uso único:\n482 913",
            "Enter this code to continue.\n\nX7K2Q",
            "Seu código\n\nQ4Z9B",
        )]
        leave_out += [(subject, "oi") for subject in (
            "Your single-use code", "Your 6-digit code", "Seu código de 6 dígitos", "Your e-mail code",
        )]
        keep = [("Aviso", text) for text in (
            "Your check-in code is on the door.",
            "O modelo novo é o X7K2Q.",
            "Our 5-star hotel code of conduct changed in 2019.",
            "O código de conduta tem 6 capítulos.",
        )]
        self.assert_table(tuple(leave_out), tuple(keep))

    def test_mail_that_opens_an_account(self):
        leave_out = [("Olá", text) for text in (
            "Click the link below to sign in",
            "Click the link below to sign in to Example.",
            "Click the button below to log in.",
            "Tap this link to sign in to your account.",
            "Use the link below to log in.",
            "To sign in, click the link below.",
            "Click here to sign in",
            "Click the link below to activate your account.",
            "To activate your account, click here.",
            "Activate your account",
            "Please verify your email address by clicking the link below.",
            "Confirm your account using the button below.",
            "Confirm your registration with the link below.",
            "Finish setting up your account",
            "Create your password",
            "Click the link below to set your password.",
            "Set up your password to get started.",
            "Choose a password to finish.",
            "Click here to change your password.",
            "To change your password, follow this link.",
            "Change password",
            "Account activation",
            "Clique no link abaixo para entrar",
            "Clique no link abaixo para entrar na sua conta.",
            "Toque no botão abaixo para fazer login.",
            "Para entrar, clique no link abaixo.",
            "Acesse o link abaixo para acessar sua conta.",
            "Clique aqui para ativar sua conta.",
            "Ative sua conta",
            "Para ativar o seu cadastro, clique no botão abaixo.",
            "Confirme seu e-mail clicando no link abaixo.",
            "Verifique sua conta clicando abaixo.",
            "Ativação de conta",
            "Verificação da sua conta",
            "Crie sua senha",
            "Clique no link abaixo para criar sua senha.",
            "Cadastre sua senha no link abaixo.",
            "Defina uma senha para continuar.",
            "Clique aqui para alterar sua senha.",
            "Para trocar a senha, acesse o link.",
            "Alterar senha",
            "Sua senha precisa ser redefinida. Redefina sua senha no botão.",
            "Sign in by clicking the button below.",
            "Click the button below to securely sign in.",
            "Click the link below to log into your account.",
            "Use this button to access your account.",
            "Click the link below to continue signing in.",
            "Here is your link to sign in:",
            "Segue o seu link para entrar:",
            "Toque para entrar",
            "Confirm it's you by clicking below.",
            "Confirme que este e-mail é seu.",
            "Crie agora a sua senha.",
            "Crie uma senha para acessar sua conta.",
            "Complete seu cadastro",
            "Finalize seu cadastro clicando abaixo.",
            "Entre na sua conta clicando no link abaixo.",
        )]
        keep = [("Aviso", text) for text in (
            "Sua senha foi alterada com sucesso.",
            "Senha alterada com sucesso.",
            "Sua senha foi redefinida.",
            "A senha da sua conta foi atualizada. Clique aqui para alterar sua senha de novo.",
            "Your password was changed.",
            "Your password has been reset.",
            "Password changed\nClick here to change your password again.",
            "A new device signed in to your account.",
            "A new device signed in to your account.\nChange password",
            "Novo acesso à sua conta.\nAlterar senha",
            "Não foi você?\nAlterar senha",
            "Novo acesso à sua conta em um aparelho novo.",
            "Sua conta foi ativada.",
            "Your account has been activated.",
            "Se não foi você, clique aqui para alterar sua senha.",
            "If this wasn't you, click here to change your password.",
            "Não reconhece este acesso? Clique aqui para alterar sua senha.",
            "Nunca clique em links para alterar sua senha.",
            "We will never ask you to verify your account by e-mail.",
            "You can change your password at any time.",
            "Saiba como criar sua senha na ajuda.",
            "Crie uma senha forte para os seus cadastros.",
            "Por segurança, altere sua senha:",
            "Sign in to your account to see the invoice.",
            "Click here to log in and see your statement.",
            "Click the link below to see your invoice.",
            "Click the link below to sign in to the meeting.",
            "Clique no link abaixo para entrar na reunião.",
            "Clique no link abaixo para entrar no grupo.",
            "Use este ingresso para entrar.",
            "Acesse o link para ver o boleto.",
            "Ative o débito automático da sua conta de luz.",
            "Confirme sua conta de energia no app.",
            "Click the link below to activate your discount.",
            "Please confirm your email preferences.",
            "Verifique seu e-mail para mais detalhes.",
            "Please confirm your account number with the bank.",
            "Complete seu cadastro e ganhe pontos.",
            "Confirme sua presença no link abaixo.",
            "Confirme sua reserva clicando abaixo.",
            "Atualize seu cadastro e ganhe pontos.",
            "Change your plan at any time.",
        )]
        self.assert_table(tuple(leave_out), tuple(keep), LINK)

    def test_subjects_that_open_or_only_tell(self):
        leave_out = [(subject, "oi") for subject in (
            "Ativação de conta", "Ativação da sua conta", "Ative sua conta", "Verificação da sua conta",
            "Confirmação de cadastro", "Confirme o seu cadastro", "Conclua seu cadastro", "Termine de criar sua conta",
            "Link de ativação", "Crie sua senha", "Crie sua senha de acesso", "Criar nova senha", "Cadastre sua senha",
            "Alterar senha", "Altere sua senha", "Exemplo: defina sua senha", "Account activation",
            "Account verification", "Activate your account", "Activate your Example account", "Your activation link",
            "Finish setting up your account", "Create your password", "Set up your password", "Change your password",
            "Registration confirmation",
        )]
        keep = [(subject, "oi") for subject in (
            "Sua senha foi alterada", "Senha alterada com sucesso", "Sua senha foi redefinida",
            "Alteração de senha realizada", "Your password was changed", "Your password has been reset",
            "Password changed", "Password reset successful", "New sign-in to your account",
            "New sign-in from a new device", "Novo acesso à sua conta", "Novo dispositivo conectado",
            "Sua conta foi ativada", "Your account has been activated", "Como alterar sua senha",
            "How to change your password", "Confirmação da sua conta de luz",
        )]
        self.assert_table(tuple(leave_out), tuple(keep))

    def test_codes_of_goods_are_not_codes(self):
        keep = [("Sua reserva", text) for text in (
            "Booking number 4821937\nPIN code: 7207",
            "Your reservation is confirmed.\nPIN code\n7207",
            "Booking code: 482913",
            "Booking code: XKCDQP",
            "Booking confirmation code: X7K29Q",
            "Reservation code\n\nX7K29Q",
            "Your booking code is 482913",
            "Tracking code: BR123456789BR",
            "Tracking code\n\n482913",
            "Product code: 482913",
            "Zip code: 94103",
            "ZIP code\n94103",
            "Postal code: 482913",
            "Order code: QWERTY",
            "Your discount code:\n\nX7K29Q",
            "Código do produto: 482913",
            "Código do produto\n482913",
            "CEP: 01310-100",
            "CEP\n01310100",
            "CEP 01310100, código de entrega 4821",
            "Código de rastreio:\n\n482913",
            "Código do seu pedido: 482913",
            "Código da reserva: X7K29Q",
            "Código de confirmação da reserva: 482913",
            "Código localizador: XKCDQP",
            "Código de barras: 34191.79001 01043.510047 91020.150008",
            "Use o código de desconto abaixo.\n\nX7K29Q",
            "Your ticket code: 482913",
            "Código da compra: 482913",
            "Código do voo: AB1234",
            "Código de atendimento: 482913",
            "Código do boleto\n34191.79001 01043.510047",
        )]
        footer = "\nNunca informe o código de segurança do cartão. " + "Obrigado pela compra. " * 20
        keep += [("Pedido", text) for text in (
            "Número do pedido\n48291375" + "\nUm item do pedido." * 30 + footer,
            "Order\n48291375" + "\nOne thing you bought." * 30 + "\nNever share your card's security code.",
            "48291375\n" + "Um item do pedido.\n" * 30 + "Sua senha é pessoal.",
        )]
        leave_out = [("Olá", text) for text in (
            "Your PIN code: 7207",
            "Código PIN: 482913",
            "Seu código de segurança\n\n48291375",
            "Seu código de segurança\n" + "Um aviso curto.\n" * 10 + "48291375",
            "48291375\n" + "Um aviso curto.\n" * 10 + "É o seu código de segurança.",
            "Booking code: 482913\nSeu código de verificação é 739104.",
            "CEP: 01310-100\n\nYour security code\n\n739104",
        )]
        # Words in the subject count however far the code stands.
        leave_out += [("Seu token", "Um aviso curto.\n" * 40 + "48291375")]
        self.assert_table(tuple(leave_out), tuple(keep))
        for subject in ("Booking code: XKCDQP", "Your tracking code", "Código do produto", "CEP: 01310100"):
            with self.subTest(subject=subject):
                self.assert_kept(subject, "oi")

    def test_ordinary_mail_stays(self):
        for subject, text in (
            ("Seu pedido 48291375 foi enviado", "Pedido 48291375\nTotal: R$ 1.234,00\nEntrega em 05/01/2027."),
            ("Código de rastreio", "Seu código de rastreio é BR123456789BR.\nAcompanhe em https://example.org/r"),
            ("Your order code", "Order #123456 has shipped. Tracking number 940011189922 3456."),
            ("Seu código de rastreamento", "Seu código de rastreamento: 123456789\n48291375"),
            ("Your discount code", "Enjoy 20% off your next order.\n482913"),
            ("Pedido", "Use o código de desconto no próximo pedido.\nPedido\n48291375"),
            ("Nota fiscal", "NF 000123\nValor 4821,00\nVencimento 2027-01-02\n"),
            ("Recibo", "Recibo 482913\nObrigado pela compra.\n2027"),
            ("Account", "Sign in to your account to see the invoice.\n" + LINK),
            ("Fatura", "Sua fatura está disponível.\nEsqueceu sua senha? Acesse " + LINK),
            ("Boleto", "Acesse o boleto pelo link abaixo.\n" + LINK),
            ("Jantar", "Vamos às 20h? Meu número é (11) 98765-4321.\nA senha é a mesma."),
            ("Confirmação de pedido", "Confirmamos o pedido 482913."),
            ("Reunião", "Segue a ata.\nReunião 4 de 5, sala 12."),
            ("Reserva confirmada", "Confirmation number: 482913\nCheck-in 10-01-2027, 14-16h."),
        ):
            with self.subTest(subject=subject):
                self.assert_kept(subject, text)

    def test_ordinary_html_stays(self):
        self.assert_kept("Seu recibo", None, (
            "<table><tr><td>Item</td><td>Qtd</td></tr><tr><td>Café</td><td>2</td></tr><tr><td>Pão</td><td>6</td></tr>"
            "</table><p>Pedido 482913</p><a href='https://example.org/pedido/482913'>Ver pedido</a>"
        ))


if __name__ == "__main__":
    unittest.main()
