"""Canonical witness encoding and a bounded parser for independent replay."""

import json
from math import isfinite

from logintel.features.schema import SHA256, json_identity

from .bounds import Proof, validate_counts
from .evidence import Session, unique_keys
from .limits import (
    DIMENSION,
    MAX_PAYLOAD,
    MAX_WITNESS_BYTES,
    MAX_WITNESS_RECORDS,
    TRUST_POLICIES,
    EvidenceError,
)

FORMAT = "evidencecore/1"
ALGORITHM = "count-witness/1"
DOMAIN = "uploaded-eligible-independent-deletions/1"


def canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def semantic_document(session: Session, verified: list[int], records: list[dict], profile: dict,
                      logits: list[str], proof: Proof, trust: str) -> dict:
    mode = "index_only" if not records else "full" if len(records) == session.full["eligible_count"] else "partial"
    return {
        "format": FORMAT, "algorithm_version": ALGORITHM, "domain": DOMAIN, "numeric_profile": profile,
        "binding": session.binding, "full": session.full, "ceiling": list(session.ceiling), "verified": verified,
        "records": records,
        "bounds": {"logit_method": "exact-products-outward-f64", "logit": logits,
                   "score_method": "singleton" if proof.completions == 1 else "enumerated",
                   "score": [proof.minimum.hex(), proof.maximum.hex()], "completions_evaluated": proof.completions},
        "result": {"status": "certified", "evidence_mode": mode, "target": session.full["label"],
                   "trust": trust, "scope": "observed-upload-only"},
    }


def _invalid_number(_: str):
    raise ValueError("JSON numbers must be integers. Use canonical hexadecimal strings for binary64")


def _integer(value: str) -> int:
    if len(value) > 20:
        raise ValueError("Oversized integer")
    return int(value)


def _digest(value: object) -> bool:
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def _float(value: object, *, probability: bool = False) -> float:
    if not isinstance(value, str) or len(value) > 32:
        raise ValueError("Missing canonical binary64 encoding")
    parsed = float.fromhex(value)
    if not isfinite(parsed) or parsed.hex() != value or (probability and not 0 <= parsed <= 1):
        raise ValueError("Invalid canonical binary64 encoding")
    return parsed


def _interval(values: object, *, probability: bool = False):
    if not isinstance(values, list) or len(values) != 2:
        raise ValueError("Expected a two-endpoint interval")
    low, high = (_float(value, probability=probability) for value in values)
    if low > high:
        raise ValueError("Inverted interval")


def _check_semantic(semantic: dict) -> None:
    if set(semantic) != {"format", "algorithm_version", "domain", "numeric_profile", "binding", "full",
                        "ceiling", "verified", "records", "bounds", "result"}:
        raise ValueError("Unexpected semantic witness fields")
    if (semantic["format"], semantic["algorithm_version"], semantic["domain"]) != (FORMAT, ALGORITHM, DOMAIN):
        raise EvidenceError("unsupported_input", "Unsupported witness format, algorithm or domain")
    binding, full, bounds, result = (semantic[key] for key in ("binding", "full", "bounds", "result"))
    _float(binding["threshold"], probability=True)
    _float(full["score"], probability=True)
    _interval(bounds["logit"])
    _interval(bounds["score"], probability=True)
    if result["trust"] not in TRUST_POLICIES:
        raise EvidenceError("unsupported_input", "Unsupported witness trust policy")
    ceiling, verified, records = (semantic[key] for key in ("ceiling", "verified", "records"))
    if not isinstance(ceiling, list) or not isinstance(verified, list):
        raise TypeError("Expected count arrays")
    validate_counts(ceiling)
    validate_counts(verified)
    if (not isinstance(records, list) or len(records) > MAX_WITNESS_RECORDS or sum(verified) != len(records)
            or any(got > total for got, total in zip(verified, ceiling, strict=True))):
        raise ValueError("Invalid record array or count reconciliation")
    previous = end = 0
    for record in records:
        if set(record) != {"line", "offset", "length", "raw_sha256", "template_id", "column"}:
            raise ValueError("Unexpected witness record fields")
        line, offset, length, column = (record[key] for key in ("line", "offset", "length", "column"))
        if (any(type(value) is not int for value in (line, offset, length, column))
                or line <= previous or offset < end or not 1 <= length <= MAX_PAYLOAD + 2
                or not 0 <= column < DIMENSION or not _digest(record["raw_sha256"]) or not _digest(record["template_id"])):
            raise ValueError("Duplicate or noncanonical witness record")
        previous, end = line, offset + length


def _check_depth(payload: bytes) -> None:
    """Bound decoder recursion while ignoring structural characters inside JSON strings."""
    depth = 0
    quoted = escaped = False
    for byte in payload:
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte in (91, 123):
            depth += 1
            if depth > 12:
                raise ValueError("Oversized JSON nesting")
        elif byte in (93, 125):
            depth -= 1
            if depth < 0:
                raise ValueError("Unbalanced JSON nesting")


def parse_witness(payload: bytes, expected_id: str | None) -> dict:
    if not isinstance(payload, bytes) or len(payload) > MAX_WITNESS_BYTES:
        raise EvidenceError("unsupported_input", "Witness exceeds the bounded UTF-8 JSON input")
    try:
        _check_depth(payload)
        document = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_keys, parse_int=_integer,
                              parse_float=_invalid_number, parse_constant=_invalid_number)
        if (set(document) != {"semantic", "witness_id", "execution"} or not isinstance(document["semantic"], dict)
                or not isinstance(document["execution"], dict) or not _digest(document["witness_id"])):
            raise ValueError("Invalid witness envelope")
        semantic = document["semantic"]
        _check_semantic(semantic)
        if document["witness_id"] != json_identity(semantic) or (expected_id is not None
                                                               and document["witness_id"] != expected_id):
            raise ValueError("Witness identity differs")
        return document
    except EvidenceError:
        raise
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as error:
        raise EvidenceError("integrity_failure", str(error)) from error
