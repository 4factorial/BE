from datetime import datetime
from uuid import UUID

from pydantic import StrictBool

from app.models.crawl_notice import Board
from app.schemas.chat import Question
from app.schemas.common import CamelModel


class QuestionRequest(CamelModel):
    question: Question
    board: Board | None = None


class BookmarkRequest(CamelModel):
    is_bookmarked: StrictBool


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
