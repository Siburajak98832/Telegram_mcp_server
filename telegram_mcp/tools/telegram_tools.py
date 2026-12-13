
import os
import secrets
import asyncio

from datetime import datetime, timedelta, timezone

from fastmcp.server.dependencies import get_access_token
from telethon.tl.types import (
    Channel,
    User,
    MessageMediaPhoto,
    MessageMediaDocument,
    MessageMediaGeo,
    MessageMediaContact,
    MessageMediaPoll,
    DocumentAttributeVideo,
    DocumentAttributeAudio,
    DocumentAttributeSticker,
    DocumentAttributeAnimated,
    DocumentAttributeFilename,
)
from telethon.tl.functions.contacts import GetContactsRequest

from telegram_mcp.core.session_manager import TelegramSessionManager


# Shared manager, with separate clients for separate account IDs.
session_manager = TelegramSessionManager()

# Pending confirmations are scoped by account ID and confirmation ID.
pending_message_requests = {}
pending_confirmation_locks = {}


def get_current_account_id():
    """
    Resolve the Telegram account from the authenticated WorkOS identity.

    Local STDIO mode uses the existing default account.
    Remote HTTP mode requires a verified access token.
    """

    access_token = get_access_token()

    if access_token is None:
        transport = os.getenv("MCP_TRANSPORT", "stdio").lower()

        if transport == "stdio":
            return "default"

        raise PermissionError(
            "Authentication is required to access Telegram."
        )

    if not access_token.subject:
        raise PermissionError(
            "The authenticated token does not contain a user identity."
        )

    return session_manager.account_id_for_user(
        access_token.subject
    )


def get_confirmation_lock(account_id, confirmation_id):
    """Get a lock for one user's confirmation request."""

    key = (account_id, confirmation_id)

    if key not in pending_confirmation_locks:
        pending_confirmation_locks[key] = asyncio.Lock()

    return pending_confirmation_locks[key]


async def get_telegram_me():
    """Get information about the current user's Telegram account."""

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    me = await client.get_me()

    return {
        "id": me.id,
        "first_name": me.first_name,
        "last_name": me.last_name,
        "username": me.username,
        "phone": me.phone,
    }


async def list_channels():
    """List broadcast channels joined by the Telegram account."""

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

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

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    entity = await client.get_entity(channel_id)

    if not isinstance(entity, Channel) or not entity.broadcast:
        raise ValueError(
            "The supplied ID does not belong to a broadcast channel."
        )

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

def get_media_type(message):
    """Identify the type of media attached to a Telegram message."""

    if not message.media:
        return None

    media = message.media

    if isinstance(media, MessageMediaPhoto):
        return "photo"

    if isinstance(media, MessageMediaDocument):
        document = media.document

        for attribute in document.attributes:
            if isinstance(attribute, DocumentAttributeVideo):
                return "video"

            if isinstance(attribute, DocumentAttributeAudio):
                return "audio"

            if isinstance(attribute, DocumentAttributeSticker):
                return "sticker"

            if isinstance(attribute, DocumentAttributeAnimated):
                return "animation"

            if isinstance(attribute, DocumentAttributeFilename):
                return "document"

        return "document"

    if isinstance(media, MessageMediaGeo):
        return "location"

    if isinstance(media, MessageMediaContact):
        return "contact"

    if isinstance(media, MessageMediaPoll):
        return "poll"

    return "other"




async def get_recent_messages():
    """
    Retrieve the latest message from every unread broadcast channel
    and every private conversation with a saved contact.
    """

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    # Get saved contact IDs.
    contacts_result = await client(GetContactsRequest(hash=0))

    contact_ids = {
        contact.user_id for contact in contacts_result.contacts
    }

    messages = []

    async for dialog in client.iter_dialogs():
        entity = dialog.entity
        message = dialog.message

        if message is None:
            continue

        # Case 1: Unread broadcast channels.
        if isinstance(entity, Channel) and entity.broadcast:
            if dialog.unread_count <= 0:
                continue

            messages.append({
                "type": "channel",
                "chat_id": entity.id,
                "chat_name": entity.title,
                "username": getattr(entity, "username", None),
                "message_id": message.id,
                "sender_id": message.sender_id,
                "outgoing": message.out,
                "text": message.message,
                "date": (
                    message.date.isoformat()
                    if message.date else None
                ),
                "unread_count": dialog.unread_count,
                "has_media": message.media is not None,
                "media_type": get_media_type(message)
            })

        # Case 2: Private conversations with saved contacts.
        elif isinstance(entity, User) and entity.id in contact_ids:
            contact_name = (
                f"{entity.first_name or ''} "
                f"{entity.last_name or ''}"
            ).strip()

            messages.append({
                "type": "private",
                "chat_id": entity.id,
                "chat_name": contact_name,
                "username": entity.username,
                "message_id": message.id,
                "sender_id": message.sender_id,
                "outgoing": message.out,
                "text": message.message,
                "date": (
                    message.date.isoformat()
                    if message.date else None
                ),
                "unread_count": dialog.unread_count,
                "has_media": message.media is not None,
            })

    messages.sort(
        key=lambda item: item["date"] or "",
        reverse=True,
    )

    return messages



async def list_contacts():
    """Retrieve saved contacts from the user's Telegram account."""

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    result = await client(GetContactsRequest(hash=0))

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
    """Search saved contacts by name, username, or phone number."""

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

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


async def send_telegram_message(
    account_id: str,
    recipient_id: int,
    message: str,
):
    """
    Internal sending function.

    The recipient must be a saved contact belonging to this account.
    """

    if recipient_id <= 0:
        raise ValueError("Invalid recipient ID.")

    if not message or not message.strip():
        raise ValueError("Message cannot be empty.")

    if len(message) > 4096:
        raise ValueError("Message cannot exceed 4096 characters.")

    client = await session_manager.get_client(account_id)

    result = await client(GetContactsRequest(hash=0))

    contact_ids = {
        contact.user_id for contact in result.contacts
    }

    if recipient_id not in contact_ids:
        raise ValueError(
            "Recipient is not present in your saved Telegram contacts."
        )

    recipient = next(
        (user for user in result.users if user.id == recipient_id),
        None,
    )

    if recipient is None:
        raise ValueError("Could not resolve the Telegram recipient.")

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
    message: str,
):
    """Prepare a Telegram message for confirmation without sending it."""

    if recipient_id <= 0:
        raise ValueError("Invalid recipient ID.")

    if not message or not message.strip():
        raise ValueError("Message cannot be empty.")

    if len(message) > 4096:
        raise ValueError("Message cannot exceed 4096 characters.")

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    result = await client(GetContactsRequest(hash=0))

    contact_ids = {
        contact.user_id for contact in result.contacts
    }

    if recipient_id not in contact_ids:
        raise ValueError("Recipient is not a saved contact.")

    recipient = next(
        (user for user in result.users if user.id == recipient_id),
        None,
    )

    if recipient is None:
        raise ValueError("Could not resolve recipient.")

    confirmation_id = secrets.token_urlsafe(16)

    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    key = (account_id, confirmation_id)

    pending_message_requests[key] = {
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
        "recipient_name": pending_message_requests[key]["recipient_name"],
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
    """Send a pending message after confirmation by its owner."""

    account_id = get_current_account_id()
    key = (account_id, confirmation_id)

    lock = get_confirmation_lock(account_id, confirmation_id)

    async with lock:
        request = pending_message_requests.get(key)

        if request is None:
            raise ValueError(
                "Invalid or already used confirmation ID."
            )

        if request["status"] != "pending":
            raise ValueError(
                "This confirmation request is no longer pending."
            )

        if datetime.now(timezone.utc) > request["expires_at"]:
            request["status"] = "expired"
            raise ValueError("Confirmation request has expired.")

        request["status"] = "sending"

        try:
            result = await send_telegram_message(
                account_id=account_id,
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



async def telegram_request_login_code(phone: str):
    """Request a Telegram verification code for the authenticated user."""

    if not phone or not phone.strip():
        raise ValueError("Phone number cannot be empty.")

    account_id = get_current_account_id()

    result = await session_manager.request_login_code(
        account_id=account_id,
        phone=phone.strip(),
    )

    return result


async def telegram_complete_login(
    code: str = "",
    password: str | None = None,
):
    """
    Complete Telegram login using the verification code
    or the optional Telegram two-step verification password.
    """

    if not code.strip() and not password:
        raise ValueError("Verification code or 2FA password is required.")

    account_id = get_current_account_id()

    result = await session_manager.complete_login(
        account_id=account_id,
        code=code.strip(),
        password=password,
    )

    return result


async def telegram_login_status():
    """Check Telegram authorization for the authenticated user."""

    account_id = get_current_account_id()

    authorized = await session_manager.connect(account_id)

    if not authorized:
        return {
            "status": "not_authorized",
            "message": "Connect your Telegram account using the login tools.",
        }

    client = await session_manager.get_client(account_id)
    me = await client.get_me()

    return {
        "status": "connected",
        "telegram_user": me.username or me.first_name,
    }


async def telegram_disconnect():
    """Permanently disconnect the authenticated user's Telegram account."""

    account_id = get_current_account_id()

    result = await session_manager.delete_connection(account_id)

    # Clear pending message confirmations belonging to this user.
    for key in list(pending_message_requests.keys()):
        if key[0] == account_id:
            pending_message_requests.pop(key, None)

    return result






async def get_recent_chats(contact: str, limit: int = 10):
    """
    Retrieve the latest 5 or 10 messages from a private conversation.
    The contact can be searched using their name, username, or Telegram user ID.
    """

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    if limit not in (5, 10):
        return {"error": "Limit must be either 5 or 10."}

    if not contact or not contact.strip():
        return {"error": "Please provide a contact name or Telegram user ID."}

    # Retrieve saved Telegram contacts.
    contacts_result = await client(GetContactsRequest(hash=0))
    users = contacts_result.users

    search = contact.strip()

    # Find contact by Telegram user ID.
    if search.isdigit():
        matches = [
            user for user in users
            if str(user.id) == search
        ]
    else:
        # Find contact by name or username.
        matches = []

        for user in users:
            full_name = (
                f"{user.first_name or ''} "
                f"{user.last_name or ''}"
            ).strip()

            username = user.username or ""

            if (
                search.lower() == full_name.lower()
                or search.lower() == username.lower()
            ):
                matches.append(user)

        # If no exact match, try partial matching.
        if not matches:
            for user in users:
                full_name = (
                    f"{user.first_name or ''} "
                    f"{user.last_name or ''}"
                ).strip()

                username = user.username or ""

                if (
                    search.lower() in full_name.lower()
                    or search.lower() in username.lower()
                ):
                    matches.append(user)

    if not matches:
        return {"error": f"No saved contact found matching '{search}'."}

    if len(matches) > 1:
        return {
            "error": "Multiple contacts matched. Please use a more specific name or user ID.",
            "matches": [
                {
                    "name": (
                        f"{user.first_name or ''} "
                        f"{user.last_name or ''}"
                    ).strip(),
                    "username": user.username,
                    "user_id": user.id,
                }
                for user in matches
            ],
        }

    user = matches[0]

    contact_name = (
        f"{user.first_name or ''} "
        f"{user.last_name or ''}"
    ).strip()

    messages = []

    async for message in client.iter_messages(user, limit=limit):
        messages.append({
            "message_id": message.id,
            "chat_id": user.id,
            "chat_name": contact_name,
            "sender": "You" if message.out else contact_name,
            "sender_id": message.sender_id,
            "outgoing": message.out,
            "text": message.message,
            "date": (
                message.date.isoformat()
                if message.date else None
            ),
            "has_media": message.media is not None,
            "media_type": get_media_type(message)
        })

    return {
        "contact": contact_name,
        "username": user.username,
        "user_id": user.id,
        "messages_count": len(messages),
        "messages": messages,
    }
