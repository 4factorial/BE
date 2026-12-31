from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api import admin, auth, chat, conversations, health, notices
from app.api.exception_handlers import register_exception_handlers
from app.core.config import settings
from app.core.database import create_engine
from app.core.logging import configure_logging
from app.schemas.common import ErrorResponse
from app.services.rag_client import RagClient


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        async with httpx.AsyncClient(timeout=settings.rag_timeout_seconds) as http_client:
            app.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
            app.state.rag_client = RagClient(http_client, settings)
            yield
    finally:
        await engine.dispose()


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="KAU 공지 챗봇",
        lifespan=lifespan,
        responses={422: {"model": ErrorResponse}},
        # 심사 요청에 Content-Type 헤더가 없어도 JSON 본문으로 읽는다.
        strict_content_type=False,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    register_exception_handlers(app)
    app.include_router(chat.router)
    app.include_router(conversations.router)
    app.include_router(notices.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(health.router)
    return app


app = create_app()
