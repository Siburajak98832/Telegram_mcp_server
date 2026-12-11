
import re
from pathlib import Path

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from telegram_mcp.config import settings


class TelegramSessionManager:
    def __init__(self):
        settings.validate()

        self.session_dir = settings.SESSION_DIR
        self.clients = {}
        self.pending_logins = {}

    def _get_session_path(self, account_id: str) -> Path:
        """Create a safe, account-specific session path."""

        if not re.fullmatch(r"[a-zA-Z0-9_-]+", account_id):
            raise ValueError("Invalid account ID.")

        return self.session_dir / account_id

    async def connect(self, account_id: str = "default"):
        """Connect using an existing Telegram session, if available."""

        if account_id not in self.clients:
            session_path = self._get_session_path(account_id)

            self.clients[account_id] = TelegramClient(
                str(session_path),
                settings.API_ID,
                settings.API_HASH,
            )

        client = self.clients[account_id]

        if not client.is_connected():
            await client.connect()

        return await client.is_user_authorized()

    async def request_login_code(self, account_id: str, phone: str):
        """Request a Telegram login code."""

        await self.connect(account_id)

        client = self.clients[account_id]

        if await client.is_user_authorized():
            return {"status": "already_authorized"}

        sent_code = await client.send_code_request(phone)

        self.pending_logins[account_id] = {
            "phone": phone,
            "phone_code_hash": sent_code.phone_code_hash,
        }

        return {"status": "code_sent"}

    async def complete_login(
        self,
        account_id: str,
        code: str,
        password: str | None = None,
    ):
        """Complete login using the OTP and optional 2FA password."""

        if account_id not in self.pending_logins:
            raise ValueError("No pending login found. Request a login code first.")

        login = self.pending_logins[account_id]
        client = self.clients[account_id]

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

        return {"status": "authorized"}

    async def get_client(self, account_id: str = "default"):
        """Return a connected, authorized Telegram client."""

        if account_id not in self.clients:
            authorized = await self.connect(account_id)
        else:
            client = self.clients[account_id]

            if not client.is_connected():
                await client.connect()

            authorized = await client.is_user_authorized()

        if not authorized:
            raise PermissionError(
                f"Telegram account '{account_id}' is not authorized."
            )

        return self.clients[account_id]

    async def disconnect(self, account_id: str = "default"):
        """Disconnect one account."""

        client = self.clients.get(account_id)

        if client and client.is_connected():
            await client.disconnect()

        self.clients.pop(account_id, None)
        self.pending_logins.pop(account_id, None)

    async def disconnect_all(self):
        """Disconnect all managed accounts."""

        for account_id in list(self.clients.keys()):
            await self.disconnect(account_id)
