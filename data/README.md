# Local data

Keep LogHub files and generated datasets on a local drive outside the OneDrive-synchronized repository. This directory documents local storage. Use `tests/fixtures/` for small, maintained synthetic fixtures.

## Data root

The CLI uses `--data-dir` first, then `LOGINTEL_DATA_DIR` from the process environment. The defaults are `%LOCALAPPDATA%\LogIntel\data` on Windows, `~/Library/Application Support/LogIntel/data` on macOS, and `$XDG_DATA_HOME/logintel/data` or `~/.local/share/logintel/data` on Linux. Paths support `~`. Set variables in the shell. The CLI reads the process environment without loading `.env` files.

```powershell
$env:LOGINTEL_DATA_DIR = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
.\.venv\Scripts\python.exe -m logintel.ingestion.dataset
```

Allow enough free space for the approximately 186.6 MB archive, all expanded entries, and filesystem overhead. The acquisition CLI checks free space before transferring, copying, and extracting. Sessionization checks free space before creating its staged database, allowing for the source size, labels, and reserve.

## CLI commands

From the repository root after the editable package setup in [README.md](../README.md).

```powershell
.\.venv\Scripts\python.exe -m logintel.ingestion.dataset --help
.\.venv\Scripts\python.exe -m logintel.ingestion.dataset --data-dir 'D:\LocalData\LogIntel'
.\.venv\Scripts\python.exe -m logintel.ingestion.dataset --archive 'D:\Downloads\HDFS_v1.zip'
.\.venv\Scripts\python.exe -m logintel.ingestion.dataset --inspect
```

`--archive` populates an empty cache from an official ZIP already on disk. A cached ZIP takes precedence once its MD5 has been verified. A corrupt ZIP or altered dataset produces a nonzero exit and preserves the existing files. Use a fresh external data root for a clean acquisition. `--inspect` requires the extracted directory and either the cached ZIP or a local ZIP supplied with `--archive`. It verifies the ZIP checksum, checks the required files against the member size, CRC and streamed SHA-256, recalculates statistics, and refreshes the manifest without contacting Zenodo.

### Manual official download

Use this fallback if the CLI cannot reach Zenodo. The downloaded ZIP still goes through the same checksum check.

```powershell
$archivePath = Join-Path $env:TEMP 'HDFS_v1.zip'
curl.exe --fail --location --proto '=https' --max-time 1800 --retry 3 --output $archivePath 'https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1'
if ($LASTEXITCODE -eq 0) {
    .\.venv\Scripts\python.exe -m logintel.ingestion.dataset --archive $archivePath
}
```

## Local outputs

- `HDFS_v1.zip` is the cached archive. The published MD5 is `76a24b4d9a6164d543fb275f89773260`. The checksum matches the expected artifact and checks for corruption.
- `HDFS_v1/` holds the extracted archive tree. The CLI discovers `HDFS.log` and `anomaly_label.csv` from the ZIP and rejects ambiguous matches.
- `HDFS_v1/dataset_manifest.json` contains relative file paths, hashes, sizes, counts, timing, sources, and verification status. Differences in measured counts or row quality produce an explicit issue and a nonzero exit. Missing or unreadable files fail verification before a new manifest is written.
- `HDFS_v1/LOGHUB_DATASET_NOTICE.txt` records the dataset terms and attribution alongside the original archive entries.
- `HDFS_v1/sessionization/` holds schema-versioned SQLite stores and their matching JSON reports. `sessions_v1_full.sqlite3` and `sessions_v1_first_100000.sqlite3` are separate build scopes. Keep custom `--output` and `--report` paths on the external local drive. Use `python -m logintel.ingestion.sessionize --inspect <database>` to verify an existing pair. See the [sessionization guide](../docs/sessionization.md).
- `HDFS_v1/splits/` holds a membership CSV and JSON manifest for each protocol. The split CLI verifies the full session store and current input hashes before staging new output. See the [splitting guide](../docs/splitting.md).
- `HDFS_v1/features/` holds one verified feature bundle per protocol. Each configuration includes a schema, manifest, and three CSR matrices. Row IDs, targets, and pattern flags are shared within a protocol. Feature builds reuse the session and split artifacts and publish from staging. See the [feature artifact guide](../docs/feature_engineering.md).
- `HDFS_v1/experiments/` holds completed candidate reports, model state, and row-aligned validation scores under separate protocol, feature, and model directories. Set a fresh external `--output` path for reruns. See the [training artifact guide](../docs/training.md).
- `HDFS_v1/evaluations/` holds the frozen plan and authorized final results. `HDFS_v1/model_bundles/` holds the trusted primary model independent of the training data. See the [final evaluation](../docs/final_evaluation.md) and [bundle guide](../docs/model_bundle.md).
- `HDFS_v1/comparisons/` is the suggested location for external validation comparison directories containing JSON and Markdown. Keep those reports and the optional Task 3.2 suite JSON outside Git and OneDrive. See the [advanced experiments guide](../docs/model_experiments.md).

Use LogHub HDFS v1 under the publisher's academic and research-use terms. Retain its notice with copies and attribute it to LOGPAI. See the [dataset card](../docs/dataset_card.md), [official terms and archive](https://zenodo.org/records/8196385), [LogHub repository](https://github.com/logpai/loghub), and [LogHub paper](https://arxiv.org/abs/2008.06448).
