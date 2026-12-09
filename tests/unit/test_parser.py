"""Synthetic HDFS-shaped records exercise the parser without the LogHub download."""

from datetime import datetime
from io import BytesIO

import pytest

from logintel.ingestion.parser import (
    FailureCategory,
    ParsedLogRecord,
    ParseFailure,
    iter_log_file,
    iter_records,
    parse_line,
)

HEADER = "081110 224817 16597 INFO dfs.DataNode$PacketResponder: "


def test_parse_header_and_preserve_evidence():
    raw = " \t081110\t224817  16597 NOTICE\tdfs.DataNode$PacketResponder \t:  Received: blk_-12  \r\n"
    record = parse_line(raw, 42)
    assert isinstance(record, ParsedLogRecord)
    assert record.line_number == 42
    assert record.timestamp == datetime(2008, 11, 10, 22, 48, 17)
    assert record.timestamp.tzinfo is None
    assert record.process_id == 16597
    assert record.level == "NOTICE"
    assert record.component == "dfs.DataNode$PacketResponder"
    assert record.message == "Received: blk_-12  "
    assert record.block_ids == ("blk_-12",)
    assert record.template == "Received: <BLOCK>"
    assert record.raw_line == raw[:-2]
    assert parse_line(HEADER).message == ""


def test_template_identifier_excludes_severity():
    info = parse_line(HEADER + "Received block blk_12")
    warn = parse_line(HEADER.replace("INFO", "WARN") + "Received block blk_13")
    assert isinstance(info, ParsedLogRecord)
    assert isinstance(warn, ParsedLogRecord)
    assert info.template_id == warn.template_id


@pytest.mark.parametrize(("message", "ids"), [
    ("Receiving blk_123", ("blk_123",)),
    ("Receiving blk_-123", ("blk_-123",)),
    ("blk_-001 from /mnt/blk_-001", ("blk_-001",)),
    ("(blk_-123), /tmp/blk_456.meta/blk_789; blk_-123.", ("blk_-123", "blk_456", "blk_789")),
    ("Block scanner started: size 89", ()),
    ("xblk_1 blk_2x blk_3_0 blk_4-5 tmp-blk_6 blk_- blk_+7 blk_8.9 blk_--9", ()),
])
def test_block_ids(message, ids):
    record = parse_line(HEADER + message)
    assert isinstance(record, ParsedLogRecord)
    assert record.block_ids == ids


def test_midnight_uses_the_date_field():
    before = parse_line("081110 235959 1 INFO dfs.Component: x")
    after = parse_line("081111 000000 1 INFO dfs.Component: x")
    assert isinstance(before, ParsedLogRecord)
    assert isinstance(after, ParsedLogRecord)
    assert (after.timestamp - before.timestamp).total_seconds() == 1


@pytest.mark.parametrize("stamp", ["081131 010101", "090229 010101", "081110 246000", "081110 010160"])
def test_invalid_calendar_or_clock(stamp):
    failure = parse_line(f"{stamp} 1 INFO dfs.Component: x")
    assert isinstance(failure, ParseFailure)
    assert failure.category == FailureCategory.TIMESTAMP


@pytest.mark.parametrize(("raw", "category"), [
    ("\tat dfs.Component.example(File.java:6)", FailureCategory.HEADER),
    ("081110 010203 no_pid INFO dfs.Component: x", FailureCategory.HEADER),
    ("081110 010203 1 INFO dfs.Component x", FailureCategory.HEADER),
    (HEADER + "x\ncontinuation", FailureCategory.HEADER),
    ("", FailureCategory.EMPTY),
    (b" \t\r\n", FailureCategory.EMPTY),
    (HEADER.encode() + b"\xff\n", FailureCategory.DECODING),
    (HEADER + "\ud800", FailureCategory.DECODING),
])
def test_failures_are_explicit(raw, category):
    failure = parse_line(raw, 7)
    assert isinstance(failure, ParseFailure)
    assert failure.category == category
    assert failure.line_number == 7


@pytest.mark.parametrize("terminator", ["", "\n", "\r\n"])
def test_byte_limit_excludes_line_terminator(terminator):
    text = HEADER + "été"
    byte_length = len(text.encode())
    for raw in (text + terminator, (text + terminator).encode()):
        assert isinstance(parse_line(raw, max_record_bytes=byte_length), ParsedLogRecord)
        assert parse_line(raw, max_record_bytes=byte_length - 1).category == FailureCategory.LENGTH


def test_iteration_recovers_after_oversized_lines(tmp_path):
    log_path = tmp_path / "synthetic.log"
    raw = HEADER.encode() + b"x"
    log_path.write_bytes(raw + b"\r\n" + b"x" * 150_000 + b"\n\xff\n" + raw)
    first, long_line, invalid_text, last = iter_log_file(log_path, max_record_bytes=len(raw))
    assert [row.line_number for row in (first, long_line, invalid_text, last)] == [1, 2, 3, 4]
    assert isinstance(first, ParsedLogRecord)
    assert isinstance(last, ParsedLogRecord)
    assert long_line.category == FailureCategory.LENGTH
    assert long_line.preview_truncated
    assert invalid_text.category == FailureCategory.DECODING
    assert invalid_text.preview == r"\xff"


def test_bounded_reads_and_checksum_callback():
    class BoundedStream(BytesIO):
        def readline(self, size=-1):
            assert 0 < size <= 65_536
            return super().readline(size)

    raw = b"x" * 150_000
    chunks = []
    (failure,) = iter_records(BoundedStream(raw), max_record_bytes=1, on_bytes=chunks.append)
    assert failure.category == FailureCategory.LENGTH
    assert failure.preview_truncated
    assert b"".join(chunks) == raw
