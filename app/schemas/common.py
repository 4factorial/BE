from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.core.exceptions import ErrorCode


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class BaseResponse[T](CamelModel):
    code: str = "SUCCESS"
    message: str = "요청에 성공했습니다."
    data: T


class Page[T](CamelModel):
    content: list[T]
    page: int
    size: int
    total_elements: int
    total_pages: int


class CursorPage[T](CamelModel):
    content: list[T]
    next_cursor: str | None


class FieldErrorDetail(CamelModel):
    pointer: str
    code: str
    detail: str


class ErrorResponse(CamelModel):
    code: ErrorCode
    message: str
    data: list[FieldErrorDetail] | None = None
