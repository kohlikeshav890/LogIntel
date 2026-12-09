"""Shared block aggregation for bounded inference and offline batches."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from logintel.ingestion.parser import FailureCategory, ParsedLogRecord, ParseFailure


@dataclass(slots=True)
class SessionAggregate:
    block_id: str
    first_timestamp: datetime
    last_timestamp: datetime
    first_line: int
    last_line: int
    event_count: int = 0
    template_counts: Counter[str] = field(default_factory=Counter)
    severity_counts: Counter[str] = field(default_factory=Counter)

    @classmethod
    def from_event(cls, record: ParsedLogRecord) -> "SessionAggregate":
        """Start an aggregate from one eligible, single-block event."""
        (block_id,) = record.block_ids
        session = cls(block_id, record.timestamp, record.timestamp, record.line_number, record.line_number)
        session.add(record)
        return session

    @property
    def observed_duration(self) -> timedelta:
        return self.last_timestamp - self.first_timestamp

    def add(self, record: ParsedLogRecord) -> None:
        if record.block_ids != (self.block_id,):
            raise ValueError(f"Event at line {record.line_number} is ineligible for {self.block_id}")
        self.first_timestamp = min(self.first_timestamp, record.timestamp)
        self.last_timestamp = max(self.last_timestamp, record.timestamp)
        self.first_line = min(self.first_line, record.line_number)
        self.last_line = max(self.last_line, record.line_number)
        self.event_count += 1
        self.template_counts[record.template_id] += 1
        self.severity_counts[record.level] += 1


@dataclass(slots=True)
class SessionBatch:
    sessions: dict[str, SessionAggregate] = field(default_factory=dict)
    templates: dict[str, tuple[str, str]] = field(default_factory=dict)

    def add(self, record: ParsedLogRecord) -> None:
        (block_id,) = record.block_ids
        mapping = (record.component, record.template)
        if self.templates.setdefault(record.template_id, mapping) != mapping:
            raise ValueError(f"Conflicting template mapping for {record.template_id}")
        session = self.sessions.get(block_id)
        if session is None:
            self.sessions[block_id] = SessionAggregate.from_event(record)
        else:
            session.add(record)


@dataclass(slots=True)
class Coverage:
    scanned_lines: int = 0
    parsed_records: int = 0
    included_events: int = 0
    excluded_no_block: int = 0
    excluded_multiple_blocks: int = 0
    failure_categories: dict[str, int] = field(default_factory=lambda: dict.fromkeys(FailureCategory, 0))

    def observe(self, record: ParsedLogRecord | ParseFailure) -> bool:
        """Count the outcome and return whether the record can be aggregated."""
        self.scanned_lines += 1
        if isinstance(record, ParseFailure):
            self.failure_categories[record.category] += 1
            return False
        self.parsed_records += 1
        blocks = len(record.block_ids)
        if blocks == 1:
            self.included_events += 1
            return True
        if blocks == 0:
            self.excluded_no_block += 1
        else:
            self.excluded_multiple_blocks += 1
        return False
