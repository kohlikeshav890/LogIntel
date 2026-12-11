"""Exercise bounded uploads, source integrity, scored sessions and restart recovery."""

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import anyio
import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette import formparsers

from logintel.api import analysis_store
from logintel.api.analysis_store import (
    INDEX_NAME,
    SOURCE_NAME,
    STAGED_SOURCE,
    AnalysisStore,
)
from logintel.api.config import Settings
from logintel.api.main import create_app
from logintel.ingestion.parser import ParsedLogRecord, parse_line
from logintel.ingestion.session_store import connect_store
from logintel.ingestion.sessions import SessionAggregate

ANALYSES = "/api/v1/analyses"


def record(message: str, *, seconds: int = 1, end: bytes = b"\n") -> bytes:
    return f"081110 0000{seconds:02} 1 INFO dfs.Test: {message}".encode() + end


@pytest.fixture
def config(bundle_fixture):
    directory, manifest, *_ = bundle_fixture
    return Settings(data_dir=directory.parent, model_bundle_path=directory.name,
                    expected_bundle_id=manifest["bundle_id"], max_record_bytes=128)


@pytest.fixture
def lines():
    return [
        record("anomaly blk_1", seconds=3),
        record("Novel café blk_2 blk_2", end=b"\r\n"),
        record("anomaly blk_1", seconds=7),
        record("mix blk_1 blk_3 blk_1"),
        record("anomaly blk_1", seconds=5),
        record("no block"),
        b"bad header\n",
        b"too long " + b"x" * 140_000 + b"\r\n",
        b"bad UTF-8 \xff\n",
        record("anomaly blk_1", seconds=2, end=b""),
    ]


def upload(client, data, filename="input.log"):
    return client.post(ANALYSES, files={"file": (filename, data, "application/octet-stream")})


def test_upload_reconciles_sessions_scoring_and_exact_byte_evidence(config, lines):
    app = create_app(config)
    source = b"".join(lines)
    with TestClient(app) as client:
        response = upload(client, source, "../../hostile\\outside.log")
        assert response.status_code == 202, response.text
        accepted = response.json()
        identity = accepted["analysis_id"]
        assert accepted == {"analysis_id": identity, "status": "completed", "status_url": f"{ANALYSES}/{identity}"}
        assert response.headers["location"] == accepted["status_url"]
        summary = client.get(accepted["status_url"]).json()
        assert summary["display_filename"] == "outside.log"
        assert summary["source_bytes"] == len(source)
        assert summary["source_sha256"] == hashlib.sha256(source).hexdigest()
        assert summary["parser_version"] == "hdfs-header-v1"
        assert summary["normalization_version"] == "hdfs-regex-v1"
        assert "source_path" not in summary
        diagnostics = summary["diagnostics"]
        for key, value in {
            "physical_lines": 10, "parsed_records": 7, "parse_failures": 3, "no_block_records": 1,
            "multi_block_records": 1, "eligible_events": 5, "evidence_associations": 7, "observed_sessions": 3,
            "scorable_sessions": 2, "unscorable_sessions": 1, "unknown_template_events": 1,
            "sessions_with_unknown_templates": 1,
        }.items():
            assert diagnostics[key] == value, key
        for failure in ("record_too_long", "malformed_header", "decoding_error"):
            assert diagnostics["failure_categories"][failure] == 1
        assert diagnostics["predicted_normal"] + diagnostics["predicted_anomalous"] == 2
        assert diagnostics["anomaly_proportion"] == diagnostics["predicted_anomalous"] / 2
        assert len(summary["warnings"]) == 5
        store = app.state.analysis_store
        store.verify_source(identity)
        directory = store.root / identity
        assert {path.name for path in directory.iterdir()} == {SOURCE_NAME, INDEX_NAME}
        assert (directory / SOURCE_NAME).read_bytes() == source
        assert [store.read_evidence(identity, i) for i in range(1, len(lines) + 1)] == lines
        with connect_store(directory / INDEX_NAME, read_only=True) as connection:
            index = connection.execute("SELECT byte_offset, raw_length FROM events ORDER BY line_number").fetchall()
            offset = 0
            for row, raw in zip(index, lines, strict=True):
                assert tuple(row) == (offset, len(raw))
                offset += len(raw)
            events = connection.execute("SELECT * FROM events ORDER BY line_number").fetchall()
            assert [events[i]["exclusion_reason"] for i in (3, 5, 6, 7, 8)] == [
                "multiple_blocks", "no_block", "malformed_header", "record_too_long", "decoding_error",
            ]
            assert events[8]["timestamp"] is None
            session_links = connection.execute(
                "SELECT line_number, block_id FROM event_blocks WHERE line_number IN (2, 4) ORDER BY line_number, block_id",
            ).fetchall()
            assert list(map(tuple, session_links)) == [(2, "blk_2"), (4, "blk_1"), (4, "blk_3")]
            sessions = {row["block_id"]: row for row in connection.execute("SELECT * FROM sessions")}
            count_rows = connection.execute("SELECT block_id, template_id, event_count FROM session_templates").fetchall()
        anomalous = sessions["blk_1"]
        assert anomalous["first_observed_timestamp"].endswith("00:00:01")
        assert anomalous["first_eligible_timestamp"].endswith("00:00:02")
        assert anomalous["last_observed_timestamp"].endswith("00:00:07")
        assert anomalous["first_eligible_line"] == 1 and anomalous["last_eligible_line"] == 10
        assert anomalous["eligible_events"] == 4 and anomalous["distinct_templates"] == 1
        assert json.loads(anomalous["severity_counts"]) == {"INFO": 4}
        assert sessions["blk_3"]["label"] is None and sessions["blk_3"]["anomaly_score"] is None
        assert sessions["blk_2"]["unknown_template_events"] == 1
        assert sum(row["event_count"] for row in count_rows) == 5
        bundle = app.state.model_service.bundle
        expected = {}
        for i in (1, 2, 3, 5, 10):
            parsed = parse_line(lines[i - 1], i)
            assert isinstance(parsed, ParsedLogRecord)
            block = parsed.block_ids[0]
            if block not in expected:
                expected[block] = SessionAggregate.from_event(parsed)
            else:
                expected[block].add(parsed)
        for block, aggregate in expected.items():
            prediction = bundle.predict(aggregate)
            assert sessions[block]["anomaly_score"] == prediction.anomaly_score
            assert sessions[block]["label"] == ("anomalous" if prediction.is_anomaly else "normal")
        assert anomalous["anomaly_score"] == summary["model"]["threshold"] == bundle.threshold
        assert anomalous["label"] == "anomalous"


@pytest.mark.parametrize(("data", "status", "code"), [
    (b"", 422, "empty_file"),
    (b"PK\x03\x04payload", 415, "unsupported_log"),
    (b"\x00\x01binary payload", 415, "unsupported_log"),
    (b"an ordinary non-HDFS text file\n", 415, "unsupported_log"),
])
def test_rejected_uploads_leave_no_artifacts(config, data, status, code):
    with TestClient(create_app(config)) as client:
        response = upload(client, data)
        assert response.status_code == status
        assert response.json()["error"]["code"] == code
        assert client.get(ANALYSES).json() == {"items": [], "next_cursor": None}
        assert all(path.is_file() for path in config.analysis_directory.iterdir())


@pytest.mark.parametrize(("field", "data", "code"), [
    ("max_upload_bytes", record("x" * 80), "file_too_large"),
    ("max_physical_lines", record("normal blk_1") * 2, "too_many_lines"),
    ("max_sessions", record("mix blk_1 blk_2"), "too_many_sessions"),
    ("max_evidence_associations", record("mix blk_1 blk_2"), "too_many_associations"),
])
def test_processing_limits_reject_without_truncating(config, field, data, code):
    with TestClient(create_app(config.model_copy(update={field: 1}))) as client:
        response = upload(client, data)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == code
        assert client.get(ANALYSES).json()["items"] == []
        assert all(path.is_file() for path in config.analysis_directory.iterdir())


def test_multipart_request_limit_counts_actual_stream_and_closes_spool(config, monkeypatch):
    config = config.model_copy(update={"max_upload_bytes": 128})
    original = formparsers.SpooledTemporaryFile
    opened = []

    def capture(*args, **kwargs):
        file = original(*args, **kwargs)
        opened.append(file)
        return file

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", capture)
    app = create_app(config)

    async def body():
        yield b'--bound\r\nContent-Disposition: form-data; name="file"; filename="large"\r\n\r\nstart'
        yield b"x" * config.max_request_bytes
        yield b"\r\n--bound--\r\n"

    async def send_requests():
        async with app.router.lifespan_context(app), httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://localhost",
        ) as client:
            headers = {"Content-Type": "multipart/form-data; boundary=bound"}
            declared = await client.post(
                ANALYSES, headers={**headers, "Content-Length": str(config.max_request_bytes + 1)},
            )
            assert declared.status_code == 413 and not opened
            streamed = await client.post(ANALYSES, headers={**headers, "Content-Length": "12"}, content=body())
            assert streamed.status_code == 413
            assert streamed.json()["error"]["code"] == "request_too_large"
            assert len(opened) == 1 and opened[0].closed
            assert (await client.get(ANALYSES)).json()["items"] == []

    anyio.run(send_requests)


def test_malformed_multipart_and_unsupported_request(config):
    with TestClient(create_app(config)) as client:
        assert client.post(ANALYSES, json={"file": "C:/secret"}).status_code == 415
        assert client.post(ANALYSES, files={"other": ("x", record("normal blk_1"))}).status_code == 400
        two = [("file", ("a", b"abc")), ("file", ("b", b"xyz"))]
        assert client.post(ANALYSES, files=two).status_code == 400
        malformed = b'--bound\r\nContent-Disposition: form-data; name="file"; filename="x"\r\n\r\ndata'
        for body in (malformed, b"wrong boundary", malformed.replace(b'name="file"', b'x="' + b"z" * 16384 + b'"')):
            response = client.post(ANALYSES, content=body, headers={"Content-Type": "multipart/form-data; boundary=bound"})
            assert response.status_code == 400
            assert response.json()["error"]["code"] == "malformed_upload"
        assert client.get(ANALYSES).json()["items"] == []


def test_list_paginates_duplicate_names_and_survives_restart(config):
    app = create_app(config)
    with TestClient(app) as client:
        first_raw, second_raw = record("normal blk_1"), record("no block")
        first = upload(client, first_raw).json()
        second = upload(client, second_raw).json()
        assert first["analysis_id"] != second["analysis_id"]
        first_summary = client.get(first["status_url"]).json()
        second_summary = client.get(second["status_url"]).json()
        assert first_summary["display_filename"] == second_summary["display_filename"]
        assert first_summary["source_sha256"] != second_summary["source_sha256"]
        assert second_summary["diagnostics"]["anomaly_proportion"] is None
        assert app.state.analysis_store.read_evidence(first["analysis_id"], 1) == first_raw
        assert app.state.analysis_store.read_evidence(second["analysis_id"], 1) == second_raw
    with TestClient(create_app(config)) as client:
        page = client.get(ANALYSES, params={"limit": 1}).json()
        assert page["items"] == [second_summary]
        assert client.get(ANALYSES, params={"limit": 1, "cursor": page["next_cursor"]}).json() == {
            "items": [first_summary], "next_cursor": None,
        }
        assert client.get(first["status_url"]).json() == first_summary
        assert client.get(f"{ANALYSES}/bad-id").status_code == 422
        assert client.get(f"{ANALYSES}/{'f' * 32}").status_code == 404
        assert client.get(ANALYSES, params={"limit": 101}).status_code == 422


@pytest.mark.parametrize("problem", ["outside", "unaligned", "truncated", "identity", "missing_line", "path"])
def test_direct_evidence_rejects_invalid_storage(config, problem):
    app = create_app(config)
    with TestClient(app) as client:
        identity = upload(client, record("normal blk_1")).json()["analysis_id"]
        store = app.state.analysis_store
        directory = store.root / identity
        if problem == "truncated":
            (directory / SOURCE_NAME).write_bytes(b"short")
        elif problem == "path":
            with connect_store(store.catalog) as connection, connection:
                connection.execute("UPDATE analyses SET source_path = '../elsewhere' WHERE analysis_id = ?", (identity,))
        else:
            with connect_store(directory / INDEX_NAME) as connection, connection:
                if problem == "outside":
                    connection.execute("UPDATE events SET raw_length = 999999")
                elif problem == "unaligned":
                    connection.execute("UPDATE events SET byte_offset = 1, raw_length = raw_length - 1")
                elif problem == "identity":
                    connection.execute("UPDATE source_identity SET parser_version = 'other'")
        with pytest.raises(ValueError, match="Evidence|Source|Physical"):
            store.read_evidence(identity, 2 if problem == "missing_line" else 1)


def test_failed_analysis_is_persisted_without_partial_results(config, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("private source path")

    monkeypatch.setattr(analysis_store, "build_index", fail)
    with TestClient(create_app(config), raise_server_exceptions=False) as client:
        response = upload(client, record("normal blk_1"))
        assert response.status_code == 500 and "private source path" not in response.text
        (failed,) = client.get(ANALYSES).json()["items"]
        assert failed["status"] == "failed" and failed["failure_code"] == "processing_failed"
        assert not (config.analysis_directory / failed["analysis_id"]).exists()


def test_restart_recovers_interrupted_jobs_and_preserves_unrelated_files(config):
    app = create_app(config)
    identity = "f" * 32
    with TestClient(app):
        store = app.state.analysis_store
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            AnalysisStore(config).start()
        with connect_store(store.catalog) as connection, connection:
            connection.execute(
                """INSERT INTO analyses(analysis_id, status, display_filename, created_at, parser_version,
                       normalization_version, model) VALUES (?, 'running', 'partial.log', ?, '', '', '{}')""",
                (identity, "2026-12-11T00:00:00Z"),
            )
        directory = store.root / identity
        directory.mkdir()
        (directory / STAGED_SOURCE).write_bytes(b"unfinished")
        (directory / "keep.txt").write_bytes(b"unrelated")
    with TestClient(create_app(config)):
        assert sorted(path.name for path in directory.iterdir()) == ["keep.txt"]
        with connect_store(config.analysis_directory / "catalog.sqlite3", read_only=True) as connection:
            row = connection.execute("SELECT status, failure_code FROM analyses WHERE analysis_id = ?", (identity,)).fetchone()
            assert tuple(row) == ("failed", "interrupted")


def test_upload_concurrency_is_bounded_while_reads_still_work(config, monkeypatch):
    app = create_app(config)
    entered, proceed = Event(), Event()
    original = AnalysisStore.run

    def pause(store, *args, **kwargs):
        entered.set()
        assert proceed.wait(10)
        return original(store, *args, **kwargs)

    monkeypatch.setattr(AnalysisStore, "run", pause)
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as worker:
        ongoing = worker.submit(upload, client, record("normal blk_1"))
        try:
            assert entered.wait(10)
            assert client.get("/api/v1/health").status_code == 200
            paused = upload(client, record("normal blk_2"))
            assert paused.status_code == 429 and paused.json()["error"]["code"] == "analysis_busy"
        finally:
            proceed.set()
        assert ongoing.result(timeout=10).status_code == 202
        assert upload(client, record("normal blk_2")).status_code == 202


def test_catalog_and_disk_safety_limits(config):
    with pytest.raises(ValidationError):
        Settings(default_page_size=101)
    with TestClient(create_app(config.model_copy(update={"max_stored_analyses": 1}))) as client:
        assert upload(client, record("normal blk_1")).status_code == 202
        response = upload(client, record("normal blk_2"))
        assert response.status_code == 507 and response.json()["error"]["code"] == "catalog_limit"
    with TestClient(create_app(config.model_copy(update={"min_storage_free_bytes": 2**60}))) as client:
        response = upload(client, record("normal blk_1"))
        assert response.status_code == 507 and response.json()["error"]["code"] == "insufficient_storage"


def test_analysis_storage_stays_outside_repo_and_frozen_artifacts(config):
    for path in (Path.cwd() / "analyses", config.bundle_directory / "analyses",
                 config.data_dir / "HDFS_v1" / "analyses"):
        with pytest.raises(ValueError, match="outside"):
            AnalysisStore(config.model_copy(update={"analysis_storage_dir": path}))
