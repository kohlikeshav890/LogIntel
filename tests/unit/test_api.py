"""Task 4.1 HTTP and lifespan checks against a standalone synthetic bundle."""

import json
import sqlite3
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from logintel.api import service
from logintel.api.config import PRIMARY_BUNDLE_ID, PRIMARY_BUNDLE_PATH, Settings
from logintel.api.main import create_app
from logintel.api.schemas import EvaluationSummary, ModelMetadata
from logintel.features.schema import json_identity
from logintel.model_bundle import BUNDLE_MANIFEST, MODEL_FILE, SCHEMA_FILE
from logintel.training.final_evaluate import file_inventory, write_json

HEALTH = "/api/v1/health"
MODEL = "/api/v1/model"


@pytest.fixture
def api_settings(bundle_fixture):
    directory, manifest, *_ = bundle_fixture
    return Settings(data_dir=directory.parent, model_bundle_path=directory.name, expected_bundle_id=manifest["bundle_id"])


def test_factory_configuration_and_openapi(tmp_path, monkeypatch):
    variables = {
        "DATA_DIR": str(tmp_path),
        "APP_NAME": "LogIntel Test",
        "APP_VERSION": "2.0",
        "ENVIRONMENT": "test",
        "API_PREFIX": "/custom/v2",
        "CORS_ORIGINS": "https://example.test:443, http://localhost:5173",
        "LOG_LEVEL": "DEBUG",
        "PORT": "8080",
    }
    for name, value in variables.items():
        monkeypatch.setenv(f"LOGINTEL_{name}", value)
    settings = Settings.from_env()
    assert settings.bundle_directory == tmp_path / PRIMARY_BUNDLE_PATH
    assert settings.expected_bundle_id == PRIMARY_BUNDLE_ID
    assert settings.environment == "test" and settings.log_level == "debug"
    assert str(settings.host) == "127.0.0.1" and settings.port == 8080
    assert settings.cors_origins == ("https://example.test", "http://localhost:5173")
    app = create_app()
    assert app.state.model_service is None
    client = TestClient(app)
    document = client.get("/openapi.json").json()
    assert document["info"] == {"title": "LogIntel Test", "version": "2.0"}
    assert set(document["paths"]) == {
        "/custom/v2/health", "/custom/v2/model", "/custom/v2/analyses", "/custom/v2/analyses/{analysis_id}",
        "/custom/v2/evaluation", "/custom/v2/predict", "/custom/v2/analyses/{analysis_id}/logs",
        "/custom/v2/analyses/{analysis_id}/sessions", "/custom/v2/analyses/{analysis_id}/sessions/{session_id}",
        "/custom/v2/analyses/{analysis_id}/sessions/{session_id}/evidencecore",
    }
    assert document["paths"]["/custom/v2/model"]["get"]["responses"]["503"]["content"]["application/json"]
    assert "Swagger UI" in client.get("/docs").text


@pytest.mark.parametrize("overrides", [
    {"api_prefix": "/api/v1/"},
    {"expected_bundle_id": "wrong"},
    {"model_bundle_path": ""},
    {"log_level": "unknown"},
    {"port": 65536},
    {"cors_origins": "*"},
    {"cors_origins": "https://example.test/path"},
    {"cors_origins": "https://user@example.test"},
])
def test_invalid_configuration(overrides):
    with pytest.raises(ValidationError):
        Settings(**overrides)


def test_standalone_lifespan_reuses_loaded_model(api_settings, bundle_fixture, monkeypatch):
    load = service.load_model_bundle

    def load_without_sqlite(*args, **kwargs):
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", Mock(side_effect=AssertionError("SQLite is unavailable")))
            return load(*args, **kwargs)

    loader = Mock(wraps=load_without_sqlite)
    monkeypatch.setattr(service, "load_model_bundle", loader)
    directory, manifest, rows, *_ = bundle_fixture
    assert list(api_settings.data_dir.iterdir()) == [directory]
    app = create_app(api_settings)
    assert app.state.model_service is None
    loader.assert_not_called()
    with TestClient(app) as client:
        assert app.state.model_service.bundle.predict(rows[-1]).is_anomaly
        for _ in range(2):
            response = client.get(HEALTH)
            assert response.status_code == 200
            assert response.json() == {
                "status": "ready", "app_version": api_settings.app_version, "model_ready": True,
                "bundle_id": manifest["bundle_id"],
            }
            assert client.get(MODEL).status_code == 200
        loader.assert_called_once_with(directory, expected_id=manifest["bundle_id"])
    assert app.state.model_service is None
    with TestClient(app):
        assert loader.call_count == 2


def test_model_metadata_and_exact_threshold(api_settings, bundle_fixture):
    directory, manifest, *_ = bundle_fixture
    identity = manifest["identity"]
    schema = json.loads((directory / SCHEMA_FILE).read_bytes())
    with TestClient(create_app(api_settings)) as client:
        response = client.get(MODEL)
    assert response.status_code == 200
    metadata = ModelMetadata.model_validate(response.json())
    assert metadata.model_name == identity["name"]
    assert metadata.model_type == "logistic_regression"
    assert metadata.model_version == metadata.bundle_id == manifest["bundle_id"]
    assert metadata.experiment_id == identity["experiment_id"]
    assert metadata.feature_schema_id == schema["schema_id"]
    assert (metadata.feature_dimension, metadata.known_vocabulary_size) == (3, 2)
    assert metadata.parser_version == schema["parser_version"]
    assert metadata.normalization_version == schema["normalization_version"]
    assert metadata.evaluation_protocol == identity["configuration"]["evaluation_protocol"]
    assert metadata.feature_configuration == "A"
    threshold = identity["decision_policy"]["threshold"]
    assert metadata.threshold == threshold
    assert f'"threshold":{threshold!r}' in response.text
    assert metadata.decision_rule == "score_gte"
    assert metadata.class_mapping.model_dump() == identity["class_mapping"]
    assert metadata.score_kind == "anomaly_score" and metadata.score_calibrated is False
    assert metadata.score_orientation == identity["score_orientation"]
    assert metadata.plan_id == identity["plan_id"]
    assert metadata.final_evaluation_id == identity["evaluation_id"]
    assert metadata.validation == EvaluationSummary.model_validate(identity["validation"])
    assert metadata.test == EvaluationSummary.model_validate(identity["test"])
    assert metadata.limitations == tuple(identity["limitations"])
    assert str(directory) not in response.text
    assert "coefficients" not in response.json()


def test_unavailable_model(api_settings):
    app = create_app(api_settings)
    with TestClient(app) as client:
        app.state.model_service = None
        for route in (HEALTH, MODEL):
            response = client.get(route)
            assert response.status_code == 503
            assert response.json() == {
                "error": {"code": "model_unavailable", "message": "The verified model is unavailable", "details": []},
            }


@pytest.mark.parametrize(("problem", "reason"), [
    ("missing", "file inventory"),
    ("wrong_id", "bundle identity"),
    ("corrupt", "checksum"),
    ("parser_version", "semantics, versions or checksum"),
    ("normalization_version", "semantics, versions or checksum"),
])
def test_rejects_invalid_bundles_at_startup(problem, reason, api_settings, bundle_fixture, caplog):
    directory, manifest, *_ = bundle_fixture
    model_path = directory / MODEL_FILE
    if problem == "missing":
        model_path.unlink()
    elif problem == "wrong_id":
        api_settings = api_settings.model_copy(update={"expected_bundle_id": "2" * 64})
    elif problem == "corrupt":
        model_path.write_bytes(model_path.read_bytes() + b"changed")
    else:
        schema = json.loads((directory / SCHEMA_FILE).read_bytes())
        schema[problem] = "incompatible"
        write_json(directory / SCHEMA_FILE, schema)
        checksums = file_inventory(directory)
        del checksums[BUNDLE_MANIFEST]
        manifest["identity"]["files"] = checksums
        manifest["bundle_id"] = json_identity(manifest["identity"])
        write_json(directory / BUNDLE_MANIFEST, manifest)
        api_settings = api_settings.model_copy(update={"expected_bundle_id": manifest["bundle_id"]})
    app = create_app(api_settings)
    with pytest.raises(RuntimeError, match="LOGINTEL_MODEL_BUNDLE_PATH") as error, TestClient(app):
        pytest.fail("An invalid bundle started")
    assert reason in str(error.value.__cause__)
    assert "Verified model startup failed" in caplog.text
    assert app.state.model_service is None


def test_cors_allows_only_configured_origins(api_settings):
    settings = api_settings.model_copy(update={"cors_origins": ("https://frontend.example",)})
    with TestClient(create_app(settings)) as client:
        origin = {"Origin": "https://frontend.example"}
        preflight = client.options(HEALTH, headers={**origin, "Access-Control-Request-Method": "GET"})
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin["Origin"]
        assert "access-control-allow-credentials" not in preflight.headers
        assert client.get(HEALTH, headers=origin).headers["access-control-allow-origin"] == origin["Origin"]
        denied = {"Origin": "http://localhost:5173"}
        assert "access-control-allow-origin" not in client.get(HEALTH, headers=denied).headers
        assert client.options(HEALTH, headers={**denied, "Access-Control-Request-Method": "GET"}).status_code == 400


def test_errors_hide_internal_details(api_settings, caplog):
    app = create_app(api_settings)

    @app.get("/broken")
    async def broken():
        raise RuntimeError("private local path")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/broken")
        assert response.status_code == 500
        assert response.json() == {
            "error": {"code": "internal_error", "message": "An unexpected service error occurred", "details": []},
        }
        assert "private local path" in caplog.text
        missing = client.get("/unknown")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
        unsupported = client.post(MODEL)
        assert unsupported.status_code == 405 and unsupported.json()["error"]["code"] == "method_not_allowed"
        assert "GET" in unsupported.headers["allow"]


def test_validation_errors_do_not_echo_input(api_settings):
    app = create_app(api_settings)

    class Body(BaseModel):
        count: int

    @app.post("/test-validation")
    async def validate(body: Body):
        return body

    with TestClient(app) as client:
        invalid = client.post("/test-validation", json={"count": "private value"})
        assert invalid.status_code == 422
        assert invalid.json()["error"]["details"] == [{"location": ["body", "count"], "code": "int_parsing"}]
        assert "private value" not in invalid.text
        malformed = client.post("/test-validation", content=b'{"count": private}',
                                headers={"Content-Type": "application/json"})
        assert malformed.status_code == 400
        assert malformed.json()["error"]["code"] == "invalid_json"
        assert "private" not in malformed.text
