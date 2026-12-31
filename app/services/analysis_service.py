from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.notice_repository import NoticeRepository


class AnalysisService:
    def __init__(self, session: AsyncSession, notices: NoticeRepository) -> None:
        self._session = session
        self._notices = notices

    async def register_new_notices(self) -> int:
        async with self._session.begin():
            return await self._notices.register_new()
