"""Stage, persist and semantically verify complete feature bundles."""

import hashlib
import json
import sqlite3
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import scipy
from scipy.sparse import load_npz, save_npz

from logintel.features import matrix, splitting
from logintel.features.eligibility import open_eligible_store
from logintel.features.schema import (
    CONFIGURATIONS,
    FeatureSchema,
    json_identity,
    load_schema,
)
from logintel.features.split_cli import read_split, verify_split
from logintel.ingestion import dataset
from logintel.ingestion.sessionize import peak_process_memory

ARTIFACT_VERSION = 1
FEATURE_REPORT = "feature_report.json"
FEATURE_MANIFEST = "feature_manifest.json"
FEATURE_SCHEMA = "feature_schema.json"


def _config_dir(configuration: str) -> str:
    return f"feature_set_{configuration.lower()}"


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, document: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=2, allow_nan=False)
        handle.write("\n")


def _file(root: Path, relative: str) -> Path:
    part = Path(relative)
    path = root / part
    if part.anchor or ".." in part.parts or path.resolve() != root.resolve() / part:
        raise dataset.DatasetError(f"Unsafe feature artifact path: {relative}")
    return path


def _entry(root: Path, relative: str, content_sha: str, expected: dict | None = None) -> dict:
    path = _file(root, relative)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    result = {"path": relative, "file_sha256": digest, "content_sha256": content_sha,
              "size_bytes": path.stat().st_size}
    if expected is not None and result != expected:
        raise dataset.DatasetError(f"Feature artifact checksum or reference differs: {relative}")
    return result


def _match(actual: dict, expected: dict, location: str) -> None:
    if any(actual.get(key) != value for key, value in expected.items()):
        raise dataset.DatasetError(f"Feature metadata or semantic identity differs: {location}")


def _shared(root: Path, partition: str, data: matrix.PartitionData, expected: dict | None) -> dict:
    rows_file = f"shared/rows_{partition}.txt"
    rows = _entry(root, rows_file, data.row_sha256, expected["rows"] if expected is not None else None)
    if rows["file_sha256"] != data.row_sha256:
        raise dataset.DatasetError(f"Block identities differ from approved {partition} membership")
    artifacts = {"rows": rows}
    for key, name, vector in (("target", "y", data.target), ("pattern_seen", "pattern_seen", data.pattern_seen)):
        relative = f"shared/{name}_{partition}.npy"
        content_sha = matrix.binary_identity(vector, len(data.target))
        path = _file(root, relative)
        if expected is None:
            with path.open("xb") as stream:
                np.save(stream, vector, allow_pickle=False)
        artifacts[key] = _entry(root, relative, content_sha, expected[key] if expected is not None else None)
        restored = np.load(path, allow_pickle=False)
        if matrix.binary_identity(restored, len(data.target)) != content_sha:
            raise dataset.DatasetError(f"Row-aligned {key} differs from the verified source in {partition}")
    return artifacts


def _matrix_file(root: Path, partition: str, data: matrix.PartitionData, schema: FeatureSchema,
                 names: list[str], expected: dict | None) -> dict:
    relative = f"{_config_dir(schema.configuration)}/X_{partition}.npz"
    path = _file(root, relative)
    projected = matrix.project(data.matrix, schema)
    rows = len(data.target)
    matrix.validate_matrix(projected, schema, rows)
    digest = matrix.matrix_identity(projected)
    statistics = matrix.matrix_statistics(projected, names)
    if expected is None:
        with path.open("xb") as stream:
            save_npz(stream, projected, compressed=True)
    entry = _entry(root, relative, digest, expected["matrix"] if expected is not None else None)
    del projected
    restored = load_npz(path)
    matrix.validate_matrix(restored, schema, rows)
    if matrix.matrix_identity(restored) != digest:
        raise dataset.DatasetError(f"Persisted sparse features differ from canonical source values: {relative}")
    return {"matrix": entry, "matrix_statistics": statistics}


def _manifest(schema_doc: dict, split: dict, partitions: dict, schema_file: dict) -> dict:
    semantic = {
        "artifact_version": ARTIFACT_VERSION, "source_identity": split["source_identity"],
        "source_split_id": split["split_id"], "source_membership_sha256": split["membership_sha256"],
        "feature_schema_id": schema_doc["schema_id"], "configuration": schema_doc["configuration"],
    }
    content = {name: {role: entry[role]["content_sha256"] for role in ("matrix", "rows", "target", "pattern_seen")}
               for name, entry in partitions.items()}
    return {**semantic, "artifact_id": json_identity({**semantic, "partition_content": content}),
            "protocol": split["protocol"], "feature_dimension": schema_doc["dimension"],
            "vocabulary_size": len(schema_doc["known_templates"]), "matrix_dtype": schema_doc["matrix_dtype"],
            "target_dtype": schema_doc["target_dtype"], "schema": schema_file, "partitions": partitions,
            "verification_status": "verified"}


def read_verified_feature_manifest(root: Path, split: dict, schema: FeatureSchema) -> tuple[dict, dict]:
    """Validate a published schema, manifest, and file bytes without decoding partition arrays."""
    protocol, configuration = schema.protocol, schema.configuration
    prefix = _config_dir(configuration)
    document = schema.document()
    schema_reference = f"{prefix}/{FEATURE_SCHEMA}"
    manifest = _json(_file(root, f"{prefix}/{FEATURE_MANIFEST}"))
    report = _json(_file(root, FEATURE_REPORT))
    if load_schema(_file(root, schema_reference), protocol=protocol, split_id=split["split_id"]) != schema:
        raise dataset.DatasetError(f"Fitted vocabulary or ordered feature schema differs for {protocol} Set {configuration}")
    schema_entry = _entry(root, schema_reference, document["schema_id"], manifest["schema"])
    partitions = manifest["partitions"]
    if set(partitions) != set(splitting.PARTITIONS):
        raise dataset.DatasetError("Incomplete or unexpected feature partitions")
    _match(manifest, _manifest(document, split, partitions, schema_entry), prefix)
    _match(report, {"artifact_version": ARTIFACT_VERSION, "verification_status": "verified",
                    "protocol": protocol, "source_split_id": split["split_id"],
                    "vocabulary_size": len(document["known_templates"])}, protocol)
    if configuration not in report["configurations"] or report["artifact_ids"][configuration] != manifest["artifact_id"]:
        raise dataset.DatasetError(f"Feature report does not identify the selected artifact for {protocol} Set {configuration}")

    paths = {}
    for partition, entry in partitions.items():
        references = {"matrix": f"{prefix}/X_{partition}.npz", "rows": f"shared/rows_{partition}.txt",
                      "target": f"shared/y_{partition}.npy", "pattern_seen": f"shared/pattern_seen_{partition}.npy"}
        for role, relative in references.items():
            content = entry[role]["content_sha256"]
            actual = _entry(root, relative, content, entry[role])
            if role == "rows" and actual["file_sha256"] != content:
                raise dataset.DatasetError(f"Row identity digest differs for {partition}")
        paths[partition] = {role: root / relative for role, relative in references.items()}
    return manifest, paths


def _process_protocol(connection: sqlite3.Connection, root: Path, split: dict, report: dict,
                      configurations: tuple[str, ...], *, inspect: bool, started: float, protocol_started: float) -> dict:
    protocol = split["protocol"]
    current_report = _json(_file(root, FEATURE_REPORT)) if inspect else None
    if inspect:
        configurations = tuple(current_report["configurations"])
        present = tuple(c for c in CONFIGURATIONS if (root / _config_dir(c)).exists())
        if not configurations or configurations != present:
            raise dataset.DatasetError("Feature report does not match available configuration directories")
    else:
        (root / "shared").mkdir(parents=True)
        for configuration in configurations:
            (root / _config_dir(configuration)).mkdir()

    vocabulary = matrix.fit_vocabulary(connection)
    enhanced = FeatureSchema(vocabulary, protocol, split["split_id"], "B")
    schemas = {c: FeatureSchema(vocabulary, protocol, split["split_id"], c) for c in configurations}
    schema_docs = {c: schema.document() for c, schema in schemas.items()}
    known_files, saved_manifests = {}, {}
    for configuration, document in schema_docs.items():
        prefix = _config_dir(configuration)
        relative = f"{prefix}/{FEATURE_SCHEMA}"
        if inspect:
            saved_manifests[configuration] = _json(_file(root, f"{prefix}/{FEATURE_MANIFEST}"))
        else:
            _write_json(_file(root, relative), document)
        saved = saved_manifests.get(configuration)
        known_files[configuration] = _entry(root, relative, document["schema_id"], saved["schema"] if inspect else None)
        restored = load_schema(_file(root, relative), protocol=protocol, split_id=split["split_id"])
        if restored != schemas[configuration]:
            raise dataset.DatasetError(f"Fitted vocabulary or ordered feature schema differs for {protocol} Set {configuration}")

    partition_entries: dict[str, dict] = {configuration: {} for configuration in configurations}
    configuration_seconds = dict.fromkeys(configurations, 0.0)
    for partition in splitting.PARTITIONS:
        dataset.report(f"{'Checking' if inspect else 'Building'} {protocol} {partition} features and row identities")
        if inspect:
            data = matrix.build_partition(connection, split, partition, enhanced)
        else:
            with _file(root, f"shared/rows_{partition}.txt").open("xb") as identities:
                data = matrix.build_partition(connection, split, partition, enhanced, identities)
        first = saved_manifests[configurations[0]]["partitions"][partition] if inspect else None
        common = _shared(root, partition, data, first)
        for configuration, schema in schemas.items():
            expected = saved_manifests[configuration]["partitions"][partition] if inspect else None
            names = [column["name"] for column in schema_docs[configuration]["columns"]]
            configured_at = time.perf_counter()
            numerical = _matrix_file(root, partition, data, schema, names, expected)
            configuration_seconds[configuration] += time.perf_counter() - configured_at
            partition_entries[configuration][partition] = {**common, **numerical, "coverage": data.diagnostics}
        del data

    runtime = {"python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
               "numpy": np.__version__, "scipy": scipy.__version__}
    timestamp = datetime.now(UTC).isoformat()
    artifacts = {}
    for configuration in configurations:
        document = _manifest(schema_docs[configuration], split, partition_entries[configuration], known_files[configuration])
        if inspect:
            _match(saved_manifests[configuration], document, f"{protocol} Set {configuration}")
        else:
            _write_json(_file(root, f"{_config_dir(configuration)}/{FEATURE_MANIFEST}"),
                        {**document, "build_timestamp_utc": timestamp, "runtime": runtime})
        artifacts[configuration] = document["artifact_id"]

    summary = {"artifact_version": ARTIFACT_VERSION, "verification_status": "verified", "protocol": protocol,
               "source_split_id": split["split_id"], "configurations": list(configurations), "artifact_ids": artifacts,
               "vocabulary_size": vocabulary.unknown_index, "global_registered_templates": report["statistics"]["distinct_templates"],
               "artifact_bytes": sum(path.stat().st_size for path in root.rglob("*") if path.is_file()
                                     and path != root / FEATURE_REPORT)}
    if inspect:
        _match(current_report, summary, protocol)
    else:
        _write_json(_file(root, FEATURE_REPORT), {**summary, "build_timestamp_utc": timestamp, "runtime": runtime,
                    "execution": {"elapsed_seconds": time.perf_counter() - started,
                                  "protocol_seconds": time.perf_counter() - protocol_started,
                                  "matrix_seconds_by_configuration": configuration_seconds,
                                  "process_memory": peak_process_memory()}})
    return summary


def _ensure_new(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Feature output exists: {path}. Inspect it or choose a fresh output root.")


def run_features(root: Path, database: Path, database_report: Path, split_root: Path, output: Path,
                 protocols: tuple[str, ...], configurations: tuple[str, ...] = CONFIGURATIONS,
                 *, inspect: bool = False) -> list[dict]:
    """Share source verification, then build or inspect complete protocol bundles."""
    if not protocols or len(set(protocols)) != len(protocols) or set(protocols) - set(splitting.PROTOCOLS):
        raise ValueError("Select at least one unique, supported evaluation protocol")
    if not inspect and (not configurations or len(set(configurations)) != len(configurations)
                        or set(configurations) - set(CONFIGURATIONS)):
        raise ValueError("Select at least one unique, supported feature configuration")
    configurations = tuple(name for name in CONFIGURATIONS if name in configurations)
    started = time.perf_counter()
    protocol_dirs = {p: output / splitting.PROTOCOL_VERSIONS[p] for p in protocols}
    if not inspect:
        for directory in protocol_dirs.values():
            _ensure_new(directory)
    splits = {}
    for protocol in protocols:
        directory = split_root / splitting.PROTOCOL_VERSIONS[protocol]
        manifest = read_split(directory)
        if manifest["protocol"] != protocol:
            raise dataset.DatasetError(f"Unexpected split protocol in {directory}")
        splits[protocol] = directory, manifest

    dataset.report("Verifying the session database and current source files")
    with open_eligible_store(root, database, database_report) as (_, report):
        if not inspect:
            output.mkdir(parents=True, exist_ok=True)
            dataset.check_disk_space(output, report["database_size_bytes"])
        with tempfile.TemporaryDirectory(dir=None if inspect else output, prefix=".feature-stage-") as temporary:
            stage = Path(temporary)
            results = []
            with splitting.workspace(stage / "work.sqlite3", database) as connection:
                dataset.report("Indexing exact pre-vocabulary patterns")
                splitting.index_patterns(connection)
                for protocol, (directory, manifest) in splits.items():
                    protocol_started = time.perf_counter()
                    dataset.report(f"Verifying approved {protocol} split membership")
                    verify_split(connection, directory, manifest, report)
                    target = protocol_dirs[protocol] if inspect else stage / protocol_dirs[protocol].name
                    results.append(_process_protocol(connection, target, manifest, report, configurations,
                                                     inspect=inspect, started=started, protocol_started=protocol_started))
            if not inspect:
                for directory in protocol_dirs.values():
                    _ensure_new(directory)
                    (stage / directory.name).rename(directory)
                    dataset.report(f"Published {directory}")
    return results
