"""Normalization tests use synthetic HDFS-shaped messages."""

import hashlib

import pytest

from logintel.ingestion.templates import (
    NORMALIZATION_VERSION,
    normalize_message,
    template_identifier,
)


@pytest.mark.parametrize(("message", "expected"), [
    ("Receiving block blk_-123 src: /10.2.3.4:1234 dest: /10.2.3.5:50010",
     "Receiving block <BLOCK> src: /<IP>:<PORT> dest: /<IP>:<PORT>"),
    ("Received blk_123 of size 1024 from /10.2.3.4.", "Received <BLOCK> of size <NUM> from /<IP>."),
    ("Deleting blk_123 file /mnt/dfs/current/subdir28/blk_123.meta.", "Deleting <BLOCK> file <PATH>."),
    ("BLOCK* NameSystem.allocateBlock: /user/root/job_123/part-00012. blk_-123",
     "BLOCK* NameSystem.allocateBlock: <PATH>. <BLOCK>"),
    ("/10.2.3.4/blocks/blk_123 and (10.2.3.4:0)", "<PATH> and (<IP>:<PORT>)"),
    ("10.2.3.4:50010:Transmitted block blk_123 to /10.2.3.5:50010",
     "<IP>:<PORT>:Transmitted block <BLOCK> to /<IP>:<PORT>"),
    ("PacketResponder\t 2 for block blk_123 terminating", "PacketResponder <NUM> for block <BLOCK> terminating"),
    ("PacketResponder blk_-123 2 Exception java.io.EOFException",
     "PacketResponder <BLOCK> <NUM> Exception java.io.EOFException"),
    ("FS2: java.io.IOException: Failed code 500 size 1.5 version 3",
     "FS2: java.io.IOException: Failed code 500 size 1.5 version 3"),
    ("FS2: Succeeded code 200 size 0", "FS2: Succeeded code 200 size <NUM>"),
    ("Bad peers 999.10.20.30 1.2.3.4.5 10.2.3.4:65536", "Bad peers 999.10.20.30 1.2.3.4.5 <IP>:65536"),
    ("blk_1x and blk_2-3", "blk_1x and blk_2-3"),
])
def test_normalization_and_idempotence(message, expected):
    assert normalize_message(message) == expected
    assert normalize_message(expected) == expected


def test_deterministic_identifier_matches_canonical_encoding():
    canonical = f"{NORMALIZATION_VERSION}\0dfs.DataNode\0Receiving block <BLOCK>"
    first = template_identifier("dfs.DataNode", "Receiving block <BLOCK>")
    other = template_identifier("dfs.FSNamesystem", "Receiving block <BLOCK>")
    assert first == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert first != other
