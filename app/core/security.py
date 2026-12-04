import hashlib
import hmac
import secrets
from app.core.config import settings


def hash_api_key(raw_api_key: str) -> str:
    """Hashes a raw tenant API key using SHA-256 with application salt."""
    salted_payload = f"{settings.API_KEY_SALT}:{raw_api_key}".encode("utf-8")
    return hashlib.sha256(salted_payload).hexdigest()


def verify_api_key(raw_api_key: str, stored_hash: str) -> bool:
    """Constant-time verification of a raw API key against its SHA-256 hash."""
    computed_hash = hash_api_key(raw_api_key)
    return hmac.compare_digest(computed_hash, stored_hash)


def generate_tenant_api_key(prefix: str = "a365_live") -> tuple[str, str]:
    """Generates a new raw API key and its corresponding SHA-256 hash."""
    raw_key = f"{prefix}_{secrets.token_urlsafe(24)}"
    return raw_key, hash_api_key(raw_key)
