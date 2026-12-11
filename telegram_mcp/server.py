
# from fastmcp import FastMCP

# from telegram_mcp.tools.telegram_tools import (
#     get_telegram_me,
#     list_channels,
#     get_channel_messages,
#     get_recent_messages,
#     list_contacts,
#     search_contacts,
#     send_telegram_message,
#     prepare_telegram_message,
#     confirm_telegram_message,
#     session_manager,
# )

# mcp = FastMCP("Telegram MCP Server")


# @mcp.tool()
# async def telegram_account():
#     """Get information about the connected Telegram account."""

#     return await get_telegram_me()


# @mcp.tool()
# async def telegram_list_channels():
#     """List broadcast channels joined by the connected Telegram account."""

#     return await list_channels()


# @mcp.tool()
# async def telegram_get_channel_messages(
#     channel_id: int,
#     limit: int = 10,
# ):
#     """Retrieve recent messages from a Telegram channel using its ID."""

#     return await get_channel_messages(channel_id, limit)



# @mcp.tool()
# async def telegram_get_recent_messages(
#     days_back: int = 20,
#     per_channel_limit: int = 100,
#     max_messages: int = 500,
# ):
#     """
#     Retrieve recent messages from all joined Telegram broadcast channels.
#     Defaults to the last 20 days.
#     """
#     return await get_recent_messages(
#         days_back=days_back,
#         per_channel_limit=per_channel_limit,
#         max_messages=max_messages,
#     )


# @mcp.tool()
# async def telegram_list_contacts():
#     """List saved contacts from the connected Telegram account."""
#     return await list_contacts()


# @mcp.tool()
# async def telegram_search_contacts(query: str):
#     """Search saved Telegram contacts by name, username or phone number."""
#     return await search_contacts(query)



# # @mcp.tool()
# # async def telegram_send_message(recipient_id: int, message: str):
# #     """
# #     Send a Telegram message to a saved contact.

# #     SAFETY REQUIREMENTS:
# #     1. Identify the recipient using Telegram contact search.
# #     2. Resolve ambiguous contacts with the user.
# #     3. Show the exact recipient and message to the user.
# #     4. Obtain explicit user confirmation for that exact message.
# #     5. Only then call this tool.

# #     Never send messages based on assumed or implicit consent.
# #     Never modify the message after confirmation without asking again.

# #     The recipient must be a verified saved Telegram contact.
# #     """
# #     return await send_telegram_message(recipient_id, message)



# @mcp.tool()
# async def telegram_prepare_message(
#     recipient_id: int,
#     message: str
# ):
#     """
#     Prepare a Telegram message without sending it.

#     Verify the recipient and return a confirmation ID.
#     Show the exact recipient and message to the user.
#     Never send the message at this stage.
#     """
#     return await prepare_telegram_message(
#         recipient_id,
#         message
#     )


# @mcp.tool()
# async def telegram_confirm_and_send(confirmation_id: str):
#     """
#     Send a previously prepared Telegram message.

#     IMPORTANT:
#     Call this tool only after the user explicitly confirms
#     the exact recipient and exact message shown in the preview.
#     """
#     return await confirm_telegram_message(confirmation_id)








# if __name__ == "__main__":
#     mcp.run(transport="stdio")





































import os

from fastmcp import FastMCP

from telegram_mcp.tools.telegram_tools import (
    get_telegram_me,
    list_channels,
    get_channel_messages,
    get_recent_messages,
    list_contacts,
    search_contacts,
    prepare_telegram_message,
    confirm_telegram_message,
)

# Read the selected transport from .env
TRANSPORT = os.getenv("MCP_TRANSPORT", "stdio").lower()

# Do not expose the current single-user tools remotely.
if TRANSPORT == "http":
    raise RuntimeError(
        "HTTP mode is temporarily disabled. "
        "Implement per-user Telegram session isolation first."
    )

if TRANSPORT != "stdio":
    raise ValueError(
        "Invalid MCP_TRANSPORT. Use 'stdio' or 'http'."
    )

mcp = FastMCP("Telegram MCP Server")


@mcp.tool()
async def telegram_account():
    """Get information about the connected Telegram account."""
    return await get_telegram_me()


@mcp.tool()
async def telegram_list_channels():
    """List the broadcast channels available to the Telegram account."""
    return await list_channels()


@mcp.tool()
async def telegram_get_channel_messages(
    channel_id: int,
    limit: int = 10,
):
    """Retrieve recent messages from a selected Telegram channel."""
    return await get_channel_messages(channel_id, limit)


@mcp.tool()
async def telegram_get_recent_messages(
    days_back: int = 20,
    per_channel_limit: int = 100,
    max_messages: int = 500,
):
    """Retrieve recent messages across subscribed broadcast channels."""
    return await get_recent_messages(
        days_back,
        per_channel_limit,
        max_messages,
    )


@mcp.tool()
async def telegram_list_contacts():
    """List contacts from the connected Telegram account."""
    return await list_contacts()


@mcp.tool()
async def telegram_search_contacts(query: str):
    """Search Telegram contacts by name or username."""
    return await search_contacts(query)


@mcp.tool()
async def telegram_prepare_message(
    recipient_id: int,
    message: str,
):
    """Prepare a message and return a confirmation preview."""
    return await prepare_telegram_message(recipient_id, message)


@mcp.tool()
async def telegram_confirm_and_send(confirmation_id: str):
    """Send a previously prepared message after user confirmation."""
    return await confirm_telegram_message(confirmation_id)


if __name__ == "__main__":
    mcp.run(transport="stdio")



