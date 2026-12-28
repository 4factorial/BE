from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_kst
from app.core.config import settings
from app.core.database import DATABASE_UNAVAILABLE_ERRORS, is_table_missing
from app.core.exceptions import ServiceUnavailableError
from app.repositories.notice_repository import NoticeRepository
from app.services.chat_service import ChatService
from app.services.notice_service import NoticeService
from app.services.rag_client import RagClient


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


def get_rag_client(request: Request) -> RagClient:
    return request.app.state.rag_client


NoticeRepositoryDep = Annotated[NoticeRepository, Depends(get_notice_repository)]


def get_chat_service(
    notices: NoticeRepositoryDep, rag_client: Annotated[RagClient, Depends(get_rag_client)]
) -> ChatService:
    return ChatService(notices, rag_client, settings.rag_timeout_seconds)


def get_notice_service(notices: NoticeRepositoryDep) -> NoticeService:
    return NoticeService(notices)


ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]
NoticeServiceDep = Annotated[NoticeService, Depends(get_notice_service)]
NowDep = Annotated[datetime, Depends(now_kst)]
