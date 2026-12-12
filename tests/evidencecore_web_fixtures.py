"""Prepare a new private Task 6.3 browser catalog using the frozen bundle and synthetic logs."""

import argparse
import json
import os
from io import BytesIO
from pathlib import Path

from evidencecore_smoke import line, negative, positive

from logintel.api.analysis_store import SOURCE_NAME, AnalysisStore
from logintel.api.config import PRIMARY_BUNDLE_ID, Settings
from logintel.api.service import ModelService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_directory", type=Path)
    args = parser.parse_args()
    out = args.private_directory.resolve()
    if out.exists():
        parser.error("Choose a new private directory")
    settings = Settings.from_env().model_copy(update={"analysis_storage_dir": out / "analyses"})
    store = AnalysisStore(settings)
    service = ModelService.load(settings.bundle_directory, expected_id=PRIMARY_BUNDLE_ID)
    blocks = {
        "anomaly": "blk_6301", "normal": "blk_6302", "index_only": "blk_6303",
        "full": "blk_6304", "corrupt": "blk_6305", "unscorable": "blk_6306",
    }
    a, n, e, f, c, u = blocks.values()
    scenarios = {
        "partials": (
            positive(a, end=b"\r\n") + positive(a) + negative(a) + line("dfs.Test", f"café {a} {a}")
            + line("dfs.Test", f"other {a}") + positive(n) + negative(n) + negative(n)
            + line("dfs.Test", f"unseen {n}") + line("dfs.Test", f"shared {n} {u}", terminator=b"")
        ),
        "index_only": negative(e) * 2 + line("dfs.Test", f"unseen {e}"),
        "full": positive(f) * 2049,
        "corrupt": positive(c, path="/one") + negative(c),
    }
    cases = {}
    store.start()
    try:
        for name, records in scenarios.items():
            analysis = store.run(BytesIO(records), f"evidencecore-{name}.log", service)
            labels = ("anomaly", "normal", "unscorable") if name == "partials" else (name,)
            for label in labels:
                cases[label] = {"analysis": analysis, "block": blocks[label]}
        path = store.root / cases["corrupt"]["analysis"] / SOURCE_NAME
        original = path.stat()
        path.write_bytes(scenarios["corrupt"].replace(b"/one", b"/two", 1))
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        (out / "cases.json").write_text(json.dumps(cases, indent=2), encoding="utf-8")
        print(json.dumps(cases))
    finally:
        store.close()


if __name__ == "__main__":
    main()
