"""Keep request-owned storage and capacity alive until blocking work finishes."""

import asyncio
from collections.abc import Callable
from typing import TypeVar

from anyio import CancelScope
from starlette.concurrency import run_in_threadpool

from logintel.api.errors import ApiError

T = TypeVar("T")


async def _wait_for_worker(work: asyncio.Future[T]) -> T:
    with CancelScope(shield=True):
        try:
            return await asyncio.shield(work)
        except asyncio.CancelledError:
            # A direct Task.cancel() bypasses AnyIO cancellation shielding.
            settled = asyncio.gather(work, return_exceptions=True)
            while not settled.done():
                try:
                    await asyncio.shield(settled)
                except asyncio.CancelledError:
                    continue
            raise


class StorageWorkers:
    def __init__(self) -> None:
        self._active: set[asyncio.Task] = set()
        self._closing = False

    async def run(self, operation: Callable[..., T], *args) -> T:
        if self._closing:
            raise ApiError(503, "analysis_unavailable", "Analysis storage is shutting down")
        worker = asyncio.create_task(run_in_threadpool(operation, *args))
        self._active.add(worker)
        try:
            return await _wait_for_worker(worker)
        finally:
            self._active.discard(worker)

    async def close(self) -> None:
        self._closing = True
        if self._active:
            await _wait_for_worker(asyncio.gather(*self._active, return_exceptions=True))
