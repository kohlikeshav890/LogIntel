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
)

from logintel import __version__
from logintel.ingestion.dataset import DATASET_FOLDER, data_root

PRIMARY_BUNDLE_PATH = Path(DATASET_FOLDER) / "model_bundles" / "logintel_primary_v1"
PRIMARY_BUNDLE_ID = "48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017"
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

    @field_validator("data_dir", "model_bundle_path", mode="before")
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
