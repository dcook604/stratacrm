"""Encryption at rest for third-party credentials stored in the database.

`EncryptedText` is a SQLAlchemy column type that transparently encrypts on write and
decrypts on read using Fernet (AES-128-CBC + HMAC-SHA256). The key is derived from
ENCRYPTION_KEY, falling back to SECRET_KEY, so a DB dump alone doesn't expose IMAP /
AI-provider credentials.

Legacy plaintext rows (written before this type existed) are returned unchanged and
get encrypted the next time the value is saved.
"""

import base64
import hashlib

import structlog
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import settings

log = structlog.get_logger()

_PREFIX = "enc:v1:"


def _fernet() -> Fernet:
    material = (settings.encryption_key or settings.secret_key).encode()
    key = hashlib.sha256(b"spectrum4-crm/field-encryption/v1:" + material).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_value(plain: str) -> str:
    return _PREFIX + _fernet().encrypt(plain.encode()).decode()


def decrypt_value(stored: str) -> str | None:
    if not stored.startswith(_PREFIX):
        return stored  # legacy plaintext
    try:
        return _fernet().decrypt(stored[len(_PREFIX):].encode()).decode()
    except InvalidToken:
        # Key was rotated or the value is corrupt. Treat as unset so the operator
        # re-enters it, rather than crashing every request that loads the config row.
        log.error("encrypted_field_undecryptable")
        return None


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "":
            return value
        return value if value.startswith(_PREFIX) else encrypt_value(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return decrypt_value(value)
