"""Read bounded byte ranges from an analysis's verified local evidence index."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from logintel.api.analysis_schemas import AnalysisSummary

SPAN_COLUMNS = """e.byte_offset, e.raw_length,
    previous.byte_offset + previous.raw_length AS previous_end, following.byte_offset AS following_offset"""
SPAN_JOINS = """
LEFT JOIN events previous ON previous.line_number = e.line_number - 1
LEFT JOIN events following ON following.line_number = e.line_number + 1
"""


@dataclass(slots=True)
class ReadStatistics:
    records_read: int = 0
    logical_bytes_read: int = 0
    read_calls: int = 0

    def read(self, stream: BinaryIO, size: int) -> bytes:
        self.read_calls += 1
        data = stream.read(size)
        self.logical_bytes_read += len(data)
        return data


@dataclass(frozen=True, slots=True)
class EvidenceIndex:
    connection: sqlite3.Connection
    source: Path
    size: int
    mtime_ns: int
    summary: AnalysisSummary
    max_record_bytes: int | None = None

    @contextmanager
    def open_source(self) -> Iterator[BinaryIO]:
        with self.source.open("rb") as stream:
            self._check_source(stream)
            try:
                yield stream
            finally:
                self._check_source(stream)

    def _check_source(self, stream: BinaryIO) -> None:
        stat = os.fstat(stream.fileno())
        path_stat = self.source.stat()
        if (stat.st_size, stat.st_mtime_ns) != (self.size, self.mtime_ns):
            raise ValueError("Source size or modification time differs from the analysis")
        if not os.path.samestat(stat, path_stat):
            raise ValueError("Source path no longer identifies the opened file")

    def span(self, line_number: int) -> sqlite3.Row:
        row = self.connection.execute(
            f"""SELECT e.line_number, {SPAN_COLUMNS} FROM events e {SPAN_JOINS} WHERE e.line_number = ?""",
            (line_number,),
        ).fetchone()
        if row is None:
            raise ValueError("Physical record is absent from the evidence index")
        return row

    def check_span(self, row: sqlite3.Row) -> tuple[int, int]:
        """Check a span against the source and adjacent indexed positions."""
        offset, length = row["byte_offset"], row["raw_length"]
        end = offset + length
        if offset < 0 or length < 1 or end > self.size:
            raise ValueError("Evidence range is outside the source")
        preceding = 0 if row["line_number"] == 1 else row["previous_end"]
        following = self.size if row["following_offset"] is None else row["following_offset"]
        if offset != preceding or end != following:
            raise ValueError("Evidence range does not align with adjacent indexed records")
        return offset, length

    @staticmethod
    def check_guard(guard: bytes) -> None:
        if guard != b"\n":
            raise ValueError("Evidence range does not start at a physical line boundary")

    def check_delimiters(self, raw: bytes, size: int, end: int, *, trailing: bytes | None = None) -> None:
        final_byte = raw[-1:] if trailing is None else trailing
        payload_size = size - 1 if trailing is None else size
        if (len(raw) != size or not final_byte or raw.find(b"\n", 0, payload_size) != -1
                or (end < self.size and final_byte != b"\n")):
            raise ValueError("Evidence range is truncated or crosses a physical line boundary")

    def read_range(self, stream: BinaryIO, row: sqlite3.Row, stats: ReadStatistics,
                   *, max_bytes: int | None = None) -> bytes:
        """Validate a physical record and read its original bytes or a bounded prefix."""
        offset, length = self.check_span(row)
        end = offset + length
        if offset:
            stream.seek(offset - 1)
            self.check_guard(stats.read(stream, 1))
        else:
            stream.seek(0)
        size = length if max_bytes is None else min(length, max_bytes)
        if size < 1:
            raise ValueError("Evidence read requires a positive byte allowance")
        raw = stats.read(stream, size)
        trailing = None
        if size < length:
            stream.seek(end - 1)
            trailing = stats.read(stream, 1)
        self.check_delimiters(raw, size, end, trailing=trailing)
        stats.records_read += 1
        return raw
