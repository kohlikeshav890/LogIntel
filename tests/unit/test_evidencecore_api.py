"""Test the EvidenceCore HTTP boundary with the actual offline engine and synthetic models."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import anyio
import httpx2
import pytest
from fastapi.testclient import TestClient

from logintel.api.analysis_store import SOURCE_NAME
from logintel.api.config import Settings
from logintel.api.evidencecore_schemas import REFERENCE_LIMIT
from logintel.api.main import create_app
from logintel.explainability import planner
from logintel.explainability.evidence import Receipt
from logintel.explainability.limits import Limits
from logintel.ingestion.session_store import connect_store

ROOT = "/api/v1/analyses"
OPTIONS = {"trust": "trusted-local", "budget": "standard"}


def line(message):
    return f"081109 203518 143 INFO dfs.Test: {message}\n".encode()


def run(client, url, block, **options):
    return client.post(f"{url}/sessions/{block}/evidencecore", json={**OPTIONS, **options})


def upload(client, records):
    result = client.post(ROOT, files={"file": ("synthetic.log", b"".join(records))})
    assert result.status_code == 202, result.text
    return result.json()["status_url"]


@pytest.fixture
def app(evidencecore_bundle):
    bundle, manifest, *_ = evidencecore_bundle
    return create_app(Settings(data_dir=bundle.parent, model_bundle_path=bundle.name,
                               expected_bundle_id=manifest["bundle_id"], min_storage_free_bytes=0))


@pytest.fixture
def inputs(app):
    with TestClient(app) as client:
        records = [line("anomaly blk_630")]*5 + [line("anomaly blk_631")]*4 + [line("normal blk_631")]*3
        records += [line("normal blk_632"), line("unknown blk_632"), line("multi blk_631 blk_633")]
        url = upload(client, records)
        yield client, url


@pytest.mark.parametrize(("block", "label", "mode", "total"), [
    ("blk_630", "anomalous", "partial", 5),
    ("blk_631", "normal", "partial", 7),
    ("blk_632", "normal", "index_only", 2),
])
def test_verified_modes_projection_and_threshold(inputs, block, label, mode, total, monkeypatch):
    client, url = inputs
    calls = []
    original = planner.verify

    def observe(*args, **kwargs):
        verified = original(*args, **kwargs)
        calls.append(verified["status"])
        return verified

    monkeypatch.setattr(planner, "verify", observe)
    reply = run(client, url, block)
    assert reply.status_code == 200, reply.text
    assert reply.headers["Cache-Control"] == "no-store"
    item = reply.json()
    assert calls == ["verified"]
    assert item["status"] == "certified", item
    assert item["prediction"]["label"] == label and item["prediction"]["exact_parity"]
    session = client.get(f"{url}/sessions/{block}").json()
    assert item["prediction"]["score"].hex() == item["prediction"]["score_hex"] == session["score"].hex()
    assert item["prediction"]["threshold"].hex() == item["prediction"]["threshold_hex"] == session["model"]["threshold"].hex()
    assert item["binding"]["bundle_id"] == session["model"]["bundle_id"]
    assert item["binding"]["feature_schema_id"] == session["model"]["feature_schema_id"]
    assert item["binding"]["source_sha256"] == session["source_sha256"]
    assert item["proof"]["independent_replay"] == "verified"
    assert item["proof"]["completions"] >= 1
    assert item["evidence"]["mode"] == mode and item["evidence"]["eligible_records"] == total
    count = item["evidence"]["selected_records"]
    assert item["evidence"]["omitted_records"] == total - count
    if mode == "partial":
        assert 0 < count < total
        record = item["evidence"]["references"][0]
        exact = client.get(f"{url}/logs", params={"session_id": block, "record_id": record["line"]}).json()
        assert [row["record_id"] for row in exact["items"]] == [record["line"]]
        assert exact["items"][0]["raw_length"] == record["length"]
    else:
        assert count == item["evidence"]["selected_bytes"] == 0
        assert item["execution"]["generation"]["logical_bytes"] == 0
    attribution = item["contributions"]
    assert attribution["unknown"]["logit_delta"] == 0
    assert attribution["absolute_logit_difference"] < 1e-12
    if block == "blk_631":
        assert attribution["positive"][0]["count"] == 4
        assert attribution["positive"][0]["logit_delta"] > 0
        assert attribution["negative"][0]["count"] == 3
        assert attribution["negative"][0]["logit_delta"] < 0


def test_replay_failure_never_emits_witness_or_proof(inputs, monkeypatch):
    client, url = inputs

    def fail(*args, **kwargs):
        return {"witness_id": None, "status": "integrity_failure", "causes": ["C:\\private\\debug"],
                "execution": Receipt("test").document("failed")}

    monkeypatch.setattr(planner, "verify", fail)
    reply = run(client, url, "blk_630")
    assert reply.status_code == 200
    assert reply.json()["status"] == "integrity_failure"
    assert "private" not in reply.text
    assert "proof" not in reply.json() and "witness_id" not in reply.json()


def test_full_fallback_limits_and_response_truncation(app):
    with TestClient(app) as client:
        records = [line("anomaly blk_630")] * 2049
        url = upload(client, records)
        reply = run(client, url, "blk_630")
        assert reply.status_code == 200, reply.text
        result = reply.json()
        assert result["status"] == "certified"
        assert result["evidence"]["mode"] == "full"
        assert result["evidence"]["selected_records"] == 2049
        assert result["evidence"]["omitted_records"] == 0
        assert result["evidence"]["references_truncated"]
        assert len(result["evidence"]["references"]) == REFERENCE_LIMIT
        assert len(reply.content) <= 12 * 1024
        assert result["proof"]["method"] == "singleton" and result["proof"]["completions"] == 1
        assert result["execution"]["fallback_reason"]
        denied = run(client, url, "blk_630", budget="budgeted").json()
        assert denied["status"] == "budget_exhausted" and "proof" not in denied
        strict_denied = run(client, url, "blk_630", trust="whole-source-hash", budget="budgeted").json()
        assert strict_denied["status"] == "budget_exhausted"
        assert strict_denied["trust"] == "whole-source-hash"
        assert strict_denied["execution"]["generation"]["hash_calls"] == 0


def test_resource_scope_input_validation_and_unscorable(inputs, app):
    client, url = inputs
    other = upload(client, [line("normal blk_634")])
    assert run(client, other, "blk_630").status_code == 404
    assert run(client, ROOT + "/" + "b" * 32, "blk_630").status_code == 404
    assert run(client, ROOT + "/invalid", "blk_630").status_code == 422
    assert run(client, url, "incorrect").status_code == 422
    for override in ({"trust": "off"}, {"budget": "arbitrary"}, {"counts": [2]}, {"source": "somewhere"}):
        assert run(client, url, "blk_630", **override).status_code == 422
    path = f"{url}/sessions/blk_630/evidencecore"
    assert client.post(path, json=None).status_code == 415
    assert client.post(path, content="bad json", headers={"Content-Type": "application/json"}).status_code == 400
    large = client.post(path, content=b" " * 1025, headers={"Content-Type": "application/json"})
    assert large.status_code == 413
    assert run(client, url, "blk_633").json()["status"] == "unscorable"
    with connect_store(app.state.analysis_store.catalog) as connection, connection:
        connection.execute("UPDATE analyses SET status = 'running' WHERE analysis_id = ?", (other.rsplit("/", 1)[1],))
    assert run(client, other, "blk_634").status_code == 409


def test_streamed_json_limit(inputs, app):
    _, url = inputs

    async def chunks():
        yield b'{"trust": "trusted-local",'
        yield b" " * 700
        yield b" " * 400
        yield b'"budget": "standard"}'

    async def request():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(f"{url}/sessions/blk_630/evidencecore", content=chunks(),
                                     headers={"Content-Type": "application/json", "Content-Length": "50"})

    assert anyio.run(request).status_code == 413


def test_strict_hash_counter_and_corruption(inputs, app):
    client, url = inputs
    strict = run(client, url, "blk_632", trust="whole-source-hash").json()
    assert strict["status"] == "certified"
    for stage in ("generation", "replay"):
        assert strict["execution"][stage]["hash_bytes"] == strict["binding"]["source_bytes"]
        assert strict["execution"][stage]["hash_calls"] == 1
    source = app.state.analysis_store.root / url.rsplit("/", 1)[1] / SOURCE_NAME
    original = source.stat()
    source.write_bytes(source.read_bytes().replace(b"unknown blk_632", b"unseen! blk_632"))
    os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert run(client, url, "blk_632").json()["status"] == "certified"
    changed = run(client, url, "blk_632", trust="whole-source-hash").json()
    assert changed["status"] == "integrity_failure" and changed["execution"]["generation"]["hash_calls"] == 1


def test_numerical_ambiguity_maps_to_distinct_state(inputs, monkeypatch):
    client, url = inputs
    original = planner.generate

    def limited(*args, **kwargs):
        return original(*args, **(kwargs | {"limits": Limits(completions=1),
                                            "planner": planner.Planner(max_rounds=0, fallback=False)}))

    monkeypatch.setattr(planner, "generate", limited)
    result = run(client, url, "blk_630").json()
    assert result["status"] == "numerical_ambiguity" and "proof" not in result


def test_one_active_investigation_and_upload_exclusion(inputs, monkeypatch):
    client, url = inputs
    started, release = Event(), Event()
    original = planner.generate

    def held(*args, **kwargs):
        started.set()
        assert release.wait(20)
        return original(*args, **kwargs)

    monkeypatch.setattr(planner, "generate", held)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(run, client, url, "blk_630")
        try:
            assert started.wait(10)
            assert run(client, url, "blk_631").status_code == 429
            upload_busy = client.post(ROOT, files={"file": ("synthetic.log", line("normal blk_639"))})
            assert upload_busy.status_code == 429
            assert client.get("/api/v1/health").status_code == 200
        finally:
            release.set()
        assert pending.result(20).json()["status"] == "certified"
    assert run(client, url, "blk_631").json()["status"] == "certified"


def test_active_upload_blocks_investigation(inputs, app, monkeypatch):
    client, url = inputs
    started, release = Event(), Event()
    original = app.state.analysis_store.run

    def held(*args, **kwargs):
        started.set()
        assert release.wait(20)
        return original(*args, **kwargs)

    monkeypatch.setattr(app.state.analysis_store, "run", held)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(upload, client, [line("normal blk_639")])
        try:
            assert started.wait(10)
            assert run(client, url, "blk_630").status_code == 429
        finally:
            release.set()
        assert pending.result(20).startswith(ROOT)


@pytest.mark.parametrize("active", ["investigation", "upload"])
def test_cancelled_request_keeps_slot_and_shutdown_waits_for_worker(app, monkeypatch, active):
    entered, release, completed = Event(), Event(), Event()

    async def exercise():
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
        store = app.state.analysis_store
        real_close = store.close
        shutdown = pending = None

        def close():
            assert completed.is_set()
            real_close()

        try:
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client:
                records = {"file": ("synthetic.log", line("normal blk_639"))}
                initial = await client.post(ROOT, files=records)
                assert initial.status_code == 202
                route = f"{initial.json()['status_url']}/sessions/blk_639/evidencecore"
                original = planner.generate if active == "investigation" else store.run

                def held(*args, **kwargs):
                    entered.set()
                    assert release.wait(10)
                    result = original(*args, **kwargs)
                    completed.set()
                    return result

                if active == "investigation":
                    monkeypatch.setattr(planner, "generate", held)
                    pending = asyncio.create_task(client.post(route, json=OPTIONS))
                    limiter = app.state.evidencecore_slot
                else:
                    monkeypatch.setattr(store, "run", held)
                    pending = asyncio.create_task(client.post(ROOT, files=records))
                    limiter = app.state.analysis_slots
                assert await asyncio.to_thread(entered.wait, 5)
                pending.cancel()
                await asyncio.sleep(0)
                pending.cancel()
                assert limiter.borrowed_tokens == 1
                contested = await (client.post(ROOT, files=records) if active == "investigation"
                                   else client.post(route, json=OPTIONS))
                assert contested.status_code == 429
                monkeypatch.setattr(store, "close", close)
                shutdown = asyncio.create_task(lifespan.__aexit__(None, None, None))
                await asyncio.sleep(0)
                assert not shutdown.done() and not completed.is_set()
        finally:
            release.set()
            if pending is not None:
                with pytest.raises(asyncio.CancelledError):
                    await pending
            if shutdown is not None:
                await shutdown
            else:
                await lifespan.__aexit__(None, None, None)
        assert completed.is_set()
        assert limiter.borrowed_tokens == 0

    asyncio.run(exercise())
