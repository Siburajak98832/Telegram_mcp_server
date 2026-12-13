
import asyncio
import hashlib
import re
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession

from telegram_mcp.storage.repository import (
    save_telegram_session,
    load_telegram_session,
    delete_telegram_account,
)
from telethon.errors import SessionPasswordNeededError

from telegram_mcp.config import settings


class TelegramSessionManager:
    def __init__(self):
        settings.validate()

        self.session_dir = settings.SESSION_DIR
        self.clients = {}
        self.pending_logins = {}
        self.account_locks = {}

    def account_id_for_user(self, user_subject: str) -> str:
        """
        Generate a safe internal account ID from an authenticated
        WorkOS user identity.
        """

        if not user_subject or not isinstance(user_subject, str):
            raise ValueError("Invalid authenticated user identity.")

        digest = hashlib.sha256(
            user_subject.encode("utf-8")
        ).hexdigest()

        return f"user_{digest}"

    def _get_account_lock(self, account_id: str):
        """Get a lock dedicated to one Telegram account."""

        if not re.fullmatch(r"[a-zA-Z0-9_-]+", account_id):
            raise ValueError("Invalid account ID.")

        if account_id not in self.account_locks:
            self.account_locks[account_id] = asyncio.Lock()

        return self.account_locks[account_id]

    def _get_session_path(self, account_id: str) -> Path:
        """Create a safe, account-specific session path."""

        if not re.fullmatch(r"[a-zA-Z0-9_-]+", account_id):
            raise ValueError("Invalid account ID.")

        return self.session_dir / account_id



    async def request_login_code(self, account_id: str, phone: str):
        """Request a Telegram login code."""

        await self.connect(account_id)

        lock = self._get_account_lock(account_id)

        async with lock:
            client = self.clients[account_id]

            if await client.is_user_authorized():
                return {"status": "already_authorized"}

            sent_code = await client.send_code_request(phone)

            self.pending_logins[account_id] = {
                "phone": phone,
                "phone_code_hash": sent_code.phone_code_hash,
            }

            return {"status": "code_sent"}


    async def connect(self, account_id: str = "default"):
        lock = self._get_account_lock(account_id)

        async with lock:
            if account_id not in self.clients:

                if account_id == "default":
                    # Preserve existing local STDIO SQLite session.
                    session = str(self._get_session_path(account_id))

                else:
                    # Load the encrypted StringSession from PostgreSQL.
                    session_string = await asyncio.to_thread(
                        load_telegram_session,
                        account_id,
                    )

                    session = StringSession(session_string or "")

                self.clients[account_id] = TelegramClient(
                    session,
                    settings.API_ID,
                    settings.API_HASH,
                )

            client = self.clients[account_id]

            if not client.is_connected():
                await client.connect()

            return await client.is_user_authorized()




    async def _save_remote_session(self, account_id: str):
        # Local STDIO sessions remain stored in SQLite.
        if account_id == "default":
            return

        client = self.clients.get(account_id)

        if client is None or not await client.is_user_authorized():
            return

        session_string = client.session.save()

        me = await client.get_me()

        await asyncio.to_thread(
            save_telegram_session,
            account_key=account_id,
            session_string=session_string,
            telegram_user_id=me.id,
            telegram_username=me.username,
        )


    async def complete_login(
            self,
            account_id: str,
            code: str,
            password: str | None = None,
        ):
            """Complete login using OTP and optional 2FA password."""

            lock = self._get_account_lock(account_id)

            async with lock:
                if account_id not in self.pending_logins:
                    raise ValueError(
                        "No pending login found. Request a login code first."
                    )

                login = self.pending_logins[account_id]
                client = self.clients.get(account_id)

                if client is None:
                    raise ValueError("Telegram client not found.")

                try:
                    if password:
                        await client.sign_in(password=password)
                    else:
                        await client.sign_in(
                            phone=login["phone"],
                            code=code,
                            phone_code_hash=login["phone_code_hash"],
                        )

                except SessionPasswordNeededError:
                    return {"status": "password_required"}

                self.pending_logins.pop(account_id, None)
                await self._save_remote_session(account_id)
                return {"status": "authorized"}




    async def get_client(self, account_id: str = "default"):
        """Return a connected, authorized Telegram client."""

        authorized = await self.connect(account_id)

        if not authorized:
            raise PermissionError(
                "Telegram account is not authorized. "
                "Complete Telegram login first."
            )

        return self.clients[account_id]

    async def disconnect(self, account_id: str = "default"):
        """Disconnect one account."""

        lock = self._get_account_lock(account_id)

        async with lock:
            client = self.clients.get(account_id)

            if client and client.is_connected():
                await self._save_remote_session(account_id)
                await client.disconnect()

            self.clients.pop(account_id, None)
            self.pending_logins.pop(account_id, None)


    async def delete_connection(self, account_id: str):
        """Permanently disconnect Telegram and delete the saved session."""

        if account_id == "default":
            raise ValueError("Cannot delete the local default session.")

        lock = self._get_account_lock(account_id)

        async with lock:
            # Delete the saved Telegram session from Supabase.
            deleted = await asyncio.to_thread(
                delete_telegram_account,
                account_id,
            )

            # Disconnect the active Telegram client without saving its session.
            client = self.clients.get(account_id)

            if client:
                if client.is_connected():
                    await client.disconnect()

                self.clients.pop(account_id, None)

            # Clear pending login information.
            self.pending_logins.pop(account_id, None)

            if not deleted:
                return {
                    "status": "not_found",
                    "message": "No saved Telegram session was found for this account."
                }

            return {
                "status": "disconnected",
                "message": "Telegram account disconnected and saved session deleted."
            }

    async def disconnect_all(self):
        """Disconnect all managed accounts."""

        for account_id in list(self.clients.keys()):
            await self.disconnect(account_id)
