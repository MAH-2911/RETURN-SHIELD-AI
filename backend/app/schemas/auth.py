from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from app.core.security import validate_strong_password


UserRole = Literal[
    "admin",
    "System Administrator",
    "Investigation Supervisor",
    "Senior Fraud Analyst",
    "Fraud Analyst",
    "Delivery Agent",
]

AccessStatus = Literal["allowed", "denied"]
ThemeMode = Literal["dark", "light"]


class UserPreferences(BaseModel):
    theme: ThemeMode = "dark"
    is_default: bool = True


class UserPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: ThemeMode


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class UserPublic(BaseModel):
    id: str
    user_code: str
    full_name: str
    email: EmailStr
    role: UserRole
    is_active: bool
    email_verified: bool = False
    access_status: AccessStatus = "allowed"
    access_updated_at: datetime | None = None
    access_updated_by: str | None = None
    last_login: datetime | None = None
    created_at: datetime
    preferences: UserPreferences = Field(default_factory=UserPreferences)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserPublic


class UserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = "Fraud Analyst"
    is_active: bool = True
    email_verified: bool = True

    @field_validator("password")
    @classmethod
    def check_strong_password(cls, value: str) -> str:
        return validate_strong_password(value)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    role: UserRole | None = None
    is_active: bool | None = None
    email_verified: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def check_optional_strong_password(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_strong_password(value)


class EmployeeEmailUpdate(BaseModel):
    email: EmailStr


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class VerifyResetOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_strong_new_password(cls, value: str) -> str:
        return validate_strong_password(value)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_strong_change_password(cls, value: str) -> str:
        return validate_strong_password(value)
