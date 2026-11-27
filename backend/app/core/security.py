from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from tempfile import NamedTemporaryFile
from os import link
from datetime import timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from app.models import utcnow

passwords = PasswordHasher(type=Type.ID)
ISSUER = "askmydocs"


def password_matches(encoded, password):
    try:
        return passwords.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def load_secret(configured: str, path: Path) -> str:
    if configured:
        return configured
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temporary:
            temporary.write(token_urlsafe(64))
            name = Path(temporary.name)
        try:
            link(name, path)
        except FileExistsError:
            pass
        finally:
            name.unlink()
    key = path.read_text(encoding="utf-8").strip()
    if len(key.encode()) < 32:
        raise ValueError("The stored JWT signing key must contain at least 32 bytes.")
    return key


def access_token(settings, secret, user_id, session_id):
    now = utcnow()
    return jwt.encode({
        "sub": str(user_id), "sid": str(session_id), "iss": ISSUER, "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }, secret, algorithm=settings.jwt_algorithm)


def access_identity(settings, secret, token):
    data = jwt.decode(token, secret, algorithms=[settings.jwt_algorithm], issuer=ISSUER,
                      options={"require": ["exp", "iat", "iss", "sub", "sid"]})
    return UUID(data["sub"]), UUID(data["sid"])


def refresh_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()
