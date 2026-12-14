import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

    
import os

from fastmcp import FastMCP
from fastmcp.server.auth.providers.workos import AuthKitProvider

from telegram_mcp.tools.telegram_tools import (
    get_telegram_me,
    list_channels,
    get_channel_messages,
    get_recent_messages,
    get_recent_chats,
    list_contacts,
    search_contacts,
    prepare_telegram_message,
    confirm_telegram_message,
    telegram_request_login_code,
    telegram_complete_login,
    telegram_login_status,
    telegram_disconnect,
    telegram_get_file,
    telegram_search_files,
    telegram_saved_messages,
)


# Load transport configuration.
# telegram_tools imports config.py, which loads the root .env file.
TRANSPORT = os.getenv("MCP_TRANSPORT", "stdio").lower()

# Configure authentication only for remote HTTP mode.
auth_provider = None

if TRANSPORT == "http":
    authkit_domain = os.getenv("WORKOS_AUTHKIT_DOMAIN")
    base_url = os.getenv("MCP_BASE_URL")

    if not authkit_domain or not base_url:
        raise ValueError(
            "Missing WorkOS configuration. "
            "Check WORKOS_AUTHKIT_DOMAIN and MCP_BASE_URL in .env"
        )

    auth_provider = AuthKitProvider(
        authkit_domain=authkit_domain,
        base_url=base_url,
    )

elif TRANSPORT != "stdio":
    raise ValueError(
        "Invalid MCP_TRANSPORT. Use 'stdio' or 'http'."
    )


mcp = FastMCP(
    name="Telegram MCP Server",
    auth=auth_provider,
)


# --------------------------------------------------
# Existing Telegram tools
# --------------------------------------------------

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
async def telegram_get_recent_messages():
    """Retrieve the latest messages from unread channels and private contacts."""
    return await get_recent_messages()



@mcp.tool()
async def telegram_get_recent_chats(
    contact: str,
    limit: int = 10,
):
    """Retrieve the latest 5 or 10 messages from a private contact."""
    return await get_recent_chats(contact, limit)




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


# --------------------------------------------------
# Telegram login tools
# --------------------------------------------------

@mcp.tool()
async def telegram_login_request_code(phone: str):
    """Request a Telegram verification code for the authenticated user."""
    return await telegram_request_login_code(phone)


@mcp.tool()
async def telegram_login_complete(
    code: str = "",
    password: str | None = None,
):
    """Complete Telegram login using the verification code or 2FA password."""
    return await telegram_complete_login(code, password)


@mcp.tool()
async def telegram_login_status_check():
    """Check whether the authenticated user has connected their Telegram account."""
    return await telegram_login_status()

    
@mcp.tool()
async def telegram_disconnect_account():
    """Permanently disconnect Telegram and delete the saved session."""
    return await telegram_disconnect()

@mcp.tool()
async def search_telegram_files(
    channel_id: int = None,
    contact: str = None,
    saved_messages: bool = False,
    file_type: str = "all",
    date_from: str = None,
    date_to: str = None,
    limit: int = 50,
):
    """Search documents and images in a Telegram channel, private chat, or Saved Messages."""
    return await telegram_search_files(
        channel_id=channel_id,
        contact=contact,
        saved_messages=saved_messages,
        file_type=file_type,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )


@mcp.tool()
async def get_telegram_file(
    message_id: int,
    channel_id: int = None,
    contact: str = None,
    saved_messages: bool = False,
):
    """Retrieve an original Telegram document or image."""
    return await telegram_get_file(
        message_id=message_id,
        channel_id=channel_id,
        contact=contact,
        saved_messages=saved_messages,
    )



@mcp.tool()
async def saved_telegram_messages(
    action: str,
    limit: int = 10,
    query: str = None,
    text: str = None,
    source_chat: str = None,
    source_message_id: int = None,
    filename: str = None,
    file_data_base64: str = None,
    mime_type: str = None,
):
    """Retrieve, search, and save messages and files in Telegram Saved Messages."""

    return await telegram_saved_messages(
        action=action,
        limit=limit,
        query=query,
        text=text,
        source_chat=source_chat,
        source_message_id=source_message_id,
        filename=filename,
        file_data_base64=file_data_base64,
        mime_type=mime_type,
    )




# --------------------------------------------------
# Server startup
# --------------------------------------------------

if __name__ == "__main__":

    if TRANSPORT == "http":
        print("Starting Telegram MCP Server in authenticated HTTP mode...")

        mcp.run(
            transport="http",
            host="0.0.0.0",
            port=int(os.getenv("PORT", "8000")),
            path="/mcp",
        )

    else:
        print("Starting Telegram MCP Server in local STDIO mode...")

        mcp.run(transport="stdio")
