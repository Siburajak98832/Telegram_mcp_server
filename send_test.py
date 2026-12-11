
import asyncio
from fastmcp import Client
from telegram_mcp.server import mcp
from telegram_mcp.tools.telegram_tools import session_manager

async def main():
    recipient_id = 1920948341  # Replace with actual contact ID

    message = "Any supply available coz its DDD."

    print("Recipient ID:", recipient_id)
    print("Message:", message)

    confirmation = input("Do you want to send this message? (yes/no): ")

    if confirmation.strip().lower() != "yes":
        print("Sending cancelled.")
        return

    try:
        async with Client(mcp) as client:
            result = await client.call_tool(
                "telegram_send_message",
                {
                    "recipient_id": recipient_id,
                    "message": message
                }
            )

            print("\nTelegram response:")
            print(result)

    finally:
        await session_manager.disconnect_all()

asyncio.run(main())
