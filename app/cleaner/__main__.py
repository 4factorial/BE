import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_kst
from app.core.config import settings
from app.core.database import create_engine
from app.core.logging import configure_logging, get_logger
from app.repositories.conversation_repository import ConversationRepository
from app.services.cleanup_service import CleanupService

logger = get_logger("app.cleaner")


async def main() -> None:
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        async with AsyncSession(engine) as session:
            deleted = await CleanupService(
                session, ConversationRepository(session)
            ).delete_expired_conversations(now_kst())
    finally:
        await engine.dispose()
    logger.info("오래된 익명 대화방 %d개 삭제", deleted)


if __name__ == "__main__":
    configure_logging()
    asyncio.run(main())
