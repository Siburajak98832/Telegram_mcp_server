
import asyncio
import getpass

from telethon.errors import SessionPasswordNeededError

from telegram_mcp.core.session_manager import TelegramSessionManager


async def main():
    manager = TelegramSessionManager()

    try:
        phone = input("Enter your Telegram phone number with country code: ")

        result = await manager.request_login_code("default", phone)

        if result["status"] == "already_authorized":
            print("Telegram account is already authorized.")
            return

        print("Login code sent to your Telegram account.")

        code = input("Enter the Telegram login code: ")

        try:
            result = await manager.complete_login("default", code)

        except SessionPasswordNeededError:
            result = {"status": "password_required"}

        if result["status"] == "password_required":
            password = getpass.getpass("Enter your Telegram 2FA password: ")
            result = await manager.complete_login(
                "default",
                code,
                password,
            )

        if result["status"] == "authorized":
            print("Telegram authorization successful!")
        else:
            print("Login status:", result)

    finally:
        await manager.disconnect_all()


if __name__ == "__main__":
    asyncio.run(main())
