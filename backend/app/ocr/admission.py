"""Keep OCR capacity reserved until native processing exits."""

import asyncio

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.core.config import settings

_shared = asyncio.Semaphore(settings.OCR_SHARED_CONCURRENCY) if settings.OCR_SHARED_CONCURRENCY else None
_limits = {"parcel": asyncio.Semaphore(4), "timetable": asyncio.Semaphore(2)}


async def run_ocr(kind, operation, *args):
    slots = _shared if _shared is not None else _limits[kind]
    if slots.locked():
        raise HTTPException(429, "OCR is busy. Try again later.", headers={"Retry-After": "2"})
    await slots.acquire()
    task = asyncio.create_task(run_in_threadpool(operation, *args))

    def release(finished):
        slots.release()
        if not finished.cancelled():
            finished.exception()

    task.add_done_callback(release)
    return await asyncio.shield(task)
