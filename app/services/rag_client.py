from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

import httpx

from app.core.config import Settings
from app.models.crawl_notice import Board

EMBEDDING_DIMENSIONS = 1024


@dataclass(frozen=True, slots=True)
class RagResult:
    answer: str
    notice_ids: list[int]


@dataclass(frozen=True, slots=True)
class NoticeText:
    title: str
    body: str
    posted_date: date
    attachment_text: str | None = None


@dataclass(frozen=True, slots=True)
class NoticeAnalysis:
    category: str | None
    application_start_at: datetime | None
    application_start_has_time: bool
    application_end_at: datetime | None
    application_end_has_time: bool
    target: str | None
    application_method: str | None


class RagClient:
    def __init__(self, http_client: httpx.AsyncClient, settings: Settings) -> None:
        self._http_client = http_client
        self._settings = settings

    async def answer(self, question: str, today: date, board: Board | None = None) -> RagResult:
        api_key = self._settings.ai_api_key
        base_url = self._settings.ai_base_url
        if api_key is None or base_url is None:
            raise RuntimeError("AI_API_KEY, AI_BASE_URL이 필요합니다.")

        payload = {"question": question, "today": today.isoformat()}
        # AI 서버는 모르는 필드를 거부하므로 범위를 골랐을 때만 보낸다.
        if board is not None:
            payload["board"] = board.value
        response = await self._http_client.post(
            f"{base_url.rstrip('/')}/answer",
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            json=payload,
        )
        response.raise_for_status()
        return _to_rag_result(response.json())

    async def analyze(self, notice: NoticeText) -> NoticeAnalysis:
        raise NotImplementedError("공지 분석 AI 연동이 아직 구현되지 않았습니다.")

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        api_key = self._settings.embedding_api_key
        base_url = self._settings.embedding_base_url
        model = self._settings.embedding_model
        if api_key is None or base_url is None or model is None:
            raise RuntimeError(
                "EMBEDDING_API_KEY, EMBEDDING_BASE_URL, EMBEDDING_MODEL이 필요합니다."
            )

        response = await self._http_client.post(
            f"{base_url.rstrip('/')}/embeddings",
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            json={"model": model, "input": list(texts)},
        )
        response.raise_for_status()

        items = sorted(response.json()["data"], key=lambda item: item["index"])
        if [item["index"] for item in items] != list(range(len(texts))):
            raise ValueError("임베딩 응답의 개수나 순서가 요청과 다릅니다.")
        embeddings = [item["embedding"] for item in items]
        if any(len(embedding) != EMBEDDING_DIMENSIONS for embedding in embeddings):
            raise ValueError(f"임베딩은 {EMBEDDING_DIMENSIONS}차원이어야 합니다.")
        return embeddings


def _to_rag_result(body: object) -> RagResult:
    match body:
        case {"answer": str(answer), "notice_ids": list(notice_ids)} if answer.strip() and all(
            type(notice_id) is int for notice_id in notice_ids
        ):
            return RagResult(answer=answer, notice_ids=notice_ids)
    raise ValueError("답변 응답의 형식이 올바르지 않습니다.")
