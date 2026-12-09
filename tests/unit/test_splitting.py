"""Exercise split logic and artifact eligibility with small synthetic HDFS stores."""

import hashlib
import json

import pytest

from logintel.features import split_cli, splitting
from logintel.features.eligibility import (
    open_eligible_store,
    validate_benchmark_coverage,
)
from logintel.ingestion import dataset, session_store, sessionize


def _inputs(root, extra=b""):
    folder = root / dataset.DATASET_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    log = b"".join(
        f"081110 0000{i:02} 1 INFO dfs.Test: {'Other' if i in (12, 17, 18, 20) else 'Received'} blk_{i:02}\n".encode()
        for i in range(1, 21)
    ) + extra
    labels = b"BlockId,Label\n" + b"".join(
        f"blk_{i:02},{'Normal' if i % 2 else 'Anomaly'}\n".encode() for i in range(1, 21)
    )
    files = {}
    for name, content in zip(dataset.REQUIRED, (log, labels), strict=True):
        (folder / name).write_bytes(content)
        files[name] = {"path": name, "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    (folder / dataset.MANIFEST).write_text(json.dumps({
        "schema_version": 1, "verification_status": "passed", "dataset": {"name": "LogHub HDFS", "version": "v1"},
        "files": files, "statistics": {"raw_log_lines": len(log.splitlines())},
    }), encoding="utf-8")
    return root, root / "sessions.sqlite3", root / "sessions_report.json"


@pytest.fixture
def source(tmp_path):
    paths = _inputs(tmp_path / "data")
    sessionize.build_database(*paths)
    return paths


def test_nearest_rank_boundary_ties_and_label_independence(source, tmp_path):
    with session_store.connect_store(source[1]) as db, db:
        db.executemany("UPDATE sessions SET last_timestamp = ? WHERE block_id = ?", [
            ("2008-11-10T00:00:12", "blk_02"), ("2008-11-10T00:00:16", "blk_04"),
            ("2008-11-10T00:00:16", "blk_13"), ("2008-11-10T00:00:12", "blk_10"),
        ])
        db.execute("UPDATE sessions SET first_timestamp = last_timestamp WHERE block_id = 'blk_10'")
    with splitting.workspace(tmp_path / "temp1.sqlite3", source[1]) as connection:
        parameters = splitting.chronological(connection)
        assert parameters["ranks"] == [12, 16]
        assert parameters["cutoffs"] == {"t1": "2008-11-10T00:00:12", "t2": "2008-11-10T00:00:16"}
        membership = {block_id: (partition, reason) for block_id, partition, reason
                      in connection.execute("SELECT * FROM membership")}
        assert len(membership) == 20
        assert membership["blk_02"] == ("excluded", "crosses_t1")
        assert membership["blk_04"] == ("excluded", "crosses_both")
        assert membership["blk_13"] == ("excluded", "crosses_t2")
        assert membership["blk_10"] == membership["blk_12"] == ("validation", "")
        assert membership["blk_16"] == ("test", "")
        digest = splitting.membership_digest(connection)
        splitting.index_patterns(connection)
        stats = splitting.summarize(connection, "chronological", parameters, 20)
        assert stats["crossing_t1"] == stats["crossing_t2"] == 2
        assert stats["excluded_sessions"] == 3
        assert stats["partitions"]["train"]["latest_end"] < stats["partitions"]["validation"]["earliest_start"]
        assert stats["partitions"]["validation"]["latest_end"] < stats["partitions"]["test"]["earliest_start"]
    with session_store.connect_store(source[1]) as db, db:
        db.execute("UPDATE labels SET label = CASE label WHEN 'Normal' THEN 'Anomaly' ELSE 'Normal' END")
    with splitting.workspace(tmp_path / "temp2.sqlite3", source[1]) as connection:
        assert splitting.chronological(connection) == parameters
        assert splitting.membership_digest(connection) == digest


def test_seeded_partitioning_is_exhaustive_and_stable(source, tmp_path):
    with splitting.workspace(tmp_path / "work.sqlite3", source[1]) as connection:
        splitting.index_patterns(connection)
        first = splitting.stratified(connection, 42)
        digest = splitting.membership_digest(connection)
        stats = splitting.summarize(connection, "stratified", first, 20)
        assert [stats["partitions"][p]["sessions"] for p in splitting.PARTITIONS] == [12, 4, 4]
        assert first["class_allocations"] == {label: {"train": 6, "validation": 2, "test": 2} for label in dataset.LABELS}
        assert splitting.stratified(connection, 42) == first
        assert splitting.membership_digest(connection) == digest
        second = splitting.stratified(connection, 7)
        assert second["class_allocations"] == first["class_allocations"]
        assert splitting.membership_digest(connection) != digest
        assert splitting.allocate_class(558_223) == (334_934, 111_645, 111_644)
        assert splitting.allocate_class(16_838) == (10_103, 3368, 3367)


def test_cli_artifacts_regenerate_with_same_identity_and_exact_overlap(source, tmp_path):
    root, database, report = source
    args = ["--data-dir", str(root), "--database", str(database), "--report", str(report)]
    db_digest = hashlib.sha256(database.read_bytes()).hexdigest()
    destination = tmp_path / "first"
    assert split_cli.main([*args, "--output", str(destination)]) == 0
    versions = list(splitting.PROTOCOL_VERSIONS.values())
    assert split_cli.main([*args, "--inspect", str(destination / versions[0]),
                           "--inspect", str(destination / versions[1])]) == 0
    assert split_cli.main([*args, "--output", str(destination)]) == 1
    copies = split_cli.build_splits(*source, tmp_path / "second", splitting.PROTOCOLS, 42)
    for copy, version in zip(copies, versions, strict=True):
        first = json.loads((destination / version / split_cli.MANIFEST_FILE).read_text(encoding="utf-8"))
        first_csv = (destination / version / split_cli.MEMBERSHIP_FILE).read_bytes()
        assert first["split_id"] == copy["split_id"]
        assert first["membership_sha256"] == copy["membership_sha256"] == hashlib.sha256(first_csv).hexdigest()
        assert first_csv == (tmp_path / "second" / version / split_cli.MEMBERSHIP_FILE).read_bytes()
        blocks = [row.split(b",")[0] for row in first_csv.splitlines()[1:]]
        assert blocks == sorted(set(blocks)) and len(blocks) == 20
    overlap = copies[0]["statistics"]["pattern_overlap"]
    assert overlap["training_unique_patterns"] == 1
    assert overlap["validation"]["seen_sessions"] == 3
    assert overlap["test"]["seen_sessions"] == 2
    assert overlap["test"]["unique_patterns"] == 2
    path = destination / versions[0] / split_cli.MEMBERSHIP_FILE
    path.write_bytes(path.read_bytes().replace(b"train", b"waste", 1))
    with pytest.raises(dataset.DatasetError, match="Membership SHA-256 differs"):
        split_cli.inspect_splits(*source, [path.parent])
    assert hashlib.sha256(database.read_bytes()).hexdigest() == db_digest


@pytest.mark.parametrize("key", ["parser_version", "normalization_version", "database_schema_version"])
def test_incompatible_versions_are_rejected_even_with_updated_artifact_digest(source, key):
    root, database, report_path = source
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["build"][key] = "incompatible"
    with session_store.connect_store(database) as connection, connection:
        connection.execute("UPDATE metadata SET value = ? WHERE key = ?", (json.dumps("incompatible"), key))
    report["database_sha256"] = hashlib.sha256(database.read_bytes()).hexdigest()
    report["database_size_bytes"] = database.stat().st_size
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with (pytest.raises(dataset.DatasetError, match="incompatible provenance"),
          open_eligible_store(root, database, report_path)):
        pytest.fail("Incompatible store should not be opened")


@pytest.mark.parametrize("extra", [b"not a header\n", b"081110 000022 1 INFO dfs.Test: no block\n",
                                   b"081110 000022 1 INFO dfs.Test: blk_01 and blk_02\n"])
def test_rejected_records_make_schema_one_store_ineligible(tmp_path, extra):
    paths = _inputs(tmp_path / "data", extra=extra)
    sessionize.build_database(*paths)
    with (pytest.raises(dataset.DatasetError, match="zero parsing failures and zero block exclusions"),
          open_eligible_store(*paths)):
        pytest.fail("Expected an ineligible session store")


def test_partial_store_and_current_source_mutation_are_ineligible(tmp_path, source):
    root, _, _ = source
    partial = (root, tmp_path / "partial.sqlite3", tmp_path / "partial_report.json")
    sessionize.build_database(*partial, max_lines=10)
    with pytest.raises(dataset.DatasetError, match="verified complete"), open_eligible_store(*partial):
        pytest.fail("Expected a partial store to be rejected")
    path = root / dataset.DATASET_FOLDER / "HDFS.log"
    path.write_bytes(path.read_bytes().replace(b"Received", b"Excluded", 1))
    with pytest.raises(dataset.DatasetError, match="Source SHA-256 differs"), open_eligible_store(*source):
        pytest.fail("Expected changed raw bytes to be rejected")


def test_offset_timestamps_and_insufficient_class_support_are_rejected(source, tmp_path):
    with session_store.connect_store(source[1]) as db:
        report = sessionize.inspect_database(*source)
        with db:
            db.execute("UPDATE sessions SET last_timestamp = last_timestamp || '+01:00' WHERE block_id = 'blk_01'")
        with pytest.raises(dataset.DatasetError, match="timezone-naive ISO"):
            validate_benchmark_coverage(db, report)
        with db:
            db.execute("UPDATE labels SET label = 'Normal'")
    with splitting.workspace(tmp_path / "work.sqlite3", source[1]) as connection:
        splitting.index_patterns(connection)
        parameters = splitting.chronological(connection)
        with pytest.raises(dataset.DatasetError, match="requires both classes"):
            splitting.summarize(connection, "chronological", parameters, 20)
