from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.exceptions import AppError, ErrorCode
from app.core.logging import get_logger
from app.schemas.common import ErrorResponse, FieldErrorDetail

logger = get_logger(__name__)

HTTP_ERRORS = {
    400: (ErrorCode.MALFORMED_REQUEST, "요청 본문을 해석할 수 없습니다."),
    404: (ErrorCode.NOT_FOUND, "대상을 찾을 수 없습니다."),
    405: (ErrorCode.METHOD_NOT_ALLOWED, "허용되지 않는 메서드입니다."),
}

FIELD_ERRORS = {
    "missing": ("required", "필수 입력값입니다."),
    "string_type": ("invalid_type", "문자열이어야 합니다."),
    "bool_type": ("invalid_type", "true 또는 false여야 합니다."),
    "int_parsing": ("invalid_type", "정수여야 합니다."),
    "string_too_short": ("too_short", "{min_length}자 이상이어야 합니다."),
    "string_too_long": ("too_long", "{max_length}자 이하여야 합니다."),
    "greater_than_equal": ("out_of_range", "{ge} 이상이어야 합니다."),
    "less_than_equal": ("out_of_range", "{le} 이하여야 합니다."),
}
DEFAULT_FIELD_ERROR = ("invalid", "올바르지 않은 값입니다.")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
    app.add_exception_handler(Exception, handle_unexpected_error)


async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    if error.status_code >= 500:
        logger.error("%s %s", request.method, request.url.path, exc_info=error)
    return _error_response(error.status_code, error.code, error.message)


async def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    errors = error.errors()
    if any(item["type"] == "json_invalid" for item in errors):
        code, message = HTTP_ERRORS[400]
        return _error_response(400, code, message)
    return _error_response(
        422,
        ErrorCode.VALIDATION_FAILED,
        "입력값이 올바르지 않습니다.",
        [_to_field_error(item) for item in errors],
    )


async def handle_http_exception(request: Request, error: HTTPException) -> JSONResponse:
    code, message = HTTP_ERRORS.get(error.status_code, (ErrorCode.INTERNAL_ERROR, AppError.message))
    return _error_response(error.status_code, code, message, headers=error.headers)


async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    logger.error("%s %s", request.method, request.url.path, exc_info=error)
    return _error_response(500, AppError.code, AppError.message)


def _to_field_error(item: Mapping[str, Any]) -> FieldErrorDetail:
    code, detail = FIELD_ERRORS.get(item["type"], DEFAULT_FIELD_ERROR)
    return FieldErrorDetail(
        pointer="".join(f"/{part}" for part in item["loc"][1:]),
        code=code,
        detail=detail.format(**item.get("ctx", {})),
    )


def _error_response(
    status_code: int,
    code: ErrorCode,
    message: str,
    data: Sequence[FieldErrorDetail] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(code=code, message=message, data=data)
    return JSONResponse(body.model_dump(mode="json"), status_code, headers)
