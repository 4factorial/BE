from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from secrets import token_hex
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Cookie, Depends, Request, Response
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_kst
from app.core.config import settings
from app.core.database import DATABASE_UNAVAILABLE_ERRORS, is_table_missing
from app.core.exceptions import ForbiddenError, ServiceUnavailableError, UnauthorizedError
from app.models.user import User, UserRole
from app.repositories.conversation_repository import ConversationRepository, Owner
from app.repositories.notice_repository import NoticeRepository
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.cleanup_service import CleanupService
from app.services.conversation_service import ConversationService
from app.services.notice_service import NoticeService
from app.services.rag_client import RagClient

SESSION_COOKIE = "session_token"
VISITOR_COOKIE = "visitor_id"


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    try:
        async with request.app.state.session_factory() as session:
            yield session
    except DATABASE_UNAVAILABLE_ERRORS as error:
        raise ServiceUnavailableError from error
    except ProgrammingError as error:
        # crawl 테이블은 크롤러가 처음 실행될 때 생기므로, 그 전에는 준비되지 않은 상태로 본다.
        if is_table_missing(error):
            raise ServiceUnavailableError from error
        raise


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_notice_repository(session: SessionDep) -> NoticeRepository:
    return NoticeRepository(session)


def get_conversation_repository(session: SessionDep) -> ConversationRepository:
    return ConversationRepository(session)


def get_user_repository(session: SessionDep) -> UserRepository:
    return UserRepository(session)


def get_rag_client(request: Request) -> RagClient:
    return request.app.state.rag_client


NoticeRepositoryDep = Annotated[NoticeRepository, Depends(get_notice_repository)]
ConversationRepositoryDep = Annotated[ConversationRepository, Depends(get_conversation_repository)]
NowDep = Annotated[datetime, Depends(now_kst)]


def get_chat_service(
    notices: NoticeRepositoryDep, rag_client: Annotated[RagClient, Depends(get_rag_client)]
) -> ChatService:
    return ChatService(notices, rag_client, settings.rag_timeout_seconds)


def get_notice_service(notices: NoticeRepositoryDep) -> NoticeService:
    return NoticeService(notices)


ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]


def get_conversation_service(
    session: SessionDep,
    conversations: ConversationRepositoryDep,
    chat_service: ChatServiceDep,
) -> ConversationService:
    return ConversationService(session, conversations, chat_service)


def get_cleanup_service(
    session: SessionDep, conversations: ConversationRepositoryDep
) -> CleanupService:
    return CleanupService(session, conversations)


def get_auth_service(
    session: SessionDep, users: Annotated[UserRepository, Depends(get_user_repository)]
) -> AuthService:
    return AuthService(session, users)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
SessionTokenDep = Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)]


async def get_current_user(
    service: AuthServiceDep, now: NowDep, token: SessionTokenDep = None
) -> User:
    user = await service.get_user(token, now) if token else None
    if user is None:
        raise UnauthorizedError
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUserDep) -> User:
    if user.role != UserRole.ADMIN:
        raise ForbiddenError
    return user


# 학생 로그인을 붙일 때는 여기서 로그인 세션을 먼저 확인해 Owner(user_id=...)를 돌려준다.
def get_owner(request: Request, response: Response) -> Owner:
    # 방문자마다 다른 응답이 프록시에 캐시되지 않게 한다.
    response.headers["Cache-Control"] = "no-store"
    visitor_ids = _parse_visitor_ids(request.cookies)
    if not visitor_ids:
        visitor_ids = (uuid4(),)
        # 여러 탭이 동시에 발급받아도 서로 덮어쓰지 않게 이름을 매번 다르게 한다.
        # 만료 시각을 주지 않아 브라우저를 닫으면 사라진다.
        response.set_cookie(
            f"{VISITOR_COOKIE}_{token_hex(4)}",
            str(visitor_ids[0]),
            path="/api",
            secure=True,
            httponly=True,
            samesite="lax",
        )
    return Owner(visitor_ids=visitor_ids)


def _parse_visitor_ids(cookies: Mapping[str, str]) -> tuple[UUID, ...]:
    parsed = (
        _parse_visitor_id(value)
        for name, value in cookies.items()
        if name.startswith(VISITOR_COOKIE)
    )
    return tuple(visitor_id for visitor_id in parsed if visitor_id is not None)


def _parse_visitor_id(value: str) -> UUID | None:
    try:
        visitor_id = UUID(value)
    except ValueError:
        return None
    return visitor_id if visitor_id.version == 4 else None


ConversationServiceDep = Annotated[ConversationService, Depends(get_conversation_service)]
OwnerDep = Annotated[Owner, Depends(get_owner)]
NoticeServiceDep = Annotated[NoticeService, Depends(get_notice_service)]
CleanupServiceDep = Annotated[CleanupService, Depends(get_cleanup_service)]
AdminDep = Annotated[User, Depends(require_admin)]
