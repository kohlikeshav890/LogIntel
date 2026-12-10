"""Open approved numerical inputs for training and validation only."""

import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix, load_npz

from logintel.features import matrix, splitting
from logintel.features.eligibility import open_eligible_store
from logintel.features.feature_store import read_verified_feature_manifest
from logintel.features.schema import CONFIGURATIONS, TARGET_LABELS, FeatureSchema
from logintel.features.split_cli import read_split, verify_split
from logintel.ingestion.dataset import DatasetError
from logintel.ingestion.dataset import report as log


@dataclass(frozen=True, slots=True)
class TrainingPartition:
    X: csr_matrix
    y: np.ndarray
    row_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TrainingData:
    schema: FeatureSchema
    feature_artifact_id: str
    membership_sha256: str
    source_identity: dict
    train: TrainingPartition
    validation: TrainingPartition


def _load_partition(connection: sqlite3.Connection, schema: FeatureSchema, split: dict,
                    partition: str, entry: dict, paths: dict[str, Path]) -> TrainingPartition:
    expected = split["statistics"]["partitions"][partition]
    size = expected["sessions"]
    X = load_npz(paths["matrix"])
    y = np.load(paths["target"], allow_pickle=False)
    matrix.validate_matrix(X, schema, size)
    if (matrix.matrix_identity(X) != entry["matrix"]["content_sha256"]
            or matrix.binary_identity(y, size) != entry["target"]["content_sha256"]):
        raise DatasetError(f"Numerical content digest differs for {partition}")
    positives = int(np.count_nonzero(y))
    if expected["classes"] != {"Normal": size - positives, "Anomaly": positives}:
        raise DatasetError(f"Unexpected class counts in {partition}")
    row_ids = tuple(paths["rows"].read_bytes().decode("ascii").splitlines())
    if len(row_ids) != size:
        raise DatasetError(f"Unexpected row identity count in {partition}")
    with closing(connection.execute("""
        SELECT m.block_id, l.label FROM membership AS m JOIN source.labels AS l USING (block_id)
        WHERE m.partition = ? ORDER BY m.block_id
    """, (partition,))) as expected_rows:
        for (block_id, target), (expected_id, label) in zip(zip(row_ids, y, strict=True), expected_rows, strict=True):
            if block_id != expected_id or target != TARGET_LABELS[label]:
                raise DatasetError(
                    f"Feature row identity or target differs from verified {partition} membership at {block_id}"
                )
    return TrainingPartition(X, y, row_ids)


def verified_training_data(root: Path, database: Path, database_report: Path, split_root: Path,
                           feature_root: Path, protocols: tuple[str, ...],
                           configuration: str) -> Iterator[TrainingData]:
    """Share source verification and yield one complete train/validation pair at a time."""
    if configuration not in CONFIGURATIONS:
        raise ValueError(f"Unsupported feature configuration: {configuration}")
    if not protocols or len(set(protocols)) != len(protocols) or set(protocols) - set(splitting.PROTOCOLS):
        raise ValueError("Select at least one unique, supported evaluation protocol")
    log("Verifying the session database and current source bytes")
    with (open_eligible_store(root, database, database_report) as (_, report),
          tempfile.TemporaryDirectory(prefix=".training-verify-") as temporary,
          splitting.workspace(Path(temporary) / "verify.sqlite3", database) as connection):
        splitting.index_patterns(connection)
        for protocol in protocols:
            version = splitting.PROTOCOL_VERSIONS[protocol]
            directory = split_root / version
            split = read_split(directory)
            if split["protocol"] != protocol:
                raise DatasetError(f"Unexpected split protocol in {directory}")
            log(f"Verifying approved {version} membership and Set {configuration} feature files")
            verify_split(connection, directory, split, report)
            schema = FeatureSchema(matrix.fit_vocabulary(connection), protocol, split["split_id"], configuration)
            manifest, paths = read_verified_feature_manifest(feature_root / version, split, schema)
            train, validation = (_load_partition(connection, schema, split, name, manifest["partitions"][name], paths[name])
                                 for name in ("train", "validation"))
            yield TrainingData(schema, manifest["artifact_id"], split["membership_sha256"],
                               split["source_identity"], train, validation)
            del train, validation
