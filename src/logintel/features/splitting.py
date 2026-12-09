"""Block-disjoint partition algorithms and exact, disk-backed split diagnostics."""

import hashlib
import sqlite3
from contextlib import contextmanager
from itertools import groupby, islice
from operator import itemgetter
from pathlib import Path
from typing import BinaryIO

from logintel.ingestion.dataset import LABELS, DatasetError
from logintel.ingestion.session_store import DURATION_SECONDS_SQL, histogram_summary

PARTITIONS = ("train", "validation", "test")
EXCLUSIONS = ("crosses_t1", "crosses_t2", "crosses_both")
PROTOCOLS = ("chronological", "stratified")
PROTOCOL_VERSIONS = {protocol: f"{protocol}_v1" for protocol in PROTOCOLS}
RATIOS = (60, 20, 20)
DEFAULT_SEED = 42
AUDITED_DATABASE = "951b191d83861c256690527b9e80dd9db5991579af90ab4c229817e438db58cd"
AUDITED_CUTOFFS = ("2008-11-11T04:17:26", "2008-11-11T07:42:33")
AUDITED_PARTITIONS = {
    "train": (272_902, 262_630, 10_272), "validation": (51_065, 49_843, 1_222),
    "test": (115_018, 113_338, 1_680), "excluded": (136_076, 132_412, 3_664),
}


@contextmanager
def workspace(path: Path, source: Path):
    """Open a disposable SQLite workspace and attach the verified source read-only."""
    connection = sqlite3.connect(path.resolve().as_uri(), uri=True)
    try:
        connection.execute("PRAGMA temp_store = FILE")
        connection.execute("PRAGMA cache_size = -32768")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("ATTACH DATABASE ? AS source", (source.resolve().as_uri() + "?mode=ro",))
        connection.executescript("""
            CREATE TABLE membership (
                block_id TEXT PRIMARY KEY,
                partition TEXT NOT NULL CHECK(partition IN ('train', 'validation', 'test', 'excluded')),
                exclusion_reason TEXT NOT NULL CHECK(
                    (partition = 'excluded' AND exclusion_reason IN ('crosses_t1','crosses_t2','crosses_both'))
                    OR (partition != 'excluded' AND exclusion_reason = ''))
            ) WITHOUT ROWID;
            CREATE INDEX membership_partition ON membership(partition);
            CREATE TABLE patterns (id INTEGER PRIMARY KEY, canonical BLOB UNIQUE NOT NULL);
            CREATE TABLE session_patterns (block_id TEXT PRIMARY KEY,
                pattern_id INTEGER NOT NULL REFERENCES patterns(id)) WITHOUT ROWID;
        """)
        yield connection
    finally:
        connection.close()


def index_patterns(connection: sqlite3.Connection) -> None:
    """Intern full canonical pattern bytes in SQLite, with no probabilistic equality test."""
    rows = connection.execute("""
        SELECT block_id, template_id, event_count FROM source.session_event_counts ORDER BY block_id, template_id
    """)
    entries = (
        (block_id, "".join(f"{template}:{count}\n" for _, template, count in counts).encode("ascii"))
        for block_id, counts in groupby(rows, key=itemgetter(0))
    )
    while batch := list(islice(entries, 4096)):
        with connection:
            connection.executemany("INSERT INTO patterns(canonical) VALUES (?) ON CONFLICT DO NOTHING",
                                   ((canonical,) for _, canonical in batch))
            connection.executemany("INSERT INTO session_patterns VALUES (?, (SELECT id FROM patterns WHERE canonical = ?))",
                                   batch)


def chronological(connection: sqlite3.Connection) -> dict:
    count = connection.execute("SELECT count(*) FROM source.sessions").fetchone()[0]
    if count == 0:
        raise DatasetError("Cannot select chronological cutoffs from an empty store")
    ranks = tuple((count * percent + 99) // 100 for percent in (60, 80))
    t1, t2 = (connection.execute("""
        SELECT first_timestamp FROM source.sessions ORDER BY first_timestamp, block_id LIMIT 1 OFFSET ?
    """, (rank - 1,)).fetchone()[0] for rank in ranks)
    with connection:
        connection.execute("DELETE FROM membership")
        connection.execute("""
            WITH classified AS (
                SELECT block_id, first_timestamp < :t1 AND last_timestamp >= :t1 AS crosses_t1,
                    first_timestamp < :t2 AND last_timestamp >= :t2 AS crosses_t2,
                    CASE WHEN last_timestamp < :t1 THEN 'train'
                        WHEN first_timestamp >= :t2 THEN 'test'
                        WHEN first_timestamp >= :t1 AND last_timestamp < :t2 THEN 'validation'
                        ELSE 'excluded' END AS partition
                FROM source.sessions
            )
            INSERT INTO membership
            SELECT block_id, partition, CASE WHEN crosses_t1 AND crosses_t2 THEN 'crosses_both'
                WHEN crosses_t1 THEN 'crosses_t1' WHEN crosses_t2 THEN 'crosses_t2' ELSE '' END
            FROM classified
        """, {"t1": t1, "t2": t2})
    return {"method": "nearest_rank_ceil_by_start_then_block_id", "ranks": list(ranks),
            "cutoffs": {"t1": t1, "t2": t2}, "target_percentages": list(RATIOS)}


def allocate_class(count: int) -> tuple[int, ...]:
    """Allocate per class by largest remainder, breaking ties in train, validation, test order."""
    quotient_remainders = [divmod(count * ratio, 100) for ratio in RATIOS]
    allocations = [base for base, _ in quotient_remainders]
    order = sorted(range(len(RATIOS)), key=lambda index: (-quotient_remainders[index][1], index))
    for index in order[:count - sum(allocations)]:
        allocations[index] += 1
    return tuple(allocations)


def stratified(connection: sqlite3.Connection, seed: int) -> dict:
    def rank_key(label: str, block_id: str) -> bytes:
        return hashlib.sha256(f"{seed}\0{label}\0{block_id}".encode("ascii")).digest()

    connection.create_function("split_rank_key", 2, rank_key, deterministic=True)
    class_totals = dict(connection.execute("SELECT label, count(*) FROM source.labels GROUP BY label"))
    allocations = {label: dict(zip(PARTITIONS, allocate_class(class_totals.get(label, 0)), strict=True))
                   for label in LABELS}
    with connection:
        connection.execute("DELETE FROM membership")
        for label, sizes in allocations.items():
            connection.execute("""
                WITH ordered AS (
                    SELECT block_id, row_number() OVER (ORDER BY split_rank_key(label, block_id), block_id) AS rank
                    FROM source.labels WHERE label = :label
                )
                INSERT INTO membership
                SELECT block_id, CASE WHEN rank <= :train THEN 'train'
                    WHEN rank <= :validation_end THEN 'validation' ELSE 'test' END, '' FROM ordered
            """, {"label": label, "train": sizes["train"], "validation_end": sizes["train"] + sizes["validation"]})
    return {"seed": seed, "method": "sha256_seed_label_block_id_rank", "allocation": "largest_remainder_per_class",
            "tie_order": list(PARTITIONS), "target_percentages": list(RATIOS), "class_allocations": allocations}


def _partition_stats(connection: sqlite3.Connection, partition: str, population: int) -> dict:
    count, normal, anomaly, earliest, latest = connection.execute("""
        SELECT count(*), count(*) FILTER (WHERE label = 'Normal'), count(*) FILTER (WHERE label = 'Anomaly'),
            min(first_timestamp), max(last_timestamp)
        FROM membership JOIN source.sessions USING (block_id) JOIN source.labels USING (block_id)
        WHERE partition = ?
    """, (partition,)).fetchone()
    events = histogram_summary(connection.execute("""
        SELECT event_count, count(*) FROM membership JOIN source.sessions USING (block_id)
        WHERE partition = ? GROUP BY event_count ORDER BY event_count
    """, (partition,)), count)
    duration = histogram_summary(connection.execute(f"""
        SELECT {DURATION_SECONDS_SQL} AS duration, count(*) FROM membership JOIN source.sessions USING (block_id)
        WHERE partition = ? GROUP BY duration ORDER BY duration
    """, (partition,)), count)
    return {"sessions": count, "population_fraction": count / population, "classes": {"Normal": normal, "Anomaly": anomaly},
            "anomaly_fraction": anomaly / count if count else None,
            "normal_fraction": normal / count if count else None, "earliest_start": earliest, "latest_end": latest,
            "events_per_session": events, "duration_seconds": duration}


def _pattern_overlap(connection: sqlite3.Connection) -> dict:
    connection.executescript("""
        DROP TABLE IF EXISTS training_patterns;
        CREATE TEMP TABLE training_patterns (pattern_id INTEGER PRIMARY KEY);
        INSERT INTO training_patterns
            SELECT DISTINCT pattern_id FROM session_patterns JOIN membership USING (block_id) WHERE partition = 'train';
    """)
    training_unique = connection.execute("SELECT count(*) FROM training_patterns").fetchone()[0]
    result = {}
    for partition, count, seen, unique, unique_seen in connection.execute("""
        SELECT partition, count(*), count(training_patterns.pattern_id), count(DISTINCT session_patterns.pattern_id),
            count(DISTINCT training_patterns.pattern_id)
        FROM membership JOIN session_patterns USING (block_id) LEFT JOIN training_patterns USING (pattern_id)
        WHERE partition IN ('validation', 'test') GROUP BY partition
    """):
        result[partition] = {"sessions": count, "seen_sessions": seen, "unseen_sessions": count - seen,
                             "seen_fraction": seen / count, "unseen_fraction": (count - seen) / count,
                             "unique_patterns": unique, "unique_patterns_seen_in_training": unique_seen}
    return {"training_unique_patterns": training_unique, **result}


def summarize(connection: sqlite3.Connection, protocol: str, parameters: dict, population: int) -> dict:
    assigned = connection.execute("SELECT count(*) FROM membership").fetchone()[0]
    if assigned != population or connection.execute("""
        SELECT 1 FROM source.sessions LEFT JOIN membership USING (block_id) WHERE membership.block_id IS NULL LIMIT 1
    """).fetchone() is not None:
        raise DatasetError("Split membership must assign every eligible block exactly once")
    if connection.execute("SELECT count(*) FROM session_patterns").fetchone()[0] != population:
        raise DatasetError("Exact pattern coverage does not match the eligible population")
    partitions = {partition: _partition_stats(connection, partition, population)
                  for partition in (*PARTITIONS, "excluded")}
    for partition in PARTITIONS:
        if not all(partitions[partition]["classes"].values()):
            raise DatasetError(f"{protocol} {partition} partition requires both classes under the fixed assignment rules")
    counts = dict(connection.execute("""
        SELECT exclusion_reason, count(*) FROM membership WHERE partition = 'excluded' GROUP BY exclusion_reason
    """))
    exclusions = {reason: counts.get(reason, 0) for reason in EXCLUSIONS}
    excluded = partitions["excluded"]["sessions"]
    if protocol == "chronological":
        train, validation, test = (partitions[name] for name in PARTITIONS)
        if train["latest_end"] >= validation["earliest_start"] or validation["latest_end"] >= test["earliest_start"]:
            raise DatasetError("Chronological retained partitions overlap in time")
        invalid_retained = connection.execute("""
            SELECT 1 FROM membership JOIN source.sessions USING (block_id) WHERE
                (partition = 'train' AND last_timestamp >= :t1)
                OR (partition = 'validation' AND (first_timestamp < :t1 OR last_timestamp >= :t2))
                OR (partition = 'test' AND first_timestamp < :t2) LIMIT 1
        """, parameters["cutoffs"]).fetchone()
        if invalid_retained is not None:
            raise DatasetError("A retained session violates a chronological cutoff")
    else:
        for label, allocation in parameters["class_allocations"].items():
            if excluded or any(partitions[name]["classes"][label] != allocation[name] for name in PARTITIONS):
                raise DatasetError("Stratified split does not match its per-class allocation")
    overlap = _pattern_overlap(connection)
    if any(overlap[name]["sessions"] != partitions[name]["sessions"] for name in ("validation", "test")):
        raise DatasetError("Pattern overlap does not cover all validation and test sessions")
    return {"eligible_sessions": population, "retained_sessions": population - excluded,
            "excluded_sessions": excluded, "retained_fraction": (population - excluded) / population,
            "excluded_fraction": excluded / population, "partitions": partitions,
            "exclusion_reasons": exclusions, "crossing_t1": exclusions["crosses_t1"] + exclusions["crosses_both"],
            "crossing_t2": exclusions["crosses_t2"] + exclusions["crosses_both"], "pattern_overlap": overlap}


def verify_audit_reference(database_sha256: str, parameters: dict, statistics: dict) -> None:
    if database_sha256 != AUDITED_DATABASE:
        return
    cutoffs = parameters["cutoffs"]
    counted = {name: (row["sessions"], row["classes"]["Normal"], row["classes"]["Anomaly"])
               for name, row in statistics["partitions"].items()}
    observed = ((cutoffs["t1"], cutoffs["t2"]), counted, statistics["crossing_t1"], statistics["crossing_t2"],
                statistics["exclusion_reasons"]["crosses_both"], statistics["retained_sessions"],
                statistics["pattern_overlap"]["validation"]["seen_sessions"],
                statistics["pattern_overlap"]["test"]["seen_sessions"])
    expected = (AUDITED_CUTOFFS, AUDITED_PARTITIONS, 72_122, 65_425, 1_471, 438_985, 50_803, 114_544)
    if observed != expected:
        raise DatasetError(f"Pinned chronological split differs from the independent audit. Observed {observed!r}")


def membership_digest(connection: sqlite3.Connection, output: BinaryIO | None = None) -> str:
    """Generate canonical CSV bytes in block-ID order and hash them while streaming."""
    digest = hashlib.sha256()
    header = b"block_id,partition,exclusion_reason\n"
    digest.update(header)
    if output is not None:
        output.write(header)
    for block_id, partition, reason in connection.execute("SELECT * FROM membership ORDER BY block_id"):
        row = f"{block_id},{partition},{reason}\n".encode("ascii")
        digest.update(row)
        if output is not None:
            output.write(row)
    return digest.hexdigest()
