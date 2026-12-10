"""Fit and inspect baseline experiments using verified train and validation features."""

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
                                           "logistic_balanced", "all"), help="Default: all compatible candidates")
    parser.add_argument("--output", type=Path, help="Root for new candidate artifacts")
    parser.add_argument("--inspect", type=Path, action="append", metavar="CANDIDATE_DIR",
                        help="Check an existing candidate's metadata and file hashes (repeatable)")
    args = parser.parse_args(argv)
    if args.inspect and any((args.data_dir, args.database, args.report, args.splits, args.features,
                             args.protocol, args.configuration, args.model, args.output)):
        parser.error("--inspect uses existing candidate directories without training options")
    try:
        from logintel.training.data import verified_training_data
        from logintel.training.experiment import (
            MODEL_IDS,
            candidate_directory,
            inspect_candidate,
            require_new_candidate,
            run_candidate,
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
        if configuration != "A" and args.model == "statistical_rarity":
            parser.error("Statistical rarity requires Feature Set A")
        models = (args.model,) if args.model not in (None, "all") else tuple(
            model for model in MODEL_IDS if configuration == "A" or model != "statistical_rarity"
        )
        output = args.output or dataset_root / "experiments"
        for protocol in protocols:
            for model in models:
                require_new_candidate(candidate_directory(output, protocol, configuration, model))

        started = time.perf_counter()
        results = []
        for data in verified_training_data(root, database, report, args.splits or dataset_root / "splits",
                                           args.features or dataset_root / "features", protocols, configuration):
            for model in models:
                dataset.report(f"Fitting {model} on {data.schema.protocol} train and scoring validation")
                result = run_candidate(data, output, model)
                results.append(result)
                dataset.report(f"Published {result['directory']}")
            del data
        print(json.dumps({"candidates": results, "run_elapsed_seconds": time.perf_counter() - started,
                          "run_process_peak_memory": peak_process_memory()}, indent=2, allow_nan=False))
    except KeyboardInterrupt:
        print("Training interrupted", file=sys.stderr)
        return 130
    except (dataset.DatasetError, OSError, sqlite3.Error, BadZipFile, EOFError, KeyError, TypeError, ValueError,
            RuntimeError) as error:
        print(f"Training error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
