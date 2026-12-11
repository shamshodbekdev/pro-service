"""Payment receipt files on disk (``RECEIPT_DIR``, never public), type-checked by content.

Only JPEG, PNG, WebP images and PDF documents are accepted; the type comes from the
file's first bytes, never from the name or the client's claimed MIME type. Files are
written with mode 0600 under the service user and served to admins only.
"""

from __future__ import annotations

import asyncio
import os
import secrets
from pathlib import Path

from pro_service.core.exceptions import NotFoundError, ValidationError

EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}


def sniff(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return None


class ReceiptStore:
    """Payment receipts on disk. Never inside ``MEDIA_DIR``: that folder is public."""

    PREFIX = "receipts/"

    def __init__(self, root: Path, *, max_bytes: int) -> None:
        self.root = root
        self.max_bytes = max_bytes

    def check(self, data: bytes) -> str:
        if not data:
            raise ValidationError("receipt_invalid")
        if len(data) > self.max_bytes:
            raise ValidationError("receipt_too_large")
        mime = sniff(data)
        if mime is None:
            raise ValidationError("receipt_invalid")
        return mime

    async def save(self, order_id: int, data: bytes) -> tuple[str, str]:
        """Store the file; returns (``receipts/<name>``, MIME type)."""
        mime = self.check(data)
        name = f"{order_id}-{secrets.token_hex(8)}{EXTENSIONS[mime]}"
        await asyncio.to_thread(self._write, self.root / name, data)
        return f"{self.PREFIX}{name}", mime

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)

    async def read(self, relative: str) -> tuple[bytes, str]:
        if not relative.startswith(self.PREFIX):
            raise NotFoundError()
        path = (self.root / relative.removeprefix(self.PREFIX)).resolve()
        if self.root.resolve() not in path.parents or not path.is_file():
            raise NotFoundError()
        data = await asyncio.to_thread(path.read_bytes)
        return data, sniff(data) or "application/octet-stream"
