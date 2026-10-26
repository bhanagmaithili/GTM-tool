"""Pluggable text extraction for Drive + uploaded files.

We intentionally keep this module sync and CPU-bound — callers should run it
in a thread via ``asyncio.to_thread`` when invoked from async code.
"""
from __future__ import annotations

import base64
import csv
import glob
import io
import logging
import os
import shutil
import subprocess
import tempfile
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

# MIME types we know how to turn into text. Anything else is skipped with a
# warning so we don't crash the indexer on exotic files.
SUPPORTED_MIME_PREFIXES = (
    "text/",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.ms-powerpoint",
    "application/msword",
    "application/vnd.ms-excel",
    "application/json",
    "application/xml",
    # Vision — Claude describes/OCRs the image into searchable text.
    "image/",     # png, jpg, webp, gif — all handled by Claude vision
    # Audio/video — transcribed via OpenAI Whisper. ffmpeg is used to strip
    # the audio track out of videos so we stay under the 25 MB Whisper cap.
    # Covers mp4, mov (video/quicktime), webm, mkv, m4v, etc.
    "video/",
    "audio/",
)

# Whisper hard file-size cap.
_WHISPER_MAX_BYTES = 25 * 1024 * 1024
# Longer audio is re-encoded to mono 16 kHz 64 kbps MP3 (~8 KB/s) and split
# into chunks this long — ~9.6 MB each, comfortably under the per-request cap —
# so a recording of any length can be transcribed instead of being skipped.
TRANSCRIBE_CHUNK_SECONDS = 20 * 60

_VIDEO_SUFFIXES = (".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi")


class MediaTooLongError(Exception):
    """Audio/video beyond what we will transcribe (size or duration limits).

    Distinct from "no speech": a long recording used to come back as empty
    text, and a video then fell through to the frame-sampling fallback
    labelled "no speech detected".
    """


class TranscriptionUnavailable(Exception):
    """Transcription can't run here (no OpenAI key, or ffmpeg missing)."""


def is_media(mime_type: str, filename: str = "") -> bool:
    mime = (mime_type or "").lower()
    return mime.startswith(("video/", "audio/")) or filename.lower().endswith(_VIDEO_SUFFIXES)


def media_transcription_blocker(mime_type: str, filename: str = "") -> Optional[str]:
    """Why this audio/video can't be transcribed here, or None if it can."""
    if not settings.OPENAI_API_KEY:
        return "Transcription is not configured"
    mime = (mime_type or "").lower()
    if (mime.startswith("video/") or filename.lower().endswith(_VIDEO_SUFFIXES)) and not shutil.which("ffmpeg"):
        return "Video can't be transcribed (ffmpeg missing)"
    return None


def split_audio_for_transcription(path: str, out_dir: str) -> list[str]:
    """ffmpeg → mono 16 kHz 64 kbps MP3 chunks of TRANSCRIBE_CHUNK_SECONDS.

    Returns the chunk paths in order; [] when the file has no audio stream
    (a silent screen capture) or ffmpeg can't read it.
    """
    pattern = os.path.join(out_dir, "chunk_%03d.mp3")
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-i", path,
            "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k",
            "-f", "segment", "-segment_time", str(TRANSCRIBE_CHUNK_SECONDS),
            pattern,
        ],
        capture_output=True,
    )
    chunks = sorted(glob.glob(os.path.join(out_dir, "chunk_*.mp3")))
    if result.returncode != 0 or not chunks:
        # "no audio stream" also lands here — expected for screen-captures.
        logger.info("ffmpeg audio split yielded nothing: %s", result.stderr[-200:])
        return []
    return chunks


def transcribe_audio_path(path: str, *, max_minutes: Optional[int] = None) -> str:
    """Transcribe an audio/video file of any length, chunked through ffmpeg.

    Raises MediaTooLongError past ``max_minutes`` (or past the single-request
    cap when ffmpeg is unavailable) and TranscriptionUnavailable without an
    OpenAI key. Returns '' when there is genuinely no speech/audio.
    """
    if not settings.OPENAI_API_KEY:
        raise TranscriptionUnavailable("OPENAI_API_KEY is not set")
    size = os.path.getsize(path)
    if not shutil.which("ffmpeg"):
        if size > _WHISPER_MAX_BYTES:
            raise MediaTooLongError(f"{size} bytes exceeds the 25 MB transcription cap and ffmpeg is missing")
        with open(path, "rb") as fh:
            return _transcribe_single(fh.read(), os.path.basename(path) or "audio.mp3")
    if max_minutes:
        duration = _probe_duration_seconds(path)
        if duration > max_minutes * 60:
            raise MediaTooLongError(f"{duration / 60:.0f} minutes exceeds the {max_minutes}-minute limit")
    with tempfile.TemporaryDirectory() as tmp:
        chunks = split_audio_for_transcription(path, tmp)
        texts = []
        for chunk in chunks:
            with open(chunk, "rb") as fh:
                texts.append(_transcribe_single(fh.read(), os.path.basename(chunk)))
    return "\n".join(t for t in texts if t).strip()


def extract_text_from_path(
    path: str, mime_type: str, filename: str = "", *, max_media_minutes: Optional[int] = None
) -> str:
    """Like extract_text, but from a file on disk.

    Audio/video never gets read into memory — ffmpeg streams it — and this
    variant RAISES MediaTooLongError / TranscriptionUnavailable so the caller
    can record why a recording wasn't indexed. Everything else is read (the
    caller has already capped its size) and handed to extract_text.
    """
    mime = (mime_type or "").lower()
    if is_media(mime, filename):
        transcript = transcribe_audio_path(path, max_minutes=max_media_minutes)
        if transcript.strip():
            return transcript
        if mime.startswith("video/") or filename.lower().endswith(_VIDEO_SUFFIXES):
            # Genuinely no speech (silent screen capture): sample frames.
            logger.info("Empty transcript — sampling frames for vision fallback")
            with tempfile.TemporaryDirectory() as tmp:
                return _video_to_vision_summary(path, tmp)
        return ""
    with open(path, "rb") as fh:
        data = fh.read()
    return extract_text(data, mime_type, filename)


def is_supported(mime_type: str) -> bool:
    mime = (mime_type or "").lower()
    return any(mime.startswith(prefix) for prefix in SUPPORTED_MIME_PREFIXES)


def extract_text(data: bytes, mime_type: str, filename: str = "") -> str:
    """Best-effort plaintext extraction. Returns '' on failure."""
    if not data:
        return ""
    mime = (mime_type or "").lower()

    try:
        if mime.startswith("text/") or mime in {"application/json", "application/xml"}:
            return _decode_text(data)
        if mime == "application/pdf":
            return _extract_pdf(data)
        if "wordprocessingml" in mime or mime == "application/msword" or filename.lower().endswith(".docx"):
            return _extract_docx(data)
        if "spreadsheetml" in mime or mime == "application/vnd.ms-excel" or filename.lower().endswith(".xlsx"):
            return _extract_xlsx(data)
        if (
            "presentationml" in mime
            or mime == "application/vnd.ms-powerpoint"
            or filename.lower().endswith(".pptx")
        ):
            return _extract_pptx(data)
        if filename.lower().endswith(".csv"):
            return _extract_csv(data)
        if mime.startswith("image/") or filename.lower().endswith((".png", ".jpg", ".jpeg")):
            return _extract_image(data, mime or "image/png")
        if mime.startswith("video/") or filename.lower().endswith(_VIDEO_SUFFIXES):
            return _extract_video(data)
        if mime.startswith("audio/"):
            return _transcribe_audio_bytes(data, filename or "audio.mp3")
    except Exception as exc:  # pragma: no cover
        logger.warning("extract_text failed for %s (%s): %s", filename, mime, exc)
        return ""

    logger.info("Skipping unsupported mime=%s filename=%s", mime, filename)
    return ""


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_pdf(data: bytes) -> str:
    import pdfplumber  # local import keeps cold-start fast

    text_parts: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            page_text: Optional[str] = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n\n".join(text_parts)


def _extract_docx(data: bytes) -> str:
    from docx import Document  # python-docx

    doc = Document(io.BytesIO(data))
    lines: list[str] = []
    for para in doc.paragraphs:
        if para.text:
            lines.append(para.text)
    # Tables sometimes hold the most interesting content (reqs docs, matrices).
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text]
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _extract_xlsx(data: bytes) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    lines: list[str] = []
    for sheet in wb.worksheets:
        lines.append(f"## Sheet: {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            values = [str(v) for v in row if v not in (None, "")]
            if values:
                lines.append(" | ".join(values))
    return "\n".join(lines)


def _extract_csv(data: bytes) -> str:
    text = _decode_text(data)
    reader = csv.reader(io.StringIO(text))
    return "\n".join(" | ".join(row) for row in reader)


def _extract_image(data: bytes, mime: str) -> str:
    """
    Use Claude vision to produce a searchable description + OCR of the image.
    Returns '' if no API key is configured (keeps indexer crash-free in dev).
    Sync wrapper over the async Anthropic SDK — callers already run this
    inside asyncio.to_thread, so blocking here is fine.
    """
    api_key = settings.claude_api_key
    if not api_key or not data:
        return ""

    import anthropic  # local import — large dep, keep cold-start cheap

    client = anthropic.Anthropic(api_key=api_key)
    b64 = base64.standard_b64encode(data).decode("ascii")
    media_type = mime if mime in {"image/png", "image/jpeg", "image/webp", "image/gif"} else "image/png"

    resp = client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=1500,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": media_type, "data": b64},
                    },
                    {
                        "type": "text",
                        "text": (
                            "Describe this image for a sales-knowledge search index. "
                            "Include: (1) a 2-3 sentence summary of what the image depicts, "
                            "(2) any visible text transcribed verbatim (OCR), "
                            "(3) key entities — company names, product names, people, logos. "
                            "Return plain text only, no markdown headers."
                        ),
                    },
                ],
            }
        ],
    )
    parts = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
    return "\n".join(parts).strip()


def _extract_video(data: bytes) -> str:
    """
    Two-stage extraction:
      1. Strip audio → Whisper transcription (handles meeting recordings, VO).
      2. If the transcript is empty (silent screen-capture / config demo),
         fall back to sampling video frames and running each through Claude
         vision. This covers the "product walk-through without voice" case
         that would otherwise produce no indexable text.
    The two results are concatenated when both exist.
    """
    if not data:
        return ""
    if not shutil.which("ffmpeg"):
        logger.warning("ffmpeg not installed — cannot transcribe mp4")
        return ""

    with tempfile.TemporaryDirectory() as tmp:
        in_path = os.path.join(tmp, "in.mp4")
        with open(in_path, "wb") as fh:
            fh.write(data)
        try:
            return extract_text_from_path(in_path, "video/mp4", "in.mp4")
        except (MediaTooLongError, TranscriptionUnavailable) as exc:
            # Not "no speech" — say nothing rather than a misleading frame
            # summary labelled "(no speech detected)".
            logger.warning("Video not transcribed: %s", exc)
            return ""


# How many frames to sample per video. 6 frames at evenly-spaced timestamps
# captures most screencast state transitions without burning too much
# Claude-vision budget (~$0.02 per video at Sonnet pricing).
_VIDEO_FRAME_SAMPLES = 6


def _video_to_vision_summary(in_path: str, tmp: str) -> str:
    """Sample N evenly-spaced frames and OCR/describe each with Claude."""
    duration = _probe_duration_seconds(in_path)
    if duration <= 0:
        return ""

    # Evenly-spaced timestamps, skipping the very first/last 5% (often blank).
    step = duration / (_VIDEO_FRAME_SAMPLES + 1)
    timestamps = [step * (i + 1) for i in range(_VIDEO_FRAME_SAMPLES)]

    frame_texts: list[str] = []
    for idx, ts in enumerate(timestamps):
        frame_path = os.path.join(tmp, f"frame_{idx}.jpg")
        r = subprocess.run(
            [
                "ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", in_path,
                "-frames:v", "1", "-q:v", "4", frame_path,
            ],
            capture_output=True,
        )
        if r.returncode != 0 or not os.path.exists(frame_path):
            continue
        with open(frame_path, "rb") as fh:
            img_bytes = fh.read()
        text = _extract_image(img_bytes, "image/jpeg")
        if text.strip():
            frame_texts.append(f"[t={ts:.0f}s]\n{text.strip()}")

    if not frame_texts:
        return ""
    return "## Video frame summary (no speech detected)\n\n" + "\n\n".join(frame_texts)


def _probe_duration_seconds(in_path: str) -> float:
    """Use ffprobe (ships with ffmpeg) to read the container duration."""
    r = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", in_path,
        ],
        capture_output=True,
        text=True,
    )
    try:
        return float(r.stdout.strip())
    except (ValueError, TypeError):
        return 0.0


def _transcribe_single(data: bytes, filename: str) -> str:
    """One transcription request (the payload must be under the 25 MB cap)."""
    from openai import OpenAI

    client = OpenAI(api_key=settings.OPENAI_API_KEY)
    resp = client.audio.transcriptions.create(
        model=settings.OPENAI_TRANSCRIPTION_MODEL,
        file=(filename, data),
    )
    return (resp.text or "").strip()


def _transcribe_audio_bytes(data: bytes, filename: str) -> str:
    """OpenAI transcription of an in-memory audio file; chunks oversized ones."""
    if not settings.OPENAI_API_KEY or not data:
        return ""
    if len(data) <= _WHISPER_MAX_BYTES:
        return _transcribe_single(data, filename)
    # A sales meeting can run 60+ min — split it rather than skipping it.
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, filename or "audio.mp3")
        with open(path, "wb") as fh:
            fh.write(data)
        try:
            return transcribe_audio_path(path)
        except (MediaTooLongError, TranscriptionUnavailable) as exc:
            logger.warning("Audio %s not transcribed: %s", filename, exc)
            return ""


def _extract_pptx(data: bytes) -> str:
    """Pull text out of every slide — title, body, notes, tables."""
    from pptx import Presentation  # python-pptx

    prs = Presentation(io.BytesIO(data))
    lines: list[str] = []
    for i, slide in enumerate(prs.slides, start=1):
        lines.append(f"## Slide {i}")
        for shape in slide.shapes:
            # Plain text boxes / titles / placeholders
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    text = " ".join(run.text for run in para.runs if run.text)
                    if text.strip():
                        lines.append(text.strip())
            # Tables occasionally carry the actual content (matrices, specs).
            if shape.has_table:
                for row in shape.table.rows:
                    cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if cells:
                        lines.append(" | ".join(cells))
        # Speaker notes — often the most useful narrative bit.
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"[Notes] {notes}")
    return "\n".join(lines)
