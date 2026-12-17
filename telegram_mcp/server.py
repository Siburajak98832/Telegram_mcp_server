import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from contextlib import asynccontextmanager
    
import os

from fastmcp import FastMCP
from fastmcp.server.auth.providers.workos import AuthKitProvider
from starlette.middleware import Middleware
from telegram_mcp.middleware import UploadSizeLimitMiddleware

import asyncio
import uuid
import io
import zipfile
from datetime import datetime, timedelta, timezone
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from telegram_mcp.tools.telegram_tools import session_manager

from telegram_mcp.storage.repository import save_upload_record
from telegram_mcp.storage.supabase_storage import (
    upload_file,
    delete_file,
    cleanup_expired_uploads,
)

from telegram_mcp.tools.telegram_tools import (
    session_manager,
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
    telegram_prepare_file as prepare_file_tool,
    telegram_confirm_and_send_file as confirm_send_file_tool,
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



@asynccontextmanager
async def server_lifespan(server):
    """Run periodic cleanup of expired Telegram uploads."""

    async def cleanup_loop():
        while True:
            try:
                result = await asyncio.to_thread(
                    cleanup_expired_uploads
                )
                print(f"Upload cleanup completed: {result}")

            except Exception as exc:
                print(f"Upload cleanup failed: {exc}")

            await asyncio.sleep(3600)

    cleanup_task = asyncio.create_task(cleanup_loop())

    try:
        yield {}
    finally:
        cleanup_task.cancel()

        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass


mcp = FastMCP(
    name="Telegram MCP Server",
    auth=auth_provider,
    lifespan=server_lifespan,
)



MAX_UPLOAD_SIZE = 10 * 1024 * 1024
MAX_MULTIPART_REQUEST_SIZE = MAX_UPLOAD_SIZE + (256 * 1024)

ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/bmp",
    "image/tiff",
    "application/pdf",
    "text/plain",
    "text/csv",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/zip",
    "application/json",
}

@mcp.custom_route(
    "/telegram/upload",
    methods=["POST"],
    name="telegram_file_upload",
)
def validate_file_content(filename: str, content_type: str, data: bytes) -> bool:
    """Validate uploaded file content against its declared file type."""

    extension = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    signatures = {
        "jpg": (content_type == "image/jpeg" and data.startswith(b"\xff\xd8\xff")),
        "jpeg": (content_type == "image/jpeg" and data.startswith(b"\xff\xd8\xff")),
        "png": (content_type == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n")),
        "gif": (content_type == "image/gif" and data.startswith((b"GIF87a", b"GIF89a"))),
        "webp": (
            content_type == "image/webp"
            and len(data) >= 12
            and data.startswith(b"RIFF")
            and data[8:12] == b"WEBP"
        ),
        "bmp": (content_type == "image/bmp" and data.startswith(b"BM")),
        "tif": (
            content_type == "image/tiff"
            and data.startswith((b"II*\x00", b"MM\x00*"))
        ),
        "tiff": (
            content_type == "image/tiff"
            and data.startswith((b"II*\x00", b"MM\x00*"))
        ),
        "pdf": (content_type == "application/pdf" and data.startswith(b"%PDF-")),
    }

    if extension in signatures:
        return signatures[extension]

    # ZIP-based formats: DOCX, XLSX, PPTX and ZIP.
    if extension in {"docx", "xlsx", "pptx", "zip"}:
        if content_type not in {
            "application/zip",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }:
            return False

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())

                if extension == "zip":
                    return True

                if "[Content_Types].xml" not in names:
                    return False

                required = {
                    "docx": "word/document.xml",
                    "xlsx": "xl/workbook.xml",
                    "pptx": "ppt/presentation.xml",
                }

                return required[extension] in names
        except (zipfile.BadZipFile, OSError):
            return False

    # Legacy Microsoft Office files use the OLE compound-file signature.
    if extension in {"doc", "xls", "ppt"}:
        return (
            data.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
            and content_type in {
                "application/msword",
                "application/vnd.ms-excel",
                "application/vnd.ms-powerpoint",
            }
        )

    # Text, CSV and JSON.
    if extension in {"txt", "csv", "json"}:
        try:
            text_data = data.decode("utf-8-sig")

            if extension == "json":
                import json
                json.loads(text_data)

            return content_type in {
                "text/plain",
                "text/csv",
                "application/json",
            }
        except (UnicodeDecodeError, ValueError):
            return False

    return False





async def telegram_file_upload(request: Request) -> Response:
    """Upload a validated file to private Supabase Storage."""

    if auth_provider is None:
        return JSONResponse(
            {"error": "HTTP authentication is not configured."},
            status_code=503,
        )

    # 1. Verify Bearer token.
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")

    if scheme.lower() != "bearer" or not token.strip():
        return JSONResponse(
            {"error": "A valid Bearer token is required."},
            status_code=401,
        )

    try:
        access_token = await auth_provider.verify_token(token.strip())
    except Exception:
        return JSONResponse(
            {"error": "Authentication failed."},
            status_code=401,
        )

    if access_token is None or not access_token.subject:
        return JSONResponse(
            {"error": "Invalid or expired access token."},
            status_code=401,
        )

    # 2. Derive account ID from authenticated identity.
    account_id = session_manager.account_id_for_user(
        access_token.subject
    )

    # 3. Parse multipart form.
    try:
        form = await request.form()
    except Exception:
        return JSONResponse(
            {"error": "Invalid multipart upload."},
            status_code=400,
        )

    storage_path = None

    try:
        uploaded = form.get("file")

        if uploaded is None or not hasattr(uploaded, "read"):
            return JSONResponse(
                {"error": "Missing file. Use the form field 'file'."},
                status_code=400,
            )

        # 4. Validate filename.
        filename = (
            getattr(uploaded, "filename", None) or ""
        ).replace("\\", "/")

        filename = filename.split("/")[-1].strip()

        content_type = getattr(uploaded, "content_type", None)

        if (
            not filename
            or filename in {".", ".."}
            or len(filename) > 255
            or "\x00" in filename
        ):
            return JSONResponse(
                {"error": "Invalid filename."},
                status_code=400,
            )

        # 5. Validate declared MIME type.
        if not content_type or content_type not in ALLOWED_MIME_TYPES:
            return JSONResponse(
                {"error": "This file type is not supported."},
                status_code=415,
            )

        # 6. Read maximum 10 MB + 1 byte.
        try:
            file_data = await uploaded.read(MAX_UPLOAD_SIZE + 1)
        except Exception:
            return JSONResponse(
                {"error": "Unable to read uploaded file."},
                status_code=400,
            )

        if not file_data:
            return JSONResponse(
                {"error": "The uploaded file is empty."},
                status_code=400,
            )

        if len(file_data) > MAX_UPLOAD_SIZE:
            return JSONResponse(
                {"error": "File size cannot exceed 10 MB."},
                status_code=413,
            )

        # 7. Verify actual file content.
        if not validate_file_content(filename, content_type, file_data):
            return JSONResponse(
                {
                    "error": (
                        "The file content does not match "
                        "its declared file type."
                    )
                },
                status_code=415,
            )

        # 8. Create account-specific storage path.
        upload_id = str(uuid.uuid4())
        storage_path = f"{account_id}/{upload_id}/{filename}"

        # 9. Upload to private Supabase Storage.
        await asyncio.to_thread(
            upload_file,
            storage_path,
            file_data,
            content_type,
        )

        # 10. Save metadata in PostgreSQL.
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)

        record = await asyncio.to_thread(
            save_upload_record,
            account_id,
            filename,
            content_type,
            len(file_data),
            storage_path,
            expires_at,
        )

        return JSONResponse(
            {
                "success": True,
                "upload_id": str(record["id"]),
                "filename": record["filename"],
                "mime_type": record["mime_type"],
                "file_size": record["file_size"],
                "status": record["status"],
                "expires_at": record["expires_at"].isoformat(),
                "message": "File uploaded successfully.",
            },
            status_code=201,
        )

    except Exception:
        # Remove the Storage object if processing or metadata saving fails.
        if storage_path:
            try:
                await asyncio.to_thread(delete_file, storage_path)
            except Exception:
                pass

        return JSONResponse(
            {"error": "File upload failed. Please try again."},
            status_code=500,
        )

    finally:
        # Close multipart upload resources.
        try:
            await form.close()
        except Exception:
            pass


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
# Telegram file sending tools
# --------------------------------------------------

@mcp.tool()
async def telegram_prepare_file(
    upload_id: str,
    recipient_id: int,
    caption: str = "",
):
    """Prepare an uploaded file for sending to a saved Telegram contact."""
    return await prepare_file_tool(
        upload_id,
        recipient_id,
        caption,
    )


@mcp.tool()
async def telegram_confirm_and_send_file(
    confirmation_id: str,
):
    """Send a prepared file after explicit user confirmation."""
    return await confirm_send_file_tool(confirmation_id)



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
        middleware=[
            Middleware(
                UploadSizeLimitMiddleware,
                max_body_size=MAX_UPLOAD_SIZE + (256 * 1024),
            )
        ],
    )

    else:
        print("Starting Telegram MCP Server in local STDIO mode...")

        mcp.run(transport="stdio")
