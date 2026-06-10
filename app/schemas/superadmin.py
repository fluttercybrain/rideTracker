from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr


class SuperAdminLoginRequest(BaseModel):
    email: EmailStr
    password: str


class SuperAdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str = "super_admin"
    super_admin_id: str
    name: str


class SchoolCreate(BaseModel):
    name: str
    address: str
    city: str


class SchoolUpdate(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    is_active: Optional[bool] = None
    features: Optional[dict] = None
    admin_id: Optional[UUID] = None


class SchoolResponse(BaseModel):
    id: UUID
    name: str
    address: str
    city: str
    super_admin_id: Optional[UUID]
    admin_id: Optional[UUID]
    is_active: bool
    features: dict
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminInviteRequest(BaseModel):
    email: EmailStr
    school_id: Optional[UUID] = None


class AdminInviteResponse(BaseModel):
    id: UUID
    invited_email: str
    school_id: Optional[UUID]
    status: str
    expires_at: datetime

    model_config = {"from_attributes": True}


class AdminListItem(BaseModel):
    id: UUID
    email: str
    full_name: str
    school_id: Optional[UUID]
    is_active: bool
    last_login_at: Optional[datetime]
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUpdate(BaseModel):
    full_name: Optional[str] = None
    school_id: Optional[UUID] = None
    is_active: Optional[bool] = None


class AuditLogItem(BaseModel):
    id: UUID
    action: str
    actor_id: UUID
    actor_role: str
    target_user_id: Optional[UUID]
    target_role: Optional[str]
    school_id: Optional[UUID]
    ip_address: Optional[str]
    notes: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class PlatformStats(BaseModel):
    total_schools: int
    active_schools: int
    total_admins: int
    total_drivers: int
    total_parents: int
