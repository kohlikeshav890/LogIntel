"""Deterministic resource ceilings shared by generation and replay."""

from dataclasses import dataclass

DIMENSION = 85
MAX_SOURCE_BYTES = 100 * 1024**2
MAX_PHYSICAL_LINES = 1_000_000
MAX_PAYLOAD = 1024**2
MAX_SPAN = 128 * 1024
MAX_WITNESS_RECORDS = 65_536
MAX_WITNESS_BYTES = 16 * 1024**2
MAX_COMPLETIONS = 256
MAX_PROOF_ROWS = 4096
MAX_POSTINGS = 2048
MAX_ROUNDS = 64
TRUST_POLICIES = ("trusted-local", "whole-source-hash")


class EvidenceError(ValueError):
    def __init__(self, status: str, cause: str):
        super().__init__(cause)
        self.status = status


@dataclass(frozen=True, slots=True)
class Limits:
    logical_bytes: int | None = None
    read_calls: int | None = None
    selected_records: int | None = None
    completions: int = MAX_COMPLETIONS
    proof_rows: int = MAX_PROOF_ROWS

    def __post_init__(self):
        maxima = (4 * MAX_SOURCE_BYTES + 256 * 1024, 4 * MAX_PHYSICAL_LINES + 256,
                  MAX_PHYSICAL_LINES, MAX_COMPLETIONS, MAX_PROOF_ROWS)
        for name, maximum in zip(self.__dataclass_fields__, maxima, strict=True):
            value = getattr(self, name)
            if value is None and name in ("logical_bytes", "read_calls", "selected_records"):
                continue
            if type(value) is not int or not 0 <= value <= maximum:
                raise EvidenceError("unsupported_input", f"Invalid {name} limit")

    @classmethod
    def budgeted(cls) -> "Limits":
        return cls(8192, 8, 16)

    def for_upload(self, size: int, lines: int) -> dict[str, int]:
        upper = {
            "logical_bytes": 4 * size + 256 * 1024,
            "read_calls": 4 * lines + 256,
            "selected_records": min(lines, MAX_WITNESS_RECORDS),
            "completions": self.completions,
            "proof_rows": self.proof_rows,
        }
        return {name: min(maximum, configured) if (configured := getattr(self, name)) is not None else maximum
                for name, maximum in upper.items()}


DEFAULT_LIMITS = Limits()
