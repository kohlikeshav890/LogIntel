"""Canonical workload publication and read-only pre-execution inspection."""

import json
import os
import platform
import shutil
import sqlite3
import subprocess
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from logintel.api.analysis_store import (
    CATALOG_NAME,
    INDEX_NAME,
    SOURCE_NAME,
    AnalysisStore,
)
from logintel.api.config import PRIMARY_BUNDLE_ID, Settings
from logintel.api.service import ModelService
from logintel.explainability.bounds import _build_identity, numeric_profile
from logintel.explainability.evidence import unique_keys
from logintel.explainability.limits import (
    MAX_WITNESS_BYTES,
    MAX_WITNESS_RECORDS,
    TRUST_POLICIES,
)
from logintel.explainability.witness import canonical
from logintel.features.schema import SHA256, json_identity

from .fixtures import install_fixtures
from .methods import BETAS, BUDGETS, method_inventory
from .reporting import GATES
from .workload import file_entry, prepare

REPO = Path(__file__).resolve().parents[3]
SCHEMA_ID = "60d3a71e6143e3da085515e0ef14f94500008ca0008685eba2ea504aac3cf190"
PLAN_ID = "6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a"
EVALUATION_ID = "91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a"
THRESHOLD = 0.9978576646369541
FORMAT = "evidencecore-benchmark/1"
PROTOCOL = ("docs/research/evidencecore_prior_art.md", "docs/research/evidencecore_specification.md",
            "docs/research/evidencecore_benchmark_plan.md", "docs/evidencecore.md")
IMPLEMENTATION_RECORDS = ("pyproject.toml", "tests/unit/conftest.py", "tests/unit/test_evidencecore.py",
                          "tests/unit/test_evidencecore_api.py", "tests/unit/test_evidencecore_benchmark.py")
PASSES = (("first-open/fresh-process", 0), ("warm-up", 0), *(("warm", i) for i in range(1, 6)))
METRICS = {
    "source": "returned application-level bytes and calls by acquisition/hash/fallback/replay; failed calls charged",
    "repeats": "overlapping returned bytes within each phase of invocation; identical spans separately counted",
    "cost": "alpha*logical_source_bytes + beta*source_read_calls; sum disjoint generation and replay",
    "sqlite": "instrumented SQL rows returned, statements and compact JSON payload; SQLite VFS reads unmeasured",
    "latency": "perf_counter_ns, report per-session median over five warm measurements then median and nearest-rank p95",
    "coverage": "all requested sessions and integrity-valid scorable sessions; failure and fallback costs included",
    "audit": "independent enumeration of accepted count boxes outside timed requests",
    "amortization": "ingestion, index construction and retained bytes allocated over 1 and 10 investigations",
}
DEVIATIONS = (
    "B0 folds strict hashing into its sequential read and relies on local trust in the trusted-local condition.",
    ("Production joint planning and common replay keep the existing greedy span-capped coalescer. The one-pass "
     "contribution control and fixed-set baselines use the minimum-cost span-capped cover."),
    ("First-open uses a fresh worker per method, weight, trust and budget. The first access per analysis is labelled; "
     "later requests to that analysis reuse the process. OS cache state is uncontrolled."),
    "SQLite VFS, physical disk reads, network bytes and device-level power state are unmeasured.",
    "Primary reconstructed uploads preserve original record bytes and order. Filtering compacts source gaps.",
    ("Oracle compares variable generation source costs without whole-source hashing or replay; budgeted feasibility "
     "is evaluated by the measured methods. Outside the 12-record limit the optimum is unavailable."),
)


def runtime_identity(bundle):
    power = None
    if os.name == "nt":
        probe = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True, check=False)
        power = probe.stdout.strip() or None
    with numeric_profile(bundle) as profile:
        return {"numerical": profile, "build": _build_identity(), "sqlite": sqlite3.sqlite_version,
                "logical_cpus": os.cpu_count(), "machine": platform.machine(),
                "source_file_interface": "Python buffered binary file", "scan_block_bytes": 128 * 1024,
                "power_scheme": power}


def code_files():
    package = REPO / "src" / "logintel"
    return {path.relative_to(REPO).as_posix(): file_entry(path)
            for path in sorted(package.rglob("*.py"))} | {name: file_entry(REPO / name) for name in IMPLEMENTATION_RECORDS}


def _inside(root: Path, relative: str) -> Path:
    target = root / relative
    if target.resolve() != target or not target.is_relative_to(root):
        raise ValueError(f"Benchmark path escaped its assigned root: {relative}")
    return target


def external(path: Path) -> Path:
    path = path.resolve()
    if path.is_relative_to(REPO) or any(part.casefold().startswith("onedrive") for part in path.parts):
        raise ValueError("Choose a private destination outside the repository and OneDrive")
    return path


def model_service(data_root: Path):
    settings = Settings(data_dir=data_root)
    service = ModelService.load(settings.bundle_directory, expected_id=PRIMARY_BUNDLE_ID)
    bundle = service.bundle
    if (bundle.schema.document()["schema_id"], bundle.threshold.hex()) != (SCHEMA_ID, THRESHOLD.hex()):
        raise ValueError("The primary schema or exact deployed threshold differs")
    if (bundle.identity["plan_id"], bundle.identity["evaluation_id"]) != (PLAN_ID, EVALUATION_ID):
        raise ValueError("The bundle's frozen ML plan or evaluation differs")
    return settings, service


def store_for(path, settings):
    return AnalysisStore(settings.model_copy(update={"analysis_storage_dir": path}))


def workload_files(stage, workload, synthetic):
    result = {"workload.json": file_entry(stage / "workload.json")}
    for name, captures in (("analyses", workload["captures"]), ("synthetic", synthetic["fixtures"])):
        for capture in captures:
            analysis = capture["analysis_id"]
            source = f"{name}/{analysis}/{SOURCE_NAME}"
            index = f"{name}/{analysis}/{INDEX_NAME}"
            result[source] = {**file_entry(stage / source), "mtime_ns": (stage / source).stat().st_mtime_ns}
            result[index] = file_entry(stage / index)
            if ((result[source]["sha256"], result[source]["bytes"]) != (capture["sha256"], capture["bytes"])
                    or result[index] != capture["index"]):
                raise ValueError("Published capture or evidence-index bytes differ")
        catalog = f"{name}/{CATALOG_NAME}"
        result[catalog] = file_entry(stage / catalog)
        owner = f"{name}/.owner.sqlite3"
        if (stage / owner).exists():
            result[owner] = file_entry(stage / owner)
    return result


def model_identity(settings, bundle):
    return {"bundle_id": bundle.bundle_id, "feature_schema_id": SCHEMA_ID, "threshold": bundle.threshold.hex(),
            "plan_id": PLAN_ID, "evaluation_id": EVALUATION_ID,
            "bundle_files": {name: file_entry(settings.bundle_directory / name)
                             for name in sorted({"model_bundle.json", *bundle.identity["files"]})}}


def read_json(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_keys)


def assemble(stage, settings, service, workload):
    """Finish the manifest around prepared analyses, with no retrieval method invocation."""
    synthetic_store = store_for(stage / "synthetic", settings)
    synthetic_store.start()
    try:
        synthetic = install_fixtures(synthetic_store, service)
    finally:
        synthetic_store.close()
    payload = {
        "format": FORMAT, "repository_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True,
        ).strip(),
        "implementation": code_files(), "protocol": {name: file_entry(REPO / name) for name in PROTOCOL},
        "workload": workload, "synthetic": synthetic,
        "files": workload_files(stage, workload, synthetic),
        "model": model_identity(settings, service.bundle), "runtime": runtime_identity(service.bundle),
        "methods": method_inventory(), "oracle": {"max_eligible": 12, "online_completion_cap": 256, "version": 1},
        "trust_policies": list(TRUST_POLICIES), "budgets": {key: asdict(value) for key, value in BUDGETS.items()},
        "standard_limits": "4*upload_bytes + 256 KiB, 4*physical_lines + 256 calls, min(lines,65536) credits",
        "witness_limits": {"bytes": MAX_WITNESS_BYTES, "entries": MAX_WITNESS_RECORDS},
        "upload_limits": {key: value for key, value in settings.model_dump().items()
                          if key.startswith(("max_upload", "max_physical", "max_evidence_associations",
                                             "max_record", "max_sessions", "max_index", "max_stored", "min_storage"))},
        "objective": {"alpha": 1, "primary_beta": 64, "betas": list(BETAS)},
        "schedule": {"seed": 61, "passes": [list(item) for item in PASSES],
                     "profiles": "all methods × beta × trust × budget × enrolled sessions × passes",
                     "first_open_unit": "one separate worker per method, beta, trust and budget",
                     "planned_requests": len(workload["population"]["enrolled"]) * len(method_inventory()) * len(PASSES)
                     * len(BETAS) * len(BUDGETS) * len(TRUST_POLICIES)},
        "metrics": METRICS, "success_gates": GATES,
        "analysis": {"primary": {"budget": "standard", "trust": "trusted-local", "beta": 64, "method": "joint-online"},
                     "strata": ["prediction", "16 smallest absolute real-logit distances per predicted label",
                                "empty witness independently refuted by an exact deployed completion"],
                     "matched_coverage": "same request set and equal verified integrity-valid scorable counts",
                     "enrollment": "ec-v1 SHA-256 first byte; full digest then block id; 128 per historical class",
                     "capture_creation": ("Single binary source pass; hash all bytes, prefilter potential ASCII block ID "
                                          "matches, parse candidates with the shared ingest policy; copy original valid "
                                          "single-block records without inserting separators or changing line endings."),
                     "overflow": "first differing digest-prefix bit; preserve source order; report unsplittable members"},
        "storage": {"workload_volume": stage.anchor, "filesystem_scope": "private local benchmark directory",
                    "medium_and_device_counters": "unmeasured"},
        "deviations": list(DEVIATIONS),
    }
    return {"manifest_id": json_identity(payload), "identity": payload}


def publish(stage, destination, document):
    destination = external(destination)
    if stage.parent.resolve() != destination.parent:
        raise ValueError("Stage and publication must share one parent and filesystem")
    lock = destination.with_name(f".{destination.name}.publish")
    lock.open("xb").close()
    try:
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("Benchmark output already exists")
        with (stage / "manifest.json").open("xb") as stream:
            stream.write(canonical(document))
            stream.flush()
            os.fsync(stream.fileno())
        stage.rename(destination)
    finally:
        lock.unlink()
    return destination / "manifest.json"


def freeze(data_root: Path, destination: Path):
    destination = external(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Benchmark output already exists")
    settings, service = model_service(data_root)
    stage = destination.with_name(f".{destination.name}-{uuid4().hex}.stage")
    stage.mkdir(mode=0o700)
    try:
        store = store_for(stage / "analyses", settings)
        store.start()
        try:
            store.check_disk_space()
            workload = prepare(data_root / "HDFS_v1", stage, store, service)
        finally:
            store.close()
        (stage / "workload.json").write_bytes(canonical(workload))
        return publish(stage, destination, assemble(stage, settings, service, workload))
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def inspect(path: Path, expected: str, *, check_code=True):
    if not SHA256.fullmatch(expected):
        raise ValueError("Expected manifest ID must be a lowercase SHA-256")
    path = path.resolve()
    document = read_json(path)
    payload = document["identity"]
    if (set(document) != {"manifest_id", "identity"} or document["manifest_id"] != expected
            or json_identity(payload) != expected or payload["format"] != FORMAT
            or path.read_bytes() != canonical(document)):
        raise ValueError("Canonical benchmark manifest identity mismatch")
    if payload["methods"] != method_inventory():
        raise ValueError("Frozen method inventory differs from the implementation")
    if check_code and (payload["implementation"] != code_files() or
                       payload["protocol"] != {name: file_entry(REPO / name) for name in PROTOCOL}):
        raise ValueError("Frozen implementation or research protocol differs")
    for relative, entry in payload["files"].items():
        target = _inside(path.parent, relative)
        expected_file = {name: entry[name] for name in ("sha256", "bytes")}
        if file_entry(target) != expected_file or ("mtime_ns" in entry and target.stat().st_mtime_ns != entry["mtime_ns"]):
            raise ValueError(f"Frozen benchmark file differs: {relative}")
    if read_json(path.parent / "workload.json") != payload["workload"]:
        raise ValueError("Frozen workload declaration differs from manifest")
    return document
