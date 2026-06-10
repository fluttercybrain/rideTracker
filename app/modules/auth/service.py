from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import ChangePasswordRequest, LoginRequest, TokenResponse


async def login(payload: LoginRequest, db: AsyncSession) -> TokenResponse:
    if payload.email:
        result = await db.execute(select(User).where(User.email == payload.email))
    else:
        result = await db.execute(select(User).where(User.phone == payload.phone))
    user = result.scalar_one_or_none()

    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    now = datetime.now(timezone.utc)
    is_first_login = user.first_login_at is None
    if is_first_login:
        user.first_login_at = now
    user.last_login_at = now
    await db.flush()

    # Provisioned users (have invited_at, no prior login) must change password
    requires_change = bool(is_first_login and user.invited_at is not None)

    token = create_access_token(str(user.id), user.role.value)
    return TokenResponse(
        access_token=token,
        user_id=str(user.id),
        role=user.role.value,
        display_name=user.full_name,
        requires_password_change=requires_change,
    )


async def change_password(
    current_user: User, payload: ChangePasswordRequest, db: AsyncSession
) -> dict:
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect",
        )
    current_user.hashed_password = hash_password(payload.new_password)
    await db.flush()
    return {"status": "ok", "message": "Password updated successfully"}
