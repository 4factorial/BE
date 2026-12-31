from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    BeforeValidator,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.models.crawl_notice import Board
from app.schemas.chat import Question
from app.schemas.common import CamelModel

TITLE_MAX_LENGTH = 50


def _collapse_whitespace(title: object) -> object:
    return " ".join(title.split()) if isinstance(title, str) else title


Title = Annotated[
    str,
    # PostgreSQL은 NUL 문자를 저장하지 못한다.
    StringConstraints(min_length=1, max_length=TITLE_MAX_LENGTH, pattern=r"^[^\x00]*$"),
    BeforeValidator(_collapse_whitespace),
]


class QuestionRequest(CamelModel):
    question: Question
    board: Board | None = None


class ConversationUpdateRequest(CamelModel):
    title: Title | None = None
    is_bookmarked: StrictBool | None = None

    # None은 "바꾸지 않음"이라는 뜻이라, 직접 보낸 null은 조용히 무시하지 않고 거절한다.
    @field_validator("title", "is_bookmarked")
    @classmethod
    def _reject_null[T](cls, value: T | None) -> T:
        if value is None:
            raise ValueError("null은 보낼 수 없습니다.")
        return value

    @model_validator(mode="after")
    def _require_any_field(self) -> Self:
        if not self.model_fields_set:
            raise PydanticCustomError("missing", "바꿀 값이 없습니다.")
        return self


class ConversationSummary(CamelModel):
    id: UUID
    title: str
    is_bookmarked: bool
    created_at: datetime
    updated_at: datetime


class ChatTurnResponse(CamelModel):
    id: int
    question: str
    answer: str
    sources: list[str]
    gen_time: int
    created_at: datetime


class StartedConversation(ConversationSummary):
    turn: ChatTurnResponse
