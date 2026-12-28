import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import create_engine
from app.core.logging import configure_logging, get_logger
from app.repositories.notice_repository import NoticeRepository
from app.services.analysis_service import AnalysisService

logger = get_logger("app.analyzer")


async def main() -> None:
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        async with AsyncSession(engine) as session:
            registered = await AnalysisService(
                session, NoticeRepository(session)
            ).register_new_notices()
    finally:
        await engine.dispose()
    logger.info("새 공지 %d건 등록", registered)
    # TODO: 공지를 조각으로 자르는 방식(크기, 겹침, review_required 처리) 논의 후 반영할 것.
    # 정해지면 여기서 공지를 자르고 RagClient.embed()로 조각마다 임베딩을 만들어 저장한다.
    logger.warning("AI 분석이 아직 구현되지 않아 신청 기간·대상·신청 방법은 비어 있습니다.")


if __name__ == "__main__":
    configure_logging()
    asyncio.run(main())
