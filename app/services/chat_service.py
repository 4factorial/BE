import asyncio
import re
from collections.abc import Sequence
from datetime import datetime
from time import perf_counter

from app.core.clock import KST
from app.core.logging import get_logger, mask_personal_info
from app.models.crawl_notice import Board
from app.repositories.notice_repository import Notice, NoticeRepository
from app.schemas.chat import ChatResponse
from app.services.rag_client import RagClient

logger = get_logger(__name__)

FALLBACK_NOTICE_LIMIT = 5
NOT_FOUND_ANSWER = "질문과 관련된 공지를 찾지 못했습니다."
FALLBACK_INTRO = (
    "지금은 답변을 생성할 수 없어 관련 공지를 안내합니다. 자세한 내용은 원문을 확인하세요."
)

WORD_PATTERN = re.compile(r"[0-9A-Za-z가-힣]{2,}")
PARTICLE_PATTERN = re.compile(r"(?<=..)(?:에서|에는|으로|은|는|이|가|을|를|의|에|도|로|와|과)$")

# 대부분의 공지 제목이나 질문에 나와 관련 없는 공지까지 찾게 만드는 단어
COMMON_WORDS = frozenset(
    {
        "공지",
        "일반공지",
        "학사공지",
        "신청",
        "가능",
        "가능한",
        "모집",
        "안내",
        "기간",
        "현재",
        "알려줘",
    }
)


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
            logger.warning("AI 답변 실패, 공지 검색 결과로 대체", exc_info=True)
            rag_finished_at = perf_counter()
            answer, sources = await self._answer_from_notices(question, board)
        else:
            rag_finished_at = perf_counter()
            answer, sources = result.answer, await self._find_sources(result.notice_ids)
        finished_at = perf_counter()

        gen_time = _to_ms(finished_at - started_at)
        logger.info(
            "chat question=%r rag_ms=%d db_ms=%d total_ms=%d",
            mask_personal_info(question),
            _to_ms(rag_finished_at - started_at),
            _to_ms(finished_at - rag_finished_at),
            gen_time,
        )
        return ChatResponse(answer=answer, sources=sources, gen_time=gen_time)

    async def _find_sources(self, notice_ids: Sequence[int]) -> list[str]:
        if not notice_ids:
            return []
        urls = await self._notices.get_source_urls(notice_ids)
        return [urls[notice_id] for notice_id in dict.fromkeys(notice_ids) if notice_id in urls]

    async def _answer_from_notices(
        self, question: str, board: Board | None
    ) -> tuple[str, list[str]]:
        notices = await self._notices.search_by_title(
            extract_keywords(question), FALLBACK_NOTICE_LIMIT, board
        )
        if not notices:
            return NOT_FOUND_ANSWER, []
        lines = [f"- {notice.title} ({_format_period(notice)})" for notice in notices]
        return "\n".join([FALLBACK_INTRO, *lines]), [notice.source_url for notice in notices]


def extract_keywords(question: str) -> list[str]:
    words = (PARTICLE_PATTERN.sub("", word) for word in WORD_PATTERN.findall(question))
    return [word for word in dict.fromkeys(words) if word not in COMMON_WORDS]


def _format_period(notice: Notice) -> str:
    if notice.application_start_at is None and notice.application_end_at is None:
        return "신청 기간은 원문 확인"
    start = _format_moment(notice.application_start_at, notice.application_start_has_time)
    end = _format_moment(notice.application_end_at, notice.application_end_has_time)
    return f"신청 기간: {start} ~ {end}".replace("  ", " ").rstrip()


def _format_moment(value: datetime | None, has_time: bool) -> str:
    if value is None:
        return ""
    local = value.astimezone(KST)
    text = f"{local.year}년 {local.month}월 {local.day}일"
    return f"{text} {local:%H:%M}" if has_time else text


def _to_ms(seconds: float) -> int:
    return round(seconds * 1000)
