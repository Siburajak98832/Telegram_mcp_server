
from telegram_mcp.storage.database import engine
from telegram_mcp.storage.models import Base, TelegramAccount


def create_tables():
    print("Creating Telegram MCP database tables...")

    Base.metadata.create_all(bind=engine)

    print("Database tables created successfully.")
    print("Table: telegram_accounts")


if __name__ == "__main__":
    try:
        create_tables()

    except Exception as exc:
        print(
            "Table creation failed:",
            type(exc).__name__,
        )
