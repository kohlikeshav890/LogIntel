"""Build and independently verify versioned HDFS split membership artifacts."""

import argparse
import hashlib
import json
import sqlite3
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from logintel.features import splitting
from logintel.features.eligibility import POLICY_VERSION, open_eligible_store
from logintel.ingestion import dataset
from logintel.ingestion.session_store import SCHEMA_VERSION
from logintel.ingestion.sessionize import peak_process_memory, source_identity

SPLIT_SCHEMA_VERSION = 1
MEMBERSHIP_FILE = "membership.csv"
MANIFEST_FILE = "split_manifest.json"


def _source(database_report: dict) -> dict:
    build = database_report["build"]
    return {**source_identity(build["source"]), "session_database_sha256": database_report["database_sha256"],
            "database_schema_version": build["database_schema_version"], "parser_version": build["parser_version"],
            "normalization_version": build["normalization_version"], "build_status": build["status"],
            "complete": build["complete"], "eligibility_policy": POLICY_VERSION}


def split_id(config: dict) -> str:
    canonical = json.dumps(config, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _assign(connection: sqlite3.Connection, protocol: str, seed: int, report: dict) -> tuple[dict, dict]:
    parameters = splitting.chronological(connection) if protocol == "chronological" else (
        splitting.stratified(connection, seed)
    )
    summary = splitting.summarize(connection, protocol, parameters, report["statistics"]["observed_sessions"])
    if protocol == "chronological":
        splitting.verify_audit_reference(report["database_sha256"], parameters, summary)
    return parameters, summary


def _configuration(protocol: str, report: dict, parameters: dict, membership_sha256: str) -> dict:
    return {"schema_version": SPLIT_SCHEMA_VERSION, "protocol": protocol,
            "algorithm_version": splitting.PROTOCOL_VERSIONS[protocol], "source_identity": _source(report),
            "parameters": parameters, "membership_sha256": membership_sha256}


def _new_destination(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Split output exists: {path}. Inspect it or choose a new output directory.")


def build_splits(
    root: Path, database: Path, database_report: Path, output: Path, protocols: tuple[str, ...], seed: int,
) -> list[dict]:
    """Build requested manifests in staging and publish independently verified memberships."""
    destinations = {protocol: output / splitting.PROTOCOL_VERSIONS[protocol] for protocol in protocols}
    for destination in destinations.values():
        _new_destination(destination)
    started = time.perf_counter()
    dataset.report("Verifying the session database and current raw log and label bytes")
    with open_eligible_store(root, database, database_report) as (_, report):
        eligibility_seconds = time.perf_counter() - started
        dataset.report("Session store passed strict schema-1 eligibility")
        output.mkdir(parents=True, exist_ok=True)
        dataset.check_disk_space(output, report["database_size_bytes"])
        with tempfile.TemporaryDirectory(dir=output, prefix=".split-stage-") as staging:
            stage = Path(staging)
            manifests = []
            with splitting.workspace(stage / "work.sqlite3", database) as connection:
                indexed_at = time.perf_counter()
                dataset.report("Indexing exact template-count patterns")
                splitting.index_patterns(connection)
                index_seconds = time.perf_counter() - indexed_at
                for protocol in protocols:
                    assigned_at = time.perf_counter()
                    dataset.report(f"Generating {protocol} membership and diagnostics")
                    path = stage / splitting.PROTOCOL_VERSIONS[protocol]
                    path.mkdir()
                    parameters, summary = _assign(connection, protocol, seed, report)
                    with (path / MEMBERSHIP_FILE).open("xb") as membership:
                        digest = splitting.membership_digest(connection, membership)
                    config = _configuration(protocol, report, parameters, digest)
                    manifest = {
                        **config, "split_id": split_id(config), "statistics": summary,
                        "generated_at_utc": datetime.now(UTC).isoformat(),
                        "source_provenance": {"session_database_path": str(database.resolve()),
                                              "session_report_path": str(database_report.resolve()),
                                              **report["build"]["source"]},
                        "runtime": {"python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version},
                        "execution": {"eligibility_seconds": eligibility_seconds, "pattern_index_seconds": index_seconds,
                                      "protocol_seconds": time.perf_counter() - assigned_at,
                                      "elapsed_seconds": time.perf_counter() - started,
                                      "process_memory": peak_process_memory()},
                    }
                    with (path / MANIFEST_FILE).open("x", encoding="utf-8", newline="\n") as stream:
                        json.dump(manifest, stream, indent=2, allow_nan=False)
                        stream.write("\n")
                    manifests.append(manifest)
            for protocol, destination in destinations.items():
                _new_destination(destination)
                (stage / splitting.PROTOCOL_VERSIONS[protocol]).rename(destination)
                dataset.report(f"Published {destination}")
    return manifests


def read_split(directory: Path) -> dict:
    """Read the split and authenticate the existing membership CSV against its manifest."""
    manifest = json.loads((directory / MANIFEST_FILE).read_text(encoding="utf-8"))
    protocol = manifest["protocol"]
    if (manifest["schema_version"] != SPLIT_SCHEMA_VERSION or protocol not in splitting.PROTOCOLS
            or manifest["algorithm_version"] != splitting.PROTOCOL_VERSIONS[protocol]):
        raise dataset.DatasetError(f"Unsupported split schema or algorithm in {directory}")
    with (directory / MEMBERSHIP_FILE).open("rb") as membership:
        digest = hashlib.file_digest(membership, "sha256").hexdigest()
    if digest != manifest["membership_sha256"]:
        raise dataset.DatasetError(f"Membership SHA-256 differs from its manifest: {directory}")
    return manifest


def verify_split(connection: sqlite3.Connection, directory: Path, manifest: dict, report: dict) -> None:
    """Verify provenance and regenerate the approved assignment in a verified workspace."""
    if manifest["source_identity"] != _source(report):
        raise dataset.DatasetError(f"Split source identity differs from the eligible database: {directory}")
    protocol = manifest["protocol"]
    seed = manifest["parameters"].get("seed", splitting.DEFAULT_SEED)
    if type(seed) is not int:
        raise dataset.DatasetError(f"Invalid stratification seed in {directory}")
    parameters, statistics = _assign(connection, protocol, seed, report)
    digest = splitting.membership_digest(connection)
    config = _configuration(protocol, report, parameters, digest)
    if (any(manifest[key] != value for key, value in config.items())
            or manifest["split_id"] != split_id(config) or manifest["statistics"] != statistics):
        raise dataset.DatasetError(f"Regenerated membership or diagnostics differ from the manifest: {directory}")


def inspect_splits(root: Path, database: Path, database_report: Path, directories: list[Path]) -> list[dict]:
    """Rehash stored CSV files and independently regenerate membership bytes and diagnostics."""
    artifacts = [(directory, read_split(directory)) for directory in directories]

    with (open_eligible_store(root, database, database_report) as (_, report),
          tempfile.TemporaryDirectory(prefix=".split-stage-") as temporary,
          splitting.workspace(Path(temporary) / "verify.sqlite3", database) as connection):
        splitting.index_patterns(connection)
        for directory, manifest in artifacts:
            verify_split(connection, directory, manifest, report)
            dataset.report(f"Verified membership SHA-256 and regenerated split identity for {directory}")
    return [manifest for _, manifest in artifacts]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Override the configured external data root")
    parser.add_argument("--database", type=Path, help="Session database (defaults to the verified full store)")
    parser.add_argument("--report", type=Path, help="Sessionization report (defaults beside the database)")
    parser.add_argument("--protocol", choices=(*splitting.PROTOCOLS, "both"), help="Split protocols (default: both)")
    parser.add_argument("--seed", type=int, help=f"Stratification seed (default: {splitting.DEFAULT_SEED})")
    parser.add_argument("--output", type=Path, help="Root for new protocol directories under external storage")
    parser.add_argument("--inspect", type=Path, action="append", metavar="PROTOCOL_DIR",
                        help="Rehash and regenerate an existing split for verification (repeatable)")
    args = parser.parse_args(argv)
    if args.inspect and (args.output or args.protocol or args.seed is not None):
        parser.error("--inspect uses each existing manifest's configuration")
    try:
        root = dataset.data_root(args.data_dir)
        dataset_root = root / dataset.DATASET_FOLDER
        database = args.database or dataset_root / "sessionization" / f"sessions_v{SCHEMA_VERSION}_full.sqlite3"
        report = args.report or database.with_name(f"{database.stem}_report.json")
        if args.inspect:
            manifests = inspect_splits(root, database, report, args.inspect)
        else:
            protocols = splitting.PROTOCOLS if args.protocol in (None, "both") else (args.protocol,)
            seed = args.seed if args.seed is not None else splitting.DEFAULT_SEED
            manifests = build_splits(root, database, report, args.output or dataset_root / "splits", protocols, seed)
        print(json.dumps([{key: manifest[key] for key in ("protocol", "split_id", "membership_sha256")}
                          for manifest in manifests], indent=2))
    except KeyboardInterrupt:
        print("Dataset splitting interrupted", file=sys.stderr)
        return 130
    except (dataset.DatasetError, OSError, sqlite3.Error, KeyError, TypeError, ValueError) as error:
        print(f"Dataset splitting error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
