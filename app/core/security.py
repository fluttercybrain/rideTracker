from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from fastapi import HTTPException, status
from jose import JWTError, jwt

from app.config import settings

# Role-based JWT expiry (in minutes)
_ROLE_EXPIRY: dict[str, int] = {
    "super_admin": 240,       # 4 hours
    "school_admin": 1440,     # 24 hours
    "driver": 10080,          # 7 days
    "parent": 10080,          # 7 days
    "vehicle_owner": 10080,   # 7 days
}


_ALGORITHM = "HS256"  # hardcoded — never configurable


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def create_access_token(subject: str | Any, role: str, expire_minutes: int | None = None) -> str:
    minutes = expire_minutes or _ROLE_EXPIRY.get(role, settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    expire = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    payload = {
        "sub": str(subject),
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[_ALGORITHM])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
