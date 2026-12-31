from typing import Annotated

from pydantic import Field, SecretStr, StringConstraints

from app.models.user import UserRole
from app.schemas.common import CamelModel


class LoginRequest(CamelModel):
    email: Annotated[
        str,
        StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=320),
    ]
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class UserResponse(CamelModel):
    email: str
    role: UserRole
