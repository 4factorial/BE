from fastapi import APIRouter

from app.api.dependencies import ChatServiceDep, NowDep
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat")
async def chat(request: ChatRequest, service: ChatServiceDep, now: NowDep) -> ChatResponse:
    return await service.answer(request.question, now)
