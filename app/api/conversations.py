from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query
from pydantic import StringConstraints

from app.api.dependencies import ConversationServiceDep, NowDep, OwnerDep
from app.schemas.common import BaseResponse, Page
from app.schemas.conversation import (
    BookmarkRequest,
    ChatTurnResponse,
    ConversationSummary,
    QuestionRequest,
    StartedConversation,
)

ConversationId = Annotated[UUID, Path(alias="conversationId")]
PageNumber = Annotated[int, Query(ge=0)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Keyword = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), Query()
]

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("", status_code=201)
async def start_conversation(
    request: QuestionRequest,
    owner: OwnerDep,
    service: ConversationServiceDep,
    now: NowDep,
) -> BaseResponse[StartedConversation]:
    return BaseResponse(data=await service.start(owner, request.question, now, request.board))


@router.get("")
async def list_conversations(
    owner: OwnerDep, service: ConversationServiceDep, page: PageNumber = 0, size: PageSize = 20
) -> BaseResponse[Page[ConversationSummary]]:
    return BaseResponse(data=await service.list_conversations(owner, page, size))


@router.get("/search")
async def search_conversations(
    q: Keyword,
    owner: OwnerDep,
    service: ConversationServiceDep,
    page: PageNumber = 0,
    size: PageSize = 20,
) -> BaseResponse[Page[ConversationSummary]]:
    return BaseResponse(data=await service.list_conversations(owner, page, size, q))


@router.get("/bookmarks")
async def list_bookmarks(
    owner: OwnerDep, service: ConversationServiceDep, page: PageNumber = 0, size: PageSize = 20
) -> BaseResponse[Page[ConversationSummary]]:
    return BaseResponse(
        data=await service.list_conversations(owner, page, size, bookmarked_only=True)
    )


@router.patch("/{conversationId}")
async def update_bookmark(
    conversation_id: ConversationId,
    request: BookmarkRequest,
    owner: OwnerDep,
    service: ConversationServiceDep,
) -> BaseResponse[ConversationSummary]:
    return BaseResponse(
        data=await service.set_bookmark(owner, conversation_id, request.is_bookmarked)
    )


@router.delete("/{conversationId}", status_code=204)
async def delete_conversation(
    conversation_id: ConversationId, owner: OwnerDep, service: ConversationServiceDep
) -> None:
    await service.delete(owner, conversation_id)


@router.post("/{conversationId}/turns", status_code=201)
async def ask_in_conversation(
    conversation_id: ConversationId,
    request: QuestionRequest,
    owner: OwnerDep,
    service: ConversationServiceDep,
    now: NowDep,
) -> BaseResponse[ChatTurnResponse]:
    return BaseResponse(
        data=await service.ask(owner, conversation_id, request.question, now, request.board)
    )


@router.get("/{conversationId}/turns")
async def list_turns(
    conversation_id: ConversationId,
    owner: OwnerDep,
    service: ConversationServiceDep,
    page: PageNumber = 0,
    size: PageSize = 20,
) -> BaseResponse[Page[ChatTurnResponse]]:
    return BaseResponse(data=await service.list_turns(owner, conversation_id, page, size))
