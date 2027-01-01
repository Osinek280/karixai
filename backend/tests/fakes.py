"""Stand-ins for the services on the internet, with answers set by a test."""

import json
import shutil
import smtplib
import ssl
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12

KEY = "sk-example-" + "x" * 30


class FakeHTTP:
    """Every request goes to `answer(path, data, headers)`, which returns (status, json)."""

    def __init__(self):
        fake = self
        self.requests = []
        self.answer = lambda path, data, headers: (404, {})

        class Handler(BaseHTTPRequestHandler):
            def reply(self, data):
                path = urlsplit(self.path).path
                fake.requests.append((path, data, dict(self.headers)))
                status, body = fake.answer(path, data, self.headers)
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self.reply(dict(parse_qsl(urlsplit(self.path).query)))

            def do_POST(self):
                self.reply(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def ai_answer(value, **extra):
    """A complete answer of the Responses API with the given JSON."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return {
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": "output_text", "text": text}]},
        ],
        "usage": {
            "input_tokens": 1000,
            "input_tokens_details": {"cached_tokens": 400},
            "output_tokens": 200,
        },
    } | extra


def certificate(folder: Path):
    """A certificate for localhost, so the real TLS checks run in the tests."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    (folder / "ca.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    store = pkcs12.serialize_key_and_certificates(
        b"mail", key, cert, None, serialization.BestAvailableEncryption(b"changeit")
    )
    (folder / "mail.p12").write_bytes(store)
    (folder / "mail.p12").chmod(0o644)
    folder.chmod(0o755)


class MailServer:
    """A real SMTP and IMAP server (GreenMail) in a container, with two mailboxes."""

    def __init__(self):
        self.folder = Path(tempfile.mkdtemp())
        certificate(self.folder)
        self.ca = str(self.folder / "ca.pem")
        self.name = f"karixai-test-mail-{uuid.uuid4().hex[:8]}"
        options = " ".join(
            [
                "-Dgreenmail.setup.test.all -Dgreenmail.hostname=0.0.0.0",
                "-Dgreenmail.users.login=email",
                "-Dgreenmail.users=app:secret@example.com,creator:secret@example.com",
                "-Dgreenmail.tls.keystore.file=/tls/mail.p12",
                "-Dgreenmail.tls.keystore.password=changeit",
            ]
        )
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                self.name,
                "-P",
                "-v",
                f"{self.folder}:/tls:ro",
                "-e",
                f"GREENMAIL_OPTS={options}",
                "greenmail/standalone:2.1.5",
            ],
            check=True,
            capture_output=True,
        )
        self.smtp, self.smtps, self.imap, self.imaps = (
            self._port(p) for p in (3025, 3465, 3143, 3993)
        )
        context = ssl.create_default_context(cafile=self.ca)
        for _ in range(100):
            try:
                smtplib.SMTP_SSL("localhost", self.smtps, timeout=2, context=context).quit()
                return
            except (OSError, smtplib.SMTPException):
                time.sleep(0.2)
        raise RuntimeError("The mail server did not start")

    def _port(self, inside):
        out = subprocess.run(
            ["docker", "port", self.name, f"{inside}/tcp"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        return int(out.splitlines()[0].rsplit(":", 1)[1])

    def account(self, user="app", **changes):
        """The form of the settings filled in for one of the mailboxes."""
        return {
            "kind": "custom",
            "sender": "Ada z Przykładu",
            "email": f"{user}@example.com",
            "password": "secret",
            "smtp_host": "localhost",
            "smtp_port": self.smtps,
            "smtp_security": "ssl",
            "imap_host": "localhost",
            "imap_port": self.imaps,
            "imap_security": "ssl",
        } | changes

    def close(self):
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)
        shutil.rmtree(self.folder, ignore_errors=True)
