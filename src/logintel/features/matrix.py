"""Ordered SQLite adapters and canonical sparse matrix diagnostics."""

import hashlib
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from operator import itemgetter
from typing import BinaryIO

import numpy as np
from scipy.sparse import csr_matrix, isspmatrix_csr

from logintel.features.extraction import CSRBuilder, FeatureInput, extract_row
from logintel.features.schema import TARGET_LABELS, FeatureSchema, Template, Vocabulary
from logintel.features.splitting import PARTITIONS
from logintel.ingestion.dataset import DatasetError


def fit_vocabulary(connection: sqlite3.Connection) -> Vocabulary:
    """Fit solely on verified membership rows marked train, without reading labels."""
    entries = connection.execute("""
        WITH observed AS (
            SELECT DISTINCT c.template_id FROM membership AS m
            JOIN source.session_event_counts AS c USING (block_id) WHERE m.partition = 'train'
        )
        SELECT observed.template_id, component, normalized_template
        FROM observed JOIN source.event_templates USING (template_id) ORDER BY observed.template_id
    """)
    return Vocabulary(tuple(Template(*entry) for entry in entries))


def _groups(cursor: sqlite3.Cursor) -> Iterator[tuple[str, dict[str, int]]]:
    for block, group in groupby(cursor, key=itemgetter(0)):
        yield block, {name: count for _, name, count in group}


def partition_rows(connection: sqlite3.Connection, partition: str) -> Iterator[tuple[str, str, int, FeatureInput]]:
    """Merge three ordered cursors, one row of aggregate data at a time."""
    if partition not in PARTITIONS:
        raise ValueError(f"Unsupported retained feature partition: {partition}")
    sessions = connection.execute("""
        SELECT m.block_id, s.event_count, s.first_timestamp, s.last_timestamp, l.label, t.pattern_id IS NOT NULL
        FROM membership AS m JOIN source.sessions AS s USING (block_id) JOIN source.labels AS l USING (block_id)
        JOIN session_patterns USING (block_id) LEFT JOIN training_patterns AS t USING (pattern_id)
        WHERE m.partition = ? ORDER BY m.block_id
    """, (partition,))
    template_groups = _groups(connection.execute("""
        SELECT m.block_id, c.template_id, c.event_count FROM membership AS m
        JOIN source.session_event_counts AS c USING (block_id)
        WHERE m.partition = ? ORDER BY m.block_id, c.template_id
    """, (partition,)))
    severity_groups = _groups(connection.execute("""
        SELECT m.block_id, c.level, c.event_count FROM membership AS m
        JOIN source.session_severity_counts AS c USING (block_id)
        WHERE m.partition = ? ORDER BY m.block_id, c.level
    """, (partition,)))
    for session, templates, severities in zip(sessions, template_groups, severity_groups, strict=True):
        block, count, first, last, label, seen = session
        if block != templates[0] or block != severities[0]:
            raise DatasetError(f"Session aggregates are misaligned at {block}")
        yield block, label, seen, FeatureInput(templates[1], severities[1], count,
                                               datetime.fromisoformat(first), datetime.fromisoformat(last))


@dataclass(slots=True)
class PartitionData:
    matrix: csr_matrix
    target: np.ndarray
    pattern_seen: np.ndarray
    row_sha256: str
    diagnostics: dict


def build_partition(connection: sqlite3.Connection, split: dict, partition: str, schema: FeatureSchema,
                    identities: BinaryIO | None = None) -> PartitionData:
    """Build one enhanced matrix and aligned metadata from a verified split population."""
    if schema.configuration != "B":
        raise ValueError("The offline partition builder requires Feature Set B")
    expected = split["statistics"]["partitions"][partition]
    count = expected["sessions"]
    builder = CSRBuilder(schema.dimension)
    targets = np.empty(count, dtype=np.uint8)
    patterns = np.empty(count, dtype=np.uint8)
    digest = hashlib.sha256()
    previous = ""
    unknown_events = unknown_sessions = total_events = rows = 0
    unseen = set()
    for index, (block, label, seen, session) in enumerate(partition_rows(connection, partition)):
        if index >= count or block <= previous:
            raise DatasetError(f"Invalid row count or block order in {partition} at {block}")
        previous = block
        try:
            row = extract_row(session, schema)
        except ValueError as error:
            raise DatasetError(f"Invalid feature input for {partition} {block}: {error}") from error
        builder.append(row)
        targets[index] = TARGET_LABELS[label]
        patterns[index] = seen
        identity = (block + "\n").encode("ascii")
        digest.update(identity)
        if identities is not None:
            identities.write(identity)
        unknown_events += row.unknown_events
        unknown_sessions += bool(row.unknown_events)
        total_events += session.event_count
        unseen.update(row.unseen_ids)
        rows += 1

    if rows != count:
        raise DatasetError(f"Source row coverage differs from verified membership in {partition}")
    anomalies = int(np.count_nonzero(targets))
    classes = {"Normal": count - anomalies, "Anomaly": anomalies}
    if classes != expected["classes"]:
        raise DatasetError(f"Target counts differ from verified membership in {partition}")
    seen_sessions = int(np.count_nonzero(patterns))
    expected_seen = count if partition == "train" else split["statistics"]["pattern_overlap"][partition]["seen_sessions"]
    if seen_sessions != expected_seen or (partition == "train" and unknown_events):
        raise DatasetError(f"Training pattern or unknown-template invariant failed in {partition}")
    return PartitionData(builder.matrix(), targets, patterns, digest.hexdigest(), {
        "classes": classes, "eligible_events": total_events, "unknown_events": unknown_events,
        "unknown_sessions": unknown_sessions, "unknown_event_fraction": unknown_events / total_events,
        "distinct_unseen_templates": len(unseen), "pattern_seen_sessions": seen_sessions,
    })


def project(matrix: csr_matrix, schema: FeatureSchema) -> csr_matrix:
    """A and C are the corresponding ordered feature prefixes of B."""
    return matrix if matrix.shape[1] == schema.dimension else matrix[:, :schema.dimension]


def validate_matrix(matrix: csr_matrix, schema: FeatureSchema, rows: int) -> None:
    if not isspmatrix_csr(matrix) or matrix.dtype.name != "float32" or matrix.shape != (rows, schema.dimension):
        raise DatasetError("Expected a float32 CSR matrix matching the schema and partition dimensions")
    matrix.check_format(full_check=True)
    if not matrix.has_canonical_format or not np.all(np.isfinite(matrix.data) & (matrix.data > 0)):
        raise DatasetError("CSR indices must be sorted and unique and stored values must be finite and positive")
    if schema.configuration != "A" and np.any(matrix[:, schema.vocabulary.unknown_index + 4].data > 1):
        raise DatasetError("WARN ratios must be within [0, 1]")


def matrix_identity(matrix: csr_matrix) -> str:
    """Hash CSR v1 shape, data, column indices and offsets in canonical byte order."""
    digest = hashlib.sha256(b"logintel-csr-v1\0float32\0")
    digest.update(np.asarray(matrix.shape, dtype="<u8").tobytes())
    for values, dtype in ((matrix.data, "<f4"), (matrix.indices, "<i8"), (matrix.indptr, "<i8")):
        digest.update(np.asarray([len(values)], dtype="<u8").tobytes())
        for start in range(0, len(values), 65536):
            digest.update(np.asarray(values[start:start + 65536], dtype=dtype).tobytes())
    return digest.hexdigest()


def binary_identity(vector: np.ndarray, rows: int) -> str:
    if not isinstance(vector, np.ndarray) or vector.dtype.name != "uint8" or vector.shape != (rows,) or np.any(vector > 1):
        raise DatasetError("Expected a row-aligned, binary uint8 vector")
    digest = hashlib.sha256(b"logintel-binary-v1\0uint8\0")
    digest.update(np.asarray([rows], dtype="<u8").tobytes())
    digest.update(memoryview(vector))
    return digest.hexdigest()


def matrix_statistics(matrix: csr_matrix, column_names: list[str]) -> dict:
    columns = matrix.tocsc()
    zeros, constant, ranges = [], [], []
    rows, dimension = matrix.shape
    for index, name in enumerate(column_names):
        values = columns.data[columns.indptr[index]:columns.indptr[index + 1]]
        lower = float(values.min()) if len(values) == rows else 0.0
        upper = float(values.max()) if len(values) else 0.0
        ranges.append([lower, upper])
        if not len(values):
            zeros.append(name)
        if lower == upper:
            constant.append(name)
    density = matrix.nnz / (rows * dimension)
    return {"shape": [rows, dimension], "nnz": matrix.nnz, "density": density, "sparsity": 1 - density,
            "value_range": [min(r[0] for r in ranges), max(r[1] for r in ranges)], "column_ranges": ranges,
            "all_zero_columns": zeros, "zero_variance_columns": constant}
