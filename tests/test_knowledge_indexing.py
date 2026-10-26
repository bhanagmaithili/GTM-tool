"""Drive knowledge indexing: off the API request, bounded memory, scoped index.

Bugs pinned here:
* Indexing ran inside the reindex API request and read every file whole into
  memory (videos included) — an OOM risk for the 1 GiB API pods.
* Tracker rows were committed once at the very end, so a crash re-did the lot.
* Qdrant point ids and delete-by-source ignored owner/scope: an AE's reindex of
  a file that is also in the admin folder overwrote the admin chunk's payload,
  and deleting one scope's copy deleted the other's.
* reset-admin wiped every admin vector but only the caller's tracker rows.
No network, Qdrant, Redis or database: fakes throughout.
"""
from __future__ import annotations

import asyncio
import os
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.clients import google_drive
from app.clients.qdrant import KnowledgeChunk, QdrantKnowledgeClient
from app.services import knowledge_indexer, text_extraction
from app.tasks import knowledge_indexing


# ── Qdrant scoping ────────────────────────────────────────────────────────────


def _chunk(owner, is_admin, source="file-1", index=0):
    return KnowledgeChunk(
        text="t", vector=[0.0], source_id=source, source_type="drive_file",
        source_name="Deck", chunk_index=index, owner_user_id=owner, is_admin=is_admin,
    )


def test_point_ids_are_scoped_by_owner_and_admin_folder():
    admin = _chunk("admin-user", True).point_id()
    rep = _chunk("rep-user", False).point_id()
    other_rep = _chunk("other-rep", False).point_id()
    assert len({admin, rep, other_rep}) == 3
    # Still deterministic within a scope, so reindexing overwrites in place.
    assert _chunk("rep-user", False).point_id() == rep
    # Every admin chunk of a file is one copy, whichever admin indexed it.
    assert _chunk("another-admin", True).point_id() == admin


class _RecordingQdrant:
    def __init__(self):
        self.deletes = []

    async def delete(self, *, collection_name, points_selector, wait):
        self.deletes.append(points_selector.filter.must)


def _qdrant_with_recorder():
    client = QdrantKnowledgeClient.__new__(QdrantKnowledgeClient)
    client._collection = "test"
    client._dims = 3
    client._bootstrapped = True
    client._client = _RecordingQdrant()
    return client


def _conditions(must):
    return {cond.key: cond.match.value for cond in must}


def test_delete_by_source_only_touches_one_users_copy():
    client = _qdrant_with_recorder()
    asyncio.run(client.delete_by_source("file-1", owner_user_id="rep-user", is_admin=False))
    assert _conditions(client._client.deletes[0]) == {
        "source_id": "file-1", "is_admin": False, "owner_user_id": "rep-user",
    }


def test_delete_by_source_in_the_admin_scope_leaves_personal_copies():
    client = _qdrant_with_recorder()
    asyncio.run(client.delete_by_source("file-1", owner_user_id="admin", is_admin=True))
    assert _conditions(client._client.deletes[0]) == {"source_id": "file-1", "is_admin": True}


# ── streaming download ────────────────────────────────────────────────────────


def _mock_drive(monkeypatch, handler):
    async def token(token_data, client_id, client_secret):
        return "access", token_data

    monkeypatch.setattr(google_drive, "_ensure_token", token)
    real = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(google_drive.httpx, "AsyncClient", factory)


def test_download_streams_to_disk(monkeypatch, tmp_path):
    _mock_drive(monkeypatch, lambda request: httpx.Response(200, content=b"hello world"))
    dest = tmp_path / "f"
    written, mime, _ = asyncio.run(google_drive.download_file_to_path(
        file_id="f1", mime_type="application/pdf", token_data={}, client_id="", client_secret="",
        dest_path=str(dest), max_bytes=1000,
    ))
    assert written == 11
    assert mime == "application/pdf"
    assert dest.read_bytes() == b"hello world"


def test_download_stops_at_the_byte_cap(monkeypatch, tmp_path):
    _mock_drive(monkeypatch, lambda request: httpx.Response(200, content=b"x" * 5000))
    with pytest.raises(google_drive.DriveFileTooLarge):
        asyncio.run(google_drive.download_file_to_path(
            file_id="f1", mime_type="video/mp4", token_data={}, client_id="", client_secret="",
            dest_path=str(tmp_path / "f"), max_bytes=1000,
        ))


def test_download_reports_a_refused_file_as_none(monkeypatch, tmp_path):
    _mock_drive(monkeypatch, lambda request: httpx.Response(404))
    written, _, _ = asyncio.run(google_drive.download_file_to_path(
        file_id="f1", mime_type="application/pdf", token_data={}, client_id="", client_secret="",
        dest_path=str(tmp_path / "f"), max_bytes=1000,
    ))
    assert written is None


# ── index_connection ──────────────────────────────────────────────────────────


class _Result:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._rows))


class FakeSession:
    def __init__(self, existing_rows=()):
        self.existing_rows = list(existing_rows)
        self.added = []
        self.deleted = []
        self.commits = 0
        self.statements = []

    async def execute(self, stmt):
        self.statements.append(str(stmt))
        return _Result(self.existing_rows)

    def add(self, obj):
        self.added.append(obj)

    async def delete(self, obj):
        self.deleted.append(obj)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1


class FakeQdrant:
    def __init__(self):
        self.upserts = []
        self.source_deletes = []

    async def ensure_collection(self):
        pass

    async def upsert(self, chunks):
        self.upserts.append(chunks)
        return len(chunks)

    async def delete_by_source(self, source_id, *, owner_user_id, is_admin):
        self.source_deletes.append((source_id, owner_user_id, is_admin))


class FakeEmbeddings:
    async def embed(self, texts):
        return [[0.1, 0.2] for _ in texts]


def _install_indexer_fakes(monkeypatch, files, *, extract=None):
    downloads = []

    async def list_files(**kwargs):
        return files, kwargs["token_data"]

    async def download(**kwargs):
        downloads.append(kwargs["file_id"])
        with open(kwargs["dest_path"], "wb") as fh:
            fh.write(b"document body")
        return 13, kwargs["mime_type"], kwargs["token_data"]

    fake_qdrant = FakeQdrant()
    monkeypatch.setattr(knowledge_indexer, "list_files_in_folder_recursive", list_files)
    monkeypatch.setattr(knowledge_indexer, "download_file_to_path", download)
    monkeypatch.setattr(knowledge_indexer, "get_qdrant_client", lambda: fake_qdrant)
    monkeypatch.setattr(knowledge_indexer, "get_embeddings_client", lambda: FakeEmbeddings())
    monkeypatch.setattr(
        knowledge_indexer,
        "extract_text_from_path",
        extract or (lambda path, mime, name, max_media_minutes=None: "Pricing is per implementation."),
    )
    return downloads, fake_qdrant


def _connection(is_admin=False):
    return SimpleNamespace(
        user_id=uuid4(), is_admin_folder=is_admin, selected_drive_folder_id="folder",
        selected_drive_folder_name="Sales", token_data={"token": "t"},
    )


def _file(file_id, mime="application/pdf", size="1000"):
    return {"id": file_id, "name": f"{file_id}.pdf", "mimeType": mime, "size": size,
            "modifiedTime": "2026-10-01T00:00:00Z", "webViewLink": "https://drive.google.com/x"}


def test_indexer_checks_size_before_downloading(monkeypatch):
    monkeypatch.setattr(knowledge_indexer.settings, "KNOWLEDGE_MAX_FILE_BYTES", 5000)
    downloads, _ = _install_indexer_fakes(monkeypatch, [_file("big", size="9000000"), _file("ok")])
    session = FakeSession()

    report = asyncio.run(knowledge_indexer.index_connection(
        session, _connection(), client_id="", client_secret=""))

    assert downloads == ["ok"]
    assert report.files_indexed == 1
    big_row = next(r for r in session.added if r.drive_file_id == "big")
    assert big_row.last_error == knowledge_indexer.SKIP_TOO_LARGE


def test_indexer_commits_each_file_and_skips_shortcut_duplicates(monkeypatch):
    downloads, _ = _install_indexer_fakes(monkeypatch, [_file("a"), _file("a"), _file("b")])
    session = FakeSession()

    asyncio.run(knowledge_indexer.index_connection(session, _connection(), client_id="", client_secret=""))

    assert downloads == ["a", "b"]
    assert len([r for r in session.added if getattr(r, "drive_file_id", None) == "a"]) == 1
    # One commit per indexed file (plus the final one), not one at the very end.
    assert session.commits >= 3


def test_video_is_skipped_when_it_cannot_be_transcribed(monkeypatch):
    downloads, _ = _install_indexer_fakes(monkeypatch, [_file("demo", mime="video/mp4")])
    monkeypatch.setattr(
        knowledge_indexer, "media_transcription_blocker", lambda mime, name: "Transcription is not configured"
    )
    session = FakeSession()

    asyncio.run(knowledge_indexer.index_connection(session, _connection(), client_id="", client_secret=""))

    assert downloads == []
    assert session.added[0].last_error == "Transcription is not configured"


def test_long_recording_is_marked_too_long_not_no_speech(monkeypatch):
    def too_long(path, mime, name, max_media_minutes=None):
        raise text_extraction.MediaTooLongError("3 hours")

    _install_indexer_fakes(monkeypatch, [_file("call", mime="audio/mpeg")], extract=too_long)
    monkeypatch.setattr(knowledge_indexer, "media_transcription_blocker", lambda mime, name: None)
    session = FakeSession()

    asyncio.run(knowledge_indexer.index_connection(session, _connection(), client_id="", client_secret=""))

    assert session.added[0].last_error == knowledge_indexer.SKIP_TOO_LONG


def test_reindex_deletes_only_this_scopes_old_chunks(monkeypatch):
    connection = _connection()
    existing = SimpleNamespace(
        drive_file_id="a", drive_modified_at=None, last_error=None, qdrant_chunk_count=4,
        name="a.pdf", mime_type="application/pdf", web_view_link="", size_bytes=1, last_indexed_at=None,
    )
    _downloads, fake_qdrant = _install_indexer_fakes(monkeypatch, [_file("a")])
    session = FakeSession(existing_rows=[existing])

    asyncio.run(knowledge_indexer.index_connection(session, connection, client_id="", client_secret=""))

    assert fake_qdrant.source_deletes == [("a", str(connection.user_id), False)]
    chunk = fake_qdrant.upserts[0][0]
    assert chunk.owner_user_id == str(connection.user_id) and chunk.is_admin is False


def test_admin_reset_clears_every_admin_tracker_row(monkeypatch):
    class _Q:
        async def delete_by_owner(self, owner, *, is_admin):
            pass

    monkeypatch.setattr(knowledge_indexer, "get_qdrant_client", lambda: _Q())
    session = FakeSession(existing_rows=["row-1", "row-2"])
    asyncio.run(knowledge_indexer.reset_scope(session, owner_user_id=uuid4(), is_admin=True))
    where = session.statements[0].split("WHERE", 1)[1]
    assert "owner_user_id" not in where
    assert session.deleted == ["row-1", "row-2"]

    session = FakeSession(existing_rows=["mine"])
    asyncio.run(knowledge_indexer.reset_scope(session, owner_user_id=uuid4(), is_admin=False))
    assert "owner_user_id" in session.statements[0].split("WHERE", 1)[1]


# ── transcription limits ──────────────────────────────────────────────────────


def test_transcription_without_ffmpeg_refuses_oversized_audio(monkeypatch, tmp_path):
    path = tmp_path / "call.webm"
    path.write_bytes(b"x" * 10)
    monkeypatch.setattr(text_extraction.settings, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(text_extraction.shutil, "which", lambda name: None)
    monkeypatch.setattr(text_extraction, "_WHISPER_MAX_BYTES", 5)
    with pytest.raises(text_extraction.MediaTooLongError):
        text_extraction.transcribe_audio_path(str(path))


def test_transcription_refuses_recordings_past_the_duration_limit(monkeypatch, tmp_path):
    path = tmp_path / "call.mp3"
    path.write_bytes(b"x")
    monkeypatch.setattr(text_extraction.settings, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(text_extraction.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(text_extraction, "_probe_duration_seconds", lambda p: 4 * 3600)
    with pytest.raises(text_extraction.MediaTooLongError):
        text_extraction.transcribe_audio_path(str(path), max_minutes=90)


def test_long_audio_is_transcribed_in_chunks(monkeypatch, tmp_path):
    path = tmp_path / "call.mp3"
    path.write_bytes(b"x")
    monkeypatch.setattr(text_extraction.settings, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(text_extraction.shutil, "which", lambda name: "/usr/bin/ffmpeg")

    def split(src, out_dir):
        chunks = []
        for i in range(3):
            chunk = os.path.join(out_dir, f"chunk_{i:03d}.mp3")
            with open(chunk, "wb") as fh:
                fh.write(f"part {i}".encode())
            chunks.append(chunk)
        return chunks

    monkeypatch.setattr(text_extraction, "split_audio_for_transcription", split)
    monkeypatch.setattr(text_extraction, "_transcribe_single", lambda data, name: data.decode())
    assert text_extraction.transcribe_audio_path(str(path)) == "part 0\npart 1\npart 2"


# ── task + endpoint wiring ────────────────────────────────────────────────────


def test_index_task_skips_when_a_run_is_in_flight(monkeypatch):
    @contextmanager
    def held(name, ttl):
        assert name == knowledge_indexing.index_lock_name("c1")
        yield False

    monkeypatch.setattr("app.core.locks.single_run_lock", held)
    result = knowledge_indexing.index_drive_folder.run("c1")
    assert result["status"] == "skipped"


def test_reindex_endpoint_enqueues_instead_of_indexing_inline(monkeypatch):
    from app.api.v1.endpoints import knowledge

    sent = []
    monkeypatch.setattr(knowledge, "is_indexing", lambda cid: False)
    monkeypatch.setattr(
        knowledge.index_drive_folder, "delay", lambda cid, force: sent.append((cid, force)) or SimpleNamespace(id="t1")
    )
    connection = SimpleNamespace(id=uuid4(), selected_drive_folder_id="f", selected_drive_folder_name="Sales")

    response = knowledge._enqueue_index(connection, True)

    assert sent == [(str(connection.id), True)]
    assert response.report["status"] == "queued"


def test_reindex_endpoint_reports_a_run_already_in_flight(monkeypatch):
    from app.api.v1.endpoints import knowledge

    monkeypatch.setattr(knowledge, "is_indexing", lambda cid: True)
    monkeypatch.setattr(knowledge.index_drive_folder, "delay", lambda *a: pytest.fail("must not enqueue twice"))
    connection = SimpleNamespace(id=uuid4(), selected_drive_folder_id="f", selected_drive_folder_name="Sales")
    assert knowledge._enqueue_index(connection, False).report["status"] == "already_running"


def test_new_skip_reasons_do_not_count_as_failures():
    from app.api.v1.endpoints import knowledge

    for reason in (knowledge_indexer.SKIP_TOO_LARGE, knowledge_indexer.SKIP_TOO_LONG, "Transcription is not configured"):
        assert knowledge._is_skip_error(reason)


def test_worker_imports_the_indexing_task():
    """celery_app's include list doesn't carry it yet — zippy_documents does."""
    import app.tasks.zippy_documents  # noqa: F401
    from app.celery_app import celery_app

    assert "app.tasks.knowledge_indexing.index_drive_folder" in celery_app.tasks
