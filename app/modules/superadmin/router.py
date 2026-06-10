import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import create_access_token, decode_token
from app.models.super_admin import SuperAdmin
from app.modules.superadmin import service
from app.schemas.superadmin import (
    AdminInviteRequest,
    AdminInviteResponse,
    AdminListItem,
    AdminUpdate,
    AuditLogItem,
    PlatformStats,
    SchoolCreate,
    SchoolResponse,
    SchoolUpdate,
    SuperAdminLoginRequest,
    SuperAdminTokenResponse,
)

router = APIRouter(prefix="/api/superadmin", tags=["Super Admin"])

_EXPIRE_MINUTES = 240  # 4 hours


# ── Auth ──────────────────────────────────────────────────────────────────────

@router.post("/auth/login", response_model=SuperAdminTokenResponse)
async def login(payload: SuperAdminLoginRequest, db: AsyncSession = Depends(get_db)):
    sa = await service.superadmin_login(payload, db)
    token = create_access_token(str(sa.id), "super_admin")
    return SuperAdminTokenResponse(
        access_token=token,
        super_admin_id=str(sa.id),
        name=sa.name,
    )


# ── Dependency ────────────────────────────────────────────────────────────────

async def get_current_superadmin(
    x_superadmin_token: str = Header(..., alias="X-SuperAdmin-Token"),
    db: AsyncSession = Depends(get_db),
) -> SuperAdmin:
    payload = decode_token(x_superadmin_token)
    if payload.get("role") != "super_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Super admin access required")
    sa_id = payload.get("sub")
    from sqlalchemy import select
    result = await db.execute(
        select(SuperAdmin).where(SuperAdmin.id == uuid.UUID(sa_id), SuperAdmin.is_active.is_(True))
    )
    sa = result.scalar_one_or_none()
    if not sa:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Super admin not found")
    return sa


# ── Schools ───────────────────────────────────────────────────────────────────

@router.get("/schools", response_model=list[SchoolResponse])
async def list_schools(
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.list_schools(db)


@router.post("/schools", response_model=SchoolResponse, status_code=201)
async def create_school(
    payload: SchoolCreate,
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.create_school(payload, sa, db)


@router.patch("/schools/{school_id}", response_model=SchoolResponse)
async def update_school(
    school_id: uuid.UUID,
    payload: SchoolUpdate,
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.update_school(school_id, payload, db)


@router.delete("/schools/{school_id}/suspend", response_model=SchoolResponse)
async def suspend_school(
    school_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.suspend_school(school_id, db)


# ── Admins ────────────────────────────────────────────────────────────────────

@router.post("/admins/invite", response_model=AdminInviteResponse, status_code=201)
async def invite_admin(
    payload: AdminInviteRequest,
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    invite, _raw_token = await service.invite_admin(payload, sa, db)
    return invite


@router.get("/admins", response_model=list[AdminListItem])
async def list_admins(
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.list_admins(db)


@router.patch("/admins/{admin_id}", response_model=AdminListItem)
async def update_admin(
    admin_id: uuid.UUID,
    payload: AdminUpdate,
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.update_admin(admin_id, payload, db)


@router.delete("/admins/{admin_id}/suspend", response_model=AdminListItem)
async def suspend_admin(
    admin_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.suspend_admin(admin_id, sa, db)


@router.post("/admins/{admin_id}/impersonate")
async def impersonate_admin(
    admin_id: uuid.UUID,
    body: dict,
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    notes = body.get("notes", "").strip()
    if not notes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="A reason (notes) is required for impersonation")
    from sqlalchemy import select
    from app.models.user import User, UserRole
    from app.models.user_provisioning_log import ActorRole, ProvisioningAction, UserProvisioningLog
    result = await db.execute(select(User).where(User.id == admin_id, User.role == UserRole.school_admin))
    user = result.scalar_one_or_none()
    if not user:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Admin not found")
    log = UserProvisioningLog(
        action=ProvisioningAction.created,
        actor_id=sa.id,
        actor_role=ActorRole.super_admin,
        target_user_id=user.id,
        target_role="school_admin",
        school_id=user.school_id,
        notes=f"[impersonate] {notes}",
    )
    db.add(log)
    await db.flush()
    token = create_access_token(str(user.id), "school_admin")
    return {
        "access_token": token,
        "token_type": "bearer",
        "impersonating": str(user.id),
        "display_name": user.full_name,
        "role": "school_admin",
    }


# ── Audit log & stats ─────────────────────────────────────────────────────────

@router.get("/audit-log")
async def audit_log(
    school_id: Optional[uuid.UUID] = None,
    limit: int = Query(100, ge=1, le=1000),
    format: Optional[str] = Query(None, description="Set to 'csv' to download as CSV"),
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    logs = await service.get_audit_log(db, school_id=school_id, limit=limit)

    if format == "csv":
        output = io.StringIO()
        fields = ["id", "action", "actor_id", "actor_role", "target_user_id",
                  "target_role", "school_id", "ip_address", "notes", "created_at"]
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in logs:
            def _val(v):
                if v is None:
                    return ""
                if hasattr(v, "value"):  # enum → use .value not repr
                    return str(v.value)
                return str(v)
            writer.writerow({f: _val(getattr(row, f, "")) for f in fields})
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=audit-log.csv"},
        )

    return [AuditLogItem.model_validate(row) for row in logs]


@router.get("/stats", response_model=PlatformStats)
async def platform_stats(
    db: AsyncSession = Depends(get_db),
    sa: SuperAdmin = Depends(get_current_superadmin),
):
    return await service.get_platform_stats(db)
