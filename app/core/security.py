import os
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from pwdlib import PasswordHash

load_dotenv()

password_hash = PasswordHash.recommended()

JWT_ISSUER = "ai-financial-audit-api"
SUPPORTED_ALGORITHMS = {"HS256", "HS384", "HS512"}


def get_jwt_settings() -> tuple[str, str, int]:
    secret = os.getenv("JWT_SECRET_KEY")

    if not secret:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    algorithm = os.getenv("JWT_ALGORITHM", "HS256")

    if algorithm not in SUPPORTED_ALGORITHMS:
        raise RuntimeError("Unsupported JWT algorithm.")

    try:
        expires_minutes = int(
            os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30")
        )
    except ValueError as exc:
        raise RuntimeError(
            "ACCESS_TOKEN_EXPIRE_MINUTES must be an integer."
        ) from exc

    if expires_minutes <= 0:
        raise RuntimeError(
            "ACCESS_TOKEN_EXPIRE_MINUTES must be greater than zero."
        )

    return secret, algorithm, expires_minutes


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(user_id: str) -> str:
    secret, algorithm, expires_minutes = get_jwt_settings()

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=expires_minutes)

    payload = {
        "sub": user_id,
        "iat": now,
        "exp": expires_at,
        "iss": JWT_ISSUER,
    }

    return jwt.encode(payload, secret, algorithm=algorithm)