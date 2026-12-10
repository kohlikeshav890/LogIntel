"""Fit, inspect, and compare CPU experiments using verified train and validation features."""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path
from zipfile import BadZipFile

from logintel.features.splitting import PROTOCOL_VERSIONS, PROTOCOLS
from logintel.ingestion import dataset
from logintel.ingestion.session_store import SCHEMA_VERSION
from logintel.ingestion.sessionize import peak_process_memory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="External data root")
    parser.add_argument("--database", type=Path, help="Existing verified session database")
    parser.add_argument("--report", type=Path, help="Existing sessionization report")
    parser.add_argument("--splits", type=Path, help="Root containing approved split artifacts")
    parser.add_argument("--features", type=Path, help="Root containing approved feature artifacts")
    parser.add_argument("--protocol", choices=(*PROTOCOLS, *PROTOCOL_VERSIONS.values(), "both"), help="Default: both")
    parser.add_argument("--configuration", choices=("A", "B", "C"), help="Default: A")
    parser.add_argument("--model", choices=("dummy_normal", "statistical_rarity", "logistic_unweighted",
                                           "logistic_balanced", "isolation_forest", "random_forest", "xgboost", "all"),
                        help="Default: all compatible Task 3.1 candidates")
    parser.add_argument("--output", type=Path, help="Root for new candidate artifacts")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inspect", type=Path, action="append", metavar="CANDIDATE_DIR",
                      help="Check an existing candidate's metadata and file hashes (repeatable)")
    mode.add_argument("--suite", choices=("task3.2",), help="Run the fixed Task 3.2 matrix and verify completed outputs")
    mode.add_argument("--compare", type=Path, metavar="REPORT_DIR", help="Publish a comparison in a fresh directory")
    parser.add_argument("--baseline-root", type=Path, help="Task 3.1 artifact root for --compare")
    parser.add_argument("--run-report", type=Path, help="Optional suite JSON with failures for --compare")
    args = parser.parse_args(argv)
    if args.inspect and any((args.data_dir, args.database, args.report, args.splits, args.features,
                             args.protocol, args.configuration, args.model, args.output, args.baseline_root, args.run_report)):
        parser.error("--inspect uses existing candidate directories without training options")
    if (args.suite or args.compare) and (args.configuration or args.model):
        parser.error("Suite and comparison use the predefined features and models")
    if not args.compare and (args.baseline_root or args.run_report):
        parser.error("--baseline-root and --run-report are comparison options")
    try:
        from logintel.training.data import verified_training_data
        from logintel.training.experiment import (
            EXPERIMENT_ERRORS,
            MODEL_IDS,
            TREE_MODEL_IDS,
            candidate_directory,
            configuration_document,
            inspect_candidate,
            new_estimator,
            require_new_candidate,
            run_candidate,
            verify_candidate_binding,
        )
    except ImportError as error:
        print(f"Training dependencies unavailable. Install logintel with the training extra. {error}", file=sys.stderr)
        return 1

    try:
        if args.inspect:
            print(json.dumps([inspect_candidate(path) for path in args.inspect], indent=2, allow_nan=False))
            return 0
        root = dataset.data_root(args.data_dir)
        dataset_root = root / dataset.DATASET_FOLDER
        database = args.database or dataset_root / "sessionization" / f"sessions_v{SCHEMA_VERSION}_full.sqlite3"
        report = args.report or database.with_name(f"{database.stem}_report.json")
        protocols = PROTOCOLS if args.protocol in (None, "both") else (args.protocol.removesuffix("_v1"),)
        configuration = args.configuration or "A"
        if configuration != "A" and args.model in MODEL_IDS[:2]:
            parser.error("The dummy and statistical rarity require Feature Set A")
        models = (args.model,) if args.model not in (None, "all") else tuple(
            model for model in MODEL_IDS if configuration == "A" or model not in MODEL_IDS[:2]
        )
        output = args.output or dataset_root / "experiments"
        if not (args.suite or args.compare):
            for protocol in protocols:
                for model in models:
                    require_new_candidate(candidate_directory(output, protocol, configuration, model))

        started = time.perf_counter()
        verified = verified_training_data(root, database, report, args.splits or dataset_root / "splits",
                                          args.features or dataset_root / "features", protocols,
                                          ("A", "B", "C") if args.suite or args.compare else configuration,
                                          validation_patterns=bool(args.compare))
        if args.compare:
            from logintel.training.comparison import compare_candidates

            comparison = compare_candidates(verified, args.baseline_root or output, output, args.compare, args.run_report)
            print(json.dumps(comparison["status_counts"], indent=2))
            return int(any(comparison["status_counts"].get(status, 0) for status in ("failed", "incomplete")))

        results = []
        failures = []
        reused = []
        for data in verified:
            schema = data.schema
            selected = models
            if args.suite:
                selected = TREE_MODEL_IDS if schema.configuration == "A" else (*MODEL_IDS[2:], *TREE_MODEL_IDS)
            for model in selected:
                target = candidate_directory(output, schema.protocol, schema.configuration, model)
                try:
                    if args.suite and (target.exists() or target.is_symlink()):
                        previous = inspect_candidate(target)
                        verify_candidate_binding(previous, data, model)
                        expected = configuration_document(schema, model, new_estimator(model, schema.configuration))
                        if expected != previous["configuration"]:
                            raise dataset.DatasetError(f"Different candidate configuration at {target}")
                        reused.append(str(target))
                        dataset.report(f"Verified existing candidate {target}")
                        continue
                    dataset.report(f"Fitting {model} on {schema.protocol} Set {schema.configuration} train and scoring validation")
                    result = run_candidate(data, output, model)
                    results.append(result)
                    dataset.report(f"Published {result['directory']}")
                except EXPERIMENT_ERRORS as error:
                    if not args.suite:
                        raise
                    failures.append({"protocol": schema.protocol, "configuration": schema.configuration,
                                     "model_id": model, "error": str(error)})
                    dataset.report(f"Failed {target}: {error}")
            del data
        print(json.dumps({"candidates": results, "run_elapsed_seconds": time.perf_counter() - started,
                          "run_process_peak_memory": peak_process_memory(), "reused": reused,
                          "failures": failures}, indent=2, allow_nan=False))
        return int(bool(failures))
    except KeyboardInterrupt:
        print("Training interrupted", file=sys.stderr)
        return 130
    except (dataset.DatasetError, OSError, sqlite3.Error, BadZipFile, EOFError, KeyError, TypeError, ValueError,
            RuntimeError, ImportError) as error:
        print(f"Training error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
