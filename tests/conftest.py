import os

import pytest

os.environ.update(
    # 연결할 수 없는 주소를 써서 테스트가 실제 DB에 닿지 않게 한다.
    DATABASE_URL="postgresql://test:test@127.0.0.1:1/test",
    RAG_TIMEOUT_SECONDS="0.2",
    ALLOWED_ORIGINS="http://localhost:3000",
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
