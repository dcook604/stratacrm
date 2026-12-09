"""Tests for security hardening: field encryption, upload signature checks, mailer, headers."""

import os
import tempfile

import pytest

from app import crypto
from app.email import send_email
from app.routers.documents import _content_matches_type


def test_encrypt_roundtrip_and_not_plaintext():
    stored = crypto.encrypt_value("super-secret-imap-pw")
    assert stored.startswith("enc:v1:")
    assert "super-secret" not in stored
    assert crypto.decrypt_value(stored) == "super-secret-imap-pw"


def test_legacy_plaintext_passes_through():
    assert crypto.decrypt_value("old-plaintext") == "old-plaintext"


def test_undecryptable_value_returns_none():
    assert crypto.decrypt_value("enc:v1:not-a-valid-token") is None


def test_type_decorator_does_not_double_encrypt():
    t = crypto.EncryptedText()
    once = t.process_bind_param("abc", None)
    assert t.process_bind_param(once, None) == once
    assert t.process_result_value(once, None) == "abc"


@pytest.mark.parametrize("mime,content,ok", [
    ("application/pdf", b"%PDF-1.7\n...", True),
    ("application/pdf", b"<html><script>alert(1)</script>", False),
    ("image/png", b"\x89PNG\r\n\x1a\n" + b"0" * 20, True),
    ("image/png", b"<svg onload=alert(1)>", False),
    ("image/jpeg", b"\xff\xd8\xff\xe0" + b"0" * 20, True),
    ("image/webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ", True),
    ("text/plain", b"hello", True),
    ("text/plain", b"MZ\x00\x00binary", False),
    ("video/mp4", b"\x00\x00\x00\x18ftypmp42", True),
    ("video/mp4", b"<html>", False),
    ("image/jpeg", b"", False),
    ("", b"%PDF-1.7", False),
])
def test_upload_signature_check(mime, content, ok):
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(content)
    try:
        assert _content_matches_type(f.name, mime) is ok
    finally:
        os.unlink(f.name)


def test_email_rejects_header_injection(monkeypatch):
    import smtplib

    def boom(*a, **k):
        raise AssertionError("must not connect to SMTP")

    monkeypatch.setattr(smtplib, "SMTP", boom)
    assert send_email("a@example.com\r\nBcc: evil@example.com", "hi", "body") is False
    assert send_email("a@example.com", "hi\nBcc: evil@example.com", "body") is False


def test_api_security_headers(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"
