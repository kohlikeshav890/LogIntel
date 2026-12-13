"""Prepare training-derived captures without invoking a retrieval method."""

import csv
import json
import os
import re
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import file_digest, sha256
from io import BytesIO
from itertools import islice
from pathlib import Path

from scipy.special import logit

from logintel.api.analysis_store import INDEX_NAME, AnalysisStore
from logintel.api.errors import ApiError
from logintel.api.service import ModelService
from logintel.explainability.bounds import CountScorer, numeric_profile
from logintel.features.extraction import FeatureInput, extract_row
from logintel.features.splitting import AUDITED_DATABASE
from logintel.ingestion.parser import ParsedLogRecord, parse_line
from logintel.ingestion.session_store import connect_store
from logintel.ingestion.sessions import SessionAggregate

MEMBERSHIP_SHA = "8575752ad130913c647a48080c21e3633facbfdd0b6b62d24e863b0a7bc8f043"
SOURCE = {"sha256": "0783096174d7832c618337f9609e06e04abd86ddd7089b3c12b407e63bfebc52",
          "bytes": 1_577_982_906, "physical_lines": 11_175_629}
MEMBERSHIP = Path("splits/chronological_v1/membership.csv")
DATABASE = Path("sessionization/sessions_v1_full.sqlite3")
LABELS = ("Normal", "Anomaly")
DEMONSTRATIONS = {
    "training-trace (Tasks 4.2–5.2, retained 69-line upload)": (
        "blk_-1817820928454947202", "blk_-3048100091565287612", "blk_-5166312134315184186",
        "blk_-5447417104355795463", "blk_2292022332915325750", "blk_7648436334209344608",
    ),
    "Task 2.1 raw-format samples, diagnostics and retained local development receipts": (
        "blk_-1327854475726165576", "blk_-1608999687919862906", "blk_-2213908169892406137",
        "blk_-3102267849859399193", "blk_-3163864803104243055", "blk_-3534832223046263084",
        "blk_-3544583377289625738", "blk_-3917209720364311536", "blk_-3969307860140069994",
        "blk_-4636774378636237431", "blk_-4980639758035468211", "blk_-5104074300443143991",
        "blk_-5155292175883521864", "blk_-5168638546081704759", "blk_-5654921881718445858",
        "blk_-5725049023565766805", "blk_-6226191317474758616", "blk_-6956966857891600521",
        "blk_-735539317907639627", "blk_-7488161830307979162", "blk_-7926847894502716349",
        "blk_-8213344449220111733", "blk_-8231612794852138254", "blk_-8438972150704940256",
        "blk_-8448264252426002797", "blk_-9073992586687739851", "blk_-9317797628967464",
        "blk_1489213014363701428", "blk_2757539257262773383", "blk_3229764436366547385",
        "blk_3830835552410639055", "blk_4525186038503580881", "blk_4641048563982434827",
        "blk_5614345125092539225", "blk_6481709338698205320", "blk_7199652096776104072",
        "blk_7648436334209344608", "blk_7825271768332397386", "blk_7851994979410534992",
        "blk_7860865514556458552", "blk_7872996501780175848", "blk_7875650753698137277",
        "blk_7881735657620712995", "blk_7908094210310192300", "blk_7932360929688350114",
        "blk_7935995218032823285", "blk_7944190324842265703", "blk_8166172679456422784",
        "blk_8388969305184146316", "blk_8916357703884984685", "blk_8959362903440008543",
        "blk_9092329617883462931",
    ),
    "Other prior local training, splitting and investigation tool receipts": (
        "blk_-1000304635958160643", "blk_-1151829027192859402", "blk_274401605260075764",
        "blk_-1000002529962039464", "blk_-100000266894974466", "blk_-1000007292892887521",
        "blk_-1000014584150379967", "blk_-1000028658773048709", "blk_-100004553717737248",
        "blk_-1000054577281647820",
    ),
}
_TOKEN = re.compile(rb"blk_-?[0-9]+")
_GROUP_LIMIT_ERRORS = {"file_too_large", "too_many_lines", "too_many_associations", "too_many_sessions"}


def file_entry(path: Path) -> dict:
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        digest = file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError(f"Input changed during hashing: {path.name}")
        return {"sha256": digest, "bytes": after.st_size}


def rank(block: str) -> bytes:
    return sha256(("ec-v1|" + block).encode("utf-8")).digest()


def select_population(labels, exclusions: dict[str, tuple[str, ...]], *, per_class: int = 128) -> dict:
    known = defaultdict(list)
    for reason, blocks in exclusions.items():
        for block in blocks:
            known[block].append(reason)
    counts = {pool: dict.fromkeys(LABELS, 0) for pool in ("development", "reserved", "eligible_reserved")}
    excluded = {block: {"block_id": block, "provenance": reason, "partition": "outside_training",
                        "digest": rank(block).hex()} for block, reason in known.items()}
    candidates = defaultdict(list)
    seen = set()
    for block, label in labels:
        if block in seen or label not in LABELS:
            raise ValueError("Invalid or duplicate chronological training membership")
        seen.add(block)
        digest = rank(block)
        pool = "development" if digest[0] < 128 else "reserved"
        counts[pool][label] += 1
        if block in known:
            excluded[block].update(partition=pool, historical_label=label)
        elif pool == "reserved":
            counts["eligible_reserved"][label] += 1
            candidates[label].append((digest, block))
    enrolled = []
    for label in LABELS:
        if len(candidates[label]) < per_class:
            raise ValueError(f"Insufficient reserved eligible training members for {label}")
        for position, (digest, block) in enumerate(sorted(candidates[label])[:per_class]):
            enrolled.append({"historical_label": label, "block_id": block, "rank": position + 1,
                             "digest": digest.hex(), "group": f"{label.lower()}-{position // 16 + 1:02}"})
    return {"pool_counts": counts, "excluded": [excluded[block] for block in sorted(excluded)],
            "enrolled": enrolled, "enrolled_historical": dict.fromkeys(LABELS, per_class)}


def training_labels(membership: Path, connection):
    with membership.open(encoding="ascii", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["block_id", "partition", "exclusion_reason"]:
            raise ValueError("Unexpected training membership format")
        blocks = (row["block_id"] for row in reader if row["partition"] == "train" and not row["exclusion_reason"])
        while batch := tuple(islice(blocks, 500)):
            parameters = ",".join("?" for _ in batch)
            matches = dict(connection.execute(
                f"SELECT s.block_id, l.label FROM sessions s JOIN labels l USING(block_id) "
                f"WHERE s.block_id IN ({parameters})", batch,
            ))
            for block in batch:
                yield block, matches[block]


def check_aggregate(connection, aggregate: SessionAggregate) -> None:
    block = aggregate.block_id
    fields = (aggregate.first_timestamp.isoformat(), aggregate.last_timestamp.isoformat(),
              aggregate.first_line, aggregate.last_line, aggregate.event_count)
    original = connection.execute(
        "SELECT first_timestamp, last_timestamp, first_line, last_line, event_count FROM sessions WHERE block_id=?",
        (block,),
    ).fetchone()
    templates = dict(connection.execute(
        "SELECT template_id, event_count FROM session_event_counts WHERE block_id=?", (block,),
    ))
    severities = dict(connection.execute(
        "SELECT level, event_count FROM session_severity_counts WHERE block_id=?", (block,),
    ))
    if original is None or (tuple(original), templates, severities) != (
        fields, aggregate.template_counts, aggregate.severity_counts,
    ):
        raise ValueError(f"Original aggregate mismatch for {block}")


@dataclass(frozen=True, slots=True)
class Line:
    block: str
    number: int
    offset: int
    length: int
    spool_offset: int


def stream_source(path: Path, directory: Path, enrolled: list[dict], record_limit: int):
    """Hash every source byte and parse every potential enrolled occurrence with the ingest parser."""
    block_groups = {item["block_id"].encode("ascii"): item["group"] for item in enrolled}
    line_maps = {group: [] for group in sorted(set(block_groups.values()))}
    aggregates = {}
    excluded = Counter()
    digest = sha256()
    size = number = 0
    with ExitStack() as stack:
        stream = stack.enter_context(path.open("rb", buffering=1024 * 1024))
        before = os.fstat(stream.fileno())
        targets = {group: stack.enter_context((directory / f"{group}.part").open("xb")) for group in line_maps}
        for number, raw in enumerate(stream, 1):
            offset = size
            size += len(raw)
            digest.update(raw)
            matches = _TOKEN.findall(raw)
            if not any(match in block_groups for match in matches):
                excluded["no_enrolled_token"] += 1
                continue
            event = parse_line(raw, number, max_record_bytes=record_limit)
            if not isinstance(event, ParsedLogRecord):
                excluded[f"candidate_{event.category}"] += 1
                continue
            if len(event.block_ids) != 1:
                excluded["candidate_multiple_blocks" if event.block_ids else "candidate_no_parsed_block"] += 1
                continue
            block = event.block_ids[0]
            group = block_groups.get(block.encode("ascii"))
            if group is None:
                excluded["candidate_not_enrolled_after_parse"] += 1
                continue
            target = targets[group]
            line_maps[group].append(Line(block, number, offset, len(raw), target.tell()))
            target.write(raw)
            if block in aggregates:
                aggregates[block].add(event)
            else:
                aggregates[block] = SessionAggregate.from_event(event)
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError("Original source changed during capture preparation")
    return ({"sha256": digest.hexdigest(), "bytes": size, "physical_lines": number,
             "excluded_records": dict(excluded)}, line_maps, aggregates)


def subgroups(members: list[dict]):
    """Split at the first differing digest bit, retaining member and source ordering."""
    ordered = sorted(members, key=lambda item: item["digest"])
    common = int(ordered[0]["digest"], 16) ^ int(ordered[-1]["digest"], 16)
    bit = common.bit_length() - 1
    if bit < 0:
        raise ValueError("Overflow split cannot distinguish the member digests")
    return tuple([item for item in ordered if (int(item["digest"], 16) >> bit) & 1 == value] for value in (0, 1))


def ingest_group(store: AnalysisStore, service: ModelService, spool: Path, name: str,
                 members: list[dict], lines: list[Line], shortfalls: list[dict]):
    if not lines:
        raise ValueError("Enrolled group has no source records")
    settings = store.settings
    over_limit = (sum(line.length for line in lines) > settings.max_upload_bytes
                  or len(lines) > min(settings.max_physical_lines, settings.max_evidence_associations)
                  or len(members) > settings.max_sessions)
    if not over_limit:
        with spool.open("rb") as stream:
            capture = BytesIO()
            for line in lines:
                stream.seek(line.spool_offset)
                raw = stream.read(line.length)
                if len(raw) != line.length:
                    raise ValueError("Incomplete staged capture record")
                capture.write(raw)
            capture.seek(0)
            try:
                analysis = store.run(capture, f"{name}.log", service)
                return [(name, members, lines, analysis)]
            except ApiError as error:
                if error.code not in _GROUP_LIMIT_ERRORS and not (
                    error.code == "insufficient_storage" and "index exceeded" in error.message
                ):
                    raise
    if len(members) == 1:
        shortfalls.append({"block_id": members[0]["block_id"], "group": name,
                           "reason": "singleton_exceeds_upload_or_index_limits"})
        return []
    captures = []
    for value, subgroup in enumerate(subgroups(members)):
        blocks = {item["block_id"] for item in subgroup}
        captures.extend(ingest_group(store, service, spool, f"{name}-{value}", subgroup,
                                     [line for line in lines if line.block in blocks], shortfalls))
    return captures


def capture_metadata(store, service, name, members, lines, analysis, aggregates):
    summary = store.summary(analysis)
    diagnostics = summary.diagnostics
    if diagnostics.eligible_events != len(lines) or diagnostics.physical_lines != len(lines):
        raise ValueError("Stored capture coverage differs from the reconstructed records")
    positions = defaultdict(list)
    for number, line in enumerate(lines, 1):
        positions[line.block].append(number)
    bundle = service.bundle
    with store.open_evidence_index(analysis) as index:
        rows = {row["block_id"]: row for row in index.connection.execute("SELECT * FROM sessions")}
        if set(rows) != set(positions) or set(rows) != {member["block_id"] for member in members}:
            raise ValueError("Stored capture enrollment differs")
        for member in members:
            block = member["block_id"]
            row, aggregate = rows[block], aggregates[block]
            template_counts = dict(index.connection.execute(
                "SELECT template_id, event_count FROM session_templates WHERE block_id=?", (block,),
            ))
            observed = (row["first_eligible_timestamp"], row["last_eligible_timestamp"], row["eligible_events"],
                        row["first_eligible_line"], row["last_eligible_line"], template_counts,
                        json.loads(row["severity_counts"]))
            expected = (aggregate.first_timestamp.isoformat(), aggregate.last_timestamp.isoformat(),
                        aggregate.event_count, positions[block][0], positions[block][-1], aggregate.template_counts,
                        aggregate.severity_counts)
            if observed != expected:
                raise ValueError(f"Capture aggregate differs for {block}")
            predicted = bundle.predict(aggregate)
            label = "anomalous" if predicted.is_anomaly else "normal"
            if (row["label"], row["anomaly_score"].hex()) != (label, predicted.anomaly_score.hex()):
                raise ValueError(f"Frozen prediction parity failed for {block}")
            feature = extract_row(FeatureInput.from_aggregate(aggregate), bundle.schema)
            counts = [0] * bundle.schema.dimension
            for col, value in zip(feature.columns, feature.values, strict=True):
                counts[col] = value
            scorer = CountScorer(bundle, tuple(counts), 1)
            full_logit = float(scorer.intercept + sum(scorer.high))
            member.update(analysis_id=analysis, capture=name, prediction=label, score=row["anomaly_score"].hex(),
                          eligible_events=len(positions[block]), aggregate_reconciled=True,
                          absolute_logit_margin=abs(full_logit - float(logit(bundle.threshold))).hex())
    return {"id": name, "analysis_id": analysis, "members": [member["block_id"] for member in members],
            "sha256": summary.source_sha256, "bytes": summary.source_bytes, "physical_lines": len(lines),
            "eligible_events": len(lines), "index": file_entry(store.root / analysis / INDEX_NAME),
            "ingestion_seconds": summary.processing_seconds, "diagnostics": diagnostics.model_dump(),
            "source_map": [[line.number, line.offset, line.length] for line in lines]}


def prepare(data: Path, directory: Path, store: AnalysisStore, service: ModelService) -> dict:
    membership, database = data / MEMBERSHIP, data / DATABASE
    inputs = {str(MEMBERSHIP.as_posix()): file_entry(membership), str(DATABASE.as_posix()): file_entry(database)}
    if (inputs[MEMBERSHIP.as_posix()]["sha256"], inputs[DATABASE.as_posix()]["sha256"]) != (
        MEMBERSHIP_SHA, AUDITED_DATABASE,
    ):
        raise ValueError("Chronological membership or training aggregate database differs from the approved input")
    with connect_store(database, read_only=True) as connection:
        population = select_population(training_labels(membership, connection), DEMONSTRATIONS)
        original, line_maps, aggregates = stream_source(
            data / "HDFS.log", directory, population["enrolled"], store.settings.max_record_bytes,
        )
        if any(original[field] != expected for field, expected in SOURCE.items()):
            raise ValueError("Original source does not match its frozen identity")
        if set(aggregates) != {member["block_id"] for member in population["enrolled"]}:
            raise ValueError("Source is missing enrolled training aggregates")
        for aggregate in aggregates.values():
            check_aggregate(connection, aggregate)

    captures, shortfalls = [], []
    with numeric_profile(service.bundle):
        for group, lines in line_maps.items():
            members = [item for item in population["enrolled"] if item["group"] == group]
            spool = directory / f"{group}.part"
            for name, subset, occurrences, analysis in ingest_group(store, service, spool, group, members, lines, shortfalls):
                captures.append(capture_metadata(store, service, name, subset, occurrences, analysis, aggregates))
            spool.unlink()
    population["stored_predictions"] = dict(Counter(item["prediction"] for item in population["enrolled"]
                                                     if "prediction" in item))
    population["near_margin"] = {
        label: [item["block_id"] for item in sorted(
            (member for member in population["enrolled"] if member.get("prediction") == label),
            key=lambda member: (float.fromhex(member["absolute_logit_margin"]), member["digest"], member["block_id"]),
        )[:16]] for label in ("normal", "anomalous")
    }
    return {"original": original, "approved_inputs": inputs, "population": population,
            "original_aggregate_reconciliations": len(aggregates), "captures": captures, "shortfalls": shortfalls}
