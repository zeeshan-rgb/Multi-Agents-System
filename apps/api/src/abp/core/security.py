import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

hasher = PasswordHasher()
_unknown_user_hash: str | None = None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> bytes:
    """Tokens are long and random, so a plain fast hash is enough. Only the hash is stored."""
    return hashlib.sha256(token.encode()).digest()


def verify_password(stored: str | None, password: str) -> bool:
    """Takes about as long for an unknown account, so response time does not reveal who has one."""
    global _unknown_user_hash
    if _unknown_user_hash is None:
        _unknown_user_hash = hasher.hash(secrets.token_urlsafe(16))
    try:
        hasher.verify(stored or _unknown_user_hash, password)
    except (VerificationError, InvalidHashError):
        return False
    return stored is not None
