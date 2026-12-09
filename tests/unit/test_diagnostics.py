"""Exercise reports using a generated, synthetic HDFS log and manifest."""

import hashlib
import json

import pytest

from logintel.ingestion import dataset, diagnostics


@pytest.fixture
def local_log(tmp_path):
    path = tmp_path / "synthetic.log"
    path.write_bytes(
        b"081110 235959 1 INFO dfs.Test: blk_1 and blk_1\r\n"
        b"081111 000000 2 DEBUG dfs.Test: blk_2 and blk_-3\n"
        b"081111 000000 3 INFO dfs.Test: blk_4 and blk_4\n"
        + b"bad header\n" * 7
        + b"081110 000000 4 NOTICE dfs.Other: restarted"
    )
    return path


def test_scan_coverage_and_bounded_failure_samples(local_log, monkeypatch):
    progress = []
    monkeypatch.setattr(diagnostics, "PROGRESS_INTERVAL", 5)
    report = diagnostics.scan_log(local_log, on_progress=progress.append)
    assert report["complete"] is True
    assert report["scanned_lines"] == 11
    assert report["parsed_lines"] == 4
    assert report["failed_lines"] == 7
    assert report["failure_rate"] == 7 / 11
    assert report["failure_categories"]["malformed_header"] == 7
    assert len(report["failure_examples"]) == diagnostics.FAILURE_EXAMPLES_PER_CATEGORY
    assert [entry["line_number"] for entry in report["failure_examples"]] == [4, 5, 6]
    assert report["block_id_counts"] == {"none": 1, "single": 2, "multiple": 1}
    assert report["severity_distribution"] == {"INFO": 2, "DEBUG": 1, "NOTICE": 1}
    assert report["unexpected_severity_lines"] == 1
    assert report["component_distribution"] == {"dfs.Test": 3, "dfs.Other": 1}
    assert report["earliest_timestamp"] == "2008-11-10T00:00:00"
    assert report["latest_timestamp"] == "2008-11-11T00:00:00"
    assert report["out_of_order_timestamps"] == 1
    assert report["distinct_template_ids"] == 2
    assert len(report["template_examples"]) == 2
    assert report["scanned_bytes_sha256"] == hashlib.sha256(local_log.read_bytes()).hexdigest()
    assert progress == [5, 10]


def test_scan_checks_eof_at_an_exact_line_limit(local_log):
    partial = diagnostics.scan_log(local_log, max_lines=2)
    prefix = b"".join(local_log.read_bytes().splitlines(keepends=True)[:2])
    assert partial["complete"] is False
    assert partial["scanned_lines"] == 2
    assert partial["scanned_bytes"] == len(prefix)
    assert partial["scanned_bytes_sha256"] == hashlib.sha256(prefix).hexdigest()
    assert diagnostics.scan_log(local_log, max_lines=11)["complete"] is True
    assert diagnostics.scan_log(local_log, max_lines=12)["complete"] is True


def test_template_and_distribution_bounds(local_log, monkeypatch):
    monkeypatch.setattr(diagnostics, "TEMPLATE_COUNT_LIMIT", 1)
    monkeypatch.setattr(diagnostics, "DISTRIBUTION_LIMIT", 1)
    report = diagnostics.scan_log(local_log)
    assert report["distinct_template_ids"] is None
    assert report["severity_distribution"] == {"INFO": 2}
    assert report["severity_unlisted_lines"] == 2
    assert report["component_distribution"] == {"dfs.Test": 3}
    assert report["component_unlisted_lines"] == 1


def test_explicit_log_cli_writes_json_and_keeps_existing_file(local_log, tmp_path):
    output = tmp_path / "reports" / "audit.json"
    args = ["--log-file", str(local_log), "--max-lines", "2", "--output", str(output)]
    assert diagnostics.main(args) == 0
    original = output.read_text(encoding="utf-8")
    report = json.loads(original)
    assert report["schema_version"] == 1
    assert report["source"] == {"path": str(local_log.resolve()), "dataset": None}
    assert report["complete"] is False
    assert report["matches_verified_manifest"] is None
    assert diagnostics.main(args) == 1
    assert output.read_text(encoding="utf-8") == original


def test_report_publication_preserves_existing_output_and_cleans_temp(tmp_path):
    output = tmp_path / "audit.json"
    output.write_text("existing output", encoding="utf-8")
    with pytest.raises(FileExistsError):
        diagnostics._write_report(output, {"complete": True})
    assert output.read_text(encoding="utf-8") == "existing output"
    assert list(tmp_path.iterdir()) == [output]


def test_cli_resolves_manifest_and_checks_complete_log(local_log, tmp_path, monkeypatch):
    root = tmp_path / "data"
    folder = root / dataset.DATASET_FOLDER
    folder.mkdir(parents=True)
    path = folder / "source.log"
    path.write_bytes(local_log.read_bytes())
    manifest = folder / dataset.MANIFEST
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "verification_status": "passed",
        "dataset": {"name": "Synthetic", "version": "v1"},
        "statistics": {"raw_log_lines": 11},
        "files": {"HDFS.log": {
            "path": path.name,
            "size_bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }},
    }), encoding="utf-8")
    monkeypatch.setenv("LOGINTEL_DATA_DIR", str(root))
    assert diagnostics.main([]) == 0
    report = json.loads((folder / "parser_diagnostics_full.json").read_text(encoding="utf-8"))
    assert report["matches_verified_manifest"] is True
    assert report["source"]["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert report["source"]["dataset"]["name"] == "Synthetic"

    path.write_bytes(path.read_bytes().replace(b"restarted", b"continued"))
    mismatch = folder / "mismatch.json"
    assert diagnostics.main(["--output", str(mismatch)]) == 1
    assert json.loads(mismatch.read_text(encoding="utf-8"))["matches_verified_manifest"] is False
