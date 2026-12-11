"""Expose completed analysis sessions and bounded raw-log previews."""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import PositiveInt

from logintel.api import investigation
from logintel.api.analysis_routes import get_analysis_store
from logintel.api.analysis_schemas import AnalysisID
from logintel.api.analysis_store import AnalysisStore
from logintel.api.errors import ApiError
from logintel.api.evidence import EvidenceIndex
from logintel.api.investigation_schemas import (
    BlockID,
    Cursor,
    EvidencePage,
    EvidenceQuery,
    SessionDetail,
    SessionPage,
    SessionQuery,
)
from logintel.api.routes import get_model_service
from logintel.api.schemas import ErrorResponse
from logintel.api.service import ModelService

logger = logging.getLogger("uvicorn.error.logintel")
router = APIRouter(prefix="/analyses/{analysis_id}", tags=["investigation"],
                   responses={code: {"model": ErrorResponse} for code in (404, 409, 422, 500, 503)})


def _page_size(store: AnalysisStore, limit: int | None) -> int:
    if limit is None:
        return store.settings.default_page_size
    if limit > store.settings.max_page_size:
        raise ApiError(422, "page_size_limit", "Requested page size exceeds the configured maximum")
    return limit


@contextmanager
def _open_index(store: AnalysisStore, analysis_id: str) -> Iterator[EvidenceIndex]:
    try:
        with store.open_evidence_index(analysis_id) as index:
            yield index
    except (ValueError, OSError, sqlite3.DatabaseError) as error:
        logger.warning("Could not read investigation contents for analysis %s", analysis_id, exc_info=error)
        raise ApiError(500, "evidence_unavailable", "The analysis evidence is unavailable or inconsistent") from error


@router.get("/sessions")
def session_list(analysis_id: AnalysisID, query: Annotated[SessionQuery, Query()],
                 store: Annotated[AnalysisStore, Depends(get_analysis_store)]) -> SessionPage:
    with _open_index(store, analysis_id) as index:
        return investigation.sessions(index, query, _page_size(store, query.limit))


@router.get("/sessions/{session_id}")
def session_detail(
    analysis_id: AnalysisID, session_id: BlockID, store: Annotated[AnalysisStore, Depends(get_analysis_store)],
    service: Annotated[ModelService, Depends(get_model_service)],
    template_limit: Annotated[PositiveInt | None, Query()] = None,
    template_cursor: Annotated[Cursor | None, Query()] = None,
) -> SessionDetail:
    with _open_index(store, analysis_id) as index:
        return investigation.session_detail(
            index, session_id, service, template_limit=_page_size(store, template_limit), template_cursor=template_cursor,
        )


@router.get("/logs")
def log_list(analysis_id: AnalysisID, query: Annotated[EvidenceQuery, Query()],
             store: Annotated[AnalysisStore, Depends(get_analysis_store)]) -> EvidencePage:
    with _open_index(store, analysis_id) as index:
        return investigation.logs(index, query, _page_size(store, query.limit),
                                  store.settings.max_evidence_preview_bytes, store.settings.max_evidence_page_bytes)
