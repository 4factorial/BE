from fastapi import APIRouter, Response

from app.api.dependencies import (
    SESSION_COOKIE,
    AuthServiceDep,
    CurrentUserDep,
    NowDep,
    SessionTokenDep,
)
from app.schemas.auth import LoginRequest, UserResponse
from app.schemas.common import BaseResponse
from app.services.auth_service import LOGIN_DURATION

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
async def login(
    request: LoginRequest, response: Response, service: AuthServiceDep, now: NowDep
) -> BaseResponse[UserResponse]:
    result = await service.login(request.email, request.password.get_secret_value(), now)
    response.set_cookie(
        SESSION_COOKIE,
        result.token,
        max_age=int(LOGIN_DURATION.total_seconds()),
        path="/api",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return BaseResponse(data=UserResponse(email=result.user.email, role=result.user.role))


@router.post("/logout", status_code=204)
async def logout(
    response: Response, service: AuthServiceDep, token: SessionTokenDep = None
) -> None:
    if token:
        await service.logout(token)
    response.delete_cookie(SESSION_COOKIE, path="/api", secure=True, httponly=True, samesite="lax")


@router.get("/me")
async def get_me(user: CurrentUserDep) -> BaseResponse[UserResponse]:
    return BaseResponse(data=UserResponse(email=user.email, role=user.role))
