"""Provide the public error envelope and log private diagnostics."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from logintel.api.schemas import ErrorBody, ErrorResponse, FieldError

logger = logging.getLogger("uvicorn.error.logintel")
HTTP_ERRORS = {
    400: ("malformed_request", "The request body is malformed"),
    404: ("not_found", "Resource not found"),
    405: ("method_not_allowed", "Method not allowed"),
    413: ("request_too_large", "The request body exceeds the byte limit"),
    503: ("model_unavailable", "The verified model is unavailable"),
}


class ApiError(Exception):
    """An anticipated failure with a fixed, client-safe message."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str, *,
                   details: tuple[FieldError, ...] = (), headers=None) -> JSONResponse:
    result = ErrorResponse(error=ErrorBody(code=code, message=message, details=details))
    return JSONResponse(result.model_dump(mode="json"), status_code=status, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status, error.code, error.message)

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException) -> JSONResponse:
        code, message = HTTP_ERRORS.get(error.status_code, ("request_failed", "The request failed"))
        return error_response(error.status_code, code, message, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        details = tuple(FieldError(location=item["loc"], code=item["type"]) for item in error.errors())
        if any(item.code == "json_invalid" for item in details):
            return error_response(400, "invalid_json", "Malformed JSON body", details=details)
        return error_response(422, "invalid_request", "Request validation failed", details=details)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        logger.error("Unexpected error while handling %s", request.method, exc_info=error)
        return error_response(500, "internal_error", "An unexpected service error occurred")
