from datetime import datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field


UserRole = Literal[
    "admin",
    "System Administrator",
    "Investigation Supervisor",
    "Senior Fraud Analyst",
    "Fraud Analyst",
    "Delivery Agent",
]

AccessStatus = Literal["allowed", "denied"]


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


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    role: UserRole | None = None
    is_active: bool | None = None
    email_verified: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class EmployeeEmailUpdate(BaseModel):
    email: EmailStr


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
