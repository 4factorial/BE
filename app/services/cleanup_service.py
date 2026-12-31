from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.conversation_repository import ConversationRepository

ANONYMOUS_RETENTION = timedelta(days=3)


class CleanupService:
    def __init__(self, session: AsyncSession, conversations: ConversationRepository) -> None:
        self._session = session
        self._conversations = conversations

    async def delete_expired_conversations(self, now: datetime) -> int:
        deleted = await self._conversations.delete_anonymous_before(now - ANONYMOUS_RETENTION)
        await self._session.commit()
        return deleted
