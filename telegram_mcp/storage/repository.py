
from sqlalchemy import select

from telegram_mcp.storage.database import SessionLocal
from telegram_mcp.storage.models import TelegramAccount
from telegram_mcp.storage.encryption import (
    encrypt_session,
    decrypt_session,
    get_encryption_key_version,
)


def save_telegram_session(
    account_key: str,
    session_string: str,
    telegram_user_id: int | None = None,
    telegram_username: str | None = None,
):
    """Encrypt and save a user's Telegram session."""

    if not account_key:
        raise ValueError("Account key is required.")

    if not session_string:
        raise ValueError("Telegram session cannot be empty.")

    encrypted_session = encrypt_session(session_string)
    key_version = get_encryption_key_version()

    with SessionLocal() as db:
        account = db.scalar(
            select(TelegramAccount).where(
                TelegramAccount.account_key == account_key
            )
        )

        if account is None:
            account = TelegramAccount(
                account_key=account_key,
            )
            db.add(account)

        account.session_ciphertext = encrypted_session
        account.encryption_key_version = key_version
        account.telegram_user_id = telegram_user_id
        account.telegram_username = telegram_username
        account.is_authorized = True

        db.commit()

        return account.id


def load_telegram_session(account_key: str):
    """Load and decrypt a user's Telegram session."""

    if not account_key:
        raise ValueError("Account user identity is required.")

    with SessionLocal() as db:
        account = db.scalar(
            select(TelegramAccount).where(
                TelegramAccount.account_key == account_key
            )
        )

        if account is None or not account.session_ciphertext:
            return None

        return decrypt_session(account.session_ciphertext)


def delete_telegram_account(account_key: str):
    """Delete a user's Telegram account record."""

    if not account_key:
        raise ValueError("Account user identity is required.")

    with SessionLocal() as db:
        account = db.scalar(
            select(TelegramAccount).where(
                TelegramAccount.account_key == account_key
            )
        )

        if account is None:
            return False

        db.delete(account)
        db.commit()

        return True
