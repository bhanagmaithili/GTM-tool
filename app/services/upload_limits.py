"""Bounded reads of uploaded files.

``await upload.read()`` pulls the whole body into the API pod's memory before
any size check can run, so one oversized file (or a few at once) could exhaust
a 1 GiB pod. Reading in chunks stops at the cap instead.
"""
from __future__ import annotations

from fastapi import HTTPException, UploadFile

# Knowledge-base resources and custom-demo production guides (PDF/DOCX/TXT).
MAX_DOCUMENT_UPLOAD_BYTES = 20 * 1024 * 1024

_CHUNK_BYTES = 1024 * 1024


async def read_upload_limited(upload: UploadFile, max_bytes: int, *, what: str = "File") -> bytes:
    """Return the upload's bytes, or raise 413 once it exceeds ``max_bytes``."""
    too_large = HTTPException(413, f"{what} too large (max {max_bytes // (1024 * 1024)} MB).")
    declared = getattr(upload, "size", None)
    if declared is not None and declared > max_bytes:
        raise too_large
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise too_large
        chunks.append(chunk)
    return b"".join(chunks)
