from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import LoginSession, User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_email(self, email: str) -> User | None:
        return await self._session.scalar(select(User).where(User.email == email))

    async def get_by_session(self, token_hash: str, now: datetime) -> User | None:
        statement = (
            select(User)
            .join(LoginSession, LoginSession.user_id == User.id)
            .where(LoginSession.token_hash == token_hash, LoginSession.expires_at > now)
        )
        return await self._session.scalar(statement)

    async def add_session(self, token_hash: str, user_id: int, expires_at: datetime) -> None:
        self._session.add(
            LoginSession(token_hash=token_hash, user_id=user_id, expires_at=expires_at)
        )
        await self._session.flush()

    async def delete_session(self, token_hash: str) -> None:
        await self._session.execute(
            delete(LoginSession).where(LoginSession.token_hash == token_hash)
        )

    async def delete_expired_sessions(self, user_id: int, now: datetime) -> None:
        await self._session.execute(
            delete(LoginSession).where(
                LoginSession.user_id == user_id, LoginSession.expires_at <= now
            )
        )
