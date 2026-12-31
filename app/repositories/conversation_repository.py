from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import ChatTurn, Conversation


@dataclass(frozen=True, slots=True, kw_only=True)
class Owner:
    # 한 브라우저의 여러 탭이 동시에 접속하면 방문자 ID가 둘 이상일 수 있다.
    visitor_ids: tuple[UUID, ...] = ()
    user_id: int | None = None

    def __post_init__(self) -> None:
        if bool(self.visitor_ids) == (self.user_id is not None):
            raise ValueError("대화의 주인은 방문자와 사용자 중 하나여야 합니다.")


@dataclass(frozen=True, slots=True)
class ConversationCursor:
    updated_at: datetime
    id: UUID


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, owner: Owner, title: str) -> Conversation:
        visitor_id = owner.visitor_ids[0] if owner.visitor_ids else None
        conversation = Conversation(visitor_id=visitor_id, user_id=owner.user_id, title=title)
        self._session.add(conversation)
        await self._session.flush()
        return conversation

    async def exists(self, owner: Owner, conversation_id: UUID) -> bool:
        statement = select(Conversation.id).where(
            Conversation.id == conversation_id, _is_owned_by(owner)
        )
        return await self._session.scalar(statement) is not None

    async def update(
        self,
        owner: Owner,
        conversation_id: UUID,
        title: str | None = None,
        is_bookmarked: bool | None = None,
    ) -> Conversation | None:
        changes = {"title": title, "is_bookmarked": is_bookmarked}
        statement = (
            update(Conversation)
            .where(Conversation.id == conversation_id, _is_owned_by(owner))
            .values({name: value for name, value in changes.items() if value is not None})
            .returning(Conversation)
        )
        return await self._session.scalar(statement)

    async def delete(self, owner: Owner, conversation_id: UUID) -> bool:
        statement = (
            delete(Conversation)
            .where(Conversation.id == conversation_id, _is_owned_by(owner))
            .returning(Conversation.id)
        )
        return await self._session.scalar(statement) is not None

    async def delete_anonymous_before(self, cutoff: datetime) -> int:
        statement = (
            delete(Conversation)
            .where(Conversation.visitor_id.is_not(None), Conversation.updated_at < cutoff)
            .returning(Conversation.id)
        )
        return len((await self._session.scalars(statement)).all())

    async def count(
        self, owner: Owner, keyword: str | None = None, bookmarked_only: bool = False
    ) -> int:
        statement = (
            select(func.count())
            .select_from(Conversation)
            .where(*_filters(owner, keyword, bookmarked_only))
        )
        return await self._session.scalar(statement) or 0

    async def list_after(
        self, owner: Owner, cursor: ConversationCursor | None, limit: int
    ) -> Sequence[Conversation]:
        statement = (
            select(Conversation)
            .where(_is_owned_by(owner))
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(limit)
        )
        if cursor is not None:
            position = tuple_(Conversation.updated_at, Conversation.id)
            statement = statement.where(position < (cursor.updated_at, cursor.id))
        return (await self._session.scalars(statement)).all()

    async def list_recent(
        self,
        owner: Owner,
        offset: int,
        limit: int,
        keyword: str | None = None,
        bookmarked_only: bool = False,
    ) -> Sequence[Conversation]:
        statement = (
            select(Conversation)
            .where(*_filters(owner, keyword, bookmarked_only))
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.scalars(statement)).all()

    async def add_turn(
        self,
        conversation_id: UUID,
        question: str,
        answer: str,
        sources: list[str],
        gen_time: int,
    ) -> ChatTurn | None:
        # 답변을 만드는 동안 지워졌을 수 있다. 먼저 갱신해 저장이 끝날 때까지 삭제를 막는다.
        touched = await self._session.scalar(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(updated_at=func.now())
            .returning(Conversation.id)
            .execution_options(synchronize_session=False)
        )
        if touched is None:
            return None
        turn = ChatTurn(
            conversation_id=conversation_id,
            question=question,
            answer=answer,
            sources=sources,
            gen_time=gen_time,
        )
        self._session.add(turn)
        await self._session.flush()
        return turn

    async def count_turns(self, conversation_id: UUID) -> int:
        statement = (
            select(func.count())
            .select_from(ChatTurn)
            .where(ChatTurn.conversation_id == conversation_id)
        )
        return await self._session.scalar(statement) or 0

    async def list_turns(
        self, conversation_id: UUID, offset: int, limit: int
    ) -> Sequence[ChatTurn]:
        statement = (
            select(ChatTurn)
            .where(ChatTurn.conversation_id == conversation_id)
            .order_by(ChatTurn.id)
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.scalars(statement)).all()


def _is_owned_by(owner: Owner) -> ColumnElement[bool]:
    if owner.user_id is not None:
        return Conversation.user_id == owner.user_id
    return Conversation.visitor_id.in_(owner.visitor_ids)


def _filters(owner: Owner, keyword: str | None, bookmarked_only: bool) -> list[ColumnElement[bool]]:
    filters = [_is_owned_by(owner)]
    if bookmarked_only:
        filters.append(Conversation.is_bookmarked)
    if keyword is not None:
        has_matching_turn = (
            select(ChatTurn.id)
            .where(
                ChatTurn.conversation_id == Conversation.id,
                or_(
                    ChatTurn.question.icontains(keyword, autoescape=True),
                    ChatTurn.answer.icontains(keyword, autoescape=True),
                ),
            )
            .exists()
        )
        filters.append(
            or_(Conversation.title.icontains(keyword, autoescape=True), has_matching_turn)
        )
    return filters
