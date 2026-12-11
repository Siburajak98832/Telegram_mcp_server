
from telegram_mcp.core.session_manager import TelegramSessionManager


async def check_telegram_connection():
    manager = TelegramSessionManager()

    try:
        authorized = await manager.connect("default")

        if authorized:
            client = await manager.get_client("default")
            me = await client.get_me()

            return {
                "status": "connected",
                "telegram_user": me.username or me.first_name,
            }

        return {
            "status": "not_authorized",
            "message": "Telegram login is required.",
        }

    finally:
        await manager.disconnect_all()
