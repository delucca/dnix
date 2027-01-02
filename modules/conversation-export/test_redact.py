"""redact.py against invented codes, passwords and keys."""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import redact  # noqa: E402


class Filter(unittest.TestCase):
    def assert_redacted(self, text: str, expected: str):
        self.assertEqual(redact.redact(text), expected)
        self.assertEqual(redact.redact(expected), expected)

    def test_login_codes(self):
        for text, expected in (
            ("Seu código de verificação é 482913", "Seu código de verificação é [redacted]"),
            ("G-482913 is your verification code", "[redacted] is your verification code"),
            ("Your code is 482 913. Do not share it", "Your code is [redacted]. Do not share it"),
            ("Use 123-456 como código de segurança.", "Use [redacted] como código de segurança."),
            ("SEU CÓDIGO DE ACESSO: 4821", "SEU CÓDIGO DE ACESSO: [redacted]"),
            ("seu código do banco é 482913", "seu código do banco é [redacted]"),
            ("código: 4821", "código: [redacted]"),
            ("code: AB12CD", "code: [redacted]"),
            ("Não compartilhe este código. 482913", "Não compartilhe este código. [redacted]"),
            ("Do not share this PIN with anyone: 9931", "Do not share this PIN with anyone: [redacted]"),
            ("OTP 552901 válido por 5 minutos", "OTP [redacted] válido por 5 minutos"),
            ("token 88421177", "token [redacted]"),
            ("2FA: X7K29QPA", "2FA: [redacted]"),
            ("Seu código de verificação é _482913_", "Seu código de verificação é _[redacted]_"),
            ("código: _4821_", "código: _[redacted]_"),
            ("Seu código de verificação é 482\u200b913", "Seu código de verificação é [redacted]"),
            ("Your Uber code is 1234. Never share this code.", "Your Uber code is [redacted]. Never share this code."),
            ("Código de acesso: 4821 (11) 98765-4321", "Código de acesso: [redacted] (11) 98765-4321"),
            ("Conta 0000123456. 482913 é o seu código de acesso", "Conta 0000123456. [redacted] é o seu código de acesso"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_passwords(self):
        for text, expected in (
            ("senha do wifi: banana#22", "senha do wifi: [redacted]"),
            ("a senha é Gato2024!", "a senha é [redacted]"),
            ("my password is hunter#two", "my password is [redacted]"),
            ("Senha:\nmelancia\nbeijo", "Senha:\n[redacted]\nbeijo"),
            ("PIN = 12 34\noutra linha", "PIN = [redacted]\noutra linha"),
            ("senha do portão 482913 ok", "senha do portão [redacted] ok"),
            # A second pass must not read the marker as the password and eat the comma.
            ("OTP: minha senha é 123 456, viu", "OTP: minha senha é [redacted], viu"),
            ("PIN 4821", "PIN [redacted]"),
            ("se\u00adnha: banana22", "senha: [redacted]"),
            ("senha 4821.", "senha [redacted]."),
            ("senha do portão 4821", "senha do portão [redacted]"),
            ("*Senha*: banana22", "*Senha*: [redacted]"),
            ("*Senha do wifi*: banana22", "*Senha do wifi*: [redacted]"),
            ("_pin_ *4821*", "_pin_ [redacted]"),
            ("~senha~ é Gato2024!", "~senha~ é [redacted]"),
            ("DB_PASSWORD=hunter22", "DB_PASSWORD=[redacted]"),
            ("Senha\nbanana22", "Senha\n[redacted]"),
            ("`password`: `abc1`", "`password`: [redacted]"),
            ("senha do wifi\n4821", "senha do wifi\n[redacted]"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_links_and_known_shapes(self):
        ghp = "ghp_" + "a1B2" * 9
        jwt = "eyJhbGciOi.eyJzdWIiOiIx.c2lnbmF0dXJl"
        pem = "-----BEGIN PRIVATE KEY-----\nMIIBVgIBADANBg\n-----END PRIVATE KEY-----"
        for text, expected in (
            (
                "entra: https://example.org/reset?token=a8f3k2m9q1z7x5c3v agora",
                "entra: https://example.org/[redacted] agora",
            ),
            ("https://sam:pw@example.org/verify/0123456789abcdef", "https://[redacted]@example.org/[redacted]"),
            (f"toma {ghp}", "toma [redacted]"),
            ("github_pat_" + "x9_" * 10, "[redacted]"),
            ("chave sk-" + "proj-" + "Z9" * 12, "chave [redacted]"),
            ("AKIA" + "ABCD1234" * 2, "[redacted]"),
            ("xoxb-" + "123456789012-abcdef", "[redacted]"),
            (f"bearer {jwt}", "bearer [redacted]"),
            (f"{pem}\ndepois", "[redacted]\ndepois"),
            ("otpauth://totp/x?secret=JBSWY3DP", "[redacted]"),
            ("https://app.example.com/login?code=8f3k2m9q1z7x5c3v", "https://app.example.com/[redacted]"),
            ("https://example.org/reset?token=qwertyuiopasdfgh", "https://example.org/[redacted]"),
            ("https://example.org/in?code=QwErTyUiOpAsDfGh", "https://example.org/[redacted]"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_assignments(self):
        for text, expected in (
            ("API_KEY=abcdefgh", "API_KEY=[redacted]"),
            ("export SERVICE_TOKEN=qwertyuiop e roda", "export SERVICE_TOKEN=[redacted] e roda"),
            ('CLIENT_SECRET = "duas palavras" ok', "CLIENT_SECRET = [redacted] ok"),
            ("SIGNING_SECRET='duas palavras'", "SIGNING_SECRET=[redacted]"),
            # A second pass must not read the marker as the secret and take what follows it.
            ('APP_SECRET="duas palavras",ok', "APP_SECRET=[redacted],ok"),
            ('APP_KEY="sem fim', "APP_KEY=[redacted] fim"),
            ("`MY_KEY=abcdefgh` no .env", "`MY_KEY=[redacted]` no .env"),
            ("ROOT_PASSWORD=melancia", "ROOT_PASSWORD=[redacted]"),
            ("my_API_KEY=abcdefgh", "my_API_KEY=[redacted]"),
            ("`API_KEY` = `abc`", "`API_KEY` = [redacted]`"),
            ("*API_KEY*=abc", "*API_KEY*=[redacted]"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_the_password_of_an_address(self):
        for text, expected in (
            ("postgres://app:melancia@db.example.org:5432/x", "postgres://app:[redacted]@db.example.org:5432/x"),
            ("redis://:abacaxi@cache:6379", "redis://:[redacted]@cache:6379"),
            ("jdbc:mysql://root:pe@ra@db/x", "jdbc:mysql://root:[redacted]@db/x"),
            ("DATABASE_URL=amqp://u:caju@mq", "DATABASE_URL=amqp://u:[redacted]@mq"),
            ("ftp://sam@example.org:melancia@ftp.example.org", "ftp://sam@example.org:[redacted]@ftp.example.org"),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_webhooks(self):
        for text, expected in (
            (
                "posta em https://hooks.slack.com/services/T0AAA/B0BBB/abcdefghij ok",
                "posta em https://hooks.slack.com/[redacted] ok",
            ),
            ("hooks.slack.com/triggers/E0A/1/abc", "hooks.slack.com/[redacted]"),
            (
                "https://discord.com/api/webhooks/123456789/abcDEF-ghi_jkl",
                "https://discord.com/api/webhooks/[redacted]",
            ),
            ("https://canary.discordapp.com/api/v10/webhooks/1/abc", "https://canary.discordapp.com/api/v10/webhooks/[redacted]"),
            (
                "https://acme.webhook.office.com/webhookb2/abc@def/IncomingWebhook/ghi",
                "https://acme.webhook.office.com/[redacted]",
            ),
            ("https://outlook.office.com/webhook/abc/IncomingWebhook/def", "https://outlook.office.com/webhook/[redacted]"),
            ("https://hooks.zapier.com/hooks/catch/123/abcdef/", "https://hooks.zapier.com/[redacted]"),
            ("https://hook.eu1.make.com/abcdefgh", "https://hook.eu1.make.com/[redacted]"),
            ("https://chat.googleapis.com/v1/spaces/AAA/messages?key=a&token=b", "https://chat.googleapis.com/v1/spaces/[redacted]"),
            ("https://api.telegram.org/bot123456:AAbbCC/sendMessage", "https://api.telegram.org/bot[redacted]"),
            ("https://maker.ifttt.com/trigger/x/with/key/abc", "https://maker.ifttt.com/trigger/[redacted]"),
            (
                "https://prod-00.westus.logic.azure.com:443/workflows/abc/triggers/manual/paths/invoke?sp=x&sig=ZZZ",
                "https://prod-00.westus.logic.azure.com:443/workflows/[redacted]",
            ),
            (
                "https://abc123.01.environment.api.powerplatform.com:443/powerautomate/automations/direct/workflows/abc?sig=ZZZ",
                "https://abc123.01.environment.api.powerplatform.com:443/powerautomate/[redacted]",
            ),
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, expected)

    def test_a_long_value_leaves_no_tail(self):
        long = "a1" * 1500
        for text, expected in (
            (f"API_KEY={long}", "API_KEY=[redacted]"),
            (f'API_KEY="{"duas palavras " * 50}" ok', "API_KEY=[redacted] ok"),
            (f"API_KEY='{'duas palavras ' * 50}' ok", "API_KEY=[redacted] ok"),
            (f"amqp://u:{long}@mq", "amqp://u:[redacted]@mq"),
            (f"hooks.slack.com/{long}", "hooks.slack.com/[redacted]"),
            (f"otpauth://totp/{long}", "[redacted]"),
        ):
            with self.subTest(text=text[:40]):
                self.assert_redacted(text, expected)

    def test_text_that_only_looks_like_the_new_shapes_stays(self):
        for text in (
            "KEY=value",
            "sort_key=created_at",
            "a API_KEY fica no cofre",
            "API_KEY= (pergunte ao time)",
            "if API_TOKEN == None:",
            "deixa _SECRET= vazio",
            'API_KEY=""',
            "ana@example.org",
            "postgres://db.example.org:5432/app",
            "ssh://git@example.org/repo.git",
            "https://example.org:8443/a@b",
            "https://example.org/sala/12:30@recepcao",
            "veja https://api.slack.com/messaging/webhooks",
            "o endereço é hooks.slack.com.",
            "https://discord.com/channels/123/456",
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, text)

    def test_what_stays(self):
        for text in (
            "chego às 1430",
            "R$ 1234,00",
            "código de rastreio BR123456789BR",
            "código do produto 12345",
            "CEP 01310-100",
            "a senha é a mesma",
            "minha senha é 45",
            "+1 202 555-0143",
            "reunião em 12/03/2027",
            "https://example.org/login",
            "seu código de acesso chega em 2027-01-01 às 14:30, por R$ 1234 ou 5000 reais",
            "OTP: ligue para +1 202 555 0143",
            "forgot your password? https://example.org/help",
            "verification code: ask at the desk",
            "your code is in the box at sala12",
            "task-force-of-the-neighbourhood",
            "https://example.org/shop?code=PROMO10",
            "spinning 4821 metres",
            "pala\u200bvra sem segredo",
        ):
            with self.subTest(text=text):
                self.assert_redacted(text, text)

    def test_folding_keeps_positions(self):
        text = "Straße İSTANBUL 🌱 ½ Ａ１ ﬁm"
        self.assertEqual(len(redact.fold(text)), len(text))
        self.assert_redacted("ß İ 🌱 senha é Gato2024 🌱", "ß İ 🌱 senha é [redacted] 🌱")
        # Typed with combining marks, as some keyboards send it.
        self.assert_redacted("co\u0301digo de verificac\u0327a\u0303o 482913", "código de verificação [redacted]")
        self.assertEqual(redact.redact("co\u0301digo"), "co\u0301digo")

    def test_hostile_text_does_not_stall(self):
        started = time.monotonic()
        for text in ("senha " * 3000, "a" * 50_000, "1 " * 20_000, "eyJ" + "a" * 50_000, "code 1234 " * 3000,
                     "http://" * 3000, "-----BEGIN X-----" * 3000, "senha " + " " * 50_000,
                     "A_" * 25_000, "_KEY" * 12_000, "a://b:" * 8000, "x://a:" + "@" * 50_000, "hooks.slack.com/" * 3000,
                     "otpauth://" * 5000, "x://a@" * 8000, "A_KEY='" * 8000, 'A_KEY="' * 8000, "a." * 25_000):
            redact.redact(text)
        self.assertLess(time.monotonic() - started, 30)

    def test_a_very_long_text_takes_no_time_to_speak_of(self):
        for text in (
            "+1234567;1234;" * 45_000,
            "+1234567;" * 30_000 + "1234;" * 70_000,
            "otp 1234 " * 70_000,
            "a" + "\u3164\u200b" * 300_000,
            "A_" * 300_000,
            "a://b:" * 100_000,
            "x://a@b:" * 70_000,
            "a." * 300_000,
            'A_KEY="' * 90_000,
        ):
            started = time.monotonic()
            redact.redact(text[:594_000])
            self.assertLess(time.monotonic() - started, 2, text[:20])


if __name__ == "__main__":
    unittest.main()
