"""Synthetic inputs for shared, sparse feature extraction and artifact verification."""

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from scipy.sparse import csr_matrix, load_npz

from logintel.features import feature_cli, feature_store, split_cli, splitting
from logintel.features.extraction import (
    FeatureInput,
    transform_session,
    transform_sessions,
)
from logintel.features.matrix import matrix_identity, validate_matrix
from logintel.features.schema import (
    FeatureSchema,
    Template,
    Vocabulary,
    json_identity,
    load_schema,
)
from logintel.ingestion import dataset, sessionize
from logintel.ingestion.parser import iter_log_file
from logintel.ingestion.sessions import SessionBatch
from logintel.ingestion.templates import template_identifier

BASE = datetime(2008, 11, 10)
T1, T2, T3, T4 = (str(i) * 64 for i in range(1, 5))


def _schema(configuration):
    return FeatureSchema(Vocabulary((Template(T1), Template(T2))), "chronological", "a" * 64, configuration)


def _session():
    return FeatureInput({T1: 2, T3: 2, T4: 1}, {"INFO": 2, "WARN": 2, "ERROR": 1}, 5,
                        BASE, BASE + timedelta(seconds=7))


def _row(matrix):
    return dict(zip(matrix.indices.tolist(), matrix.data.tolist(), strict=True))


def test_shared_unknown_counts_and_all_feature_configurations():
    aggregate = _session()
    schema = _schema("B")
    before = schema.document()
    a, b, c = (_row(transform_session(aggregate, _schema(name))) for name in "ABC")
    assert a == {0: 2, 2: 3}
    assert b == {**a, 3: 5, 4: 3, 5: 2, 6: pytest.approx(0.4), 7: 1, 8: 7}
    assert c == {index: value for index, value in b.items() if index != 8}
    assert _row(transform_session(replace(aggregate, last_timestamp=BASE), schema)) == c
    assert sum(a.values()) == aggregate.event_count
    assert schema.document() == before
    with pytest.raises(TypeError):
        schema.vocabulary.indices[T3] = 2


@pytest.mark.parametrize(("replacement", "message"), [
    ({"event_count": 0}, "exact float32"),
    ({"event_count": True}, "positive integers"),
    ({"event_count": 2**24 + 1}, "exact float32"),
    ({"event_count": float("inf")}, "positive integers"),
    ({"template_counts": {T1: float("nan")}}, "positive integers"),
    ({"template_counts": {T1: 0}}, "exact float32"),
    ({"template_counts": {"invalid": 5}}, "canonical SHA-256"),
    ({"template_counts": {T1: 4}}, "template counts must sum"),
    ({"severity_counts": {"WARN": 4}}, "Severity counts must sum"),
    ({"severity_counts": {"INFO": -1, "WARN": 6}}, "exact float32"),
    ({"last_timestamp": BASE - timedelta(seconds=1)}, "nonnegative observed duration"),
    ({"last_timestamp": BASE.replace(tzinfo=UTC)}, "timezone-naive"),
])
def test_invalid_aggregates_are_rejected(replacement, message):
    with pytest.raises(ValueError, match=message):
        transform_session(replace(_session(), **replacement), _schema("B"))


def test_canonical_sparse_matrix_and_semantic_identity(tmp_path):
    schema = _schema("B")
    original = transform_sessions((_session(), _session()), schema)
    validate_matrix(original, schema, 2)
    assert original.shape == (2, 9) and original.dtype == np.float32 and original.has_canonical_format
    alternate = original.copy()
    alternate.indices = alternate.indices.astype(np.int64)
    alternate.indptr = alternate.indptr.astype(np.int64)
    assert matrix_identity(original) == matrix_identity(alternate)
    alternate.data[0] = np.nan
    with pytest.raises(dataset.DatasetError, match="finite and positive"):
        validate_matrix(alternate, schema, 2)

    path = tmp_path / "schema.json"
    document = schema.document()
    path.write_text(json.dumps(document), encoding="utf-8")
    assert load_schema(path, protocol="chronological", split_id="a" * 64) == schema
    with pytest.raises(ValueError, match="incompatible"):
        load_schema(path, split_id="b" * 64)
    for key, value, message in (("schema_version", 2, "Unsupported"), ("unknown_index", 0, "canonical schema")):
        modified = {**document, key: value}
        path.write_text(json.dumps(modified), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            load_schema(path)
    document["columns"][1]["name"] = document["columns"][0]["name"]
    document.pop("schema_id")
    path.write_text(json.dumps({**document, "schema_id": json_identity(document)}), encoding="utf-8")
    with pytest.raises(ValueError, match="canonical schema"):
        load_schema(path)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "data"
    folder = root / dataset.DATASET_FOLDER
    folder.mkdir(parents=True)
    operations = {2: "Boundary", 12: "Validation", 17: "TestOnly"}
    log = b"".join(f"081110 0000{i:02} 1 INFO dfs.Test: {operations.get(i, 'Received')} blk_{i:02}\n".encode()
                   for i in range(1, 21))
    log += (b"081110 000001 23 WARN dfs.Test: Received blk_01\n"
            b"081110 000005 23 ERROR dfs.Test: Received blk_03\n"
            b"081110 000013 23 WARN dfs.Test: Boundary blk_02\n"
            b"081110 000012 23 WARN dfs.Test: ValidationSecond blk_12\n")
    labels = b"BlockId,Label\n" + b"".join(
        f"blk_{i:02},{'Normal' if i % 2 else 'Anomaly'}\n".encode() for i in range(1, 21))
    files = {}
    for name, content in zip(dataset.REQUIRED, (log, labels), strict=True):
        (folder / name).write_bytes(content)
        files[name] = {"path": name, "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    (folder / dataset.MANIFEST).write_text(json.dumps({
        "schema_version": 1, "verification_status": "passed", "dataset": {"name": "LogHub HDFS", "version": "v1"},
        "files": files, "statistics": {"raw_log_lines": len(log.splitlines())},
    }), encoding="utf-8")
    database = root / "sessions.sqlite3"
    report = root / "sessions_report.json"
    splits = root / "splits"
    sessionize.build_database(root, database, report, batch_size=3)
    split_cli.build_splits(root, database, report, splits, splitting.PROTOCOLS, 42)
    return root, database, report, splits


def _cli_args(source, output):
    root, database, report, splits = source
    return ["--data-dir", str(root), "--database", str(database), "--report", str(report),
            "--splits", str(splits), "--output", str(output)]


def test_synthetic_cli_smoke_and_raw_to_sqlite_inference_parity(source, tmp_path, monkeypatch):
    def reject_dense(*args, **kwargs):
        pytest.fail("Sparse features must stay sparse")

    monkeypatch.setattr(csr_matrix, "toarray", reject_dense)
    monkeypatch.setattr(csr_matrix, "todense", reject_dense)
    output = tmp_path / "features"
    args = _cli_args(source, output)
    assert feature_cli.main(args) == 0
    raw = source[0] / dataset.DATASET_FOLDER / "HDFS.log"
    memory = SessionBatch()
    for record in iter_log_file(raw):
        memory.add(record)
    assert len(memory.templates) == 5
    chron_vocab = None
    for protocol in splitting.PROTOCOLS:
        folder = output / splitting.PROTOCOL_VERSIONS[protocol]
        all_values = {}
        for configuration in "ABC":
            bundle = folder / f"feature_set_{configuration.lower()}"
            schema = load_schema(bundle / "feature_schema.json")
            ids = tuple(schema.vocabulary.indices)
            assert ids == tuple(sorted(ids))
            if protocol == "chronological":
                chron_vocab = ids
                assert ids == (template_identifier("dfs.Test", "Received <BLOCK>"),)
            else:
                assert chron_vocab != ids
            for part in splitting.PARTITIONS:
                rows = (folder / "shared" / f"rows_{part}.txt").read_text(encoding="ascii").splitlines()
                assert rows == sorted(set(rows))
                if protocol == "chronological":
                    assert "blk_02" not in rows
                expected = transform_sessions((FeatureInput.from_aggregate(memory.sessions[block]) for block in rows), schema)
                matrix = load_npz(bundle / f"X_{part}.npz")
                assert matrix_identity(expected) == matrix_identity(matrix)
                assert matrix.shape == (len(rows), schema.dimension) and matrix.dtype == np.float32
                all_values[configuration, part] = matrix
                targets = np.load(folder / "shared" / f"y_{part}.npy", allow_pickle=False)
                assert targets.dtype == np.uint8
                assert targets.tolist() == [1 - int(block[-2:]) % 2 for block in rows]
            manifest = json.loads((bundle / "feature_manifest.json").read_text(encoding="utf-8"))
            assert manifest["partitions"]["train"]["coverage"]["unknown_events"] == 0
            if protocol == "chronological":
                assert manifest["partitions"]["validation"]["coverage"]["distinct_unseen_templates"] == 2
        for part in splitting.PARTITIONS:
            enhanced = all_values["B", part]
            for config in "AC":
                projected = all_values[config, part]
                assert matrix_identity(enhanced[:, :projected.shape[1]]) == matrix_identity(projected)
    assert feature_cli.main([*args, "--inspect"]) == 0
    assert feature_cli.main(args) == 1


def test_stable_artifact_id_and_corrupted_sidecar_rejected(source, tmp_path):
    first, second = (tmp_path / name for name in ("first", "second"))
    args = ["--protocol", "chronological", "--configuration", "C"]
    assert feature_cli.main([*_cli_args(source, first), *args]) == 0
    assert feature_cli.main([*_cli_args(source, second), *args]) == 0
    paths = [path / "chronological_v1" / "feature_set_c" / "feature_manifest.json" for path in (first, second)]
    manifests = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    assert manifests[0]["artifact_id"] == manifests[1]["artifact_id"]
    assert manifests[0]["feature_schema_id"] == manifests[1]["feature_schema_id"]
    target = first / "chronological_v1" / "shared" / "y_validation.npy"
    data = bytearray(target.read_bytes())
    data[-1] ^= 1
    target.write_bytes(data)
    with pytest.raises(dataset.DatasetError, match="checksum or reference differs"):
        feature_store.run_features(*source, first, ("chronological",), inspect=True)


def test_ineligible_and_incompatible_sources_do_not_publish(source, tmp_path):
    root, database, report, splits = source
    partial = root / "short.sqlite3"
    partial_report = root / "short_report.json"
    sessionize.build_database(root, partial, partial_report, max_lines=10)
    output = tmp_path / "unpublished"
    with pytest.raises(dataset.DatasetError, match="verified complete"):
        feature_store.run_features(root, partial, partial_report, splits, output, ("chronological",))
    split = splits / "chronological_v1" / "split_manifest.json"
    manifest = json.loads(split.read_text(encoding="utf-8"))
    manifest["source_identity"]["parser_version"] = "unsupported"
    split.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(dataset.DatasetError, match="source identity differs"):
        feature_store.run_features(root, database, report, splits, output, ("chronological",))
    assert not list(output.iterdir())


def test_write_failure_leaves_no_verified_bundle(source, tmp_path, monkeypatch):
    def interrupted(*args, **kwargs):
        raise OSError("synthetic sparse write failure")

    output = tmp_path / "failed"
    monkeypatch.setattr(feature_store, "save_npz", interrupted)
    assert feature_cli.main([*_cli_args(source, output), "--protocol", "chronological"]) == 1
    assert not list(output.iterdir())
