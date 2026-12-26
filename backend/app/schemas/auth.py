from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.users import UserOut


class BootstrapStatus(BaseModel):
    needs_setup: bool


class BootstrapRequest(BaseModel):
    school_name: str = Field(min_length=2, max_length=200)
    school_code: str = Field(min_length=2, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    admin_username: str = Field(min_length=3, max_length=80)
    admin_password: str = Field(min_length=8, max_length=128)
    admin_full_name: str = Field(min_length=2, max_length=200)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)
    school_code: Optional[str] = Field(default=None, max_length=50)


class RefreshRequest(BaseModel):
    # Optional: cookie sessions send no body token; the refresh cookie is used instead.
    refresh_token: Optional[str] = None


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class SchoolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    timezone: str


class MeOut(UserOut):
    permissions: List[str] = []
    school: SchoolOut


class AuthResponse(TokenPair):
    user: MeOut
