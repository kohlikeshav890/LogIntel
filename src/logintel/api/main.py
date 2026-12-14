"""FastAPI application factory and model lifespan."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter

from anyio import CancelScope, CapacityLimiter
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from logintel.api.analysis_routes import router as analysis_router
from logintel.api.analysis_store import AnalysisStore
from logintel.api.config import Settings
from logintel.api.errors import install_error_handlers
from logintel.api.evidencecore_routes import router as evidencecore_router
from logintel.api.investigation_routes import router as investigation_router
from logintel.api.prediction import router as prediction_router
from logintel.api.routes import router
from logintel.api.service import ModelService
from logintel.api.storage_workers import StorageWorkers

logger = logging.getLogger("uvicorn.error.logintel")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        started = perf_counter()
        try:
            model = await run_in_threadpool(ModelService.load, settings.bundle_directory,
                                            expected_id=settings.expected_bundle_id,
                                            evaluation_directory=settings.evaluation_directory)
        except Exception as error:
            message = (
                "Verified model startup failed. Check LOGINTEL_DATA_DIR, LOGINTEL_MODEL_BUNDLE_PATH, "
                "LOGINTEL_EXPECTED_BUNDLE_ID and the bundle's recorded runtime."
            )
            logger.exception("%s Configured bundle path: %s", message, settings.model_bundle_path)
            raise RuntimeError(message) from error
        try:
            store = AnalysisStore(settings)
            await run_in_threadpool(store.start)
        except Exception as error:
            message = "Analysis storage startup failed. Check LOGINTEL_ANALYSIS_STORAGE_DIR and the single-server lock."
            logger.exception(message)
            raise RuntimeError(message) from error
        app.state.model_service = model
        app.state.analysis_store = store
        app.state.analysis_slots = CapacityLimiter(settings.max_concurrent_analyses)
        app.state.evidencecore_slot = CapacityLimiter(1)
        app.state.storage_workers = StorageWorkers()
        logger.info("Ready in %s with verified bundle %s and analysis storage (%.3f s)", settings.environment,
                    settings.expected_bundle_id, perf_counter() - started)
        try:
            yield
        finally:
            app.state.model_service = None
            app.state.analysis_store = None
            with CancelScope(shield=True):
                try:
                    await app.state.storage_workers.close()
                finally:
                    await run_in_threadpool(store.close)
            logger.info("Released the verified model service and analysis storage")

    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan, debug=False)
    app.state.model_service = None
    app.state.analysis_store = None
    app.state.settings = settings
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"],
                       expose_headers=["Location"])
    install_error_handlers(app)
    app.include_router(router, prefix=settings.api_prefix)
    app.include_router(analysis_router, prefix=settings.api_prefix)
    app.include_router(investigation_router, prefix=settings.api_prefix)
    app.include_router(evidencecore_router, prefix=settings.api_prefix)
    app.include_router(prediction_router, prefix=settings.api_prefix)
    return app
