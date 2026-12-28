import asyncpg
from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError, ProgrammingError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

CONNECT_TIMEOUT_SECONDS = 3
QUERY_TIMEOUT_SECONDS = 5

# 연결 단계의 asyncpg·OS 예외는 SQLAlchemy 예외로 감싸지지 않고 그대로 올라온다.
DATABASE_UNAVAILABLE_ERRORS = (
    OperationalError,
    InterfaceError,
    PoolTimeoutError,
    asyncpg.PostgresError,
    asyncpg.InterfaceError,
    OSError,
)

UNDEFINED_TABLE = "42P01"


def is_table_missing(error: ProgrammingError) -> bool:
    return getattr(error.orig, "sqlstate", None) == UNDEFINED_TABLE


def create_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(
        database_url,
        # 검색어에 든 전화번호·학번이 쿼리 오류 로그에 남지 않게 한다.
        hide_parameters=True,
        pool_pre_ping=True,
        pool_timeout=CONNECT_TIMEOUT_SECONDS,
        connect_args={
            "timeout": CONNECT_TIMEOUT_SECONDS,
            "command_timeout": QUERY_TIMEOUT_SECONDS,
        },
    )


async def ping(session: AsyncSession) -> None:
    await session.execute(text("SELECT 1"))
