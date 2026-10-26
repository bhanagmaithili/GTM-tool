"""Uploads are size-capped before they are all in memory and parsed off the
event loop; resource lists page in SQL without embeddings; call audio goes to
Redis through the async client."""
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException, UploadFile
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import call_recordings, custom_demo, sales_resources
from app.services.upload_limits import read_upload_limited


def _upload(data: bytes, name="guide.pdf") -> UploadFile:
    return UploadFile(file=io.BytesIO(data), filename=name)


async def test_upload_over_the_cap_is_refused_without_reading_it_all():
    upload = _upload(b"x" * (3 * 1024 * 1024))
    reads = []
    original = upload.read

    async def tracking_read(size=-1):
        reads.append(size)
        return await original(size)

    upload.read = tracking_read
    with pytest.raises(HTTPException) as exc:
        await read_upload_limited(upload, 2 * 1024 * 1024)
    assert exc.value.status_code == 413
    assert -1 not in reads  # never "read everything"


async def test_upload_under_the_cap_is_returned_whole():
    assert await read_upload_limited(_upload(b"hello"), 1024) == b"hello"


async def test_declared_size_over_the_cap_is_refused_up_front():
    upload = UploadFile(file=io.BytesIO(b""), filename="a.pdf", size=10_000)
    with pytest.raises(HTTPException):
        await read_upload_limited(upload, 1_000)


async def test_resource_pdf_is_parsed_in_a_worker_thread(monkeypatch):
    offload = AsyncMock(return_value="extracted text")
    monkeypatch.setattr(sales_resources.asyncio, "to_thread", offload)
    monkeypatch.setattr(sales_resources, "build_chunks_for_resource", AsyncMock(return_value=[]))
    created = AsyncMock(return_value="resource")
    monkeypatch.setattr(sales_resources.SalesResourceRepository, "create", created)
    result = await sales_resources.upload_resource(SimpleNamespace(), SimpleNamespace(), file=_upload(b"%PDF-1.4"),
                                                   title="Case study", category="case_study", description=None,
                                                   tags="[]", modules="[]")
    assert result == "resource"
    assert offload.await_args.args[1] == b"%PDF-1.4"


async def test_custom_demo_pdf_is_parsed_in_a_worker_thread(monkeypatch):
    offload = AsyncMock(return_value="guide text")
    monkeypatch.setattr(custom_demo.asyncio, "to_thread", offload)
    session = SimpleNamespace(add=lambda _o: None, commit=AsyncMock(), refresh=AsyncMock())
    tasks = SimpleNamespace(add_task=lambda *_a: None)
    monkeypatch.setattr(custom_demo, "_demo_to_out", lambda demo: demo)
    demo = await custom_demo.generate_from_file(tasks, session, SimpleNamespace(), file=_upload(b"%PDF-1.4"),
                                                title="Demo", client_name="", client_domain="",
                                                company_id=None, deal_id=None)
    assert offload.await_args.args[0] is custom_demo.extract_pdf_text
    assert demo.source_text == "guide text"


async def test_resource_list_pages_in_sql_and_skips_embeddings():
    statements = []

    async def execute(stmt):
        statements.append(stmt)
        if len(statements) == 1:
            return SimpleNamespace(scalar_one=lambda: 42)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))

    page = await sales_resources.list_resources(SimpleNamespace(execute=execute), SimpleNamespace(),
                                                SimpleNamespace(skip=20, limit=10), category="case_study",
                                                module="outreach", q=None, active_only=True)
    assert page.total == 42 and page.page == 3
    compiled = statements[1].compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "LIMIT %(param_1)s OFFSET %(param_2)s" in sql
    assert {compiled.params["param_1"], compiled.params["param_2"]} == {10, 20}
    assert "sales_resources.modules @>" in sql and "sales_resources.category = " in sql
    assert "sales_resources.chunks" not in sql.split("FROM")[0]  # embeddings never loaded for a list
    count_sql = str(statements[0].compile(dialect=postgresql.dialect()))
    assert count_sql.startswith("SELECT count(*)") and "sales_resources.category = " in count_sql


async def test_call_audio_goes_to_redis_asynchronously(monkeypatch):
    redis = SimpleNamespace(setex=AsyncMock(), exists=AsyncMock(return_value=1))
    monkeypatch.setattr(call_recordings, "_audio_redis", redis)
    monkeypatch.setattr(call_recordings, "get_call_loggable_contact", AsyncMock())
    queued = []
    monkeypatch.setattr("app.tasks.transcribe_call.transcribe_call_task.delay", lambda rid: queued.append(rid))
    session = SimpleNamespace(add=lambda _o: None, commit=AsyncMock(), refresh=AsyncMock())

    recording = await call_recordings.upload_call_recording(
        session, SimpleNamespace(id=uuid4()), audio=_upload(b"RIFFaudio", "call.webm"), contact_id=uuid4(),
        deal_id=None, consent_acknowledged_at=None, duration_seconds=12,
    )

    key, ttl, payload = redis.setex.await_args.args
    assert key == f"call_rec_audio:{recording.id}" and ttl == 30 * 60 and payload == b"RIFFaudio"
    assert queued == [str(recording.id)]


async def test_oversized_audio_is_refused_before_anything_is_stored(monkeypatch):
    redis = SimpleNamespace(setex=AsyncMock())
    monkeypatch.setattr(call_recordings, "_audio_redis", redis)
    monkeypatch.setattr(call_recordings, "_MAX_AUDIO_BYTES", 4)
    monkeypatch.setattr(call_recordings, "get_call_loggable_contact", AsyncMock())
    session = SimpleNamespace(add=lambda _o: None, commit=AsyncMock(), refresh=AsyncMock())
    with pytest.raises(HTTPException) as exc:
        await call_recordings.upload_call_recording(
            session, SimpleNamespace(id=uuid4()), audio=_upload(b"too much audio", "call.webm"),
            contact_id=uuid4(), deal_id=None, consent_acknowledged_at=None, duration_seconds=None,
        )
    assert exc.value.status_code == 413
    session.commit.assert_not_awaited()
    redis.setex.assert_not_awaited()


async def test_recording_without_a_consent_acknowledgement_stores_none(monkeypatch):
    """The column records when the rep saw the consent notice; inventing "now"
    made every recording look acknowledged."""
    redis = SimpleNamespace(setex=AsyncMock(), exists=AsyncMock(return_value=1))
    monkeypatch.setattr(call_recordings, "_audio_redis", redis)
    monkeypatch.setattr(call_recordings, "get_call_loggable_contact", AsyncMock())
    monkeypatch.setattr("app.tasks.transcribe_call.transcribe_call_task.delay", lambda rid: None)
    session = SimpleNamespace(add=lambda _o: None, commit=AsyncMock(), refresh=AsyncMock())

    recording = await call_recordings.upload_call_recording(
        session, SimpleNamespace(id=uuid4()), audio=_upload(b"RIFFaudio", "call.webm"), contact_id=uuid4(),
        deal_id=None, consent_acknowledged_at=None, duration_seconds=12,
    )

    assert recording.consent_acknowledged_at is None
