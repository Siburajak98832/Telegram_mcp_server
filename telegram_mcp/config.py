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

    @classmethod
    def validate(cls):
        if not cls.API_ID or not cls.API_HASH:
            raise ValueError("Missing Telegram API credentials.")

        cls.API_ID = int(cls.API_ID)

        if os.getenv("MCP_TRANSPORT", "stdio").lower() == "stdio":
            cls.SESSION_DIR.mkdir(parents=True, exist_ok=True)


settings = Settings()