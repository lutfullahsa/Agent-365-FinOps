from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.api.deps import get_current_tenant
from app.db.models import Tenant, DepartmentBudget, AIAgentInventory, FinOpsGovernanceAction
from app.db.session import get_db
from app.schemas.finops import (
    DepartmentCreate,
    DepartmentResponse,
    AgentCreate,
    AgentResponse,
    UsageLogCreate,
    UsageLogResponse,
    GovernanceActionResponse,
    ExecutiveFinOpsSummary,
)
from app.services.finops_engine import (
    get_bulk_token_spend_map,
    calculate_agent_spend,
    get_department_period_spend,
    ingest_usage_and_enforce_governance,
    scan_and_flag_zombie_agents,
    reclaim_zombie_agent_license,
    build_executive_summary,
)

router = APIRouter()


def current_billing_period() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


@router.post("/departments", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED, tags=["Departments"])
def create_department(
    payload: DepartmentCreate,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    exists = (
        db.query(DepartmentBudget)
        .filter(DepartmentBudget.tenant_id == tenant.id, DepartmentBudget.department_code == payload.department_code)
        .first()
    )
    if exists:
        raise HTTPException(status_code=409, detail="Department code already exists for this tenant.")

    dept = DepartmentBudget(tenant_id=tenant.id, **payload.model_dump())
    db.add(dept)
    db.commit()
    db.refresh(dept)
    return dept


@router.get("/departments", response_model=list[DepartmentResponse], tags=["Departments"])
def list_departments(
    billing_period: str = Query(default_factory=current_billing_period, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    depts = db.query(DepartmentBudget).filter(DepartmentBudget.tenant_id == tenant.id).all()
    results = []
    for d in depts:
        spend = get_department_period_spend(db, tenant.id, d.id, billing_period)
        util = float((spend / d.monthly_budget_usd) * 100) if d.monthly_budget_usd > 0 else 0.0
        item = DepartmentResponse.model_validate(d)
        item.current_spend_usd = spend
        item.utilization_pct = round(util, 2)
        results.append(item)
    return results


@router.post("/departments/{dept_id}/unfreeze", response_model=DepartmentResponse, tags=["Departments"])
def unfreeze_department(
    dept_id: str,
    new_monthly_budget_usd: Decimal | None = Query(default=None, gt=0),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    dept = (
        db.query(DepartmentBudget)
        .filter(DepartmentBudget.id == dept_id, DepartmentBudget.tenant_id == tenant.id)
        .first()
    )
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found.")

    dept.is_frozen = False
    if new_monthly_budget_usd is not None:
        dept.monthly_budget_usd = new_monthly_budget_usd
    db.commit()
    db.refresh(dept)
    return dept
@router.post("/agents", response_model=AgentResponse, status_code=status.HTTP_201_CREATED, tags=["AI Agent Inventory"])
def register_agent(
    payload: AgentCreate,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    if payload.department_id:
        dept = (
            db.query(DepartmentBudget)
            .filter(DepartmentBudget.id == payload.department_id, DepartmentBudget.tenant_id == tenant.id)
            .first()
        )
        if not dept:
            raise HTTPException(status_code=404, detail="Department not found in tenant scope.")

    exists = (
        db.query(AIAgentInventory)
        .filter(AIAgentInventory.tenant_id == tenant.id, AIAgentInventory.agent_slug == payload.agent_slug)
        .first()
    )
    if exists:
        raise HTTPException(status_code=409, detail="Agent slug already registered for this tenant.")

    agent = AIAgentInventory(tenant_id=tenant.id, **payload.model_dump())
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


@router.get("/agents", response_model=list[AgentResponse], tags=["AI Agent Inventory"])
def list_agents(
    billing_period: str = Query(default_factory=current_billing_period, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    agents = db.query(AIAgentInventory).filter(AIAgentInventory.tenant_id == tenant.id).all()
    token_map = get_bulk_token_spend_map(db, tenant.id, billing_period)
    output = []
    for a in agents:
        item = AgentResponse.model_validate(a)
        item.current_month_spend_usd = calculate_agent_spend(a, token_map.get(a.id, Decimal("0.000000")))
        output.append(item)
    return output


@router.post("/usage", response_model=UsageLogResponse, status_code=status.HTTP_201_CREATED, tags=["Telemetry & FinOps"])
def record_agent_usage(
    payload: UsageLogCreate,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    agent = (
        db.query(AIAgentInventory)
        .filter(AIAgentInventory.id == payload.agent_id, AIAgentInventory.tenant_id == tenant.id)
        .first()
    )
    if not agent:
        raise HTTPException(status_code=404, detail="AI Agent not found in tenant inventory.")

    try:
        log_entry, actions = ingest_usage_and_enforce_governance(
            db=db,
            tenant=tenant,
            agent=agent,
            billing_period=payload.billing_period,
            prompt_tokens=payload.prompt_tokens,
            completion_tokens=payload.completion_tokens,
            api_calls_count=payload.api_calls_count,
            api_cost_usd=payload.api_cost_usd,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    resp = UsageLogResponse.model_validate(log_entry)
    resp.governance_triggered = actions
    return resp


@router.post("/governance/scan-zombies", response_model=list[AgentResponse], tags=["Telemetry & FinOps"])
def trigger_zombie_scan(
    inactive_days: int = Query(default=30, ge=1, le=365),
    prod_only: bool = Query(default=True),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    flagged = scan_and_flag_zombie_agents(db, tenant, inactive_days=inactive_days, prod_only=prod_only)
    return [AgentResponse.model_validate(a) for a in flagged]


@router.post("/agents/{agent_id}/reclaim", response_model=AgentResponse, tags=["AI Agent Inventory"])
def reclaim_agent_license(
    agent_id: str,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    agent = (
        db.query(AIAgentInventory)
        .filter(AIAgentInventory.id == agent_id, AIAgentInventory.tenant_id == tenant.id)
        .first()
    )
    if not agent:
        raise HTTPException(status_code=404, detail="AI Agent not found.")
    if agent.status == "RECLAIMED":
        raise HTTPException(status_code=400, detail="Agent license is already reclaimed.")

    return reclaim_zombie_agent_license(db, tenant, agent)


@router.post("/agents/{agent_id}/unfreeze", response_model=AgentResponse, tags=["AI Agent Inventory"])
def unfreeze_agent(
    agent_id: str,
    new_monthly_quota_usd: Decimal | None = Query(default=None, gt=0),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    agent = (
        db.query(AIAgentInventory)
        .filter(AIAgentInventory.id == agent_id, AIAgentInventory.tenant_id == tenant.id)
        .first()
    )
    if not agent:
        raise HTTPException(status_code=404, detail="AI Agent not found.")

    agent.status = "ACTIVE"
    agent.frozen_reason = None
    if new_monthly_quota_usd is not None:
        agent.monthly_quota_usd = new_monthly_quota_usd
    db.commit()
    db.refresh(agent)
    return agent


@router.get("/governance/actions", response_model=list[GovernanceActionResponse], tags=["Telemetry & FinOps"])
def list_governance_actions(
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    return (
        db.query(FinOpsGovernanceAction)
        .filter(FinOpsGovernanceAction.tenant_id == tenant.id)
        .order_by(FinOpsGovernanceAction.created_at.desc())
        .all()
    )


@router.get("/reports/executive-summary", response_model=ExecutiveFinOpsSummary, tags=["Executive Reporting"])
def executive_summary(
    billing_period: str = Query(default_factory=current_billing_period, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    return build_executive_summary(db, tenant, billing_period)
