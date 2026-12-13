"""Freeze or inspect the private EvidenceCore benchmark and run authorized work."""

import argparse
import json
from pathlib import Path

from logintel.explainability.limits import TRUST_POLICIES

from .manifest import freeze, inspect, read_json
from .methods import BETAS, BUDGETS, METHOD_BY_ID
from .schedule import execute, first_worker
from .smoke import smoke


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freezing = commands.add_parser("freeze", help="construct and publish the workload without running retrieval")
    freezing.add_argument("--data-root", type=Path, required=True)
    freezing.add_argument("--output", type=Path, required=True)
    inspection = commands.add_parser("inspect", help="verify the expected freeze ID and frozen file identities")
    inspection.add_argument("manifest", type=Path)
    inspection.add_argument("--expected-id", required=True)
    development = commands.add_parser("smoke", help="run synthetic and approved development requests only")
    development.add_argument("--data-root", type=Path, required=True)
    development.add_argument("--output", type=Path, required=True)
    development.add_argument("--development-trace", type=Path)
    for name in ("execute", "_first-open"):
        execution = commands.add_parser(name)
        execution.add_argument("manifest", type=Path)
        execution.add_argument("--expected-id", required=True)
        execution.add_argument("--data-root", type=Path, required=True)
        execution.add_argument("--results", type=Path, required=True)
        execution.add_argument("--authorize-reserved", action="store_true")
        if name == "_first-open":
            execution.add_argument("method", choices=METHOD_BY_ID)
            execution.add_argument("beta", type=int, choices=BETAS)
            execution.add_argument("trust", choices=TRUST_POLICIES)
            execution.add_argument("budget", choices=BUDGETS)
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            path = freeze(args.data_root.resolve(), args.output)
            document = read_json(path)
            print(json.dumps({"manifest": str(path), "manifest_id": document["manifest_id"]}))
        elif args.command == "inspect":
            document = inspect(args.manifest, args.expected_id)
            identity = document["identity"]
            print(json.dumps({"manifest_id": document["manifest_id"], "verified_files": len(identity["files"]),
                              "verified_implementation_files": len(identity["implementation"]),
                              "enrolled": len(identity["workload"]["population"]["enrolled"]),
                              "planned_requests": identity["schedule"]["planned_requests"],
                              "status": "verified"}))
        elif args.command == "smoke":
            path, summary = smoke(args.data_root.resolve(), args.output, args.development_trace)
            print(json.dumps({"development_receipt": str(path), **summary}))
        else:
            if not args.authorize_reserved:
                raise PermissionError("Reserved execution requires --authorize-reserved and the expected manifest ID")
            if args.command == "_first-open":
                first_worker(args.manifest.resolve(), args.expected_id, args.data_root.resolve(),
                             args.results.resolve(), args.method, args.beta, args.trust, args.budget)
            else:
                print(execute(args.manifest, args.expected_id, args.data_root, args.results, authorized=True))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"EvidenceCore benchmark: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
