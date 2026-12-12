"""Generate or independently verify a private EvidenceCore witness offline."""

import argparse
import json
import os
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from logintel.api.analysis_store import AnalysisStore
from logintel.api.config import PRIMARY_BUNDLE_ID, Settings
from logintel.ingestion.dataset import DATASET_FOLDER
from logintel.model_bundle import load_model_bundle

from .evidence import Receipt
from .limits import MAX_WITNESS_BYTES, TRUST_POLICIES, EvidenceError, Limits
from .planner import generate
from .verifier import OPERATION_ERRORS, failure, verify
from .witness import canonical

_EXIT = {"certified": 0, "verified": 0, "integrity_failure": 3, "unsupported_input": 4, "unscorable": 5,
         "budget_exhausted": 6, "numerical_ambiguity": 7, "insufficient_evidence": 8}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("generate", "verify"):
        sub = commands.add_parser(command)
        sub.add_argument("--analysis", required=True, help="Completed analysis ID")
        sub.add_argument("--session", required=True, help="HDFS block ID")
        sub.add_argument("--bundle-id", choices=[PRIMARY_BUNDLE_ID], default=PRIMARY_BUNDLE_ID,
                         help="Expected identity of the configured trusted primary bundle")
        sub.add_argument("--trust", choices=TRUST_POLICIES, required=True)
        sub.add_argument("--budgeted", action="store_true", help="Use the 8 KiB / 8 calls / 16 records condition")
        for option in ("logical-bytes", "read-calls", "selected-records", "completions", "proof-rows"):
            sub.add_argument(f"--{option}", type=int, help="Tighten this per-phase resource limit")
    commands.choices["generate"].add_argument("--output", type=Path, help="New witness file in private local storage")
    commands.choices["verify"].add_argument("witness", type=Path)
    commands.choices["verify"].add_argument("--expected-witness-id", help="Check a previously retained exact identity")
    return parser


def _limits(args) -> Limits:
    base = Limits.budgeted() if args.budgeted else Limits()
    configured = {}
    for option in ("logical_bytes", "read_calls", "selected_records", "completions", "proof_rows"):
        if (value := getattr(args, option)) is not None:
            prior = getattr(base, option)
            configured[option] = value if prior is None else min(value, prior)
    return replace(base, **configured)


def _destination(args, result: dict, settings: Settings) -> Path:
    path = args.output
    if path is None:
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "state"))
        path = local / "LogIntel" / "evidencecore" / f"witness-{result['witness_id']}-{uuid4().hex[:8]}.json"
    path = path.expanduser().resolve()
    repo = Path(__file__).resolve().parents[3]
    synced = [Path(os.environ[name]).resolve() for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
              if os.environ.get(name)]
    protected = (repo, settings.analysis_directory, settings.bundle_directory, settings.evaluation_directory,
                 (settings.data_dir / DATASET_FOLDER).resolve(), *synced)
    if any(path.is_relative_to(root) for root in protected) or any(
        part.casefold() == "onedrive" or part.casefold().startswith("onedrive - ") for part in path.parts
    ) or any((parent / ".git").exists() for parent in path.parents):
        raise EvidenceError("unsupported_input", "Choose a private witness file outside Git, OneDrive and analysis storage")
    return path


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        limits = _limits(args)
        settings = Settings.from_env()
        store = AnalysisStore(settings)
        # Settings identify a controlled local installation. The expected frozen ID is
        # checked along with all model file hashes before the loader deserializes it.
        try:
            bundle = load_model_bundle(settings.bundle_directory, expected_id=args.bundle_id)
        except OPERATION_ERRORS as error:
            raise EvidenceError("unsupported_input", f"Configured primary bundle unavailable: {error}") from error
        if args.command == "generate":
            result = generate(store, bundle, args.analysis, args.session, args.trust, limits=limits)
            if result["witness_id"] is not None:
                path = _destination(args, result, settings)
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
                descriptor = os.open(path, flags, 0o600)
                try:
                    with os.fdopen(descriptor, "wb") as stream:
                        stream.write(canonical(result))
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
                semantic = result["semantic"]
                result = {"status": "certified", "witness_id": result["witness_id"], "witness": str(path),
                          "evidence_mode": semantic["result"]["evidence_mode"], "full": semantic["full"],
                          "bounds": semantic["bounds"], "execution": result["execution"]}
        else:
            with args.witness.open("rb") as stream:
                payload = stream.read(MAX_WITNESS_BYTES + 1)
            result = verify(store, bundle, args.analysis, args.session, args.trust, payload,
                            expected_id=args.expected_witness_id, limits=limits)
    except OPERATION_ERRORS as error:
        result = failure(error, Receipt(f"cli-{args.command}/1"))
    print(json.dumps(result, indent=2, ensure_ascii=True, allow_nan=False))
    return _EXIT[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
