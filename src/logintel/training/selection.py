"""Read the audited benchmark for validation selection without opening the session store."""

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.sparse import load_npz

from logintel.features import matrix
from logintel.features.feature_store import (
    FEATURE_MANIFEST,
    FEATURE_REPORT,
    FEATURE_SCHEMA,
    read_verified_feature_manifest,
)
from logintel.features.schema import CONFIGURATIONS, FeatureSchema, load_schema
from logintel.features.split_cli import (
    MANIFEST_FILE,
    MEMBERSHIP_FILE,
    read_split,
    split_id,
)
from logintel.features.splitting import AUDITED_DATABASE, PROTOCOL_VERSIONS
from logintel.ingestion.dataset import DATASET_FOLDER, DatasetError
from logintel.training.experiment import (
    MODEL_IDS,
    REPORT_NAME,
    ROWS_NAME,
    SCORES_NAME,
    TARGETS_NAME,
    TREE_MODEL_IDS,
    candidate_directory,
    inspect_candidate,
    verify_candidate_binding,
)
from logintel.training.thresholds import checked_scores

AUDITED_REVISION = "634f534c96f8b148f4ba6f765fb0a575896f7c42"
AUDITED_INVENTORIES = {
    "task_3_1_run.json": "845e1b903a9121b6635c68bfe48046f4757efcfab4fb68b3ebff99da05995346",
    "task_3_2_run.json": "e26e61a4d9c5de37d69bc1e6d54830cea9d88c784b5093f55016af85ab709b24",
}


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _pinned_json(path: Path, expected: str) -> dict:
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != expected:
        raise DatasetError(f"Audited JSON checksum differs: {path}")
    return json.loads(content)


def audited_inventory(root: Path) -> tuple[dict, dict]:
    """Bind approved reports to the exact reports captured in the two prior run ledgers."""
    documents = {name: _pinned_json(root / DATASET_FOLDER / "experiments" / name, sha)
                 for name, sha in AUDITED_INVENTORIES.items()}
    originals = {path.replace("\\", "/"): sha for path, sha in
                 documents["task_3_2_run.json"]["unchanged_input_and_baseline_files"].items()}
    candidates = {}
    for entry in (row for document in documents.values() for row in document["candidates"]):
        report = {key: value for key, value in entry.items() if key not in ("directory", "artifact_bytes")}
        configuration = report["configuration"]
        identity = tuple(configuration[key] for key in ("evaluation_protocol", "feature_configuration", "model_id"))
        if identity in candidates:
            raise DatasetError(f"Duplicate candidate in the audited inventory: {identity}")
        # The original publisher wrote indent-2 JSON with a single LF terminator.
        encoded = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8")
        candidates[identity] = hashlib.sha256(encoded).hexdigest()
    expected = {(protocol, config, model) for protocol in PROTOCOL_VERSIONS.values() for config in CONFIGURATIONS
                for model in approved_models(config)}
    if candidates.keys() != expected:
        raise DatasetError("Audited inventory must contain the 34 declared candidates exactly once")
    return originals, candidates


def approved_models(configuration: str) -> tuple[str, ...]:
    baselines = MODEL_IDS if configuration == "A" else MODEL_IDS[2:]
    return (*baselines, *TREE_MODEL_IDS)


def read_membership(root: Path, protocol: str, inventory: dict, chronological_test: set[str]) -> tuple[dict, bytes, dict]:
    version = PROTOCOL_VERSIONS[protocol]
    relative = f"{DATASET_FOLDER}/splits/{version}"
    directory = root / relative
    pinned = _pinned_json(directory / MANIFEST_FILE, inventory[f"{relative}/{MANIFEST_FILE}"])
    split = read_split(directory)
    identity = {key: split[key] for key in ("schema_version", "protocol", "algorithm_version", "source_identity",
                                            "parameters", "membership_sha256")}
    if (split != pinned or split["protocol"] != protocol or split["split_id"] != split_id(identity)
            or split["membership_sha256"] != inventory[f"{relative}/{MEMBERSHIP_FILE}"]
            or split["source_identity"]["session_database_sha256"] != AUDITED_DATABASE):
        raise DatasetError(f"Approved split or source database identity differs for {version}")
    rows = bytearray()
    overlap = {"train": 0, "validation": 0}
    with (directory / MEMBERSHIP_FILE).open(encoding="ascii", newline="") as stream:
        for row in csv.DictReader(stream):
            block, partition = row["block_id"], row["partition"]
            if partition == "validation":
                rows.extend(f"{block}\n".encode("ascii"))
            if protocol == "chronological" and partition == "test":
                chronological_test.add(block)
            elif partition in overlap and block in chronological_test:
                overlap[partition] += 1
    return split, bytes(rows), overlap


def read_validation(root: Path, split: dict, configuration: str, inventory: dict,
                    approved_rows: bytes) -> tuple[FeatureSchema, dict, dict, np.ndarray]:
    protocol = PROTOCOL_VERSIONS[split["protocol"]]
    relative = f"{DATASET_FOLDER}/features/{protocol}"
    directory = root / relative
    feature_directory = f"feature_set_{configuration.lower()}"
    pinned = _pinned_json(directory / feature_directory / FEATURE_MANIFEST,
                          inventory[f"{relative}/{feature_directory}/{FEATURE_MANIFEST}"])
    _pinned_json(directory / FEATURE_REPORT, inventory[f"{relative}/{FEATURE_REPORT}"])
    schema = load_schema(directory / feature_directory / FEATURE_SCHEMA, protocol=split["protocol"], split_id=split["split_id"])
    if schema.configuration != configuration:
        raise DatasetError(f"Unexpected feature configuration in {directory}")
    manifest, paths = read_verified_feature_manifest(directory, split, schema)
    if manifest != pinned:
        raise DatasetError(f"Feature manifest differs from the audited artifact in {directory}")
    validation = paths["validation"]
    expected = manifest["partitions"]["validation"]
    # The approved membership is already sorted by block ID, just like the feature rows.
    if validation["rows"].read_bytes() != approved_rows:
        raise DatasetError(f"Validation rows differ from approved membership for {protocol}")
    targets = np.load(validation["target"], allow_pickle=False)
    stats = split["statistics"]["partitions"]["validation"]
    if (matrix.binary_identity(targets, stats["sessions"]) != expected["target"]["content_sha256"]
            or int(targets.sum()) != stats["classes"]["Anomaly"]):
        raise DatasetError(f"Validation target identity differs for {protocol}")
    return schema, manifest, validation, targets


def read_candidate(root: Path, model_id: str, schema: FeatureSchema, manifest: dict, approved_rows: bytes,
                   targets: np.ndarray, audited_report_sha256: str) -> tuple[Path, dict, np.ndarray]:
    directory = candidate_directory(root / DATASET_FOLDER / "experiments", schema.protocol, schema.configuration, model_id)
    if file_sha256(directory / REPORT_NAME) != audited_report_sha256:
        raise DatasetError(f"Audited candidate report checksum differs: {directory}")
    report = inspect_candidate(directory)
    provenance = {"split_id": schema.split_id, "membership_sha256": manifest["source_membership_sha256"],
                  "feature_artifact_id": manifest["artifact_id"], "feature_schema_id": manifest["feature_schema_id"],
                  "source_identity": manifest["source_identity"]}
    verify_candidate_binding(report, schema, provenance, model_id)
    saved_targets = np.load(directory / TARGETS_NAME, allow_pickle=False)
    if (saved_targets.dtype != targets.dtype or not np.array_equal(saved_targets, targets)
            or (directory / ROWS_NAME).read_bytes() != approved_rows):
        raise DatasetError(f"Audited candidate validation alignment differs: {directory}")
    expected_partition = None if model_id == "dummy_normal" else "validation"
    if (report["threshold_selected_on"] != expected_partition
            or (expected_partition is None and report["decision_threshold"] is not None)):
        raise DatasetError(f"Invalid original validation decision provenance: {directory}")
    return directory, report, checked_scores(np.load(directory / SCORES_NAME, allow_pickle=False), targets.size)


def load_validation_matrix(schema: FeatureSchema, manifest: dict, path: Path, rows: int):
    features = load_npz(path)
    matrix.validate_matrix(features, schema, rows)
    if matrix.matrix_identity(features) != manifest["partitions"]["validation"]["matrix"]["content_sha256"]:
        raise DatasetError(f"Validation matrix content differs: {path}")
    return features
