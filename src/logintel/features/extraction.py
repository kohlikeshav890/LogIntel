"""Shared session-to-CSR transformation for offline generation and in-memory scoring."""

import re
from array import array
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from numbers import Integral

import numpy as np
from scipy.sparse import csr_matrix

from logintel.features.schema import SHA256, FeatureSchema
from logintel.ingestion.sessions import SessionAggregate

MAX_EXACT_COUNT = 2**24
_SEVERITY = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


@dataclass(frozen=True, slots=True)
class FeatureInput:
    template_counts: Mapping[str, int]
    severity_counts: Mapping[str, int]
    event_count: int
    first_timestamp: datetime
    last_timestamp: datetime

    @classmethod
    def from_aggregate(cls, aggregate: SessionAggregate) -> "FeatureInput":
        return cls(aggregate.template_counts, aggregate.severity_counts, aggregate.event_count,
                   aggregate.first_timestamp, aggregate.last_timestamp)


def _count(value: int) -> int:
    if type(value) is not int and (not isinstance(value, Integral) or isinstance(value, bool)):
        raise ValueError("Session counts must be positive integers")
    if not 1 <= value <= MAX_EXACT_COUNT:
        raise ValueError(f"Session counts must be in [1, {MAX_EXACT_COUNT}] for exact float32 event counts")
    return int(value)


@dataclass(slots=True)
class SparseRow:
    columns: list[int]
    values: list[float]
    unknown_events: int
    unseen_ids: tuple[str, ...]


def extract_row(session: FeatureInput, schema: FeatureSchema) -> SparseRow:
    total = _count(session.event_count)
    if any(not isinstance(stamp, datetime) or stamp.tzinfo is not None
           for stamp in (session.first_timestamp, session.last_timestamp)):
        raise ValueError("Expected timezone-naive datetime bounds for an HDFS session")
    duration = (session.last_timestamp - session.first_timestamp).total_seconds()
    if not isfinite(duration) or duration < 0:
        raise ValueError("Expected a finite, nonnegative observed duration")

    known = []
    unseen = []
    unknown = 0
    vocabulary = schema.vocabulary
    for identifier, count in session.template_counts.items():
        if not isinstance(identifier, str) or not SHA256.fullmatch(identifier):
            raise ValueError("Expected a canonical SHA-256 template ID for each template count")
        count = _count(count)
        index = vocabulary.indices.get(identifier)
        if index is None:
            unknown += count
            unseen.append(identifier)
        else:
            known.append((index, count))
    known.sort()
    if sum(count for _, count in known) + unknown != total:
        raise ValueError("Known and unknown template counts must sum to the eligible event count")
    if unknown:
        known.append((vocabulary.unknown_index, unknown))

    severities = {}
    for level, count in session.severity_counts.items():
        if not isinstance(level, str) or not _SEVERITY.fullmatch(level):
            raise ValueError("Expected a valid HDFS severity token for each severity count")
        severities[level] = _count(count)
    if sum(severities.values()) != total:
        raise ValueError("Severity counts must sum to the eligible event count")

    warn = severities.get("WARN", 0)
    behaviour = (total, len(session.template_counts), warn, warn / total,
                 total - warn - severities.get("INFO", 0), duration)
    known.extend((vocabulary.unknown_index + offset, value)
                 for offset, value in enumerate(behaviour[:schema.behaviour_count], 1) if value)
    return SparseRow([index for index, _ in known], [value for _, value in known], unknown, tuple(unseen))


class CSRBuilder:
    """Accumulate primitive CSR buffers for a partition, without storing Python rows."""

    def __init__(self, dimension: int):
        self.dimension = dimension
        self._indices = array("i")
        self._values = array("f")
        self._offsets = array("i", [0])

    def append(self, row: SparseRow) -> None:
        self._indices.extend(row.columns)
        self._values.extend(row.values)
        self._offsets.append(len(self._indices))

    def matrix(self) -> csr_matrix:
        return csr_matrix((np.asarray(self._values), np.asarray(self._indices), np.asarray(self._offsets)),
                          shape=(len(self._offsets) - 1, self.dimension), dtype=np.float32)


def transform_sessions(sessions: Iterable[FeatureInput], schema: FeatureSchema) -> csr_matrix:
    builder = CSRBuilder(schema.dimension)
    for session in sessions:
        builder.append(extract_row(session, schema))
    return builder.matrix()


def transform_session(session: FeatureInput, schema: FeatureSchema) -> csr_matrix:
    return transform_sessions((session,), schema)
