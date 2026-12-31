import asyncio
from collections.abc import Coroutine
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Path, Query, Request
from pydantic import AfterValidator, StringConstraints

from app.api.dependencies import ConversationServiceDep, NowDep, OwnerDep
from app.core.exceptions import RequestCancelledError
from app.schemas.common import BaseResponse, CursorPage, Page
from app.schemas.conversation import (
    ChatTurnResponse,
    ConversationSummary,
    ConversationUpdateRequest,
    QuestionRequest,
    StartedConversation,
)
from app.services.conversation_service import decode_cursor


def _check_cursor(cursor: str) -> str:
    decode_cursor(cursor)
    return cursor


ConversationId = Annotated[UUID, Path(alias="conversationId")]
PageNumber = Annotated[int, Query(ge=0)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str, AfterValidator(_check_cursor)]
Keyword = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), Query()
]

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("", status_code=201)
async def start_conversation(
    http_request: Request,
    request: QuestionRequest,
    owner: OwnerDep,
    service: ConversationServiceDep,
    now: NowDep,
) -> BaseResponse[StartedConversation]:
    work = service.start(owner, request.question, now, request.board)
    return BaseResponse(data=await _cancel_on_disconnect(http_request, work))


@router.get("")
async def list_conversations(
    owner: OwnerDep,
    service: ConversationServiceDep,
    cursor: Annotated[Cursor | None, Query(description="이전 응답의 `nextCursor`")] = None,
    size: PageSize = 20,
) -> BaseResponse[CursorPage[ConversationSummary]]:
    return BaseResponse(data=await service.list_conversations(owner, cursor, size))


@router.get("/search")
async def search_conversations(
    q: Keyword,
    owner: OwnerDep,
    service: ConversationServiceDep,
    page: PageNumber = 0,
    size: PageSize = 20,
) -> BaseResponse[Page[ConversationSummary]]:
    return BaseResponse(data=await service.find_conversations(owner, page, size, q))


@router.get("/bookmarks")
async def list_bookmarks(
    owner: OwnerDep, service: ConversationServiceDep, page: PageNumber = 0, size: PageSize = 20
) -> BaseResponse[Page[ConversationSummary]]:
    return BaseResponse(
        data=await service.find_conversations(owner, page, size, bookmarked_only=True)
    )


@router.patch("/{conversationId}")
async def update_conversation(
    conversation_id: ConversationId,
    request: ConversationUpdateRequest,
    owner: OwnerDep,
    service: ConversationServiceDep,
) -> BaseResponse[ConversationSummary]:
    return BaseResponse(
        data=await service.update(owner, conversation_id, request.title, request.is_bookmarked)
    )


@router.delete("/{conversationId}", status_code=204)
async def delete_conversation(
    conversation_id: ConversationId, owner: OwnerDep, service: ConversationServiceDep
) -> None:
    await service.delete(owner, conversation_id)


@router.post("/{conversationId}/turns", status_code=201)
async def ask_in_conversation(
    conversation_id: ConversationId,
    http_request: Request,
    request: QuestionRequest,
    owner: OwnerDep,
    service: ConversationServiceDep,
    now: NowDep,
) -> BaseResponse[ChatTurnResponse]:
    work = service.ask(owner, conversation_id, request.question, now, request.board)
    return BaseResponse(data=await _cancel_on_disconnect(http_request, work))


@router.get("/{conversationId}/turns")
async def list_turns(
    conversation_id: ConversationId,
    owner: OwnerDep,
    service: ConversationServiceDep,
    page: PageNumber = 0,
    size: PageSize = 20,
) -> BaseResponse[Page[ChatTurnResponse]]:
    return BaseResponse(data=await service.list_turns(owner, conversation_id, page, size))


# 정지 버튼을 누르면 브라우저가 연결을 끊는다.
# FastAPI는 연결이 끊겨도 처리를 계속하므로 직접 멈춘다.
async def _cancel_on_disconnect[T](request: Request, work: Coroutine[Any, Any, T]) -> T:
    task = asyncio.create_task(work)
    disconnected = asyncio.create_task(_wait_for_disconnect(request))
    try:
        await asyncio.wait({task, disconnected}, return_when=asyncio.FIRST_COMPLETED)
        if not task.done():
            raise RequestCancelledError
        return task.result()
    finally:
        task.cancel()
        disconnected.cancel()
        # DB 세션이 닫히기 전에 작업이 완전히 끝나야 한다.
        await asyncio.gather(task, disconnected, return_exceptions=True)


async def _wait_for_disconnect(request: Request) -> None:
    while (await request.receive())["type"] != "http.disconnect":
        pass
