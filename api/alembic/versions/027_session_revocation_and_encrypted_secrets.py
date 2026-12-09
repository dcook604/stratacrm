"""Session revocation column; widen credential columns and encrypt them at rest.

Revision ID: 027
Revises: 026
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

revision = "027"
down_revision = "026"
branch_labels = None
depends_on = None

_SECRET_COLUMNS = ("anthropic_api_key", "deepseek_api_key", "imap_password")


def upgrade():
    op.add_column("users", sa.Column("sessions_valid_after", sa.DateTime(timezone=True), nullable=True))

    # Ciphertext is longer than the plaintext, so widen before encrypting.
    for col in _SECRET_COLUMNS:
        op.alter_column("email_ingest_config", col, type_=sa.Text(), existing_nullable=True)

    # Encrypt any existing plaintext values in place.
    from app.crypto import encrypt_value, _PREFIX

    conn = op.get_bind()
    row = conn.execute(sa.text(
        "SELECT id, anthropic_api_key, deepseek_api_key, imap_password FROM email_ingest_config"
    )).mappings().all()
    for r in row:
        for col in _SECRET_COLUMNS:
            val = r[col]
            if val and not val.startswith(_PREFIX):
                conn.execute(
                    sa.text(f"UPDATE email_ingest_config SET {col} = :v WHERE id = :id"),
                    {"v": encrypt_value(val), "id": r["id"]},
                )


def downgrade():
    from app.crypto import decrypt_value

    conn = op.get_bind()
    for r in conn.execute(sa.text(
        "SELECT id, anthropic_api_key, deepseek_api_key, imap_password FROM email_ingest_config"
    )).mappings().all():
        for col in _SECRET_COLUMNS:
            val = r[col]
            if val:
                conn.execute(
                    sa.text(f"UPDATE email_ingest_config SET {col} = :v WHERE id = :id"),
                    {"v": decrypt_value(val), "id": r["id"]},
                )
    for col in _SECRET_COLUMNS:
        op.alter_column("email_ingest_config", col, type_=sa.String(500), existing_nullable=True)
    op.drop_column("users", "sessions_valid_after")
