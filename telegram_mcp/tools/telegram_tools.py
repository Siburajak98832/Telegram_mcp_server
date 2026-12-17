
import os
import secrets
import asyncio
# import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
from fastmcp.utilities.types import File, Image
import base64
from io import BytesIO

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
# from telegram_mcp.storage.repository import reserve_upload_record
from mcp.types import ImageContent, EmbeddedResource, BlobResourceContents
from telegram_mcp.storage.repository import (
    get_upload_record,
    update_upload_status,
    reserve_upload_record,
)
from telegram_mcp.storage.supabase_storage import download_file

from telethon.tl.functions.contacts import GetContactsRequest

from telegram_mcp.core.session_manager import TelegramSessionManager


# Shared manager, with separate clients for separate account IDs.
session_manager = TelegramSessionManager()

# Text message confirmations
pending_message_requests = {}
pending_confirmation_locks = {}

# File sending confirmations
pending_file_requests = {}
pending_file_confirmation_locks = {}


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

def get_file_confirmation_lock(account_id, confirmation_id):
    """Get a lock for one user's file confirmation request."""

    key = (account_id, confirmation_id)

    if key not in pending_file_confirmation_locks:
        pending_file_confirmation_locks[key] = asyncio.Lock()

    return pending_file_confirmation_locks[key]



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




async def telegram_prepare_file(
    upload_id: str,
    recipient_id: int,
    caption: str = "",
):
    """Prepare an uploaded file for sending to a saved Telegram contact."""

    if recipient_id <= 0:
        return {"error": "Invalid Telegram recipient ID."}

    if len(caption) > 1024:
        return {"error": "Caption cannot exceed 1024 characters."}

    account_id = get_current_account_id()

    # Retrieve an upload belonging to this account.
    try:
        upload = await asyncio.to_thread(
            get_upload_record,
            account_id,
            upload_id,
        )
    except ValueError as exc:
        return {"error": str(exc)}

    if upload is None:
        return {"error": "Upload not found."}

    if upload["status"] != "uploaded":
        return {
            "error": (
                f"Upload cannot be used. "
                f"Current status: {upload['status']}."
            )
        }

    # Check upload expiry.
    now = datetime.now(timezone.utc)
    expires_at = upload["expires_at"]

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if now >= expires_at:
        await asyncio.to_thread(
            update_upload_status,
            account_id,
            upload_id,
            "expired",
        )
        return {
            "error": "Upload has expired. Please upload the file again."
        }

    # Verify the recipient is a saved Telegram contact.
    client = await session_manager.get_client(account_id)

    result = await client(GetContactsRequest(hash=0))

    contact_ids = {
        contact.user_id for contact in result.contacts
    }

    if recipient_id not in contact_ids:
        return {
            "error": "Recipient is not a saved Telegram contact."
        }

    contact = next(
        (
            user for user in result.users
            if user.id == recipient_id
        ),
        None,
    )

    if contact is None:
        return {"error": "Could not resolve recipient."}

    recipient_name = " ".join(
        part for part in [
            contact.first_name,
            contact.last_name,
        ]
        if part
    ) or contact.username or str(recipient_id)

    # Reserve the upload by changing its status.
    try:
        reserved = await asyncio.to_thread(
            reserve_upload_record,
            account_id,
            upload_id,
        )
    except ValueError as exc:
        return {"error": str(exc)}

    if not reserved:
        return {
            "error": (
                "This upload has already been reserved, expired, "
                "or is no longer available."
            )
        }

    # Create confirmation request.
    confirmation_id = secrets.token_urlsafe(16)
    confirmation_expires_at = (
        datetime.now(timezone.utc) + timedelta(minutes=5)
    )

    pending_file_requests[(account_id, confirmation_id)] = {
        "upload_id": upload_id,
        "recipient_id": recipient_id,
        "recipient_name": recipient_name,
        "filename": upload["filename"],
        "caption": caption,
        "storage_path": upload["storage_path"],
        "expires_at": confirmation_expires_at,
        "status": "pending",
    }

    return {
        "status": "awaiting_confirmation",
        "confirmation_id": confirmation_id,
        "recipient": recipient_name,
        "recipient_id": recipient_id,
        "filename": upload["filename"],
        "file_size": upload["file_size"],
        "caption": caption,
        "expires_at": confirmation_expires_at.isoformat(),
        "expires_in_seconds": 300,
        "instruction": (
            "Show the recipient, filename and caption to the user. "
            "Ask for explicit confirmation before calling "
            "telegram_confirm_and_send_file."
        ),
    }



async def telegram_confirm_and_send_file(confirmation_id: str):
    """Send a prepared Telegram file after explicit confirmation."""

    account_id = get_current_account_id()
    key = (account_id, confirmation_id)

    lock = get_file_confirmation_lock(account_id, confirmation_id)

    async with lock:
        request = pending_file_requests.get(key)

        if request is None:
            return {
                "error": "Confirmation request not found or already processed."
            }

        if request["status"] != "pending":
            return {
                "error": "This confirmation request has already been processed."
            }

        now = datetime.now(timezone.utc)

        if now >= request["expires_at"]:
            request["status"] = "expired"

            await asyncio.to_thread(
                update_upload_status,
                account_id,
                request["upload_id"],
                "expired",
            )

            return {
                "error": "Confirmation expired. Please prepare the file again."
            }

        # Verify that the original upload is still valid.
        upload = await asyncio.to_thread(
            get_upload_record,
            account_id,
            request["upload_id"],
        )

        if upload is None:
            request["status"] = "failed"
            return {
                "error": "Uploaded file record no longer exists."
            }

        if upload["status"] != "pending":
            request["status"] = "failed"
            return {
                "error": "This uploaded file is no longer available."
            }

        upload_expires_at = upload["expires_at"]

        if upload_expires_at.tzinfo is None:
            upload_expires_at = upload_expires_at.replace(
                tzinfo=timezone.utc
            )

        if now >= upload_expires_at:
            request["status"] = "expired"

            await asyncio.to_thread(
                update_upload_status,
                account_id,
                request["upload_id"],
                "expired",
            )

            return {
                "error": "Uploaded file has expired. Please upload it again."
            }

        # Mark request as sending before contacting Telegram.
        request["status"] = "sending"

        await asyncio.to_thread(
            update_upload_status,
            account_id,
            request["upload_id"],
            "sending",
        )

        try:
            # Download the file from private Supabase Storage.
            file_data = await asyncio.to_thread(
                download_file,
                request["storage_path"],
            )

            if not file_data:
                raise ValueError("Downloaded file is empty.")

        except Exception as exc:
            # Telegram has not been contacted yet.
            request["status"] = "failed"

            await asyncio.to_thread(
                update_upload_status,
                account_id,
                request["upload_id"],
                "failed",
            )

            return {
                "status": "failed",
                "error": f"Could not retrieve uploaded file: {exc}",
            }

        # Prepare the file for Telethon.
        file_obj = BytesIO(file_data)
        file_obj.name = request["filename"]

        try:
            client = await session_manager.get_client(account_id)

            await client.send_file(
                entity=request["recipient_id"],
                file=file_obj,
                caption=request["caption"] or None,
            )

        except Exception as exc:
            # Telegram may or may not have accepted the file.
            request["status"] = "unknown"

            await asyncio.to_thread(
                update_upload_status,
                account_id,
                request["upload_id"],
                "unknown",
            )

            return {
                "status": "unknown",
                "filename": request["filename"],
                "recipient": request["recipient_name"],
                "message": (
                    "The sending outcome is uncertain. "
                    "Check the Telegram conversation manually. "
                    "Do not retry this upload automatically."
                ),
                "error": str(exc),
            }

        # Telegram confirmed successful sending.
        request["status"] = "sent"

        await asyncio.to_thread(
            update_upload_status,
            account_id,
            request["upload_id"],
            "sent",
        )

        return {
            "status": "sent",
            "filename": request["filename"],
            "recipient": request["recipient_name"],
            "message": "File successfully sent through Telegram.",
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



async def telegram_search_files(
    channel_id: int = None,
    contact: str = None,
    saved_messages: bool = False,
    file_type: str = "all",
    date_from: str = None,
    date_to: str = None,
    limit: int = 50,
):
    """Search documents and images in a Telegram channel, private chat, or Saved Messages."""

    target_count = sum([
        channel_id is not None,
        contact is not None,
        saved_messages,
    ])

    if target_count != 1:
        raise ValueError(
            "Provide exactly one target: channel_id, contact, or saved_messages=True."
        )

    if contact is not None and not contact.strip():
        raise ValueError("Contact cannot be empty.")

    if file_type not in ("all", "document", "image"):
        raise ValueError("file_type must be all, document, or image.")

    if not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100.")

    # Parse date filters. Date-only date_to values include the entire day.
    start_date = None
    end_date = None
    end_date_exclusive = None

    def parse_date(value, is_end=False):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            raise ValueError(
                "Dates must use ISO format, such as YYYY-MM-DD or "
                "YYYY-MM-DDTHH:MM:SS+00:00."
            )

        if len(value) == 10:
            parsed = parsed.replace(tzinfo=timezone.utc)

            if is_end:
                parsed += timedelta(days=1)
        elif parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        else:
            parsed = parsed.astimezone(timezone.utc)

        return parsed

    if date_from:
        start_date = parse_date(date_from)

    if date_to:
        parsed_end = parse_date(date_to, is_end=True)

        if len(date_to) == 10:
            end_date_exclusive = parsed_end
        else:
            end_date = parsed_end

    if start_date and end_date_exclusive and start_date >= end_date_exclusive:
        raise ValueError("date_from cannot be later than date_to.")

    if start_date and end_date and start_date > end_date:
        raise ValueError("date_from cannot be later than date_to.")

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    if saved_messages:
        entity = "me"

    elif channel_id is not None:
        entity = await client.get_entity(channel_id)

        if not isinstance(entity, Channel) or not entity.broadcast:
            raise ValueError("The supplied ID is not a broadcast channel.")

    else:
        entity = await client.get_entity(contact)

    results = []

    # Searches the latest 500 messages in the selected chat.
    async for message in client.iter_messages(entity, limit=500):

        if not message.media:
            continue

        message_date = message.date

        if start_date and message_date < start_date:
            continue

        if end_date_exclusive and message_date >= end_date_exclusive:
            continue

        if end_date and message_date > end_date:
            continue

        media_type = get_media_type(message)

        if media_type not in ("photo", "document"):
            continue

        document = getattr(message, "document", None)
        mime_type = document.mime_type if document else None

        is_image = (
            media_type == "photo"
            or (mime_type and mime_type.startswith("image/"))
        )

        if file_type == "image" and not is_image:
            continue

        if file_type == "document" and is_image:
            continue

        filename = (
            message.file.name
            if message.file and message.file.name
            else f"telegram_photo_{message.id}.jpg"
            if media_type == "photo"
            else f"telegram_file_{message.id}"
        )

        results.append({
            "message_id": message.id,
            "chat_id": message.chat_id,
            "chat_title": (
                "Saved Messages"
                if saved_messages
                else getattr(entity, "title", None)
                or getattr(entity, "first_name", None)
                or str(entity.id)
            ),
            "filename": filename,
            "file_type": "image" if is_image else "document",
            "mime_type": mime_type,
            "size_bytes": message.file.size if message.file else None,
            "date": message_date.isoformat() if message_date else None,
        })

        if len(results) >= limit:
            break

    return results



async def telegram_get_file(
    message_id: int,
    channel_id: int = None,
    contact: str = None,
    saved_messages: bool = False,
):
    """
    Retrieve an original Telegram document or image.

    Supported locations:
    - Broadcast channels using channel_id.
    - Private chats or contacts using contact.
    - Telegram Saved Messages using saved_messages=True.

    Returns:
    - FastMCP Image for images.
    - FastMCP File for documents.
    """

    # Validate that exactly one target is provided.
    target_count = sum([
        channel_id is not None,
        contact is not None,
        saved_messages,
    ])

    if target_count != 1:
        raise ValueError(
            "Provide exactly one target: channel_id, contact, "
            "or saved_messages=True."
        )

    if message_id <= 0:
        raise ValueError("message_id must be a positive integer.")

    if contact is not None and (
        not isinstance(contact, str) or not contact.strip()
    ):
        raise ValueError("Contact cannot be empty.")

    if channel_id is not None and channel_id <= 0:
        raise ValueError("Channel ID must be positive.")

    # Get authenticated Telegram client.
    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    # Resolve the target chat.
    if saved_messages:
        entity = "me"

    elif channel_id is not None:
        entity = await client.get_entity(channel_id)

        if not isinstance(entity, Channel) or not entity.broadcast:
            raise ValueError(
                "The supplied ID is not a broadcast channel."
            )

    else:
        entity = await client.get_entity(contact)

    # Retrieve the requested message.
    message = await client.get_messages(
        entity,
        ids=message_id,
    )

    if not message:
        raise ValueError(
            "Message not found in the specified chat. "
            "Check the message ID and target."
        )

    # Check supported media.
    media_type = get_media_type(message)

    if media_type not in ("photo", "document"):
        raise ValueError(
            "This message does not contain a supported file or image."
        )

    mime_type = message.file.mime_type if message.file else None

    is_image = (
        media_type == "photo"
        or (
            mime_type is not None
            and mime_type.startswith("image/")
        )
    )

    # Determine filename.
    if message.file and message.file.name:
        filename = message.file.name
    elif is_image:
        filename = f"telegram_photo_{message.id}.jpg"
    else:
        filename = f"telegram_file_{message.id}"

    # Ensure filename has an extension.
    extension = Path(filename).suffix.lstrip(".").lower()

    if not extension:
        if is_image:
            extension = {
                "image/jpeg": "jpg",
                "image/png": "png",
                "image/gif": "gif",
                "image/webp": "webp",
                "image/bmp": "bmp",
                "image/tiff": "tiff",
            }.get(mime_type, "jpg")
        elif mime_type and "/" in mime_type:
            extension = mime_type.split("/", 1)[1].lower()
        else:
            extension = "bin"

        filename = f"{filename}.{extension}"

    # Download original Telegram file bytes.
    file_data = await client.download_media(
        message,
        file=bytes,
    )

    if not file_data:
        raise ValueError(
            "Telegram could not download the requested file."
        )

    # Encode downloaded bytes for MCP content.
    encoded_data = base64.b64encode(file_data).decode("utf-8")

    # Return images as MCP ImageContent.
    if is_image:
        image_mime_type = (
            mime_type
            if mime_type and mime_type.startswith("image/")
            else f"image/{extension}"
        )

        if image_mime_type == "image/jpg":
            image_mime_type = "image/jpeg"

        return ImageContent(
            data=encoded_data,
            mimeType=image_mime_type,
        )

    # Return documents as embedded binary resources.
    file_mime_type = mime_type or "application/octet-stream"

    return EmbeddedResource(
        resource=BlobResourceContents(
            uri=f"telegram://file/{message.id}/{filename}",
            mimeType=file_mime_type,
            blob=encoded_data,
        )
    )


async def telegram_saved_messages(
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
    """
    Retrieve, search, and save messages and files in Telegram Saved Messages.

    Actions:
    - get: Retrieve recent saved messages.
    - search: Search saved messages by text.
    - save_text: Save new text.
    - save_file: Forward an existing file or upload a new Base64 file.
    """

    if action not in ("get", "search", "save_text", "save_file"):
        raise ValueError(
            "Action must be get, search, save_text, or save_file."
        )

    account_id = get_current_account_id()
    client = await session_manager.get_client(account_id)

    # Action 1: Retrieve recent Saved Messages.
    if action == "get":

        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

        messages = await client.get_messages("me", limit=limit)

        return [
            {
                "message_id": msg.id,
                "text": msg.message,
                "date": msg.date.isoformat() if msg.date else None,
                "media_type": get_media_type(msg),
                "filename": msg.file.name if msg.file else None,
            }
            for msg in messages
        ]

    # Action 2: Search Saved Messages.
    if action == "search":

        if not query or not query.strip():
            raise ValueError("Provide a search query.")

        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

        matches = []

        async for msg in client.iter_messages(
            "me",
            limit=500,
            search=query,
        ):
            matches.append({
                "message_id": msg.id,
                "text": msg.message,
                "date": msg.date.isoformat() if msg.date else None,
                "media_type": get_media_type(msg),
                "filename": msg.file.name if msg.file else None,
            })

            if len(matches) >= limit:
                break

        return matches

    # Action 3: Save new text.
    if action == "save_text":

        if not text or not text.strip():
            raise ValueError("Text cannot be empty.")

        sent = await client.send_message("me", text)

        return {
            "success": True,
            "message_id": sent.id,
            "message": "Text saved to Telegram Saved Messages.",
        }

    # Action 4: Save a file.
    if action == "save_file":

        forward_requested = (
            source_chat is not None
            or source_message_id is not None
        )

        upload_requested = (
            filename is not None
            or file_data_base64 is not None
        )

        if forward_requested and upload_requested:
            raise ValueError(
                "Choose either forwarding an existing file or uploading a new file."
            )

        # Validate forwarding parameters.
        if forward_requested:

            if not source_chat or source_message_id is None:
                raise ValueError(
                    "Both source_chat and source_message_id are required for forwarding."
                )

            if source_message_id <= 0:
                raise ValueError("source_message_id must be positive.")

            # Find the original message.
            source_message = await client.get_messages(
                source_chat,
                ids=source_message_id,
            )

            if not source_message:
                raise ValueError("Source message not found.")

            source_media_type = get_media_type(source_message)

            if source_media_type not in ("photo", "document"):
                raise ValueError(
                    "The source message must contain a document or image."
                )

            # Forward the original message to Saved Messages.
            forwarded = await client.forward_messages(
                "me",
                source_message_id,
                source_chat,
            )

            if not forwarded:
                raise ValueError("Telegram could not forward the file.")

            if isinstance(forwarded, (list, tuple)):
                forwarded = forwarded[0]
            if not forwarded:
                raise ValueError("Telegram did not return the forwarded message.")

            return {
                "success": True,
                "message_id": forwarded.id,
                "message": "File forwarded to Telegram Saved Messages.",
            }

        # Validate new file upload parameters.
        if upload_requested:

            if not filename or not filename.strip():
                raise ValueError("A valid filename is required.")

            if not file_data_base64 or not file_data_base64.strip():
                raise ValueError("Base64 file content is required.")

            # Check encoded size before decoding.
            if len(file_data_base64) > 14_000_000:
                raise ValueError(
                    "File is too large. Maximum upload size is 10 MB."
                )

            try:
                file_bytes = base64.b64decode(
                    file_data_base64,
                    validate=True,
                )
            except Exception:
                raise ValueError("Invalid Base64 file content.")

            # Check actual decoded file size.
            if len(file_bytes) > 10 * 1024 * 1024:
                raise ValueError(
                    "File exceeds the 10 MB upload limit."
                )

            if not file_bytes:
                raise ValueError("The uploaded file is empty.")

            # Create an in-memory file with its original filename.
            file_buffer = BytesIO(file_bytes)
            file_buffer.name = filename

            sent = await client.send_file(
                "me",
                file=file_buffer,
                mime_type=mime_type,
            )

            if not sent:
                raise ValueError("Telegram could not upload the file.")

            if isinstance(sent, (list, tuple)):
                if not sent:
                    raise ValueError("Telegram did not return the uploaded message.")
                sent = sent[0]

            if not sent:
                raise ValueError("Telegram did not return the uploaded message.")

            return {
                "success": True,
                "message_id": sent.id,
                "filename": filename,
                "message": "File uploaded to Telegram Saved Messages.",
            }

        raise ValueError(
            "For save_file, provide either source_chat and "
            "source_message_id, or filename and file_data_base64."
        )