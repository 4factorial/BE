from fastapi import APIRouter

from app.api.dependencies import AdminDep, CleanupServiceDep, NowDep
from app.core.logging import get_logger
from app.schemas.admin import CleanupResult
from app.schemas.common import BaseResponse

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.delete("/expired-conversations")
async def delete_expired_conversations(
    admin: AdminDep, service: CleanupServiceDep, now: NowDep
) -> BaseResponse[CleanupResult]:
    deleted = await service.delete_expired_conversations(now)
    logger.info("관리자 %d: 오래된 익명 대화방 %d개 삭제", admin.id, deleted)
    return BaseResponse(data=CleanupResult(deleted_count=deleted))
