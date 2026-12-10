"""Shared synthetic HDFS artifact fixtures."""

import hashlib
import json

import pytest

from logintel.features import split_cli, splitting
from logintel.ingestion import dataset, sessionize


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
