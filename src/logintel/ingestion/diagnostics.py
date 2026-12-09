"""Audit HDFS parser coverage with bounded memory and JSON output."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from itertools import islice
from pathlib import Path

from logintel.ingestion import dataset
from logintel.ingestion.parser import (
    DEFAULT_LEVELS,
    DEFAULT_MAX_RECORD_BYTES,
    PARSER_VERSION,
    FailureCategory,
    ParseFailure,
    iter_records,
)
from logintel.ingestion.templates import NORMALIZATION_VERSION

REPORT_VERSION = 1
TEMPLATE_COUNT_LIMIT = 10_000
TEMPLATE_EXAMPLE_LIMIT = 20
EXAMPLE_TEXT_LIMIT = 360
FAILURE_EXAMPLES_PER_CATEGORY = 3
DISTRIBUTION_LIMIT = 256
DISTRIBUTION_KEY_LIMIT = 128
PROGRESS_INTERVAL = 1_000_000


def resolve_source(root: Path, log_file: Path | None) -> tuple[Path, dict]:
    """Use the verified manifest for HDFS v1, or identify an explicit input file."""
    if log_file is not None:
        path = log_file.resolve(strict=True)
        return path, {"path": str(path), "dataset": None}

    manifest_path = root / dataset.DATASET_FOLDER / dataset.MANIFEST
    manifest_bytes = manifest_path.read_bytes()
    try:
        manifest = json.loads(manifest_bytes)
        if manifest["schema_version"] != 1 or manifest["verification_status"] != "passed":
            raise dataset.DatasetError(f"Expected a verified version 1 manifest at {manifest_path}")
        entry = manifest["files"]["HDFS.log"]
        relative = Path(entry["path"])
        if relative.anchor or ".." in relative.parts:
            raise ValueError("Expected a relative HDFS.log path within the dataset directory")
        path = dataset.contained_path(manifest_path.parent, relative).resolve(strict=True)
        if path.stat().st_size != entry["size_bytes"]:
            raise dataset.DatasetError(f"Log size differs from the verified manifest: {path}")
        return path, {
            "path": str(path),
            "dataset": manifest["dataset"],
            "manifest_path": str(manifest_path.resolve()),
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "expected_file_sha256": entry["sha256"],
            "expected_physical_lines": manifest["statistics"]["raw_log_lines"],
        }
    except (KeyError, TypeError, ValueError) as error:
        raise dataset.DatasetError(f"Invalid dataset manifest {manifest_path}: {error}") from error


def _count_group(counts: Counter[str], value: str) -> int:
    if len(value) <= DISTRIBUTION_KEY_LIMIT and (value in counts or len(counts) < DISTRIBUTION_LIMIT):
        counts[value] += 1
        return 0
    return 1


def scan_log(
    path: Path, *, max_lines: int | None = None, max_record_bytes: int = DEFAULT_MAX_RECORD_BYTES,
    on_progress: Callable[[int], None] | None = None,
) -> dict:
    """Scan up to a physical-line limit and check for EOF without parsing another line."""
    if max_lines is not None and max_lines < 1:
        raise ValueError("max_lines must be positive")
    started = time.perf_counter()
    checksum = hashlib.sha256()
    block_counts = [0, 0, 0]
    failures = dict.fromkeys(FailureCategory, 0)
    failure_examples: list[dict] = []
    examples: dict[str, dict] = {}
    template_ids: set[str] | None = set()
    severity: Counter[str] = Counter()
    components: Counter[str] = Counter()
    other_severity = other_components = unexpected_level = 0
    scanned = parsed = out_of_order = 0
    earliest = latest = previous = None

    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        records = iter_records(stream, max_record_bytes=max_record_bytes, on_bytes=checksum.update)
        for record in islice(records, max_lines):
            scanned += 1
            if on_progress is not None and scanned % PROGRESS_INTERVAL == 0:
                on_progress(scanned)
            if isinstance(record, ParseFailure):
                failures[record.category] += 1
                if failures[record.category] <= FAILURE_EXAMPLES_PER_CATEGORY:
                    failure_examples.append(asdict(record))
                continue

            parsed += 1
            block_counts[min(2, len(record.block_ids))] += 1
            other_severity += _count_group(severity, record.level)
            other_components += _count_group(components, record.component)
            unexpected_level += record.level not in DEFAULT_LEVELS
            timestamp = record.timestamp
            if earliest is None or timestamp < earliest:
                earliest = timestamp
            if latest is None or timestamp > latest:
                latest = timestamp
            out_of_order += previous is not None and timestamp < previous
            previous = timestamp

            if template_ids is not None:
                template_ids.add(record.template_id)
                if len(template_ids) > TEMPLATE_COUNT_LIMIT:
                    template_ids = None
            if len(examples) < TEMPLATE_EXAMPLE_LIMIT and record.template_id not in examples:
                examples[record.template_id] = {
                    "line_number": record.line_number,
                    "component": record.component[:EXAMPLE_TEXT_LIMIT],
                    "message": record.message[:EXAMPLE_TEXT_LIMIT],
                    "template": record.template[:EXAMPLE_TEXT_LIMIT],
                    "template_id": record.template_id,
                    "text_truncated": max(len(record.component), len(record.message), len(record.template))
                    > EXAMPLE_TEXT_LIMIT,
                }

        complete = not stream.peek(1)
        scanned_bytes = stream.tell()
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise dataset.DatasetError(f"Log changed during the scan: {path}")

    failed = sum(failures.values())
    if scanned != parsed + failed or parsed != sum(block_counts):
        raise RuntimeError("Parser coverage counters did not reconcile")
    elapsed = time.perf_counter() - started
    return {
        "schema_version": REPORT_VERSION,
        "parser_version": PARSER_VERSION,
        "normalization_version": NORMALIZATION_VERSION,
        "complete": complete,
        "max_lines": max_lines,
        "max_record_bytes": max_record_bytes,
        "source_size_bytes": before.st_size,
        "scanned_bytes": scanned_bytes,
        "scanned_bytes_sha256": checksum.hexdigest(),
        "scanned_lines": scanned,
        "parsed_lines": parsed,
        "failed_lines": failed,
        "failure_rate": failed / scanned if scanned else 0.0,
        "failure_categories": failures,
        "block_id_counts": dict(zip(("none", "single", "multiple"), block_counts)),
        "severity_distribution": dict(severity),
        "severity_unlisted_lines": other_severity,
        "unexpected_severity_lines": unexpected_level,
        "component_distribution": dict(components),
        "component_unlisted_lines": other_components,
        "earliest_timestamp": earliest.isoformat() if earliest is not None else None,
        "latest_timestamp": latest.isoformat() if latest is not None else None,
        "out_of_order_timestamps": out_of_order,
        "distinct_template_ids": len(template_ids) if template_ids is not None else None,
        "distinct_template_limit": TEMPLATE_COUNT_LIMIT,
        "template_examples": list(examples.values()),
        "failure_examples": failure_examples,
        "elapsed_seconds": elapsed,
        "lines_per_second": scanned / elapsed,
    }


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def _write_report(output: Path, report: dict) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
        # Publish the complete report without replacing a concurrent output.
        if os.name == "nt":
            temporary.rename(output)
        else:
            os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Override the configured data root")
    parser.add_argument("--log-file", type=Path, help="Scan this file instead of resolving the dataset manifest")
    parser.add_argument("--max-lines", type=_positive_int, help="Scan at most this many physical lines")
    parser.add_argument("--max-record-bytes", type=_positive_int, default=DEFAULT_MAX_RECORD_BYTES,
                        help="Maximum UTF-8 record bytes excluding LF/CRLF (default: %(default)s)")
    parser.add_argument("--output", type=Path, help="New JSON report path (defaults under the data root)")
    args = parser.parse_args(argv)

    try:
        root = dataset.data_root(args.data_dir)
        path, source = resolve_source(root, args.log_file)
        scope = f"first_{args.max_lines}" if args.max_lines is not None else "full"
        prefix = "parser_diagnostics" if args.log_file is None else "custom_parser_diagnostics"
        output = args.output or root / dataset.DATASET_FOLDER / f"{prefix}_{scope}.json"
        if output.exists():
            raise FileExistsError(f"Choose a new report path because this path exists: {output}")
        report = scan_log(path, max_lines=args.max_lines, max_record_bytes=args.max_record_bytes,
                          on_progress=lambda lines: dataset.report(f"Scanned {lines:,} physical lines"))
        report["source"] = source
        matches_manifest = None
        if report["complete"] and args.log_file is None:
            matches_manifest = (
                report["scanned_bytes_sha256"] == source["expected_file_sha256"]
                and report["scanned_lines"] == source["expected_physical_lines"]
            )
        report["matches_verified_manifest"] = matches_manifest
        _write_report(output, report)
        dataset.report(f"Scanned {report['scanned_lines']:,} physical lines in {report['elapsed_seconds']:.2f}s")
        dataset.report(f"Wrote diagnostics to {output}")
        if matches_manifest is False:
            raise dataset.DatasetError("Complete scan did not match the verified manifest checksum and line count")
    except (OSError, dataset.DatasetError, ValueError) as error:
        print(f"Parser diagnostics error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
