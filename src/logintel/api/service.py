"""Keep the schema-bound inference bundle and its public metadata together."""

from dataclasses import dataclass
from pathlib import Path

from logintel.api.evaluation import EvaluationReport, build_evaluation
from logintel.api.schemas import ModelMetadata
from logintel.ingestion.dataset import DatasetError
from logintel.model_bundle import ModelBundle, load_model_bundle


@dataclass(frozen=True, slots=True)
class ModelService:
    bundle: ModelBundle
    metadata: ModelMetadata
    evaluation: EvaluationReport

    @classmethod
    def load(cls, directory: Path, *, expected_id: str, evaluation_directory: Path | None = None) -> "ModelService":
        bundle = load_model_bundle(directory, expected_id=expected_id)
        identity = bundle.identity
        schema = bundle.schema.document()
        configuration = identity["configuration"]
        if configuration["model_id"] != "logistic_balanced":
            raise DatasetError("Expected the balanced Logistic Regression configuration")
        if identity["score_kind"] != "uncalibrated_classifier_probability":
            raise DatasetError("Unsupported primary bundle score kind")
        metadata = ModelMetadata(
            model_name=identity["name"],
            model_type="logistic_regression",
            model_version=bundle.bundle_id,
            bundle_id=bundle.bundle_id,
            experiment_id=identity["experiment_id"],
            feature_schema_id=schema["schema_id"],
            feature_schema_version=schema["schema_version"],
            evaluation_protocol=configuration["evaluation_protocol"],
            feature_configuration=bundle.schema.configuration,
            feature_dimension=bundle.schema.dimension,
            known_vocabulary_size=bundle.schema.vocabulary.unknown_index,
            parser_version=schema["parser_version"],
            normalization_version=schema["normalization_version"],
            threshold=bundle.threshold,
            decision_rule=identity["decision_policy"]["kind"],
            class_mapping=identity["class_mapping"],
            score_kind="anomaly_score",
            score_orientation=identity["score_orientation"],
            score_calibrated=False,
            plan_id=identity["plan_id"],
            final_evaluation_id=identity["evaluation_id"],
            validation=identity["validation"],
            test=identity["test"],
            limitations=identity["limitations"],
        )
        return cls(bundle, metadata, build_evaluation(metadata, identity, evaluation_directory))
