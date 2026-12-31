import asyncio
from collections.abc import Sequence
from datetime import datetime
from time import perf_counter

from app.core.clock import KST
from app.core.logging import get_logger, mask_personal_info
from app.models.crawl_notice import Board
from app.repositories.notice_repository import NoticeRepository
from app.schemas.chat import ChatResponse
from app.services.rag_client import RagClient, RagResult

logger = get_logger(__name__)

AI_UNAVAILABLE_ANSWER = "지금은 답변을 드릴 수 없습니다. 잠시 후 다시 시도해 주세요."


class ChatService:
    def __init__(
        self, notices: NoticeRepository, rag_client: RagClient, rag_timeout_seconds: float
    ) -> None:
        self._notices = notices
        self._rag_client = rag_client
        self._rag_timeout_seconds = rag_timeout_seconds

    async def answer(
        self, question: str, now: datetime, board: Board | None = None
    ) -> ChatResponse:
        started_at = perf_counter()
        try:
            async with asyncio.timeout(self._rag_timeout_seconds):
                result = await self._rag_client.answer(question, now.astimezone(KST).date(), board)
        except Exception:
            # 심사용 API는 AI가 실패해도 정해진 형식으로 응답해야 한다.
            logger.warning("AI 답변 실패, 안내 문구로 응답", exc_info=True)
            result = RagResult(answer=AI_UNAVAILABLE_ANSWER, notice_ids=[])
        rag_finished_at = perf_counter()
        sources = await self._find_sources(result.notice_ids)
        finished_at = perf_counter()

        gen_time = _to_ms(finished_at - started_at)
        logger.info(
            "chat question=%r rag_ms=%d db_ms=%d total_ms=%d",
            mask_personal_info(question),
            _to_ms(rag_finished_at - started_at),
            _to_ms(finished_at - rag_finished_at),
            gen_time,
        )
        return ChatResponse(answer=result.answer, sources=sources, gen_time=gen_time)

    async def _find_sources(self, notice_ids: Sequence[int]) -> list[str]:
        if not notice_ids:
            return []
        urls = await self._notices.get_source_urls(notice_ids)
        return [urls[notice_id] for notice_id in dict.fromkeys(notice_ids) if notice_id in urls]


def _to_ms(seconds: float) -> int:
    return round(seconds * 1000)
