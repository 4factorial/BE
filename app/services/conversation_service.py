from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import KST
from app.core.exceptions import NotFoundError
from app.models.conversation import ChatTurn, Conversation
from app.models.crawl_notice import Board
from app.repositories.conversation_repository import (
    ConversationCursor,
    ConversationRepository,
    Owner,
)
from app.schemas.chat import ChatResponse
from app.schemas.common import CursorPage, Page
from app.schemas.conversation import (
    TITLE_MAX_LENGTH,
    ChatTurnResponse,
    ConversationSummary,
    StartedConversation,
)
from app.services.chat_service import ChatService


class ConversationService:
    def __init__(
        self,
        session: AsyncSession,
        conversations: ConversationRepository,
        chat_service: ChatService,
    ) -> None:
        self._session = session
        self._conversations = conversations
        self._chat_service = chat_service

    async def start(
        self, owner: Owner, question: str, now: datetime, board: Board | None = None
    ) -> StartedConversation:
        reply = await self._chat_service.answer(question, now, board)
        conversation = await self._conversations.create(owner, make_title(question))
        turn = await self._save_turn(conversation.id, question, reply)
        return StartedConversation(**_to_summary(conversation).model_dump(), turn=turn)

    async def ask(
        self,
        owner: Owner,
        conversation_id: UUID,
        question: str,
        now: datetime,
        board: Board | None = None,
    ) -> ChatTurnResponse:
        await self._ensure_exists(owner, conversation_id)
        # AI 답변을 기다리는 동안 DB 연결을 붙잡지 않게 돌려준다.
        await self._session.commit()
        reply = await self._chat_service.answer(question, now, board)
        return await self._save_turn(conversation_id, question, reply)

    async def list_conversations(
        self, owner: Owner, cursor: str | None, size: int
    ) -> CursorPage[ConversationSummary]:
        after = decode_cursor(cursor) if cursor is not None else None
        # 다음 목록이 있는지 알기 위해 하나 더 조회한다.
        found = await self._conversations.list_after(owner, after, size + 1)
        conversations = found[:size]
        return CursorPage[ConversationSummary](
            content=[_to_summary(conversation) for conversation in conversations],
            next_cursor=encode_cursor(conversations[-1]) if len(found) > size else None,
        )

    async def find_conversations(
        self,
        owner: Owner,
        page: int,
        size: int,
        keyword: str | None = None,
        bookmarked_only: bool = False,
    ) -> Page[ConversationSummary]:
        total = await self._conversations.count(owner, keyword, bookmarked_only)
        offset = page * size
        conversations = (
            await self._conversations.list_recent(owner, offset, size, keyword, bookmarked_only)
            if offset < total
            else []
        )
        return Page[ConversationSummary](
            content=[_to_summary(conversation) for conversation in conversations],
            page=page,
            size=size,
            total_elements=total,
            total_pages=-(-total // size),
        )

    async def list_turns(
        self, owner: Owner, conversation_id: UUID, page: int, size: int
    ) -> Page[ChatTurnResponse]:
        await self._ensure_exists(owner, conversation_id)
        total = await self._conversations.count_turns(conversation_id)
        offset = page * size
        turns = (
            await self._conversations.list_turns(conversation_id, offset, size)
            if offset < total
            else []
        )
        return Page[ChatTurnResponse](
            content=[_to_turn(turn) for turn in turns],
            page=page,
            size=size,
            total_elements=total,
            total_pages=-(-total // size),
        )

    async def update(
        self,
        owner: Owner,
        conversation_id: UUID,
        title: str | None = None,
        is_bookmarked: bool | None = None,
    ) -> ConversationSummary:
        conversation = await self._conversations.update(
            owner, conversation_id, title, is_bookmarked
        )
        if conversation is None:
            raise _conversation_not_found()
        await self._session.commit()
        return _to_summary(conversation)

    async def delete(self, owner: Owner, conversation_id: UUID) -> None:
        if not await self._conversations.delete(owner, conversation_id):
            raise _conversation_not_found()
        await self._session.commit()

    async def _ensure_exists(self, owner: Owner, conversation_id: UUID) -> None:
        if not await self._conversations.exists(owner, conversation_id):
            raise _conversation_not_found()

    async def _save_turn(
        self, conversation_id: UUID, question: str, reply: ChatResponse
    ) -> ChatTurnResponse:
        # PostgreSQL은 NUL 문자를 저장하지 못한다.
        answer = reply.answer.replace("\x00", "")
        turn = await self._conversations.add_turn(
            conversation_id, question, answer, reply.sources, reply.gen_time
        )
        if turn is None:
            raise _conversation_not_found()
        await self._session.commit()
        return _to_turn(turn)


def make_title(question: str) -> str:
    title = " ".join(question.split())
    if len(title) <= TITLE_MAX_LENGTH:
        return title
    return f"{title[: TITLE_MAX_LENGTH - 1].rstrip()}…"


def encode_cursor(conversation: Conversation) -> str:
    position = f"{conversation.updated_at.isoformat()}|{conversation.id}"
    return urlsafe_b64encode(position.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> ConversationCursor:
    try:
        position = urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        updated_at, conversation_id = position.split("|")
        return ConversationCursor(
            datetime.fromisoformat(updated_at).astimezone(UTC), UUID(conversation_id)
        )
    except (ValueError, OverflowError) as error:
        raise ValueError("커서가 올바르지 않습니다.") from error


def _conversation_not_found() -> NotFoundError:
    return NotFoundError("대화방을 찾을 수 없습니다.")


def _to_summary(conversation: Conversation) -> ConversationSummary:
    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        is_bookmarked=conversation.is_bookmarked,
        created_at=conversation.created_at.astimezone(KST),
        updated_at=conversation.updated_at.astimezone(KST),
    )


def _to_turn(turn: ChatTurn) -> ChatTurnResponse:
    return ChatTurnResponse(
        id=turn.id,
        question=turn.question,
        answer=turn.answer,
        sources=turn.sources,
        gen_time=turn.gen_time,
        created_at=turn.created_at.astimezone(KST),
    )
