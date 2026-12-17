from sqlalchemy import select, update
from datetime import datetime, timezone
from uuid import UUID

from telegram_mcp.storage.models import TelegramUpload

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



def save_upload_record(
    account_key: str,
    filename: str,
    mime_type: str,
    file_size: int,
    storage_path: str,
    expires_at: datetime,
):
    """Save metadata for an uploaded file."""

    if not account_key:
        raise ValueError("Account key is required.")

    if not filename or not mime_type or not storage_path:
        raise ValueError("File metadata is incomplete.")

    if file_size <= 0 or file_size > 10 * 1024 * 1024:
        raise ValueError("File size must be between 1 byte and 10 MB.")

    with SessionLocal() as db:
        upload = TelegramUpload(
            account_key=account_key,
            filename=filename,
            mime_type=mime_type,
            file_size=file_size,
            storage_path=storage_path,
            expires_at=expires_at,
            status="uploaded",
        )

        db.add(upload)
        db.commit()
        db.refresh(upload)

        return {
            "id": str(upload.id),
            "account_key": upload.account_key,
            "filename": upload.filename,
            "mime_type": upload.mime_type,
            "file_size": upload.file_size,
            "storage_path": upload.storage_path,
            "status": upload.status,
            "expires_at": upload.expires_at,
        }


def get_upload_record(account_key: str, upload_id: str):
    """Retrieve an upload belonging to the specified account."""

    if not account_key:
        raise ValueError("Account key is required.")

    try:
        upload_uuid = UUID(upload_id)
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid upload ID.") from None

    with SessionLocal() as db:
        upload = db.scalar(
            select(TelegramUpload).where(
                TelegramUpload.id == upload_uuid,
                TelegramUpload.account_key == account_key,
            )
        )

        if upload is None:
            return None

        return {
            "id": str(upload.id),
            "account_key": upload.account_key,
            "filename": upload.filename,
            "mime_type": upload.mime_type,
            "file_size": upload.file_size,
            "storage_path": upload.storage_path,
            "status": upload.status,
            "expires_at": upload.expires_at,
        }



def update_upload_status(
    account_key: str,
    upload_id: str,
    status: str,
):
    """Update the status of an upload owned by the account."""

    if not account_key:
        raise ValueError("Account key is required.")

    allowed_statuses = {
    "uploaded",
    "pending",
    "sending",
    "sent",
    "unknown",
    "expired",
    "failed",
}

    if status not in allowed_statuses:
        raise ValueError("Invalid upload status.")

    try:
        upload_uuid = UUID(upload_id)
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid upload ID.") from None

    with SessionLocal() as db:
        upload = db.scalar(
            select(TelegramUpload).where(
                TelegramUpload.id == upload_uuid,
                TelegramUpload.account_key == account_key,
            )
        )

        if upload is None:
            return False

        upload.status = status
        db.commit()

        return True


def delete_upload_record(account_key: str, upload_id: str):
    """Delete metadata for an upload owned by the account."""

    if not account_key:
        raise ValueError("Account key is required.")

    try:
        upload_uuid = UUID(upload_id)
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid upload ID.") from None

    with SessionLocal() as db:
        upload = db.scalar(
            select(TelegramUpload).where(
                TelegramUpload.id == upload_uuid,
                TelegramUpload.account_key == account_key,
            )
        )

        if upload is None:
            return False

        db.delete(upload)
        db.commit()

        return True


def reserve_upload_record(account_key: str, upload_id: str):
    """Atomically reserve an uploaded file for sending."""

    if not account_key:
        raise ValueError("Account key is required.")

    try:
        upload_uuid = UUID(upload_id)
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid upload ID.") from None

    now = datetime.now().astimezone()

    with SessionLocal() as db:
        result = db.execute(
            update(TelegramUpload)
            .where(
                TelegramUpload.id == upload_uuid,
                TelegramUpload.account_key == account_key,
                TelegramUpload.status == "uploaded",
                TelegramUpload.expires_at > now,
            )
            .values(status="pending")
        )

        db.commit()

        return result.rowcount == 1


def get_expired_upload_records():
    """Retrieve expired uploads that are safe to clean up."""

    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        uploads = db.scalars(
            select(TelegramUpload).where(
                TelegramUpload.expires_at <= now,
                TelegramUpload.status.in_([
                    "uploaded",
                    "pending",
                    "expired",
                ]),
            )
        ).all()

        return [
            {
                "id": str(upload.id),
                "account_key": upload.account_key,
                "storage_path": upload.storage_path,
            }
            for upload in uploads
        ]