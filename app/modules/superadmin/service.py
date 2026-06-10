import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models.admin_invitation import AdminInvitation, InvitationStatus
from app.models.school import School
from app.models.super_admin import SuperAdmin
from app.models.user import User, UserRole
from app.models.user_provisioning_log import ActorRole, ProvisioningAction, UserProvisioningLog
from app.schemas.superadmin import (
    AdminInviteRequest,
    AdminUpdate,
    SchoolCreate,
    SchoolUpdate,
    SuperAdminLoginRequest,
)


async def superadmin_login(payload: SuperAdminLoginRequest, db: AsyncSession) -> SuperAdmin:
    result = await db.execute(
        select(SuperAdmin).where(SuperAdmin.email == payload.email, SuperAdmin.is_active.is_(True))
    )
    sa = result.scalar_one_or_none()
    if not sa or not verify_password(payload.password, sa.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    sa.last_login_at = datetime.now(timezone.utc)
    await db.flush()
    return sa


# ── Schools ───────────────────────────────────────────────────────────────────

async def list_schools(db: AsyncSession) -> list[School]:
    result = await db.execute(select(School).order_by(School.created_at.desc()))
    return list(result.scalars().all())


async def create_school(payload: SchoolCreate, sa: SuperAdmin, db: AsyncSession) -> School:
    school = School(
        name=payload.name,
        address=payload.address,
        city=payload.city,
        super_admin_id=sa.id,
    )
    db.add(school)
    await db.flush()
    await db.refresh(school)
    return school


async def update_school(school_id: uuid.UUID, payload: SchoolUpdate, db: AsyncSession) -> School:
    result = await db.execute(select(School).where(School.id == school_id))
    school = result.scalar_one_or_none()
    if not school:
        raise HTTPException(status_code=404, detail="School not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(school, field, value)
    await db.flush()
    await db.refresh(school)
    return school


async def suspend_school(school_id: uuid.UUID, db: AsyncSession) -> School:
    return await update_school(school_id, SchoolUpdate(is_active=False), db)


# ── Admin invitations ─────────────────────────────────────────────────────────

async def invite_admin(
    payload: AdminInviteRequest, sa: SuperAdmin, db: AsyncSession
) -> tuple[AdminInvitation, str]:
    raw_token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    invite = AdminInvitation(
        invited_email=payload.email,
        school_id=payload.school_id,
        invited_by=sa.id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=48),
    )
    db.add(invite)
    await db.flush()
    await db.refresh(invite)

    await _write_log(
        action=ProvisioningAction.created,
        actor_id=sa.id,
        actor_role=ActorRole.super_admin,
        target_role="school_admin",
        school_id=payload.school_id,
        db=db,
    )
    return invite, raw_token


async def list_admins(db: AsyncSession) -> list[User]:
    result = await db.execute(
        select(User).where(User.role == UserRole.school_admin).order_by(User.created_at.desc())
    )
    return list(result.scalars().all())


async def update_admin(admin_id: uuid.UUID, payload: AdminUpdate, db: AsyncSession) -> User:
    result = await db.execute(select(User).where(User.id == admin_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Admin not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    await db.flush()
    await db.refresh(user)
    return user


async def suspend_admin(admin_id: uuid.UUID, sa: SuperAdmin, db: AsyncSession) -> User:
    user = await update_admin(admin_id, AdminUpdate(is_active=False), db)
    await _write_log(
        action=ProvisioningAction.suspended,
        actor_id=sa.id,
        actor_role=ActorRole.super_admin,
        target_user_id=user.id,
        target_role="school_admin",
        school_id=user.school_id,
        db=db,
    )
    return user


# ── Audit log ─────────────────────────────────────────────────────────────────

async def get_audit_log(
    db: AsyncSession, school_id: uuid.UUID | None = None, limit: int = 100
) -> list[UserProvisioningLog]:
    q = select(UserProvisioningLog).order_by(UserProvisioningLog.created_at.desc()).limit(limit)
    if school_id:
        q = q.where(UserProvisioningLog.school_id == school_id)
    result = await db.execute(q)
    return list(result.scalars().all())


# ── Platform stats ────────────────────────────────────────────────────────────

async def get_platform_stats(db: AsyncSession) -> dict:
    total_schools = (await db.execute(select(func.count()).select_from(School))).scalar()
    active_schools = (
        await db.execute(select(func.count()).select_from(School).where(School.is_active.is_(True)))
    ).scalar()
    total_admins = (
        await db.execute(
            select(func.count()).select_from(User).where(User.role == UserRole.school_admin)
        )
    ).scalar()
    total_drivers = (
        await db.execute(
            select(func.count()).select_from(User).where(User.role == UserRole.driver)
        )
    ).scalar()
    total_parents = (
        await db.execute(
            select(func.count()).select_from(User).where(User.role == UserRole.parent)
        )
    ).scalar()
    return {
        "total_schools": total_schools,
        "active_schools": active_schools,
        "total_admins": total_admins,
        "total_drivers": total_drivers,
        "total_parents": total_parents,
    }


# ── Helper ─────────────────────────────────────────────────────────────────────

async def _write_log(
    *,
    action: ProvisioningAction,
    actor_id: uuid.UUID,
    actor_role: ActorRole,
    db: AsyncSession,
    target_user_id: uuid.UUID | None = None,
    target_role: str | None = None,
    school_id: uuid.UUID | None = None,
    ip_address: str | None = None,
    notes: str | None = None,
) -> None:
    log = UserProvisioningLog(
        action=action,
        actor_id=actor_id,
        actor_role=actor_role,
        target_user_id=target_user_id,
        target_role=target_role,
        school_id=school_id,
        ip_address=ip_address,
        notes=notes,
    )
    db.add(log)
    await db.flush()
