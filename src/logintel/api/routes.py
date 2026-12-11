"""Readiness and verified model metadata."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from logintel.api.evaluation import EvaluationReport
from logintel.api.schemas import ErrorResponse, HealthResponse, ModelMetadata
from logintel.api.service import ModelService

router = APIRouter(responses={503: {"model": ErrorResponse, "description": "Verified model unavailable"}})


def get_model_service(request: Request) -> ModelService:
    service = request.app.state.model_service
    if service is None:
        raise HTTPException(status_code=503)
    return service


@router.get("/health")
async def health(request: Request, service: Annotated[ModelService, Depends(get_model_service)]) -> HealthResponse:
    return HealthResponse(app_version=request.app.version, bundle_id=service.bundle.bundle_id)


@router.get("/model")
async def model(service: Annotated[ModelService, Depends(get_model_service)]) -> ModelMetadata:
    return service.metadata


@router.get("/evaluation")
async def evaluation(service: Annotated[ModelService, Depends(get_model_service)]) -> EvaluationReport:
    return service.evaluation
