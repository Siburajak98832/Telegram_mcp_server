
from telethon.tl.types import Channel

from telegram_mcp.core.session_manager import TelegramSessionManager
from datetime import datetime, timedelta, timezone
from telethon.tl.functions.contacts import GetContactsRequest
import secrets
# Shared manager for the local Telegram account
session_manager = TelegramSessionManager()
# session_manager = TelegramSessionManager()
pending_message_requests = {}


async def get_telegram_me():
    """Get information about the currently connected Telegram account."""

    client = await session_manager.get_client("default")
    me = await client.get_me()

    return {
        "id": me.id,
        "first_name": me.first_name,
        "last_name": me.last_name,
        "username": me.username,
        "phone": me.phone,
    }


async def list_channels():
    """List all broadcast channels joined by the Telegram account."""

    client = await session_manager.get_client("default")

    channels = []

    async for dialog in client.iter_dialogs():
        entity = dialog.entity

        if isinstance(entity, Channel) and entity.broadcast:
            channels.append({
                "id": entity.id,
                "title": entity.title,
                "username": getattr(entity, "username", None),
                "unread_count": dialog.unread_count,
            })

    return channels


async def get_channel_messages(channel_id: int, limit: int = 10):
    """Retrieve recent messages from a Telegram channel."""

    if limit < 1 or limit > 100:
        raise ValueError("Limit must be between 1 and 100.")

    client = await session_manager.get_client("default")

    entity = await client.get_entity(channel_id)

    if not isinstance(entity, Channel) or not entity.broadcast:
        raise ValueError("The supplied ID does not belong to a broadcast channel.")

    messages = []

    async for message in client.iter_messages(entity, limit=limit):
        messages.append({
            "message_id": message.id,
            "channel": entity.title,
            "text": message.message,
            "date": message.date.isoformat() if message.date else None,
            "has_media": message.media is not None,
        })

    return messages




async def get_recent_messages(
    days_back: int = 10,
    per_channel_limit: int = 100,
    max_messages: int = 500,
):
    """
    Retrieve recent messages from all joined broadcast channels.

    Defaults to the last 30 days.
    Messages are returned newest first.
    """

    if days_back < 1 or days_back > 365:
        raise ValueError("days_back must be between 1 and 365.")

    if per_channel_limit < 1 or per_channel_limit > 200:
        raise ValueError("per_channel_limit must be between 1 and 200.")

    if max_messages < 1 or max_messages > 2000:
        raise ValueError("max_messages must be between 1 and 2000.")

    client = await session_manager.get_client("default")

    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_back)

    messages = []

    # Go through all joined broadcast channels.
    async for dialog in client.iter_dialogs():

        entity = dialog.entity

        if not isinstance(entity, Channel) or not entity.broadcast:
            continue

        # Retrieve recent messages from this channel.
        async for message in client.iter_messages(
            entity,
            limit=per_channel_limit,
        ):

            # Messages are returned newest first.
            # Stop when we reach messages older than our date range.
            if message.date and message.date < cutoff_date:
                break

            messages.append({
                "channel_id": entity.id,
                "channel": entity.title,
                "username": getattr(entity, "username", None),
                "message_id": message.id,
                "text": message.message,
                "date": message.date.isoformat() if message.date else None,
                "has_media": message.media is not None,
            })

    # Sort all collected messages by date, newest first.
    messages.sort(
        key=lambda item: item["date"] or "",
        reverse=True,
    )

    # Apply the overall result limit.
    return messages[:max_messages]




async def list_contacts():
    """Retrieve saved contacts from the connected Telegram account."""

    client = await session_manager.get_client("default")

    result = await client(GetContactsRequest(hash=0))

    # Identify actual saved contacts.
    contact_ids = {
        contact.user_id for contact in result.contacts
    }

    contacts = []

    for user in result.users:
        if user.id not in contact_ids:
            continue

        contacts.append({
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "username": user.username,
            "phone": user.phone,
        })

    return contacts


async def search_contacts(query: str):
    """
    Search saved Telegram contacts by name, username or phone number.
    """

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    client = await session_manager.get_client("default")

    result = await client(GetContactsRequest(hash=0))

    contact_ids = {
        contact.user_id for contact in result.contacts
    }

    search_query = query.strip().lower().lstrip("@")

    matches = []

    for user in result.users:
        if user.id not in contact_ids:
            continue

        first_name = user.first_name or ""
        last_name = user.last_name or ""
        username = user.username or ""
        phone = user.phone or ""

        full_name = f"{first_name} {last_name}".strip()

        searchable_text = [
            full_name.lower(),
            username.lower(),
            phone.lower(),
        ]

        if any(search_query in value for value in searchable_text):
            matches.append({
                "id": user.id,
                "first_name": first_name,
                "last_name": last_name,
                "username": username,
                "phone": phone,
            })

    return matches



async def send_telegram_message(recipient_id: int, message: str):
    """
    Send a Telegram message to a saved contact.

    The recipient must be verified against the account's saved contacts.
    """

    if recipient_id <= 0:
        raise ValueError("Invalid recipient ID.")

    if not message or not message.strip():
        raise ValueError("Message cannot be empty.")

    if len(message) > 4096:
        raise ValueError("Message cannot exceed 4096 characters.")

    client = await session_manager.get_client("default")

    # Retrieve saved contacts
    result = await client(GetContactsRequest(hash=0))

    # Verify that the recipient is a saved contact
    contact_ids = {
        contact.user_id for contact in result.contacts
    }

    if recipient_id not in contact_ids:
        raise ValueError(
            "Recipient is not present in your saved Telegram contacts."
        )

    # Find the recipient's Telegram user entity
    recipient = next(
        (user for user in result.users if user.id == recipient_id),
        None,
    )

    if recipient is None:
        raise ValueError("Could not resolve the Telegram recipient.")

    # Send the message
    sent_message = await client.send_message(recipient, message)

    return {
        "status": "sent",
        "recipient_id": recipient.id,
        "recipient_name": (
            f"{recipient.first_name or ''} "
            f"{recipient.last_name or ''}"
        ).strip(),
        "message_id": sent_message.id,
        "date": (
            sent_message.date.isoformat()
            if sent_message.date else None
        ),
        "message": sent_message.message,
    }



async def prepare_telegram_message(
    recipient_id: int,
    message: str
):
    """
    Prepare a Telegram message for user confirmation.
    Does not send the message.
    """

    if recipient_id <= 0:
        raise ValueError("Invalid recipient ID.")

    if not message or not message.strip():
        raise ValueError("Message cannot be empty.")

    if len(message) > 4096:
        raise ValueError("Message cannot exceed 4096 characters.")

    client = await session_manager.get_client("default")

    # Verify recipient against saved contacts
    result = await client(GetContactsRequest(hash=0))

    contact_ids = {
        contact.user_id for contact in result.contacts
    }

    if recipient_id not in contact_ids:
        raise ValueError("Recipient is not a saved contact.")

    recipient = next(
        (user for user in result.users if user.id == recipient_id),
        None
    )

    if recipient is None:
        raise ValueError("Could not resolve recipient.")

    # Generate a unique confirmation ID
    confirmation_id = secrets.token_urlsafe(16)

    # Store the pending request for five minutes
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    pending_message_requests[confirmation_id] = {
        "recipient_id": recipient_id,
        "message": message,
        "recipient_name": (
            f"{recipient.first_name or ''} "
            f"{recipient.last_name or ''}"
        ).strip(),
        "expires_at": expires_at,
        "status": "pending",
    }

    return {
        "status": "awaiting_confirmation",
        "confirmation_id": confirmation_id,
        "recipient_name": pending_message_requests[
            confirmation_id
        ]["recipient_name"],
        "recipient_id": recipient_id,
        "message": message,
        "expires_at": expires_at.isoformat(),
        "instruction": (
            "Show the recipient and exact message to the user. "
            "Ask for explicit confirmation before calling "
            "telegram_confirm_and_send."
        ),
    }


async def confirm_telegram_message(confirmation_id: str):
    """
    Send a previously prepared Telegram message
    after the user confirms it in the AI conversation.
    """

    request = pending_message_requests.get(confirmation_id)

    if request is None:
        raise ValueError("Invalid or already used confirmation ID.")

    if request["status"] != "pending":
        raise ValueError("This confirmation request is no longer pending.")

    if datetime.now(timezone.utc) > request["expires_at"]:
        request["status"] = "expired"
        raise ValueError("Confirmation request has expired.")

    # Prevent the same request from being used twice
    request["status"] = "sending"

    try:
        result = await send_telegram_message(
            recipient_id=request["recipient_id"],
            message=request["message"],
        )

        request["status"] = "sent"

        return {
            "status": "sent",
            "recipient_name": request["recipient_name"],
            "message": request["message"],
            "message_id": result["message_id"],
        }

    except Exception:
        request["status"] = "failed"
        raise
