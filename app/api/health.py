from fastapi import APIRouter

from app.api.dependencies import SessionDep
from app.core.database import ping
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(session: SessionDep) -> HealthResponse:
    await ping(session)
    return HealthResponse()
