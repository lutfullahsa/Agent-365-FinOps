from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from app.core.security import hash_api_key
from app.db.models import Tenant
from app.db.session import get_db


def get_current_tenant(
    x_api_key: str = Header(..., min_length=10, description="Tenant API Key (e.g. a365_live_...)"),
    db: Session = Depends(get_db),
) -> Tenant:
    """Authenticates and isolates the active tenant using SHA-256 hashed API key lookup."""
    key_hash = hash_api_key(x_api_key.strip())
    tenant = db.query(Tenant).filter(Tenant.api_key_hash == key_hash, Tenant.is_active.is_(True)).first()
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive Tenant API Key.",
        )
    return tenant
