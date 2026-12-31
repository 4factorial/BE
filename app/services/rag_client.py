from dataclasses import dataclass
from datetime import date

import httpx

from app.core.config import Settings
from app.models.base import MAX_BIGINT
from app.models.crawl_notice import Board


@dataclass(frozen=True, slots=True)
class RagResult:
    answer: str
    notice_ids: list[int]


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


def _to_rag_result(body: object) -> RagResult:
    match body:
        case {"answer": str(answer), "notice_ids": list(notice_ids)} if all(
            # DB의 bigint 범위를 넘는 ID로 출처를 조회하면 오류가 나서 답변 전체가 실패한다.
            type(notice_id) is int and abs(notice_id) <= MAX_BIGINT
            for notice_id in notice_ids
        ):
            # PostgreSQL은 NUL 문자를 저장하지 못한다. 지운 뒤에 빈 답변인지 확인한다.
            answer = answer.replace("\x00", "")
            if answer.strip():
                return RagResult(answer=answer, notice_ids=notice_ids)
    raise ValueError("답변 응답의 형식이 올바르지 않습니다.")
