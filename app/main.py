from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_v1_router
from app.core.config import settings
from app.core.security import hash_api_key
from app.db.models import AIAgentInventory, DepartmentBudget, Tenant
from app.db.session import SessionLocal, check_db_connection, init_db


def seed_demo_enterprise_data() -> None:
    db = SessionLocal()
    try:
        existing = db.query(Tenant).filter(Tenant.slug == settings.DEFAULT_DEMO_TENANT_SLUG).first()
        if existing:
            return

        demo_tenant = Tenant(
            name="Acme Corp Global",
            slug=settings.DEFAULT_DEMO_TENANT_SLUG,
            api_key_hash=hash_api_key(settings.DEFAULT_DEMO_API_KEY),
            monthly_global_budget_usd=Decimal("50000.000000"),
            is_active=True,
        )
        db.add(demo_tenant)
        db.flush()

        dept_eng = DepartmentBudget(
            tenant_id=demo_tenant.id,
            department_code="ENG-CORE",
            department_name="Core Engineering & R&D",
            monthly_budget_usd=Decimal("25000.000000"),
        )
        dept_ops = DepartmentBudget(
            tenant_id=demo_tenant.id,
            department_code="OPS-M365",
            department_name="Enterprise Operations",
            monthly_budget_usd=Decimal("10000.000000"),
        )
        db.add_all([dept_eng, dept_ops])
        db.flush()

        now_utc = datetime.now(timezone.utc)
        agents = [
            AIAgentInventory(
                tenant_id=demo_tenant.id,
                department_id=dept_eng.id,
                agent_name="Cursor Enterprise Coding Fleet",
                agent_slug="cursor-eng-fleet",
                environment="PROD",
                platform="CURSOR",
                model_name="claude-3-7-sonnet",
                billing_model="HYBRID",
                owner_email="vp-eng@acmecorp.example",
                seat_count=40,
                monthly_license_cost_usd=Decimal("1600.000000"),
                monthly_quota_usd=Decimal("12000.000000"),
                status="ACTIVE",
                last_active_at=now_utc - timedelta(hours=2),
            ),
            AIAgentInventory(
                tenant_id=demo_tenant.id,
                department_id=dept_ops.id,
                agent_name="Legacy M365 Copilot HR Pack",
                agent_slug="m365-hr-zombie",
                environment="PROD",
                platform="M365_COPILOT",
                model_name="m365-copilot-enterprise",
                billing_model="LICENSE_BASED",
                owner_email="it-admin@acmecorp.example",
                seat_count=25,
                monthly_license_cost_usd=Decimal("750.000000"),
                status="ZOMBIE",
                last_active_at=now_utc - timedelta(days=48),
            ),
        ]
        db.add_all(agents)
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_demo_enterprise_data()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "healthy" if check_db_connection() else "degraded",
        "service": settings.APP_NAME,
    }
