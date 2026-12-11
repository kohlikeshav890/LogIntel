"""Exercise investigation, prediction and benchmark metadata with synthetic artifacts."""

import hashlib
import json

import anyio
import httpx2
import pytest
from fastapi.testclient import TestClient

from logintel.api.analysis_store import INDEX_NAME
from logintel.api.config import Settings
from logintel.api.main import create_app
from logintel.features.schema import json_identity
from logintel.ingestion.parser import PARSER_VERSION
from logintel.ingestion.session_store import connect_store
from logintel.ingestion.templates import NORMALIZATION_VERSION, template_identifier
from logintel.model_bundle import BUNDLE_MANIFEST
from logintel.training.final_evaluate import MANIFEST, RESULTS, write_json

ANALYSES = "/api/v1/analyses"
PREDICT = "/api/v1/predict"
EVALUATION = "/api/v1/evaluation"


@pytest.fixture
def config(bundle_fixture):
    directory, manifest, *_ = bundle_fixture
    return Settings(data_dir=directory.parent, model_bundle_path=directory.name, expected_bundle_id=manifest["bundle_id"],
                    max_record_bytes=128)


def _line(message: str, second: int = 1, ending: bytes = b"\n") -> bytes:
    return f"081110 0000{second:02} 1 INFO dfs.Test: {message}".encode() + ending


@pytest.fixture
def records():
    return [
        _line("anomaly blk_1", 1), _line("anomaly blk_2", 1),
        _line("anomaly blk_1", 2), _line("anomaly blk_2", 2),
        _line("anomaly blk_1", 3), _line("anomaly blk_2", 3),
        _line("anomaly blk_1", 4), _line("anomaly blk_2", 4),
        _line("normal blk_3", 2), _line("normal blk_3", 4),
        _line("Novel café blk_3 blk_3", 3, b"\r\n"),
        _line("multi blk_3 blk_4 blk_3", 5),
        b"invalid UTF-8 \xff\r\n",
        b"L" * 400_000 + b"\n",
        _line("no block", 6, b""),
    ]


def _upload(client, records):
    result = client.post(ANALYSES, files={"file": ("evidence.log", b"".join(records))})
    assert result.status_code == 202, result.text
    return result.json()["status_url"]


def test_sessions_are_sorted_filtered_and_page_context_survives_restart(config, records):
    with TestClient(create_app(config)) as client:
        root = _upload(client, records)
        other = _upload(client, [_line("normal blk_9")])
        url = root + "/sessions"
        first = client.get(url, params={"label": "anomalous", "limit": 1}).json()
        assert first["items"][0]["session_id"] == "blk_1"
        cursor = first["next_cursor"]
        for path, query in [
            (url, {"label": "normal", "cursor": cursor}),
            (url, {"label": "anomalous", "sort": "event_count", "cursor": cursor}),
            (url, {"label": "anomalous", "direction": "asc", "cursor": cursor}),
            (other + "/sessions", {"label": "anomalous", "cursor": cursor}),
            (url, {"label": "anomalous", "cursor": "invalid"}),
        ]:
            response = client.get(path, params=query)
            assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_cursor"
        assert client.get(url, params={"limit": 101}).status_code == 422
        assert client.get(url, params={"direction": "DROP TABLE"}).status_code == 422
        assert client.get(url, params={"label": "normal"}).json()["items"][0]["session_id"] == "blk_3"
        unscorable, = client.get(url, params={"label": "unscorable"}).json()["items"]
        assert unscorable["session_id"] == "blk_4" and unscorable["score"] is unscorable["label"] is None
        for direction, expected in (("asc", ["blk_3", "blk_1", "blk_2", "blk_4"]),
                                    ("desc", ["blk_1", "blk_2", "blk_3", "blk_4"])):
            response = client.get(url, params={"direction": direction}).json()
            assert [item["session_id"] for item in response["items"]] == expected
        assert [item["session_id"] for item in client.get(url, params={"sort": "event_count", "direction": "asc"}).json()["items"]
                ] == ["blk_4", "blk_3", "blk_1", "blk_2"]
        assert client.get(url, params={"sort": "observed_timestamp"}).json()["items"][0]["session_id"] == "blk_3"
        assert client.get(url, params={"session_id": "blk_2"}).json()["items"][0]["session_id"] == "blk_2"
        assert client.get(other + "/sessions/blk_3").status_code == 404
    with TestClient(create_app(config)) as client:
        rest = client.get(url, params={"label": "anomalous", "cursor": cursor}).json()
        assert rest["next_cursor"] is None
        assert rest["items"][0]["session_id"] == "blk_2"
        assert rest["items"][0]["score"] == first["items"][0]["score"]
        assert client.get(root + "/logs", params={"session_id": "blk_3"}).status_code == 200


def test_detail_preserves_counts_provenance_and_associations(config, records):
    app = create_app(config)
    with TestClient(app) as client:
        root = _upload(client, records)
        path = root + "/sessions/blk_3"
        first = client.get(path, params={"template_limit": 1}).json()
        last = client.get(path, params={"template_cursor": first["next_template_cursor"]}).json()
        templates = first["templates"] + last["templates"]
        assert last["next_template_cursor"] is None
        assert {(item["normalized_template"], item["event_count"], item["known"]) for item in templates} == {
            ("normal <BLOCK>", 2, True), ("Novel café <BLOCK> <BLOCK>", 1, False),
        }
        assert first["severity_counts"] == {"INFO": 3}
        assert first["eligible_event_count"] == 3 and first["distinct_template_count"] == 2
        assert first["unknown_template_event_count"] == 1 and first["excluded_evidence_count"] == 1
        assert first["observed_duration_seconds"] == 3
        assert first["last_observed_timestamp"].endswith("00:00:05")
        assert first["last_eligible_timestamp"].endswith("00:00:04")
        assert first["source_bytes"] == len(b"".join(records))
        assert first["source_sha256"] == hashlib.sha256(b"".join(records)).hexdigest()
        assert first["model"]["bundle_id"] == config.expected_bundle_id
        assert first["multi_block_evidence"] == [{
            "line_number": 12, "associated_block_ids": ["blk_3", "blk_4"],
            "association_count": 2, "associations_truncated": False,
        }]
        assert client.get(root + "/sessions/blk_1", params={"template_cursor": first["next_template_cursor"]}).status_code == 422
        unscorable = client.get(root + "/sessions/blk_4").json()
        assert unscorable["status"] == "unscorable" and unscorable["first_eligible_timestamp"] is None
        assert unscorable["score"] is unscorable["label"] is None
        directory = app.state.analysis_store.root / first["analysis_id"]
        with connect_store(directory / INDEX_NAME, read_only=True) as connection:
            stored = connection.execute("SELECT anomaly_score, label FROM sessions WHERE block_id = 'blk_3'").fetchone()
        assert tuple(stored) == (first["score"], first["label"])


def test_evidence_filters_and_exact_byte_index(config, records):
    app = create_app(config)
    with TestClient(app) as client:
        root = _upload(client, records)
        url = root + "/logs"
        query = {"session_id": "blk_3", "eligible": True}
        first = client.get(url, params={**query, "limit": 2}).json()
        second = client.get(url, params={**query, "cursor": first["next_cursor"]}).json()
        for item, number in zip(first["items"] + second["items"], (9, 10, 11), strict=True):
            raw = records[number - 1]
            assert item["record_id"] == item["line_number"] == number
            assert item["raw_length"] == item["preview_bytes"] == len(raw)
            assert item["byte_offset"] == sum(map(len, records[:number - 1]))
            assert item["raw_text_preview"].encode() == raw and item["preview_truncated"] is False
            assert app.state.analysis_store.read_evidence(first["analysis_id"], number) == raw
        assert second["next_cursor"] is None
        record = second["items"][0]
        assert record["associated_block_ids"] == ["blk_3"]
        assert record["template"]["component"] == "dfs.Test"
        assert client.get(url, params={"template_id": record["template"]["template_id"], "severity": "INFO"}
                          ).json()["items"] == [record]
        shared, = client.get(url, params={"session_id": "blk_4", "exclusion_reason": "multiple_blocks"}).json()["items"]
        assert shared["associated_block_ids"] == ["blk_3", "blk_4"] and shared["eligible"] is False
        failed = client.get(url, params={"parse_status": "failed"}).json()["items"]
        assert [item["line_number"] for item in failed] == [13, 14]
        assert failed[0]["template"] is None and failed[0]["timestamp"] is None
        assert "\ufffd" in failed[0]["raw_text_preview"] and failed[0]["raw_text_preview"].endswith("\r\n")
        no_block, = client.get(url, params={"exclusion_reason": "no_block"}).json()["items"]
        assert no_block["raw_text_preview"].encode() == records[-1]
        assert client.get(url, params={"session_id": "blk_99"}).status_code == 404
        assert client.get(url, params={"cursor": first["next_cursor"]}).status_code == 422


def test_evidence_preview_stays_bounded_for_oversize_records(config, records):
    limited = config.model_copy(update={"max_evidence_preview_bytes": 16, "max_evidence_page_bytes": 20})
    with TestClient(create_app(limited)) as client:
        root = _upload(client, records)
        query = {"parse_status": "failed"}
        page = client.get(root + "/logs", params=query).json()
        assert page["returned_preview_bytes"] == 20
        assert [record["preview_bytes"] for record in page["items"]] == [16, 4]
        giant = page["items"][1]
        assert giant["raw_text_preview"] == "L" * 4 and giant["raw_length"] == len(records[13])
        assert giant["preview_truncated"] is True and giant["exclusion_reason"] == "record_too_long"
        assert page["next_cursor"] is None
        assert page["retrieval"] == {"records_read": 2, "logical_bytes_read": 24, "read_calls": 6}
        page = client.get(root + "/logs").json()
        assert page["next_cursor"] and len(page["items"]) == 2
        rest = client.get(root + "/logs", params={"cursor": page["next_cursor"]}).json()
        assert rest["items"][0]["line_number"] == 3


def test_inconsistent_index_and_incomplete_analysis_errors_are_sanitized(config, records):
    app = create_app(config)
    with TestClient(app) as client:
        root = _upload(client, records)
        store = app.state.analysis_store
        identity = root.rsplit("/", 1)[-1]
        with connect_store(store.root / identity / INDEX_NAME) as connection, connection:
            connection.execute("UPDATE events SET raw_length = 9999999 WHERE line_number = 1")
        response = client.get(root + "/logs")
        assert response.status_code == 500 and response.json()["error"]["code"] == "evidence_unavailable"
        assert "9999999" not in response.text and str(store.root) not in response.text
        with connect_store(store.catalog) as connection, connection:
            connection.execute("UPDATE analyses SET status = 'running' WHERE analysis_id = ?", (identity,))
        assert client.get(root + "/sessions").status_code == 409
        assert client.get(root + "/logs").status_code == 409


def _aggregate_request():
    return {
        "schema_version": "2", "session_id": "blk_1", "complete": True,
        "parser_version": PARSER_VERSION, "normalization_version": NORMALIZATION_VERSION,
        "first_timestamp": "2008-11-10T00:00:01", "last_timestamp": "2008-11-10T00:00:04", "eligible_event_count": 4,
        "template_counts": [{"template_id": template_identifier("dfs.Test", "anomaly <BLOCK>"), "count": 4}],
        "severity_counts": [{"severity": "INFO", "count": 4}],
    }


def test_structured_predictions_match_persisted_and_frozen_threshold(config, records):
    with TestClient(create_app(config)) as client:
        root = _upload(client, records)
        detail = client.get(root + "/sessions/blk_1").json()
        aggregate = _aggregate_request()
        v1 = {"schema_version": "1", "session_id": "blk_1", "complete": True, "events": [
            {"timestamp": f"2008-11-10T{hour:02}:00:{second:02}{offset}", "level": "INFO",
             "component": "dfs.Test", "message": "anomaly blk_1"}
            for second, hour, offset in ((1, 2, "+02:00"), (2, 1, "+01:00"), (3, 0, "Z"), (4, 5, "+05:00"))
        ]}
        response = client.post(PREDICT, json=aggregate)
        assert response.status_code == 200, response.text
        assert client.post(PREDICT, json=v1).json() == {**response.json(), "schema_version": "1"}
        result = response.json()
        assert result["score"] == result["threshold"] == detail["score"] == detail["model"]["threshold"]
        assert result["label"] == detail["label"] == "anomalous"
        assert result["feature_schema_id"] == detail["model"]["feature_schema_id"]
        aggregate["first_timestamp"] = "2008-11-10T02:00:01+02:00"
        aggregate["last_timestamp"] = "2008-11-10T01:00:04+01:00"
        assert client.post(PREDICT, json=aggregate).json() == result
        aggregate["template_counts"] = [{"template_id": "d" * 64, "count": 4}, {"template_id": "f" * 64, "count": 0}]
        unfamiliar = client.post(PREDICT, json=aggregate).json()
        assert unfamiliar["unknown_template_event_count"] == 4 and unfamiliar["unknown_template_count"] == 1
        assert unfamiliar["unknown_template_event_proportion"] == 1.0
        assert len(client.get(ANALYSES).json()["items"]) == 1


@pytest.mark.parametrize(("field", "value", "code"), [
    ("eligible_event_count", True, "invalid_request"),
    ("eligible_event_count", 4.0, "invalid_request"),
    ("eligible_event_count", -1, "invalid_request"),
    ("eligible_event_count", 2**24 + 1, "invalid_request"),
    ("eligible_event_count", 0, "invalid_request"),
    ("eligible_event_count", 5001, "too_many_events"),
    ("template_counts", [{"template_id": "d" * 64, "count": False}], "invalid_request"),
    ("template_counts", [{"template_id": "d" * 64, "count": 1.5}], "invalid_request"),
    ("template_counts", [{"template_id": "not-a-digest", "count": 4}], "invalid_request"),
    ("template_counts", [{"template_id": "d" * 64, "count": 2}] * 2, "duplicate_counts"),
    ("severity_counts", [{"severity": "INFO", "count": 3}], "count_mismatch"),
    ("severity_counts", [{"severity": "INFO", "count": -1}], "invalid_request"),
    ("parser_version", "old", "incompatible_versions"),
    ("normalization_version", "old", "incompatible_versions"),
    ("schema_version", "unsupported", "invalid_request"),
    ("first_timestamp", 1234567890, "invalid_request"),
    ("first_timestamp", "2008-11-10T00:00:01Z", "invalid_timestamps"),
    ("last_timestamp", "2008-11-10T00:00:00", "invalid_timestamps"),
    ("complete", False, "incomplete_session"),
])
def test_structured_aggregate_rejects_invalid_input(config, field, value, code):
    with TestClient(create_app(config)) as client:
        request = {**_aggregate_request(), field: value}
        result = client.post(PREDICT, json=request)
        assert result.status_code == (413 if code == "too_many_events" else 422), result.text
        assert result.json()["error"]["code"] == code


def test_structured_event_validation_and_request_size(config):
    request = {"schema_version": "1", "session_id": "blk_1", "complete": True, "events": [
        {"timestamp": "2008-11-10T01:00:00+01:00", "level": "INFO", "component": "dfs.Test", "message": "anomaly blk_1"},
        {"timestamp": "2008-11-10T02:00:00+02:00", "level": "INFO", "component": "dfs.Test", "message": "anomaly blk_1"},
    ]}
    with TestClient(create_app(config)) as client:
        assert client.post(PREDICT, json=request).status_code == 200
        for field, value, error in [
            ("timestamp", "2008-11-10T02:00:00", "invalid_timestamps"),
            ("timestamp", "2008-11-10T02:00:00+03:00", "invalid_timestamps"),
            ("message", "anomaly blk_1 blk_2", "invalid_membership"),
        ]:
            change = {**request, "events": [request["events"][0], {**request["events"][1], field: value}]}
            result = client.post(PREDICT, json=change)
            assert result.status_code == 422 and result.json()["error"]["code"] == error
        assert client.post(PREDICT, content=b"{}", headers={"Content-Type": "text/plain"}).status_code == 415
        malformed = client.post(PREDICT, content=b"{", headers={"Content-Type": "application/json"})
        assert malformed.status_code == 400 and malformed.json()["error"]["code"] == "invalid_json"
        nonfinite = {**_aggregate_request(), "eligible_event_count": float("inf")}
        bad_number = client.post(PREDICT, content=json.dumps(nonfinite), headers={"Content-Type": "application/json"})
        assert bad_number.status_code == 422 and bad_number.json()["error"]["code"] == "invalid_request"
    app = create_app(config.model_copy(update={"max_prediction_bytes": 16}))

    async def chunks():
        yield b'{"schema'
        yield b'_version":"2"}'

    async def check_bound():
        async with app.router.lifespan_context(app), httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://localhost",
        ) as client:
            headers = {"Content-Type": "application/json"}
            early = await client.post(PREDICT, content=b"{}", headers={**headers, "Content-Length": "17"})
            streamed = await client.post(PREDICT, content=chunks(), headers={**headers, "Content-Length": "3"})
            for response in (early, streamed):
                assert response.status_code == 413, response.text
                assert response.json()["error"]["code"] == "request_too_large"

    anyio.run(check_bound)


def test_evaluation_bundle_only_returns_benchmark_metrics(config, bundle_fixture):
    _, manifest, *_ = bundle_fixture
    identity = manifest["identity"]
    with TestClient(create_app(config)) as client:
        response = client.get(EVALUATION)
        assert response.status_code == 200
        report = response.json()
        assert report["evaluation_id"] == identity["evaluation_id"]
        assert report["protocol"] == identity["configuration"]["evaluation_protocol"]
        assert report["bundle_id"] == manifest["bundle_id"]
        assert report["comparisons_status"] == "unavailable" and report["comparisons"] is None
        for part in ("validation", "test"):
            assert report[part] == {key: identity[part][key] for key in report[part]}
        assert client.get("/openapi.json").json()["paths"][PREDICT]["post"]["requestBody"]["content"]["application/json"]


def test_optional_comparisons_are_pinned_and_corruption_isolated(config, bundle_fixture):
    directory, manifest, *_ = bundle_fixture
    identity = manifest["identity"]
    release = config.evaluation_directory
    release.mkdir(parents=True)
    primary = {
        "model_id": "logistic_balanced", "feature_configuration": "A", "roles": ["principal_detector"],
        "decision_policy": identity["decision_policy"], "validation": identity["validation"],
        "test": identity["test"], "experiment_id": identity["experiment_id"],
        "subgroups": {"seen": identity["test"], "unseen": identity["test"]},
    }
    others = [
        {**primary, "experiment_id": f"{i:064x}", "model_id": "statistical_rarity",
         "decision_policy": {"kind": "score_gte", "threshold": 12.0}}
        for i in range(1, 8)
    ]
    write_json(release / RESULTS, {
        "plan_id": identity["plan_id"], "partition": "test", "primary_protocol": "chronological_v1",
        "protocols": {"chronological_v1": [primary, *others[:3]], "stratified_v1": others[3:]},
    })
    raw = (release / RESULTS).read_bytes()
    report_identity = {"schema_version": 1, "plan_id": identity["plan_id"],
                       "files": {RESULTS: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}}}
    identity["evaluation_id"] = json_identity(report_identity)
    write_json(release / MANIFEST, {**report_identity, "evaluation_id": identity["evaluation_id"],
                                    "verification_status": "verified"})
    manifest["bundle_id"] = json_identity(identity)
    write_json(directory / BUNDLE_MANIFEST, manifest)
    settings = config.model_copy(update={"expected_bundle_id": manifest["bundle_id"]})
    with TestClient(create_app(settings)) as client:
        report = client.get(EVALUATION).json()
        assert report["comparisons_status"] == "available" and len(report["comparisons"]) == 8
        assert report["comparisons"][1]["decision_policy"]["threshold"] == 12.0
        assert report["comparisons"][0]["subgroups"]["seen"] == report["test"]
    (release / RESULTS).write_bytes(raw + b" ")
    with TestClient(create_app(settings)) as client:
        report = client.get(EVALUATION).json()
        assert report["comparisons_status"] == "invalid" and report["comparisons"] is None
        assert report["validation"]["rows"] == identity["validation"]["rows"]
