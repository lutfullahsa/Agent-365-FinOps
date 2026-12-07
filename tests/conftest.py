import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.core.config as config_module
import app.main as main_module
from app.core.security import generate_tenant_api_key
from app.db import session as db_session_module
from app.db.models import Tenant
from app.db.session import Base, get_db

TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
).execution_options(schema_translate_map={config_module.settings.DB_SCHEMA_NAME: None})

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)

# Lifespan ve uygulama içi oturumların da aynı bellek içi motoru kullanmasını sağla
db_session_module.engine = TEST_ENGINE
db_session_module.SessionLocal = TestingSessionLocal
db_session_module.init_db = lambda: Base.metadata.create_all(bind=TEST_ENGINE)
main_module.SessionLocal = TestingSessionLocal
main_module.init_db = lambda: Base.metadata.create_all(bind=TEST_ENGINE)


@pytest.fixture(scope="function")
def db_session():
    Base.metadata.create_all(bind=TEST_ENGINE)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=TEST_ENGINE)


@pytest.fixture(scope="function")
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    main_module.app.dependency_overrides[get_db] = override_get_db
    with TestClient(main_module.app) as test_client:
        yield test_client
    main_module.app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def tenant_alpha(db_session):
    raw_key, key_hash = generate_tenant_api_key(prefix="a365_test_alpha")
    tenant = Tenant(
        name="Alpha Global Corp",
        slug="alpha-global",
        api_key_hash=key_hash,
        monthly_global_budget_usd="50000.000000",
        is_active=True,
    )
    db_session.add(tenant)
    db_session.commit()
    db_session.refresh(tenant)
    return {"tenant": tenant, "headers": {"X-API-Key": raw_key}}


@pytest.fixture(scope="function")
def tenant_beta(db_session):
    raw_key, key_hash = generate_tenant_api_key(prefix="a365_test_beta")
    tenant = Tenant(
        name="Beta Ventures Ltd",
        slug="beta-ventures",
        api_key_hash=key_hash,
        monthly_global_budget_usd="20000.000000",
        is_active=True,
    )
    db_session.add(tenant)
    db_session.commit()
    db_session.refresh(tenant)
    return {"tenant": tenant, "headers": {"X-API-Key": raw_key}}
