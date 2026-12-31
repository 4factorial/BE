import asyncio

from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import is_table_missing
from app.core.logging import get_logger
from app.repositories.notice_repository import NoticeRepository

logger = get_logger(__name__)

REGISTRATION_INTERVAL_SECONDS = 600


class NoticeRegistrationService:
    def __init__(self, session: AsyncSession, notices: NoticeRepository) -> None:
        self._session = session
        self._notices = notices

    async def register_new_notices(self) -> int:
        async with self._session.begin():
            return await self._notices.register_new()


async def register_notices_periodically(session_factory: async_sessionmaker[AsyncSession]) -> None:
    while True:
        try:
            async with session_factory() as session:
                registered = await NoticeRegistrationService(
                    session, NoticeRepository(session)
                ).register_new_notices()
            if registered:
                logger.info("새 공지 %d건 등록", registered)
        except Exception as error:
            # crawl 테이블은 크롤러가 처음 실행될 때 생기므로, 그 전에는 오류로 보지 않는다.
            if isinstance(error, ProgrammingError) and is_table_missing(error):
                logger.info("공지 테이블이 아직 없어 등록을 건너뜀")
            else:
                logger.warning("공지 등록 실패, 다음 주기에 다시 시도", exc_info=True)
        await asyncio.sleep(REGISTRATION_INTERVAL_SECONDS)
