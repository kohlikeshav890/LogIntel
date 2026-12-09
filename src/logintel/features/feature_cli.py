"""Generate or independently inspect sparse features for verified HDFS splits."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from zipfile import BadZipFile

from logintel.features import splitting
from logintel.ingestion import dataset
from logintel.ingestion.session_store import SCHEMA_VERSION


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Override the configured external data root")
    parser.add_argument("--database", type=Path, help="Session database, defaulting to the full store")
    parser.add_argument("--report", type=Path, help="Sessionization report, defaulting beside the database")
    parser.add_argument("--splits", type=Path, help="Directory containing approved protocol split directories")
    parser.add_argument("--output", type=Path, help="Feature artifact root for generation or inspection")
    parser.add_argument("--protocol", choices=(*splitting.PROTOCOLS, "both"), default="both")
    parser.add_argument("--configuration", choices=("A", "B", "C", "all"), help="Generate one set or all sets (default)")
    parser.add_argument("--inspect", action="store_true", help="Verify existing bundles read-only")
    args = parser.parse_args(argv)
    if args.inspect and args.configuration is not None:
        parser.error("--inspect verifies every configuration declared in each selected protocol report")
    try:
        from logintel.features.feature_store import run_features
        from logintel.features.schema import CONFIGURATIONS
    except ImportError as error:
        print(f"Feature dependencies unavailable. Install logintel with the features extra. {error}", file=sys.stderr)
        return 1

    root = dataset.data_root(args.data_dir)
    dataset_root = root / dataset.DATASET_FOLDER
    database = args.database or dataset_root / "sessionization" / f"sessions_v{SCHEMA_VERSION}_full.sqlite3"
    report = args.report or database.with_name(f"{database.stem}_report.json")
    protocols = splitting.PROTOCOLS if args.protocol == "both" else (args.protocol,)
    configurations = CONFIGURATIONS if args.configuration in (None, "all") else (args.configuration,)
    try:
        results = run_features(root, database, report, args.splits or dataset_root / "splits",
                               args.output or dataset_root / "features", protocols, configurations, inspect=args.inspect)
        print(json.dumps(results, indent=2))
    except KeyboardInterrupt:
        print("Feature generation interrupted", file=sys.stderr)
        return 130
    except (dataset.DatasetError, OSError, sqlite3.Error, BadZipFile, EOFError, KeyError, TypeError, ValueError) as error:
        print(f"Feature artifact error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
