
import os
from pathlib import Path

from dotenv import load_dotenv

# Project root directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from the root .env file
load_dotenv(BASE_DIR / ".env")


class Settings:
    API_ID = os.getenv("TELEGRAM_API_ID")
    API_HASH = os.getenv("TELEGRAM_API_HASH")

    SESSION_DIR = BASE_DIR / "data" / "sessions"

    # Supabase Storage configuration
    SUPABASE_URL = os.getenv("SUPABASE_URL")

    # Use a server-side secret key or legacy service_role key.
    SUPABASE_KEY = (
        os.getenv("SUPABASE_SECRET_KEY")
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    )

    SUPABASE_BUCKET = os.getenv(
        "SUPABASE_BUCKET",
        "telegram-temp-uploads"
    )

    @classmethod
    def validate(cls):
        if not cls.API_ID or not cls.API_HASH:
            raise ValueError("Missing Telegram API credentials.")

        cls.API_ID = int(cls.API_ID)

        if os.getenv("MCP_TRANSPORT", "stdio").lower() == "stdio":
            cls.SESSION_DIR.mkdir(parents=True, exist_ok=True)

    @classmethod
    def validate_storage(cls):
        if not cls.SUPABASE_URL:
            raise ValueError("Missing SUPABASE_URL.")

        if not cls.SUPABASE_KEY:
            raise ValueError(
                "Missing SUPABASE_SECRET_KEY or "
                "SUPABASE_SERVICE_ROLE_KEY."
            )

        if not cls.SUPABASE_BUCKET:
            raise ValueError("Missing SUPABASE_BUCKET.")


settings = Settings()
