"""Validate local configuration for the HTTP backend."""

import os
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    IPvAnyAddress,
    StringConstraints,
    field_validator,
    model_validator,
)

from logintel import __version__
from logintel.ingestion.dataset import DATASET_FOLDER, data_root
from logintel.ingestion.parser import DEFAULT_MAX_RECORD_BYTES

MIB = 1024**2
MULTIPART_OVERHEAD = 64 * 1024
PRIMARY_BUNDLE_PATH = Path(DATASET_FOLDER) / "model_bundles" / "logintel_primary_v1"
PRIMARY_BUNDLE_ID = "48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017"
FINAL_EVALUATION_PATH = Path(DATASET_FOLDER) / "evaluations" / "task-3.3b"
BundleID = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True)

    app_name: NonEmptyString = "LogIntel"
    app_version: NonEmptyString = __version__
    environment: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]*$")] = "local"
    data_dir: Path = Field(default_factory=data_root)
    model_bundle_path: Path = PRIMARY_BUNDLE_PATH
    expected_bundle_id: BundleID = PRIMARY_BUNDLE_ID
    api_prefix: Annotated[str, StringConstraints(pattern=r"^(/[a-zA-Z0-9_-]+)+$")] = "/api/v1"
    cors_origins: tuple[str, ...] = ("http://localhost:5173",)
    log_level: Literal["critical", "error", "warning", "info", "debug"] = "info"
    host: IPvAnyAddress = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    analysis_storage_dir: Path | None = None
    max_upload_bytes: int = Field(default=25 * MIB, ge=1, le=100 * MIB)
    max_record_bytes: int = Field(default=DEFAULT_MAX_RECORD_BYTES, ge=1, le=MIB)
    max_physical_lines: int = Field(default=150_000, ge=1, le=1_000_000)
    max_sessions: int = Field(default=20_000, ge=1, le=200_000)
    max_evidence_associations: int = Field(default=300_000, ge=1, le=2_000_000)
    max_concurrent_analyses: int = Field(default=1, ge=1, le=4)
    default_page_size: int = Field(default=20, ge=1, le=500)
    max_page_size: int = Field(default=100, ge=1, le=500)
    max_index_bytes: int = Field(default=96 * MIB, ge=64 * 1024, le=1024 * MIB)
    min_storage_free_bytes: int = Field(default=128 * MIB, ge=0)
    max_stored_analyses: int = Field(default=100, ge=1, le=10_000)
    max_evidence_preview_bytes: int = Field(default=1024, ge=1, le=4096)
    max_evidence_page_bytes: int = Field(default=64 * 1024, ge=1, le=256 * 1024)
    max_prediction_bytes: int = Field(default=MIB, ge=1, le=4 * MIB)
    max_prediction_events: int = Field(default=5000, ge=1, le=1_000_000)
    evaluation_path: Path = FINAL_EVALUATION_PATH

    @field_validator("data_dir", "model_bundle_path", "analysis_storage_dir", "evaluation_path", mode="before")
    @classmethod
    def check_path(cls, path):
        if isinstance(path, str) and not path.strip():
            raise ValueError("Path must be nonempty")
        return path

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, origins):
        if isinstance(origins, str):
            return tuple(part.strip() for part in origins.split(",")) if origins.strip() else ()
        return origins

    @field_validator("cors_origins")
    @classmethod
    def check_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        canonical = []
        for origin in origins:
            if not re.fullmatch(r"https?://[^/?#@*\\\s]+", origin):
                raise ValueError("Use explicit HTTP(S) origins with no credentials, path, query or fragment")
            url = AnyHttpUrl(origin)
            suffix = "" if url.port == {"http": 80, "https": 443}[url.scheme] else f":{url.port}"
            canonical.append(f"{url.scheme}://{url.host}{suffix}")
        return tuple(dict.fromkeys(canonical))

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, level):
        return level.lower() if isinstance(level, str) else level

    @model_validator(mode="after")
    def check_page_size(self) -> "Settings":
        if self.default_page_size > self.max_page_size:
            raise ValueError("Default page size cannot exceed the maximum page size")
        return self

    @classmethod
    def from_env(cls) -> "Settings":
        return cls.model_validate({
            name: os.environ[key]
            for name in cls.model_fields
            if (key := f"LOGINTEL_{name.upper()}") in os.environ
        })

    @property
    def bundle_directory(self) -> Path:
        return (data_root(self.data_dir) / self.model_bundle_path.expanduser()).resolve()

    @property
    def evaluation_directory(self) -> Path:
        return (data_root(self.data_dir) / self.evaluation_path.expanduser()).resolve()

    @property
    def analysis_directory(self) -> Path:
        root = data_root(self.data_dir)
        configured = self.analysis_storage_dir or Path("analyses")
        directory = (root / configured.expanduser()).resolve()
        repo = Path(__file__).resolve().parents[3]
        synced_roots = [Path(value).resolve() for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
                        if (value := os.environ.get(key))]
        protected = [repo, *synced_roots, self.bundle_directory, (root / DATASET_FOLDER).resolve()]
        if any(directory.is_relative_to(path) for path in protected) or any(
            part.casefold() == "onedrive" or part.casefold().startswith("onedrive - ") for part in directory.parts
        ):
            raise ValueError("Choose analysis storage outside the repository, OneDrive and frozen artifacts")
        return directory

    @property
    def max_request_bytes(self) -> int:
        return self.max_upload_bytes + MULTIPART_OVERHEAD
