from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.modules.auth.service import change_password, login
from app.schemas.auth import ChangePasswordRequest, LoginRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Obtain a JWT access token (email or phone)",
)
async def login_endpoint(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    return await login(payload, db)


@router.post(
    "/change-password",
    summary="Change password (required on first login for provisioned accounts)",
)
async def change_password_endpoint(
    payload: ChangePasswordRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await change_password(current_user, payload, db)
