
from functools import lru_cache

from supabase import Client, create_client

from telegram_mcp.config import settings


@lru_cache(maxsize=1)
def get_supabase_client() -> Client:
    """Create and reuse the Supabase client."""

    settings.validate_storage()

    return create_client(
        settings.SUPABASE_URL,
        settings.SUPABASE_KEY,
    )


def upload_file(
    storage_path: str,
    file_data: bytes,
    content_type: str,
):
    """Upload a file to the private Supabase Storage bucket."""

    if not storage_path:
        raise ValueError("Storage path cannot be empty.")

    if not file_data:
        raise ValueError("File cannot be empty.")

    if len(file_data) > 10 * 1024 * 1024:
        raise ValueError("File size cannot exceed 10 MB.")

    if not content_type:
        raise ValueError("Content type is required.")

    client = get_supabase_client()

    return client.storage.from_(
        settings.SUPABASE_BUCKET
    ).upload(
        path=storage_path,
        file=file_data,
        file_options={
            "content-type": content_type,
            "upsert": "false",
        },
    )


def download_file(storage_path: str) -> bytes:
    """Download a file from private Supabase Storage."""

    if not storage_path:
        raise ValueError("Storage path cannot be empty.")

    client = get_supabase_client()

    return client.storage.from_(
        settings.SUPABASE_BUCKET
    ).download(storage_path)


def delete_file(storage_path: str):
    """Delete a temporary file from Supabase Storage."""

    if not storage_path:
        raise ValueError("Storage path cannot be empty.")

    client = get_supabase_client()

    return client.storage.from_(
        settings.SUPABASE_BUCKET
    ).remove([storage_path])

def cleanup_expired_uploads():
    """Delete expired uploads from Supabase Storage and PostgreSQL."""

    from telegram_mcp.storage.repository import (
        get_expired_upload_records,
        delete_upload_record,
    )

    expired_uploads = get_expired_upload_records()

    results = {
        "deleted": 0,
        "failed": 0,
    }

    for upload in expired_uploads:
        account_key = upload["account_key"]
        upload_id = upload["id"]
        storage_path = upload["storage_path"]

        try:
            delete_file(storage_path)

            deleted = delete_upload_record(
                account_key,
                upload_id,
            )

            if deleted:
                results["deleted"] += 1
            else:
                results["failed"] += 1

        except Exception:
            results["failed"] += 1

    return results
