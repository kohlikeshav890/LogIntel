"""Immutable training vocabulary and ordered, portable feature schemas."""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from logintel.features.splitting import PROTOCOLS
from logintel.ingestion.parser import PARSER_VERSION
from logintel.ingestion.templates import NORMALIZATION_VERSION, template_identifier

SCHEMA_VERSION = 1
VOCABULARY_VERSION = "train-observed-v1"
SHA256 = re.compile(r"[0-9a-f]{64}")
CONFIGURATIONS = ("A", "B", "C")
TARGET_LABELS = MappingProxyType({"Normal": 0, "Anomaly": 1})
BEHAVIOUR = (
    ("event_count", "Total eligible events"),
    ("distinct_template_count", "Distinct actual template IDs including each unseen ID"),
    ("warn_count", "Events with exact severity WARN"),
    ("warn_ratio", "WARN count divided by eligible event count"),
    ("other_severity_count", "Events with severity other than INFO or WARN"),
    ("observed_duration_seconds", "Latest minus earliest timezone-naive source timestamp in seconds"),
)


def json_identity(document: dict) -> str:
    canonical = json.dumps(document, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class Template:
    template_id: str
    component: str | None = None
    normalized_template: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.template_id, str) or not SHA256.fullmatch(self.template_id):
            raise ValueError("Expected a full lowercase SHA-256 template ID")
        if self.component is None and self.normalized_template is None:
            return
        if (not isinstance(self.component, str) or not isinstance(self.normalized_template, str)
                or self.template_id != template_identifier(self.component, self.normalized_template)):
            raise ValueError(f"Template description does not match canonical ID {self.template_id}")


@dataclass(frozen=True, slots=True)
class Vocabulary:
    templates: tuple[Template, ...]
    indices: Mapping[str, int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        items = tuple(self.templates)
        identifiers = tuple(template.template_id for template in items)
        if not identifiers or tuple(sorted(set(identifiers))) != identifiers:
            raise ValueError("Training template IDs must be nonempty, unique and lexicographically ordered")
        object.__setattr__(self, "templates", items)
        object.__setattr__(self, "indices", MappingProxyType({key: index for index, key in enumerate(identifiers)}))

    @property
    def unknown_index(self) -> int:
        return len(self.templates)


@dataclass(frozen=True, slots=True)
class FeatureSchema:
    vocabulary: Vocabulary
    protocol: str
    split_id: str
    configuration: str

    def __post_init__(self) -> None:
        if self.configuration not in CONFIGURATIONS:
            raise ValueError(f"Unsupported feature configuration: {self.configuration}")
        if self.protocol not in PROTOCOLS or not isinstance(self.split_id, str) or not SHA256.fullmatch(self.split_id):
            raise ValueError("Expected a supported protocol and full source split ID")

    @property
    def behaviour_count(self) -> int:
        return {"A": 0, "B": 6, "C": 5}[self.configuration]

    @property
    def dimension(self) -> int:
        return self.vocabulary.unknown_index + 1 + self.behaviour_count

    def _content(self) -> dict:
        columns = [{"index": index, "name": f"template:{entry.template_id}", "role": "event_count",
                    "description": "Raw event count for the training-observed canonical template"}
                   for index, entry in enumerate(self.vocabulary.templates)]
        unknown = self.vocabulary.unknown_index
        columns.append({"index": unknown, "name": "template:unknown", "role": "unknown_count",
                        "description": "Summed counts for canonical template IDs absent from training"})
        columns.extend({"index": unknown + offset, "name": name, "role": "behaviour",
                        "description": description}
                       for offset, (name, description) in enumerate(BEHAVIOUR[:self.behaviour_count], 1))
        return {
            "schema_version": SCHEMA_VERSION, "vocabulary_version": VOCABULARY_VERSION,
            "protocol": self.protocol, "source_split_id": self.split_id, "configuration": self.configuration,
            "parser_version": PARSER_VERSION, "normalization_version": NORMALIZATION_VERSION,
            "vocabulary_order": "lexicographic_full_sha256", "unknown_index": unknown,
            "known_templates": [{"template_id": item.template_id, "component": item.component,
                                 "normalized_template": item.normalized_template}
                                for item in self.vocabulary.templates],
            "columns": columns, "dimension": self.dimension, "matrix_dtype": "float32",
            "target_dtype": "uint8", "target_labels": dict(TARGET_LABELS),
        }

    def document(self) -> dict:
        content = self._content()
        return {**content, "schema_id": json_identity(content)}


def load_schema(path: Path, *, protocol: str | None = None, split_id: str | None = None) -> FeatureSchema:
    document = json.loads(path.read_text(encoding="utf-8"))
    try:
        if document["schema_version"] != SCHEMA_VERSION or document["vocabulary_version"] != VOCABULARY_VERSION:
            raise ValueError("Unsupported feature schema or vocabulary version")
        vocabulary = Vocabulary(tuple(Template(entry["template_id"], entry["component"], entry["normalized_template"])
                                      for entry in document["known_templates"]))
        schema = FeatureSchema(vocabulary, document["protocol"], document["source_split_id"], document["configuration"])
        if json_identity(document) != json_identity(schema.document()):
            raise ValueError("Feature schema columns, semantics, versions or checksum differ from the canonical schema")
        if (protocol is not None and schema.protocol != protocol) or (split_id is not None and schema.split_id != split_id):
            raise ValueError("Feature schema is incompatible with the selected split")
    except (KeyError, TypeError) as error:
        raise ValueError(f"Incomplete or invalid feature schema: {path}") from error
    return schema
