"""Synthetic HDFS log and labels exercise the complete local build path."""

import hashlib
import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from logintel.ingestion import dataset, session_store, sessionize
from logintel.ingestion.parser import ParsedLogRecord, parse_line
from logintel.ingestion.sessions import SessionAggregate, SessionBatch

LOG = (
    b"081110 000003 1 INFO dfs.Test: Received blk_1 from blk_1\n"
    b"081110 000004 1 NOTICE dfs.Test: Received blk_-2\n"
    b"not an HDFS header\n"
    b"081110 000002 1 INFO dfs.Test: no block referenced\n"
    b"081110 000001 1 WARN dfs.Test: Received blk_1 from blk_1\n"
    b"081110 000010 1 INFO dfs.Test: blk_1 and blk_-2\n"
    b"081110 000003 1 INFO dfs.Test: Received blk_3\n"
    b"081110 000004 1 INFO dfs.Test: Finished blk_-2\n"
    b"081110 000008 1 INFO dfs.Test: Finished blk_1"
)
LABELS = b"\xef\xbb\xbfBlockId,Label\r\nblk_1,Normal\r\nblk_-2,Anomaly\r\nblk_99,Normal\r\n"


def _write_source(root, log=LOG, labels=LABELS):
    folder = root / dataset.DATASET_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, content in zip(dataset.REQUIRED, (log, labels), strict=True):
        (folder / name).write_bytes(content)
        files[name] = {"path": name, "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    (folder / dataset.MANIFEST).write_text(json.dumps({
        "schema_version": 1, "verification_status": "passed", "dataset": {"name": "Synthetic", "version": "v1"},
        "files": files, "statistics": {"raw_log_lines": len(log.splitlines())},
    }), encoding="utf-8")
    return folder


@pytest.fixture
def inputs(tmp_path):
    root = tmp_path / "source"
    _write_source(root)
    return root, tmp_path / "store.sqlite3", tmp_path / "store_report.json"


def test_reusable_aggregate_tracks_bounds_and_rejects_wrong_block():
    first = parse_line(LOG.splitlines()[0], 9)
    second = parse_line(LOG.splitlines()[4], 3)
    session = SessionAggregate.from_event(first)
    assert session.observed_duration == timedelta(0)
    session.add(second)
    assert session.first_timestamp == datetime(2008, 11, 10, 0, 0, 1)
    assert session.last_timestamp == datetime(2008, 11, 10, 0, 0, 3)
    assert session.observed_duration.total_seconds() == 2
    assert (session.first_line, session.last_line, session.event_count) == (3, 9, 2)
    assert session.template_counts == {first.template_id: 2}
    assert session.severity_counts == {"INFO": 1, "WARN": 1}
    with pytest.raises(ValueError, match="ineligible"):
        session.add(parse_line(LOG.splitlines()[1]))


def test_full_build_and_readonly_inspection(inputs):
    root, database, report = inputs
    result = sessionize.build_database(*inputs, batch_size=4)
    assert sessionize.inspect_database(*inputs) == result
    build = result["build"]
    assert build["status"] == "verified_complete"
    assert build["complete"] is True
    assert build["batches"] == 3
    assert build["scanned_bytes"] == len(LOG)
    assert build["source"]["labels"]["sha256"] == hashlib.sha256(LABELS).hexdigest()
    coverage = build["coverage"]
    assert coverage["scanned_lines"] == 9
    assert coverage["parsed_records"] == 8
    assert coverage["included_events"] == 6
    assert coverage["excluded_no_block"] == coverage["excluded_multiple_blocks"] == 1
    assert coverage["failure_categories"]["malformed_header"] == result["physical_line_failures"] == 1
    stats = result["statistics"]
    assert stats["observed_sessions"] == stats["labelled_blocks"] == 3
    assert stats["matched_sessions"] == 2
    assert stats["unmatched_sessions"] == stats["labels_without_session"] == 1
    assert stats["matched_normal_sessions"] == stats["matched_anomalous_sessions"] == 1
    assert (stats["events_in_matched_sessions"], stats["events_in_unmatched_sessions"]) == (5, 1)
    assert stats["session_events"] == stats["template_events"] == stats["severity_events"] == 6
    assert stats["distinct_templates"] == 3
    assert stats["block_template_rows"] == stats["block_severity_rows"] == 5
    assert stats["single_event_sessions"] == 1
    assert stats["zero_duration_sessions"] == 2
    assert stats["severity_totals"] == {"INFO": 4, "WARN": 1, "NOTICE": 1}
    assert stats["session_event_counts"]["median"] == 2
    assert stats["duration_seconds"]["median"] == 0
    assert stats["duration_seconds"]["max"] == 7
    assert all(stats["invariants"].values())
    assert result["database_sha256"] == hashlib.sha256(database.read_bytes()).hexdigest()
    with session_store.connect_store(database, read_only=True) as connection:
        session = connection.execute("SELECT * FROM sessions WHERE block_id = ?", ("blk_1",)).fetchone()
        assert tuple(session) == ("blk_1", "2008-11-10T00:00:01", "2008-11-10T00:00:08", 1, 9, 3)
        counts = connection.execute("SELECT event_count FROM session_event_counts WHERE block_id = ? ORDER BY 1",
                                    ("blk_1",)).fetchall()
        assert [row[0] for row in counts] == [1, 2]
        assert connection.execute("SELECT label FROM labels WHERE block_id = 'blk_99'").fetchone()[0] == "Normal"
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("DELETE FROM sessions")
    assert root.is_dir() and report.is_file()


def test_batch_size_does_not_change_session_tables_or_audit(inputs):
    root, database, report = inputs
    second = database.with_name("other.sqlite3")
    one = sessionize.build_database(*inputs, batch_size=1)
    two = sessionize.build_database(root, second, report.with_name("other.json"), batch_size=20)
    assert one["statistics"] == two["statistics"]
    assert one["build"]["coverage"] == two["build"]["coverage"]
    with (session_store.connect_store(database, read_only=True) as a,
          session_store.connect_store(second, read_only=True) as b):
        for sql in (
            "SELECT * FROM sessions ORDER BY block_id",
            "SELECT * FROM event_templates ORDER BY template_id",
            "SELECT * FROM session_event_counts ORDER BY block_id, template_id",
            "SELECT * FROM session_severity_counts ORDER BY block_id, level",
        ):
            assert a.execute(sql).fetchall() == b.execute(sql).fetchall()


@pytest.mark.parametrize("batch_size", [1, 4, len(LOG.splitlines()) + 1])
def test_sessionbatch_matches_persisted_aggregates(inputs, batch_size):
    memory = SessionBatch()
    for line, raw in enumerate(LOG.splitlines(), 1):
        record = parse_line(raw, line)
        if isinstance(record, ParsedLogRecord) and len(record.block_ids) == 1:
            memory.add(record)
    sessionize.build_database(*inputs, batch_size=batch_size)
    with session_store.connect_store(inputs[1], read_only=True) as connection:
        persisted = list(connection.execute("SELECT * FROM sessions ORDER BY block_id"))
        assert {row["block_id"] for row in persisted} == set(memory.sessions)
        for row in persisted:
            block = memory.sessions[row["block_id"]]
            assert tuple(row) == (block.block_id, block.first_timestamp.isoformat(), block.last_timestamp.isoformat(),
                                  block.first_line, block.last_line, block.event_count)
            assert dict(connection.execute("SELECT template_id, event_count FROM session_event_counts WHERE block_id = ?",
                                           (block.block_id,))) == block.template_counts
            assert dict(connection.execute("SELECT level, event_count FROM session_severity_counts WHERE block_id = ?",
                                           (block.block_id,))) == block.severity_counts


@pytest.mark.parametrize(("name", "old", "new"), [
    ("HDFS.log", b"Finished", b"Modified"), ("anomaly_label.csv", b"blk_99", b"blk_98"),
])
def test_explicit_source_verification_rejects_same_size_mutations(inputs, name, old, new):
    original = sessionize.build_database(*inputs)
    source = inputs[0] / dataset.DATASET_FOLDER / name
    source.write_bytes(source.read_bytes().replace(old, new))
    assert sessionize.inspect_database(*inputs) == original
    with pytest.raises(dataset.DatasetError, match="Source SHA-256 differs"):
        sessionize.inspect_database(*inputs, verify_sources=True)


def test_source_verification_accepts_byte_identical_relocated_storage(inputs, tmp_path):
    result = sessionize.build_database(*inputs)
    relocated = tmp_path / "relocated"
    _write_source(relocated)
    assert sessionize.inspect_database(relocated, *inputs[1:], verify_sources=True) == result


def test_cli_partial_reopens_and_existing_outputs_are_preserved(inputs, capsys):
    root, database, report = inputs
    args = ["--data-dir", str(root), "--output", str(database), "--max-lines", "2", "--batch-size", "1"]
    assert sessionize.main(args) == 0
    payload = report.read_bytes()
    db_sha = hashlib.sha256(database.read_bytes()).hexdigest()
    partial = json.loads(payload)
    assert partial["build"]["status"] == "verified_partial"
    assert partial["build"]["complete"] is False
    assert partial["build"]["scanned_bytes_sha256"] == hashlib.sha256(b"".join(LOG.splitlines(True)[:2])).hexdigest()
    assert partial["statistics"]["observed_sessions"] == 2
    assert partial["statistics"]["labels_without_session"] == 1
    assert sessionize.main(["--data-dir", str(root), "--inspect", str(database)]) == 0
    assert json.loads(capsys.readouterr().out)["build"]["status"] == "verified_partial"
    assert sessionize.main(args) == 1
    assert report.read_bytes() == payload
    assert hashlib.sha256(database.read_bytes()).hexdigest() == db_sha


def test_limit_equal_to_file_length_is_complete(inputs):
    assert sessionize.build_database(*inputs, max_lines=9)["build"]["complete"] is True


@pytest.mark.parametrize(("labels", "message"), [
    (LABELS + b"blk_1,Normal\n", "Duplicate label"),
    (LABELS + b"blk_1,Anomaly\n", "Conflicting labels"),
    (LABELS + b"missing-label\n", "Malformed label CSV"),
    (LABELS + b"bad-block,Normal\n", "Invalid label block ID"),
    (LABELS + b"blk_7,Unknown\n", "Invalid label"),
    (b"wrong,header\nblk_1,Normal\n", "Unexpected label CSV header"),
])
def test_bad_labels_abort_without_publishing(inputs, labels, message):
    root, database, report = inputs
    _write_source(root, labels=labels)
    with pytest.raises((dataset.DatasetError, sqlite3.IntegrityError), match=message):
        sessionize.build_database(*inputs, batch_size=2)
    assert not database.exists() and not report.exists()
    assert not list(database.parent.glob(".sessionize-*"))


@pytest.mark.parametrize(("name", "old", "new", "max_lines"), [
    ("HDFS.log", b"Finished", b"Modified", None),
    ("HDFS.log", b"Finished", b"Modified", 1),
    ("anomaly_label.csv", b"blk_99", b"blk_98", None),
])
def test_checksums_include_label_bytes_and_unscanned_log_suffix(inputs, name, old, new, max_lines):
    root, database, report = inputs
    source = root / dataset.DATASET_FOLDER / name
    source.write_bytes(source.read_bytes().replace(old, new))
    with pytest.raises(dataset.DatasetError, match="SHA-256 differs"):
        sessionize.build_database(*inputs, max_lines=max_lines)
    assert not database.exists() and not report.exists()


def test_template_conflict_aborts_batch_in_memory_and_sqlite(tmp_path):
    event = parse_line(LOG.splitlines()[0])
    conflict = replace(event, template="unexpected mapping")
    batch = SessionBatch()
    batch.add(event)
    with pytest.raises(ValueError, match="Conflicting template mapping"):
        batch.add(conflict)
    with session_store.connect_store(tmp_path / "stage.sqlite3") as connection:
        session_store.initialize_store(connection)
        session_store.write_batch(connection, batch)
        other = SessionBatch()
        other.add(conflict)
        with pytest.raises(sqlite3.IntegrityError, match="Conflicting template mapping"):
            session_store.write_batch(connection, other)
        assert connection.execute("SELECT event_count FROM sessions").fetchone()[0] == 1


def test_per_session_audit_catches_count_transfer_with_unchanged_total(inputs):
    result = sessionize.build_database(*inputs)
    with session_store.connect_store(inputs[1]) as connection:
        with connection:
            connection.execute("UPDATE sessions SET event_count = event_count + 1 WHERE block_id = 'blk_-2'")
            connection.execute("UPDATE sessions SET event_count = event_count - 1 WHERE block_id = 'blk_1'")
        with pytest.raises(dataset.DatasetError, match="Per-session"):
            session_store.audit_store(connection, result["build"]["coverage"])


def test_audit_runs_foreign_key_and_sqlite_integrity_checks(inputs):
    result = sessionize.build_database(*inputs)
    with session_store.connect_store(inputs[1]) as connection:
        connection.execute("PRAGMA foreign_keys = OFF")
        with connection:
            connection.execute("INSERT INTO session_severity_counts VALUES ('orphan', 'INFO', 1)")
        with pytest.raises(dataset.DatasetError, match="foreign_key_check"):
            session_store.audit_store(connection, result["build"]["coverage"])
        connection.execute("PRAGMA ignore_check_constraints = ON")
        with connection:
            connection.execute("UPDATE session_severity_counts SET event_count = 0 WHERE block_id = 'orphan'")
        connection.execute("PRAGMA ignore_check_constraints = OFF")
        with pytest.raises(dataset.DatasetError, match="integrity_check"):
            session_store.audit_store(connection, result["build"]["coverage"])
    with pytest.raises(dataset.DatasetError, match="SHA-256 differs from the report"):
        sessionize.inspect_database(*inputs)


def test_global_counter_reconciliation(inputs):
    result = sessionize.build_database(*inputs)
    coverage = {**result["build"]["coverage"], "scanned_lines": 50}
    with (session_store.connect_store(inputs[1], read_only=True) as connection,
          pytest.raises(dataset.DatasetError, match="physical_lines")):
        session_store.audit_store(connection, coverage)


def test_interrupt_after_flushing_a_batch_never_publishes(inputs, monkeypatch):
    root, database, report = inputs
    write_batch = session_store.write_batch

    def interrupted(connection, batch):
        write_batch(connection, batch)
        raise KeyboardInterrupt

    monkeypatch.setattr(session_store, "write_batch", interrupted)
    assert sessionize.main(["--data-dir", str(root), "--output", str(database), "--batch-size", "1"]) == 130
    assert not database.exists() and not report.exists()
    assert not list(database.parent.glob(".sessionize-*"))


def test_publication_does_not_overwrite_concurrent_database(tmp_path):
    staged_db = tmp_path / "staged.sqlite3"
    staged_report = tmp_path / "staged.json"
    database = tmp_path / "final.sqlite3"
    report = tmp_path / "final.json"
    staged_db.write_bytes(b"staged db")
    staged_report.write_bytes(b"staged report")
    database.write_bytes(b"existing db")
    with pytest.raises(FileExistsError):
        sessionize._publish(staged_db, staged_report, database, report)
    assert not report.exists()
    assert database.read_bytes() == b"existing db"
