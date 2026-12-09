"""Acquire and verify the pinned LogHub HDFS v1 dataset."""

import argparse
import csv
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import unicodedata
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPOSITORY = "https://github.com/logpai/loghub"
RECORD = "https://zenodo.org/records/8196385"
ARCHIVE_NAME = "HDFS_v1.zip"
ARCHIVE_URL = f"{RECORD}/files/{ARCHIVE_NAME}?download=1"
ARCHIVE_MD5 = "76a24b4d9a6164d543fb275f89773260"
DATASET_FOLDER = "HDFS_v1"
MANIFEST = "dataset_manifest.json"
NOTICE = "LOGHUB_DATASET_NOTICE.txt"
PAPER = "https://arxiv.org/abs/2008.06448"
XU_PAPER = "https://doi.org/10.1145/1629575.1629587"
REQUIRED = ("HDFS.log", "anomaly_label.csv")
PUBLISHED = {
    "raw_log_lines": 11_175_629,
    "labelled_blocks": 575_061,
    "normal": 558_223,
    "anomalous": 16_838,
}
PUBLISHED_ARCHIVE_BYTES_APPROX = 186_600_000
PUBLISHED_LOG_GIB_APPROX = 1.47
CHUNK_SIZE = 1024**2
MAX_ARCHIVE_BYTES = 256 * CHUNK_SIZE
MAX_EXPANDED_BYTES = 4 * 1024**3
MAX_ENTRIES = 1024
MAX_LABEL_BYTES = 32 * CHUNK_SIZE
DISK_RESERVE = 64 * CHUNK_SIZE
TIMEOUT_SECONDS = 30
ATTEMPTS = 3
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
LABEL_HEADER = ["BlockId", "Label"]
LABELS = {"Normal": 1, "Anomaly": 2}
LOG_HEADER = re.compile(rb"\d{6} \d{6} \d+ [A-Z]+ [^:\s]+: ")
BLOCK_ID = re.compile(r"blk_-?[0-9]+")
WINDOWS_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}) | {
    prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}


class DatasetError(Exception):
    """The requested dataset operation could not be verified."""


def data_root(override: Path | None = None) -> Path:
    """Resolve CLI override, environment variable, then platform default."""
    configured = os.environ.get("LOGINTEL_DATA_DIR")
    if override is not None:
        return override.expanduser().resolve()
    if configured:
        return Path(configured).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return (base / "LogIntel" / "data").resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "LogIntel" / "data").resolve()
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return (base / "logintel" / "data").resolve()


def report(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def check_disk_space(directory: Path, data_bytes: int) -> None:
    free = shutil.disk_usage(directory).free
    required = data_bytes + DISK_RESERVE
    if free < required:
        raise DatasetError(f"Insufficient disk space at {directory}: need {required} bytes, have {free}")


def chunks(stream):
    return iter(lambda: stream.read(CHUNK_SIZE), b"")


def archive_digest(stream, destination=None, *, progress=False) -> str:
    checksum = hashlib.md5(usedforsecurity=False)
    written = 0
    next_report = 16 * CHUNK_SIZE
    for chunk in chunks(stream):
        written += len(chunk)
        if written > MAX_ARCHIVE_BYTES:
            raise DatasetError(f"Archive exceeds {MAX_ARCHIVE_BYTES} bytes")
        checksum.update(chunk)
        if destination is not None:
            destination.write(chunk)
        if progress and written >= next_report:
            report(f"Received {written / CHUNK_SIZE:.0f} MiB")
            next_report += 16 * CHUNK_SIZE
    return checksum.hexdigest()


def verify_digest(actual: str) -> str:
    if actual != ARCHIVE_MD5:
        raise DatasetError(f"Archive MD5 mismatch: expected {ARCHIVE_MD5}, got {actual}")
    return actual


def download_archive(destination) -> str:
    request = Request(ARCHIVE_URL, headers={"User-Agent": "LogIntel-dataset/1"})
    for attempt in range(1, ATTEMPTS + 1):
        report(f"Downloading {ARCHIVE_NAME} from Zenodo (attempt {attempt}/{ATTEMPTS})")
        destination.seek(0)
        destination.truncate()
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                if response.status != 200 or not response.geturl().startswith("https://"):
                    raise DatasetError(f"Unexpected download response: HTTP {response.status}")
                actual = archive_digest(response, destination, progress=True)
                length = response.headers.get("Content-Length")
                if length is not None and str(destination.tell()) != length.strip():
                    raise ConnectionError("Download ended before the advertised byte count")
                return actual
        except HTTPError as error:
            error.close()
            failure = str(error)
            if error.code not in RETRYABLE_STATUS:
                raise DatasetError(f"Official download failed: {failure}") from error
        except (URLError, TimeoutError, ConnectionError, http.client.HTTPException) as error:
            failure = str(error)
        report(f"Download interrupted: {failure}")
        if attempt < ATTEMPTS:
            time.sleep(2 ** (attempt - 1))
    raise DatasetError(f"Official download failed after {ATTEMPTS} attempts: {failure}")


def acquire_archive(root: Path, local_archive: Path | None, inspect_only: bool) -> tuple[Path, str]:
    archive = root / ARCHIVE_NAME
    if archive.is_symlink():
        raise DatasetError(f"Archive cache must be a regular file: {archive}")
    if archive.exists():
        if not archive.is_file():
            raise DatasetError(f"Archive cache must be a regular file: {archive}")
        with archive.open("rb") as stream:
            digest = verify_digest(archive_digest(stream))
        report(f"Reusing checksum-verified archive {archive}")
        return archive, digest
    if inspect_only and local_archive is None:
        raise DatasetError(f"Inspection needs the verified archive at {archive} or --archive FILE")

    # Reserve room for the archive before creating the partial file.
    check_disk_space(root, local_archive.stat().st_size if local_archive else MAX_ARCHIVE_BYTES)
    with tempfile.NamedTemporaryFile(dir=root, suffix=".part", delete=False) as partial:
        partial_path = Path(partial.name)
        try:
            if local_archive is None:
                digest = verify_digest(download_archive(partial))
            else:
                report(f"Copying local archive {local_archive}")
                with local_archive.open("rb") as source:
                    digest = verify_digest(archive_digest(source, partial))
            partial.close()
            try:
                # Publish without overwriting a file created by another process.
                if sys.platform == "win32":
                    partial_path.rename(archive)
                else:
                    os.link(partial_path, archive)
            except FileExistsError:
                return acquire_archive(root, None, inspect_only)
        finally:
            partial.close()
            partial_path.unlink(missing_ok=True)
    report(f"Archive MD5 matched: {digest}")
    return archive, digest


def archive_members(archive: zipfile.ZipFile) -> dict[Path, zipfile.ZipInfo]:
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
        raise DatasetError("ZIP exceeds the entry count or expanded size limit")

    members = {}
    paths = {}
    for entry in entries:
        name = entry.orig_filename
        parts = name.removesuffix("/").split("/")
        if len(parts) > 32 or any(
            part in {"", ".", ".."}
            or part.endswith((".", " "))
            or re.search(r'[\\:<>"|?*\x00-\x1f]', part)
            or part.partition(".")[0].rstrip(" ").upper() in WINDOWS_DEVICES
            for part in parts
        ):
            raise DatasetError(f"Unsafe ZIP path: {name!r}")
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if kind not in {0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG} or (
            entry.is_dir() and entry.file_size
        ):
            raise DatasetError(f"Unsafe ZIP entry type: {name!r}")
        path = Path(*parts)
        if path in members or len(parts) == 1 and parts[0].casefold() in {
            MANIFEST.casefold(), NOTICE.casefold()
        }:
            raise DatasetError(f"Conflicting ZIP destination: {name!r}")
        for parent in (*reversed(path.parents[:-1]), path):
            key = unicodedata.normalize("NFC", parent.as_posix()).casefold()
            directory = parent != path or entry.is_dir()
            destination = (parent.as_posix(), directory)
            if paths.setdefault(key, destination) != destination:
                raise DatasetError(f"Conflicting ZIP destination: {name!r}")
        members[path] = entry
    return members


def discover_required(members: dict[Path, zipfile.ZipInfo]) -> dict[str, Path]:
    found = {}
    for name in REQUIRED:
        matches = [
            path for path, entry in members.items()
            if path.name.casefold() == name.casefold() and not entry.is_dir()
        ]
        if len(matches) != 1:
            raise DatasetError(f"Expected one {name} in the archive, found {len(matches)}: {matches}")
        found[name] = matches[0]
    return found


def contained_path(directory: Path, relative: Path) -> Path:
    target = directory / relative
    if target.resolve() != directory.resolve() / relative:
        raise DatasetError(f"Unsafe dataset destination: {target}")
    return target


def extract_members(archive: zipfile.ZipFile, members: dict[Path, zipfile.ZipInfo], stage: Path):
    for relative, entry in members.items():
        target = contained_path(stage, relative)
        if entry.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as source, target.open("xb") as destination:
                shutil.copyfileobj(source, destination, length=CHUNK_SIZE)


def checked_file(path: Path, entry: zipfile.ZipInfo, expected_sha256: str, *, capture: bool = False) -> dict:
    if not path.is_file() or path.stat().st_size != entry.file_size:
        raise DatasetError(f"Required file is missing or differs in size from the verified ZIP: {path}")
    checksum = hashlib.sha256()
    crc, size, lines = 0, 0, 0
    last = b""
    captured = bytearray() if capture else None
    with path.open("rb") as stream:
        for chunk in chunks(stream):
            size += len(chunk)
            if size > entry.file_size:
                raise DatasetError(f"File grew during inspection: {path}")
            checksum.update(chunk)
            crc = zlib.crc32(chunk, crc)
            lines += chunk.count(b"\n")
            last = chunk[-1:]
            if captured is not None:
                captured.extend(chunk)
    sha256 = checksum.hexdigest()
    if size != entry.file_size or crc != entry.CRC or sha256 != expected_sha256:
        raise DatasetError(f"Required file differs from the verified ZIP: {path}")
    return {
        "size_bytes": size,
        "sha256": sha256,
        "lines": lines + int(bool(last) and last != b"\n"),
        "content": captured,
    }


def inspect_labels(stream) -> tuple[dict, list[str]]:
    reader = csv.reader(stream, strict=True)
    header = next(reader, [])
    if header != LABEL_HEADER:
        raise DatasetError(f"Unexpected label CSV header: expected {LABEL_HEADER}, got {header}")
    counts = {
        "labelled_blocks": 0, "normal": 0, "anomalous": 0, "invalid_label_rows": 0,
        "invalid_block_id_rows": 0, "malformed_rows": 0, "duplicate_rows": 0,
        "duplicate_block_ids": 0, "conflicting_duplicate_block_ids": 0,
    }
    seen = {}
    duplicates, conflicts = set(), set()
    for row in reader:
        if len(row) != 2:
            counts["malformed_rows"] += 1
            continue
        block_id, label = row
        label_bit = LABELS.get(label, 0)
        if not label_bit:
            counts["invalid_label_rows"] += 1
        if not BLOCK_ID.fullmatch(block_id):
            counts["invalid_block_id_rows"] += 1
            continue
        if block_id in seen:
            counts["duplicate_rows"] += 1
            duplicates.add(block_id)
        seen[block_id] = seen.get(block_id, 0) | label_bit
        if seen[block_id] == 3:
            conflicts.add(block_id)
        if label_bit:
            counts["normal" if label_bit == 1 else "anomalous"] += 1
    counts["labelled_blocks"] = len(seen)
    counts["duplicate_block_ids"] = len(duplicates)
    counts["conflicting_duplicate_block_ids"] = len(conflicts)
    valid_labels = counts["normal"] + counts["anomalous"]
    counts["anomaly_percentage"] = 100 * counts["anomalous"] / valid_labels if valid_labels else None
    return counts, header


def inspect_dataset(directory: Path, found: dict[str, Path], archive: zipfile.ZipFile,
                    members: dict[Path, zipfile.ZipInfo]):
    log_path, label_path = (contained_path(directory, found[name]) for name in REQUIRED)
    if members[found[REQUIRED[1]]].file_size > MAX_LABEL_BYTES:
        raise DatasetError("Label CSV exceeds inspection size limit")
    log_entry, label_entry = (members[found[name]] for name in REQUIRED)
    with archive.open(log_entry) as stream:
        log = checked_file(log_path, log_entry, hashlib.file_digest(stream, "sha256").hexdigest())
    with archive.open(label_entry) as stream:
        labels = checked_file(label_path, label_entry, hashlib.file_digest(stream, "sha256").hexdigest(), capture=True)
    with io.TextIOWrapper(io.BytesIO(labels.pop("content")), encoding="utf-8-sig", newline="") as stream:
        label_counts, label_header = inspect_labels(stream)

    with log_path.open("rb") as stream:
        sample = [stream.readline(4096) for _ in range(5)]
    sample = [line for line in sample if line]
    matches = sum(bool(LOG_HEADER.match(line)) for line in sample)
    raw_lines = log.pop("lines")
    labels.pop("lines")
    log.pop("content")
    actual = {"raw_log_lines": raw_lines, **label_counts}
    issues = [
        f"{key}: published {expected}, observed {actual[key]}"
        for key, expected in PUBLISHED.items() if actual[key] != expected
    ]
    for key in (
        "invalid_label_rows", "invalid_block_id_rows", "malformed_rows", "duplicate_block_ids",
        "conflicting_duplicate_block_ids",
    ):
        if actual[key]:
            issues.append(f"{key}: {actual[key]}")
    if not sample or matches != len(sample):
        issues.append(f"Expected HDFS header shape in {len(sample)} sampled records, matched {matches}")
    return {
        "files": {
            name: {"path": found[name].as_posix(), **info}
            for name, info in zip(REQUIRED, (log, labels), strict=True)
        },
        "statistics": actual,
        "label_csv_header": label_header,
        "format_sample": {
            "records_checked": len(sample),
            "matching_header_shape": matches,
            "header_shape": "YYMMDD HHMMSS numeric PID level component: message",
        },
        "issues": issues,
    }


def write_manifest(directory: Path, manifest: dict) -> None:
    target = contained_path(directory, Path(MANIFEST))
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=directory, suffix=".tmp", delete=False
    ) as output:
        temporary = Path(output.name)
        try:
            json.dump(manifest, output, indent=2, allow_nan=False)
            output.write("\n")
            output.close()
            temporary.replace(target)
        finally:
            if temporary.exists():
                output.close()
                temporary.unlink()


def verify_directory(directory, archive, digest, zipped, found, members, started) -> dict:
    started_inspection = time.monotonic()
    report("Inspecting raw log and label CSV")
    inspection = inspect_dataset(directory, found, zipped, members)
    elapsed = round(time.monotonic() - started_inspection, 3)
    manifest = {
        "schema_version": 1,
        "dataset": {"name": "LogHub HDFS", "version": "v1"},
        "source": {"repository": REPOSITORY, "dataset_documentation": f"{REPOSITORY}/tree/master/HDFS",
                   "zenodo_record": RECORD, "archive_url": ARCHIVE_URL},
        "archive": {
            "name": ARCHIVE_NAME,
            "published_md5": ARCHIVE_MD5,
            "actual_md5": digest,
            "size_bytes": archive.stat().st_size,
        },
        "acquired_at_utc": datetime.fromtimestamp(archive.stat().st_mtime, UTC).isoformat(),
        "verified_at_utc": datetime.now(UTC).isoformat(),
        "published_statistics": {
            **PUBLISHED,
            "archive_bytes_approx": PUBLISHED_ARCHIVE_BYTES_APPROX,
            "raw_log_gib_approx": PUBLISHED_LOG_GIB_APPROX,
        },
        "license": {
            "source": RECORD, "notice_file": NOTICE, "attribution": "Curated by LOGPAI",
            "references": [PAPER, XU_PAPER],
        },
        **inspection,
        "verification_status": "passed" if not inspection["issues"] else "data_quality_issue",
        "inspection_seconds": elapsed,
        "acquisition_and_verification_seconds": round(time.monotonic() - started, 3),
    }
    notice = contained_path(directory, Path(NOTICE))
    if not notice.exists():
        with notice.open("x", encoding="utf-8") as output:
            output.write(
                "LogHub HDFS v1 · Curated by LOGPAI\n\n"
                "The dataset is available for research and academic use. Retain this notice "
                "with copies and attribute use or distribution to the LogHub repository. "
                "Cite the LogHub paper where applicable.\n\n"
                f"Publisher's license notice and record: {RECORD}\n"
                f"LogHub repository: {REPOSITORY}\nLogHub paper: {PAPER}\n"
                f"Original HDFS study: {XU_PAPER}\n"
            )
    write_manifest(directory, manifest)
    return manifest


def acquire_dataset(root: Path, local_archive: Path | None = None, *, inspect_only=False) -> Path:
    """Verify cached data or acquire and inspect a fresh copy before publishing it."""
    started = time.monotonic()
    target = root / DATASET_FOLDER
    if target.is_symlink() or target.resolve() != target:
        raise DatasetError(f"Dataset directory must be a real directory: {target}")
    if inspect_only and not target.is_dir():
        raise DatasetError(f"No extracted dataset directory to inspect: {target}")
    root.mkdir(parents=True, exist_ok=True)
    archive, digest = acquire_archive(root, local_archive, inspect_only)
    with zipfile.ZipFile(archive) as zipped:
        members = archive_members(zipped)
        found = discover_required(members)
        if target.exists():
            if not target.is_dir():
                raise DatasetError(f"Existing dataset destination is not a directory: {target}")
            report(f"Rechecking existing extracted files in {target}")
            manifest = verify_directory(target, archive, digest, zipped, found, members, started)
        else:
            check_disk_space(root, sum(entry.file_size for entry in members.values()))
            with tempfile.TemporaryDirectory(dir=root, prefix=".hdfs-stage-") as temporary:
                stage = Path(temporary) / DATASET_FOLDER
                stage.mkdir()
                report(f"Extracting {len(members)} ZIP entries")
                extract_members(zipped, members, stage)
                manifest = verify_directory(stage, archive, digest, zipped, found, members, started)
                # Atomically publish the complete staged directory.
                if target.exists():
                    raise DatasetError(f"Dataset appeared during extraction. Rerun to verify {target}")
                stage.rename(target)
    path = target / MANIFEST
    if manifest["issues"]:
        raise DatasetError(f"Data-quality issues recorded in {path}: " + "; ".join(manifest["issues"]))
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="External storage root (overrides LOGINTEL_DATA_DIR)")
    parser.add_argument("--archive", type=Path, help="Local copy of the official ZIP for an empty cache")
    parser.add_argument("--inspect", action="store_true", help="Recheck existing extracted files without downloading")
    args = parser.parse_args(argv)
    try:
        path = acquire_dataset(data_root(args.data_dir), args.archive, inspect_only=args.inspect)
    except KeyboardInterrupt:
        report("Dataset verification interrupted. Rerun to continue using any verified archive.")
        return 130
    except (
        DatasetError, OSError, RuntimeError, zipfile.BadZipFile, csv.Error, UnicodeError,
        NotImplementedError, zlib.error,
    ) as error:
        report(f"Dataset verification failed: {error}")
        return 1
    print(f"Dataset verified. Manifest: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
