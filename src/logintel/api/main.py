"""FastAPI application factory and model lifespan."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from logintel.api.config import Settings
from logintel.api.errors import install_error_handlers
from logintel.api.routes import router
from logintel.api.service import ModelService

logger = logging.getLogger("uvicorn.error.logintel")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        started = perf_counter()
        try:
            app.state.model_service = ModelService.load(settings.bundle_directory, expected_id=settings.expected_bundle_id)
        except Exception as error:
            message = (
                "Verified model startup failed. Check LOGINTEL_DATA_DIR, LOGINTEL_MODEL_BUNDLE_PATH, "
                "LOGINTEL_EXPECTED_BUNDLE_ID and the bundle's recorded runtime."
            )
            logger.exception("%s Configured bundle path: %s", message, settings.model_bundle_path)
            raise RuntimeError(message) from error
        logger.info("Ready in %s with verified bundle %s (%.3f s)", settings.environment,
                    settings.expected_bundle_id, perf_counter() - started)
        try:
            yield
        finally:
            app.state.model_service = None
            logger.info("Released the verified model service")

    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan, debug=False)
    app.state.model_service = None
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET"])
    install_error_handlers(app)
    app.include_router(router, prefix=settings.api_prefix)
    return app
