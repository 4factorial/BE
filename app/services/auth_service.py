import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import TooManyRequestsError, UnauthorizedError
from app.models.user import User
from app.repositories.user_repository import UserRepository

LOGIN_DURATION = timedelta(days=1)

password_hasher = PasswordHasher()
# 없는 계정도 같은 시간이 걸리게 해서 가입 여부를 알아낼 수 없게 한다.
DUMMY_HASH = password_hasher.hash(token_urlsafe())
# 해시 계산은 메모리와 CPU를 많이 쓴다. 로그인 요청이 몰려도 /api/chat이 느려지지 않게 제한한다.
hash_slots = asyncio.Semaphore(2)
# 비밀번호 확인을 기다리는 요청이 끝없이 쌓이지 않게, 처리 중인 로그인이 이만큼이면 거절한다.
MAX_PENDING_LOGINS = 10
login_slots = asyncio.Semaphore(MAX_PENDING_LOGINS)


@dataclass(frozen=True, slots=True)
class Login:
    user: User
    token: str


class AuthService:
    def __init__(self, session: AsyncSession, users: UserRepository) -> None:
        self._session = session
        self._users = users

    async def login(self, email: str, password: str, now: datetime) -> Login:
        if login_slots.locked():
            raise TooManyRequestsError
        async with login_slots:
            user = await self._users.get_by_email(email)
            # 비밀번호를 확인하는 동안 DB 연결을 붙잡지 않게 돌려준다.
            await self._session.commit()
            async with hash_slots:
                is_correct = await asyncio.to_thread(
                    _verify_password, user.password_hash if user else DUMMY_HASH, password
                )
        if user is None or not is_correct or user.email_verified_at is None:
            raise UnauthorizedError("이메일 또는 비밀번호가 올바르지 않습니다.")

        token = token_urlsafe(32)
        await self._users.delete_expired_sessions(user.id, now)
        await self._users.add_session(_hash_token(token), user.id, now + LOGIN_DURATION)
        await self._session.commit()
        return Login(user=user, token=token)

    async def get_user(self, token: str, now: datetime) -> User | None:
        return await self._users.get_by_session(_hash_token(token), now)

    async def logout(self, token: str) -> None:
        await self._users.delete_session(_hash_token(token))
        await self._session.commit()


def _verify_password(password_hash: str, password: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def _hash_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()
