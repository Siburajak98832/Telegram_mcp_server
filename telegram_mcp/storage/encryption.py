
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


ENCRYPTION_KEY = os.getenv("TELEGRAM_SESSION_ENCRYPTION_KEY")
KEY_VERSION = os.getenv("TELEGRAM_SESSION_KEY_VERSION", "v1")


if not ENCRYPTION_KEY:
    raise ValueError(
        "TELEGRAM_SESSION_ENCRYPTION_KEY is missing from .env"
    )


try:
    fernet = Fernet(ENCRYPTION_KEY.encode("utf-8"))
except Exception:
    raise ValueError(
        "TELEGRAM_SESSION_ENCRYPTION_KEY is invalid."
    ) from None


def encrypt_session(session_data: str) -> str:
    """Encrypt a Telegram session string."""

    if not session_data:
        raise ValueError("Session data cannot be empty.")

    encrypted = fernet.encrypt(
        session_data.encode("utf-8")
    )

    return encrypted.decode("utf-8")


def decrypt_session(encrypted_data: str) -> str:
    """Decrypt a Telegram session string."""

    if not encrypted_data:
        raise ValueError("Encrypted session data cannot be empty.")

    try:
        decrypted = fernet.decrypt(
            encrypted_data.encode("utf-8")
        )

        return decrypted.decode("utf-8")

    except InvalidToken:
        raise ValueError(
            "Session decryption failed. Check the encryption key."
        ) from None


def get_encryption_key_version() -> str:
    """Return the version of the active encryption key."""

    return KEY_VERSION
