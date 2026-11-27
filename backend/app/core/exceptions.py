"""Structured Error Handling and Exception Handlers."""

import logging
from typing import Any, Optional
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("unidrop.exceptions")


class _VerificationAccessFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # Uvicorn access records use (client, method, target, protocol, status).
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and _verification_path(str(args[2])):
            record.args = (*args[:2], "/verification/[redacted]", *args[3:])
        return True


def _verification_path(target: str) -> bool:
    path = target.split("?", 1)[0]
    return "/verification/" in path or "/hostel/deliveries/" in path


_verification_access_filter = _VerificationAccessFilter()


class UniDropAPIException(StarletteHTTPException):
    """Base API Exception for UniDrop."""

    def __init__(
        self,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        message: str = "An unexpected server error occurred",
        code: str = "INTERNAL_SERVER_ERROR",
        details: Optional[Any] = None,
    ):
        super().__init__(status_code=status_code, detail=message)
        self.code = code
        self.message = message
        self.details = details


def _validation_error_response() -> JSONResponse:
    # Validation errors can contain raw body bytes, field values, and validator context.
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "success": False,
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request payload validation failed",
                "details": None,
            },
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register structured JSON exception handlers with the FastAPI application."""
    logging.getLogger("uvicorn.access").addFilter(_verification_access_filter)

    @app.exception_handler(UniDropAPIException)
    async def unidrop_exception_handler(request: Request, exc: UniDropAPIException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                },
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        # FastAPI wraps JSON body decoding errors such as invalid UTF-8 in HTTP 400.
        if (
            exc.status_code == status.HTTP_400_BAD_REQUEST
            and exc.detail == "There was an error parsing the body"
            and isinstance(exc.__cause__, UnicodeDecodeError)
        ):
            return _validation_error_response()

        detail = exc.detail
        if _verification_path(request.url.path) and exc.status_code == 400 and exc.__cause__ is not None:
            detail = "Invalid pickup request."
        code = f"HTTP_{exc.status_code}"
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content={
                "success": False,
                "error": {
                    "code": code,
                    "message": str(detail),
                    "details": None,
                },
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return _validation_error_response()

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        if _verification_path(request.url.path):
            logger.error("Unhandled pickup request error.")
        else:
            logger.exception("Unhandled server exception encountered: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "success": False,
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected internal server error occurred",
                    "details": None,
                },
            },
        )
