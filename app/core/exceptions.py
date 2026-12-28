from enum import StrEnum


class ErrorCode(StrEnum):
    MALFORMED_REQUEST = "COMMON_MALFORMED_REQUEST"
    NOT_FOUND = "COMMON_NOT_FOUND"
    METHOD_NOT_ALLOWED = "COMMON_METHOD_NOT_ALLOWED"
    VALIDATION_FAILED = "COMMON_VALIDATION_FAILED"
    INTERNAL_ERROR = "COMMON_INTERNAL_ERROR"
    SERVICE_UNAVAILABLE = "COMMON_SERVICE_UNAVAILABLE"


class AppError(Exception):
    status_code = 500
    code = ErrorCode.INTERNAL_ERROR
    message = "서버 오류가 발생했습니다."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.message
        super().__init__(self.message)


class NotFoundError(AppError):
    status_code = 404
    code = ErrorCode.NOT_FOUND
    message = "대상을 찾을 수 없습니다."


class ServiceUnavailableError(AppError):
    status_code = 503
    code = ErrorCode.SERVICE_UNAVAILABLE
    message = "지금은 서비스를 이용할 수 없습니다. 잠시 후 다시 시도해 주세요."
