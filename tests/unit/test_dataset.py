import hashlib
import io
import json
import stat
import zipfile
from urllib.error import URLError

import pytest

from logintel.ingestion import dataset

# Tiny invented records exercise acquisition and inspection without using LogHub data.
SYNTHETIC_LOG = (
    b"261209 090000 1 INFO test.Component: synthetic blk_1\n"
    b"261209 090001 1 WARN test.Component: synthetic blk_2"
)
SYNTHETIC_CSV = "BlockId,Label\r\nblk_1,Normal\r\nblk_2,Anomaly\r\n"


@pytest.fixture
def local_zip(tmp_path, monkeypatch):
    path = tmp_path / "fixture.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("example/logs/HDFS.log", SYNTHETIC_LOG)
        archive.writestr("example/labels/anomaly_label.csv", SYNTHETIC_CSV)
        archive.writestr("example/LICENSE", "Synthetic fixture notice")
    monkeypatch.setattr(dataset, "ARCHIVE_MD5", hashlib.md5(path.read_bytes()).hexdigest())
    monkeypatch.setattr(
        dataset, "PUBLISHED",
        {"raw_log_lines": 2, "labelled_blocks": 2, "normal": 1, "anomalous": 1},
    )
    return path


def test_streamed_checksum(monkeypatch):
    monkeypatch.setattr(dataset, "CHUNK_SIZE", 2)
    content = b"synthetic archive bytes"
    output = io.BytesIO()
    result = dataset.archive_digest(io.BytesIO(content), output)
    assert result == hashlib.md5(content).hexdigest()
    assert output.getvalue() == content


def test_checksum_mismatch_is_not_cached(tmp_path, local_zip):
    local_zip.write_bytes(b"wrong bytes")
    root = tmp_path / "data"
    with pytest.raises(dataset.DatasetError, match="MD5 mismatch"):
        dataset.acquire_dataset(root, local_zip)
    assert list(root.iterdir()) == []


def test_local_archive_extraction_and_manifest(tmp_path, local_zip):
    path = dataset.acquire_dataset(tmp_path / "data", local_zip)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert manifest["verification_status"] == "passed"
    assert manifest["archive"]["actual_md5"] == dataset.ARCHIVE_MD5
    assert manifest["acquired_at_utc"].endswith("+00:00")
    assert manifest["format_sample"]["matching_header_shape"] == 2
    stats = manifest["statistics"]
    assert stats["raw_log_lines"] == 2
    assert stats["anomaly_percentage"] == 50
    assert manifest["label_csv_header"] == dataset.LABEL_HEADER
    log = manifest["files"]["HDFS.log"]
    assert log["path"] == "example/logs/HDFS.log"
    assert log["sha256"] == hashlib.sha256(SYNTHETIC_LOG).hexdigest()
    assert (path.parent / log["path"]).read_bytes() == SYNTHETIC_LOG
    assert (path.parent / "example/LICENSE").read_text() == "Synthetic fixture notice"
    assert dataset.RECORD in (path.parent / dataset.NOTICE).read_text(encoding="utf-8")


@pytest.mark.parametrize("unsafe", ["../escape", "/absolute", "C:/absolute", r"dir\escape", "AUX.txt"])
def test_zip_rejects_unsafe_paths(tmp_path, unsafe):
    path = tmp_path / "unsafe.zip"
    stored_name = unsafe.replace("\\", "/")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(stored_name, "synthetic bytes")
    if stored_name != unsafe:
        # The Windows ZIP writer normalizes separators. Patch both ZIP name fields.
        path.write_bytes(path.read_bytes().replace(stored_name.encode(), unsafe.encode()))
    with zipfile.ZipFile(path) as archive, pytest.raises(dataset.DatasetError, match="Unsafe ZIP"):
        dataset.archive_members(archive)


@pytest.mark.parametrize("name", ["dir/con.log", "dir/COM¹.txt", "dir/lpt9", "NUL .log", "conout$",
                                    "dir/file.", "dir/file ", "dir/file:stream"])
def test_zip_rejects_windows_device_names_and_unsafe_suffixes(tmp_path, name):
    path = tmp_path / "fixture.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(name, b"fixture")
    with zipfile.ZipFile(path) as archive, pytest.raises(dataset.DatasetError, match="Unsafe ZIP"):
        dataset.archive_members(archive)


def test_zip_allows_device_name_prefixes_in_regular_filenames(tmp_path):
    names = ["dir/console.log", "dir/LPT10.log", "dir/embedded.AUX", "dir/part number.txt"]
    path = tmp_path / "fixture.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, b"fixture")
    with zipfile.ZipFile(path) as archive:
        assert [p.as_posix() for p in dataset.archive_members(archive)] == names


def test_zip_rejects_symlinks(tmp_path):
    path = tmp_path / "symlink.zip"
    link = zipfile.ZipInfo("log-link")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(link, "../outside")
    with zipfile.ZipFile(path) as archive, pytest.raises(dataset.DatasetError, match="entry type"):
        dataset.archive_members(archive)


@pytest.mark.parametrize("names", [("Dir/a", "dir/b"), ("file", "file/child")])
def test_zip_rejects_conflicting_destinations(tmp_path, names):
    path = tmp_path / "collision.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, "synthetic bytes")
    with zipfile.ZipFile(path) as archive, pytest.raises(dataset.DatasetError, match="Conflicting ZIP"):
        dataset.archive_members(archive)


def test_invalid_zip_exits_nonzero(tmp_path, monkeypatch, capsys):
    path = tmp_path / "invalid.zip"
    path.write_bytes(b"synthetic invalid zip")
    monkeypatch.setattr(dataset, "ARCHIVE_MD5", hashlib.md5(path.read_bytes()).hexdigest())
    assert dataset.main(["--data-dir", str(tmp_path / "data"), "--archive", str(path)]) == 1
    assert "File is not a zip file" in capsys.readouterr().err
    assert not (tmp_path / "data" / dataset.DATASET_FOLDER).exists()


@pytest.mark.parametrize("names", [("HDFS.log",), ("x/HDFS.log", "y/HDFS.log", "anomaly_label.csv")])
def test_missing_or_ambiguous_required_files(tmp_path, names):
    path = tmp_path / "incomplete.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, "synthetic bytes")
    with zipfile.ZipFile(path) as archive, pytest.raises(dataset.DatasetError, match="Expected one"):
        dataset.discover_required(dataset.archive_members(archive))


def test_inspect_labels_counts_duplicate_conflicting_and_invalid_rows():
    labels = io.StringIO(
        SYNTHETIC_CSV + "blk_1,Anomaly\nblk_1,Normal\nblk_3,unknown\n"
        "blk_3,Normal\nblk_4,normal\nwrong,Normal\nshort-row\n"
    )
    stats, header = dataset.inspect_labels(labels)
    assert header == ["BlockId", "Label"]
    assert stats["labelled_blocks"] == 4
    assert stats["normal"] == 3
    assert stats["anomalous"] == 2
    assert stats["anomaly_percentage"] == 40
    assert stats["duplicate_rows"] == 3
    assert stats["duplicate_block_ids"] == 2
    assert stats["conflicting_duplicate_block_ids"] == 1
    assert stats["invalid_label_rows"] == 2
    assert stats["invalid_block_id_rows"] == 1
    assert stats["malformed_rows"] == 1


def test_inspect_labels_rejects_unexpected_header():
    with pytest.raises(dataset.DatasetError, match="Unexpected label CSV header"):
        dataset.inspect_labels(io.StringIO("id,label\nblk_1,Normal\n"))


def test_published_discrepancies_report_failure(tmp_path, local_zip, monkeypatch):
    monkeypatch.setitem(dataset.PUBLISHED, "raw_log_lines", 3)
    root = tmp_path / "data"
    with pytest.raises(dataset.DatasetError, match="published 3, observed 2"):
        dataset.acquire_dataset(root, local_zip)
    manifest = json.loads((root / dataset.DATASET_FOLDER / dataset.MANIFEST).read_text())
    assert manifest["verification_status"] == "data_quality_issue"


def test_rerun_reuses_archive_but_detects_modified_extracted_data(tmp_path, local_zip, monkeypatch):
    root = tmp_path / "data"
    path = dataset.acquire_dataset(root, local_zip)
    local_zip.unlink()

    def unexpected_network(*args, **kwargs):
        pytest.fail("Cached verification must not access the network")

    monkeypatch.setattr(dataset, "urlopen", unexpected_network)
    assert dataset.acquire_dataset(root, inspect_only=True) == path
    manifest = json.loads(path.read_text(encoding="utf-8"))
    log = path.parent / manifest["files"]["HDFS.log"]["path"]
    log.write_bytes(SYNTHETIC_LOG.replace(b"blk_1", b"blk_9"))
    with pytest.raises(dataset.DatasetError, match="differs from the verified ZIP"):
        dataset.acquire_dataset(root, inspect_only=True)


def test_cached_source_sha_comparison_is_independent_of_crc(tmp_path, local_zip, monkeypatch):
    root = tmp_path / "data"
    manifest = dataset.acquire_dataset(root, local_zip)
    log = manifest.parent / "example" / "logs" / "HDFS.log"
    altered = log.read_bytes().replace(b"blk_1", b"blk_9")
    log.write_bytes(altered)
    with zipfile.ZipFile(local_zip) as archive:
        original_crc = archive.getinfo("example/logs/HDFS.log").CRC
    checksum = dataset.zlib.crc32
    monkeypatch.setattr(dataset.zlib, "crc32", lambda block, previous: (
        original_crc if block == altered else checksum(block, previous)
    ))
    original_manifest = manifest.read_bytes()
    with pytest.raises(dataset.DatasetError, match="differs from the verified ZIP"):
        dataset.acquire_dataset(root, inspect_only=True)
    assert manifest.read_bytes() == original_manifest


def test_network_retries_are_bounded(tmp_path, monkeypatch, capsys):
    attempts = []

    def unavailable(request, *, timeout):
        attempts.append((request.full_url, timeout))
        raise URLError("synthetic DNS failure")

    monkeypatch.setattr(dataset, "urlopen", unavailable)
    monkeypatch.setattr(dataset.time, "sleep", lambda seconds: None)
    root = tmp_path / "data"
    assert dataset.main(["--data-dir", str(root)]) == 1
    assert attempts == [(dataset.ARCHIVE_URL, dataset.TIMEOUT_SECONDS)] * dataset.ATTEMPTS
    assert "synthetic DNS failure" in capsys.readouterr().err
    assert list(root.iterdir()) == []


def test_incomplete_http_response_restarts_partial_download(tmp_path, local_zip, monkeypatch):
    payload = local_zip.read_bytes()
    responses = iter([payload[:5], payload])

    class Response(io.BytesIO):
        status = 200

        def __init__(self, body):
            super().__init__(body)
            self.headers = {"Content-Length": str(len(payload))}

        def geturl(self):
            return dataset.ARCHIVE_URL

    monkeypatch.setattr(dataset, "urlopen", lambda *args, **kwargs: Response(next(responses)))
    monkeypatch.setattr(dataset.time, "sleep", lambda seconds: None)
    root = tmp_path / "data"
    assert dataset.acquire_dataset(root).is_file()
    assert (root / dataset.ARCHIVE_NAME).read_bytes() == payload
    assert not list(root.glob("*.part"))


def test_data_dir_precedence(tmp_path, monkeypatch):
    configured = tmp_path / "environment"
    override = tmp_path / "cli"
    monkeypatch.setenv("LOGINTEL_DATA_DIR", str(configured))
    assert dataset.data_root() == configured
    assert dataset.data_root(override) == override


def test_disk_space_error_contains_sizes(tmp_path, monkeypatch):
    monkeypatch.setattr(dataset.shutil, "disk_usage", lambda path: type("Disk", (), {"free": 1024})())
    with pytest.raises(dataset.DatasetError, match=r"Insufficient disk space.*have 1024"):
        dataset.check_disk_space(tmp_path, 2048)
