"""Accept one bounded multipart upload and expose persistent analysis summaries."""

from collections.abc import AsyncIterator
from typing import Annotated

from anyio import WouldBlock
from fastapi import APIRouter, Depends, Query, Request, Response
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from logintel.api.analysis_schemas import (
    AnalysisAccepted,
    AnalysisID,
    AnalysisList,
    AnalysisSummary,
)
from logintel.api.analysis_store import AnalysisStore
from logintel.api.errors import ApiError
from logintel.api.routes import get_model_service
from logintel.api.schemas import ErrorResponse
from logintel.api.service import ModelService

router = APIRouter(prefix="/analyses", tags=["analyses"])
_MAX_PART_HEADER_BYTES = 16 * 1024
_UPLOAD_SCHEMA = {
    "requestBody": {
        "required": True,
        "content": {"multipart/form-data": {"schema": {
            "type": "object",
            "required": ["file"],
            "properties": {"file": {"type": "string", "format": "binary"}},
            "additionalProperties": False,
        }}},
    },
}


class LogMultipartParser(MultiPartParser):
    """Require a closing boundary and cap part headers as they stream in."""

    complete = False
    header_bytes = 0

    def _count_header(self, start: int, end: int) -> None:
        self.header_bytes += end - start
        if self.header_bytes > _MAX_PART_HEADER_BYTES:
            raise MultiPartException("Multipart part headers exceed the limit")

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        self._count_header(start, end)
        super().on_header_field(data, start, end)

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        self._count_header(start, end)
        super().on_header_value(data, start, end)

    def on_end(self) -> None:
        self.complete = True


def get_analysis_store(request: Request) -> AnalysisStore:
    store = request.app.state.analysis_store
    if store is None:
        raise ApiError(503, "analysis_unavailable", "Analysis storage is unavailable")
    return store


async def _bounded_body(request: Request, limit: int) -> AsyncIterator[bytes]:
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise ApiError(413, "request_too_large", "The multipart body exceeds the request byte limit")
        yield chunk


@router.post("", status_code=202, openapi_extra=_UPLOAD_SCHEMA,
             responses={status: {"model": ErrorResponse} for status in (400, 413, 415, 422, 429, 503, 507)})
async def upload_analysis(
    request: Request, response: Response, service: Annotated[ModelService, Depends(get_model_service)],
    store: Annotated[AnalysisStore, Depends(get_analysis_store)],
) -> AnalysisAccepted:
    kind, options = parse_options_header(request.headers.get("content-type"))
    if kind != b"multipart/form-data" or request.headers.get("content-encoding", "identity").lower() != "identity":
        raise ApiError(415, "unsupported_media", "Use an uncompressed multipart request with a file field")
    boundary = options.get(b"boundary", b"")
    if not 0 < len(boundary) <= 70:
        raise ApiError(400, "malformed_upload", "The multipart boundary is missing or invalid")
    limit = store.settings.max_request_bytes
    declared = request.headers.get("content-length")
    if declared is not None and declared.isascii() and declared.isdecimal():
        digits = declared.lstrip("0") or "0"
        if len(digits) > len(str(limit)) or int(digits) > limit:
            raise ApiError(413, "request_too_large", "The multipart body exceeds the request byte limit")
    state = request.app.state
    slots = state.analysis_slots
    if state.evidencecore_slot.borrowed_tokens:
        raise ApiError(429, "analysis_busy", "An EvidenceCore investigation currently holds the analysis resources")
    try:
        slots.acquire_nowait()
    except WouldBlock as error:
        raise ApiError(429, "analysis_busy", "All analysis slots are busy") from error
    try:
        await run_in_threadpool(store.check_disk_space)
        parser = LogMultipartParser(request.headers, _bounded_body(request, limit), max_files=1, max_fields=0)
        try:
            form = await parser.parse()
        except (MultiPartException, ClientDisconnect) as error:
            raise ApiError(400, "malformed_upload", "Expected one complete multipart file field named file") from error
        try:
            file = form.get("file")
            if not parser.complete or not isinstance(file, UploadFile):
                raise ApiError(400, "malformed_upload", "Expected one complete multipart file field named file")
            if file.size is not None and file.size > store.settings.max_upload_bytes:
                raise ApiError(413, "file_too_large", "The uploaded file exceeds the byte limit")
            analysis_id = await run_in_threadpool(store.run, file.file, file.filename or "", service)
        finally:
            await form.close()
    finally:
        slots.release()
    status_url = request.url_for("get_analysis", analysis_id=analysis_id).path
    response.headers["Location"] = status_url
    return AnalysisAccepted(analysis_id=analysis_id, status_url=status_url)


@router.get("")
def list_analyses(
    store: Annotated[AnalysisStore, Depends(get_analysis_store)],
    limit: Annotated[int | None, Query(ge=1)] = None,
    cursor: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> AnalysisList:
    page_size = store.settings.default_page_size if limit is None else limit
    if page_size > store.settings.max_page_size:
        raise ApiError(422, "page_size_limit", "Requested page size exceeds the configured maximum")
    return store.list(page_size, cursor)


@router.get("/{analysis_id}", responses={404: {"model": ErrorResponse}})
def get_analysis(analysis_id: AnalysisID, store: Annotated[AnalysisStore, Depends(get_analysis_store)]) -> AnalysisSummary:
    return store.summary(analysis_id)
