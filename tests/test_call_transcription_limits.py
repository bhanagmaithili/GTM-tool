"""Call recordings over the 25 MB transcription cap.

They used to be sent as one request, which the API rejects, and the rep saw
"Whisper transcription returned no text" — indistinguishable from silence.
Now they're split into chunks, or marked "too long to transcribe" when they
can't be split. The OpenAI client and ffmpeg are faked.
"""
from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace

import pytest

from app.config import settings
from app.services import text_extraction
from app.tasks import transcribe_call


class _FakeTranscriptions:
    def __init__(self):
        self.files = []

    async def create(self, *, model, file, language, response_format):
        self.files.append(os.path.basename(file.name))
        return f"text of {os.path.basename(file.name)}"


class _FakeOpenAI:
    instances = []

    def __init__(self, api_key):
        self.audio = SimpleNamespace(transcriptions=_FakeTranscriptions())
        _FakeOpenAI.instances.append(self)

    async def close(self):
        pass


@pytest.fixture
def fake_openai(monkeypatch):
    import openai

    _FakeOpenAI.instances = []
    monkeypatch.setattr(openai, "AsyncOpenAI", _FakeOpenAI)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test")
    return _FakeOpenAI


def test_small_recording_is_one_request(fake_openai, tmp_path):
    path = tmp_path / "call.webm"
    path.write_bytes(b"x" * 10)
    text = asyncio.run(transcribe_call._transcribe_with_whisper(str(path)))
    assert text == "text of call.webm"


def test_oversized_recording_is_transcribed_in_chunks(fake_openai, monkeypatch, tmp_path):
    path = tmp_path / "call.webm"
    path.write_bytes(b"x" * 100)
    monkeypatch.setattr(text_extraction, "WHISPER_MAX_BYTES", 50)
    monkeypatch.setattr(transcribe_call.shutil, "which", lambda name: "/usr/bin/ffmpeg")

    def split(src, out_dir):
        chunks = []
        for i in range(2):
            chunk = os.path.join(out_dir, f"chunk_{i:03d}.mp3")
            with open(chunk, "wb") as fh:
                fh.write(b"a")
            chunks.append(chunk)
        return chunks

    monkeypatch.setattr(text_extraction, "split_audio_for_transcription", split)
    text = asyncio.run(transcribe_call._transcribe_with_whisper(str(path)))
    assert text == "text of chunk_000.mp3\ntext of chunk_001.mp3"


def test_oversized_recording_without_ffmpeg_is_too_long_not_silent(fake_openai, monkeypatch, tmp_path):
    path = tmp_path / "call.webm"
    path.write_bytes(b"x" * 100)
    monkeypatch.setattr(text_extraction, "WHISPER_MAX_BYTES", 50)
    monkeypatch.setattr(transcribe_call.shutil, "which", lambda name: None)
    with pytest.raises(text_extraction.MediaTooLongError):
        asyncio.run(transcribe_call._transcribe_with_whisper(str(path)))
    assert fake_openai.instances == []
