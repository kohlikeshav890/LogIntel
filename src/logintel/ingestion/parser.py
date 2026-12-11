"""Parse individual HDFS records and stream physical log lines."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO

from logintel.ingestion.templates import (
    extract_block_ids,
    normalize_message,
    template_identifier,
)

PARSER_VERSION = "hdfs-header-v1"
DEFAULT_MAX_RECORD_BYTES = 64 * 1024
DEFAULT_LEVELS = frozenset({"TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL"})
FAILURE_PREVIEW_LIMIT = 240
_DRAIN_BYTES = 64 * 1024

_HEADER = re.compile(
    r"[ \t]*(?P<date>[0-9]{6})[ \t]+(?P<time>[0-9]{6})[ \t]+"
    r"(?P<pid>[0-9]{1,10})[ \t]+(?P<level>[A-Za-z][A-Za-z0-9_-]*)[ \t]+"
    r"(?P<component>[A-Za-z_$][A-Za-z0-9_.$-]*)[ \t]*:[ \t]*"
    r"(?P<message>[^\r\n]*)"
)


class FailureCategory(StrEnum):
    EMPTY = "empty_record"
    HEADER = "malformed_header"
    TIMESTAMP = "invalid_timestamp"
    DECODING = "decoding_error"
    LENGTH = "record_too_long"


@dataclass(frozen=True, slots=True)
class ParseFailure:
    line_number: int
    category: FailureCategory
    preview: str
    preview_truncated: bool


@dataclass(frozen=True, slots=True)
class ParsedLogRecord:
    line_number: int
    timestamp: datetime
    process_id: int
    level: str
    component: str
    message: str
    block_ids: tuple[str, ...]
    template: str
    template_id: str
    raw_line: str


@dataclass(frozen=True, slots=True)
class IndexedRecord:
    outcome: ParsedLogRecord | ParseFailure
    byte_offset: int
    raw_length: int


def _failure(line_number: int, category: FailureCategory, raw: str | bytes) -> ParseFailure:
    preview = raw[:FAILURE_PREVIEW_LIMIT]
    if isinstance(preview, bytes):
        preview = preview.decode("utf-8", errors="backslashreplace")
    return ParseFailure(
        line_number, category, preview[:FAILURE_PREVIEW_LIMIT],
        len(raw) > FAILURE_PREVIEW_LIMIT or len(preview) > FAILURE_PREVIEW_LIMIT,
    )


def parse_line(
    raw: str | bytes, line_number: int = 1, *, max_record_bytes: int = DEFAULT_MAX_RECORD_BYTES,
) -> ParsedLogRecord | ParseFailure:
    """Parse one LF/CRLF-delimited or unterminated record with strict UTF-8."""
    if max_record_bytes < 1:
        raise ValueError("max_record_bytes must be positive")
    if isinstance(raw, bytes):
        if raw.endswith(b"\n"):
            raw = raw[:-1].removesuffix(b"\r")
        if len(raw) > max_record_bytes:
            return _failure(line_number, FailureCategory.LENGTH, raw)
        try:
            line = raw.decode("utf-8")
        except UnicodeDecodeError:
            return _failure(line_number, FailureCategory.DECODING, raw)
    else:
        line = raw[:-1].removesuffix("\r") if raw.endswith("\n") else raw
        if len(line) > max_record_bytes:
            return _failure(line_number, FailureCategory.LENGTH, line)
        try:
            byte_length = len(line.encode("utf-8"))
        except UnicodeEncodeError:
            return _failure(line_number, FailureCategory.DECODING, line)
        if byte_length > max_record_bytes:
            return _failure(line_number, FailureCategory.LENGTH, line)

    if not line.strip():
        return _failure(line_number, FailureCategory.EMPTY, line)
    header = _HEADER.fullmatch(line)
    if header is None:
        return _failure(line_number, FailureCategory.HEADER, line)
    date, time, pid, level, component, message = header.groups()
    try:
        timestamp = datetime(
            2000 + int(date[:2]), int(date[2:4]), int(date[4:]),
            int(time[:2]), int(time[2:4]), int(time[4:]),
        )
    except ValueError:
        return _failure(line_number, FailureCategory.TIMESTAMP, line)
    block_ids = extract_block_ids(message)
    template = normalize_message(message)
    return ParsedLogRecord(
        line_number, timestamp, int(pid), level, component, message,
        block_ids, template, template_identifier(component, template), line,
    )


def iter_indexed_records(
    stream: BinaryIO, *, max_record_bytes: int = DEFAULT_MAX_RECORD_BYTES,
    on_bytes: Callable[[bytes], None] | None = None,
) -> Iterator[IndexedRecord]:
    """Yield outcomes and byte ranges relative to the start of this scan.

    An optional callback receives each consumed byte once, including terminators
    and rejected records. A caller can use it to hash the scanned bytes.
    """
    if max_record_bytes < 1:
        raise ValueError("max_record_bytes must be positive")
    line_number = 0
    offset = 0
    read_limit = max_record_bytes + 2  # Allow a CRLF beyond the payload limit.
    while raw := stream.readline(read_limit):
        line_number += 1
        raw_length = len(raw)
        if on_bytes is not None:
            on_bytes(raw)
        result = parse_line(raw, line_number, max_record_bytes=max_record_bytes)
        if len(raw) == read_limit and not raw.endswith(b"\n"):
            while chunk := stream.readline(_DRAIN_BYTES):
                raw_length += len(chunk)
                if on_bytes is not None:
                    on_bytes(chunk)
                if chunk.endswith(b"\n"):
                    break
            # This outcome describes the drained line even with a tiny byte cap.
            if isinstance(result, ParseFailure) and not result.preview_truncated:
                result = ParseFailure(line_number, result.category, result.preview, True)
        yield IndexedRecord(result, offset, raw_length)
        offset += raw_length


def iter_records(
    stream: BinaryIO, *, max_record_bytes: int = DEFAULT_MAX_RECORD_BYTES,
    on_bytes: Callable[[bytes], None] | None = None,
) -> Iterator[ParsedLogRecord | ParseFailure]:
    """Yield one outcome per physical line, with bounded reads and optional byte callback."""
    for record in iter_indexed_records(stream, max_record_bytes=max_record_bytes, on_bytes=on_bytes):
        yield record.outcome


def iter_log_file(
    path: Path, *, max_record_bytes: int = DEFAULT_MAX_RECORD_BYTES,
) -> Iterator[ParsedLogRecord | ParseFailure]:
    """Open and stream a local file. Use the path and line numbers for evidence."""
    with path.open("rb") as stream:
        yield from iter_records(stream, max_record_bytes=max_record_bytes)
