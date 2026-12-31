from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.dependencies import NoticeServiceDep, NowDep
from app.models.base import MAX_BIGINT
from app.schemas.common import BaseResponse, Page
from app.schemas.notice import NoticeDetail, NoticeSummary

router = APIRouter(prefix="/api/v1/notices", tags=["notices"])


@router.get("")
async def list_notices(
    service: NoticeServiceDep,
    now: NowDep,
    page: Annotated[int, Query(ge=0)] = 0,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> BaseResponse[Page[NoticeSummary]]:
    return BaseResponse(data=await service.list_notices(page, size, now))


@router.get("/{noticeId}")
async def get_notice(
    notice_id: Annotated[int, Path(alias="noticeId", ge=1, le=MAX_BIGINT)],
    service: NoticeServiceDep,
    now: NowDep,
) -> BaseResponse[NoticeDetail]:
    return BaseResponse(data=await service.get_notice(notice_id, now))
