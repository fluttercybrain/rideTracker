from typing import Optional

from pydantic import BaseModel, EmailStr, field_validator, model_validator


class SignupRequest(BaseModel):
    email: Optional[EmailStr] = None
    full_name: str
    password: str
    role: str = "parent"
    phone: Optional[str] = None

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v


class LoginRequest(BaseModel):
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    password: str

    @model_validator(mode="after")
    def require_email_or_phone(self) -> "LoginRequest":
        if not self.email and not self.phone:
            raise ValueError("Provide either email or phone")
        return self


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    role: str
    display_name: str = ""
    requires_password_change: bool = False


class UserResponse(BaseModel):
    id: str
    email: Optional[str]
    full_name: str
    role: str
    is_active: bool

    model_config = {"from_attributes": True}
