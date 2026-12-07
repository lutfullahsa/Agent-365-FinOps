from datetime import datetime, timedelta, timezone
from decimal import Decimal
from app.db.models import AIAgentInventory, DepartmentBudget


def test_health_and_auth_guardrails(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    unauth = client.get("/api/v1/departments", headers={"X-API-Key": "a365_invalid_key"})
    assert unauth.status_code == 401


def test_multi_tenant_isolation_and_idor_protection(client, tenant_alpha, tenant_beta):
    dept_res = client.post(
        "/api/v1/departments",
        json={
            "department_code": "ENG-01",
            "department_name": "Platform Engineering",
            "monthly_budget_usd": "10000.00",
        },
        headers=tenant_alpha["headers"],
    )
    assert dept_res.status_code == 201
    dept_id = dept_res.json()["id"]

    agent_res = client.post(
        "/api/v1/agents",
        json={
            "department_id": dept_id,
            "agent_name": "Alpha Private Copilot",
            "agent_slug": "alpha-private-copilot",
            "environment": "PROD",
            "platform": "CURSOR",
            "model_name": "cursor-fast-v1",
            "billing_model": "LICENSE_BASED",
            "owner_email": "sec@alpha.example",
            "seat_count": 5,
            "monthly_license_cost_usd": "200.00",
        },
        headers=tenant_alpha["headers"],
    )
    assert agent_res.status_code == 201
    alpha_agent_id = agent_res.json()["id"]

    beta_depts = client.get("/api/v1/departments", headers=tenant_beta["headers"]).json()
    assert len(beta_depts) == 0

    idor_reclaim = client.post(
        f"/api/v1/agents/{alpha_agent_id}/reclaim",
        headers=tenant_beta["headers"],
    )
    assert idor_reclaim.status_code == 404


def test_zombie_scan_prod_only_and_license_reclamation_savings(client, db_session, tenant_alpha):
    dept = DepartmentBudget(
        tenant_id=tenant_alpha["tenant"].id,
        department_code="MKT-01",
        department_name="Growth Marketing",
        monthly_budget_usd=Decimal("5000.000000"),
    )
    db_session.add(dept)
    db_session.commit()
    db_session.refresh(dept)

    stale_date = datetime.now(timezone.utc) - timedelta(days=45)
    prod_zombie = AIAgentInventory(
        tenant_id=tenant_alpha["tenant"].id,
        department_id=dept.id,
        agent_name="Legacy M365 Copilot Pack",
        agent_slug="legacy-m365-pack",
        environment="PROD",
        platform="M365_COPILOT",
        model_name="m365-copilot-enterprise",
        billing_model="LICENSE_BASED",
        owner_email="ops@alpha.example",
        seat_count=10,
        monthly_license_cost_usd=Decimal("300.000000"),
        status="ACTIVE",
        last_active_at=stale_date,
    )
    dev_sandbox = AIAgentInventory(
        tenant_id=tenant_alpha["tenant"].id,
        department_id=dept.id,
        agent_name="Dev Sandbox Agent",
        agent_slug="dev-sandbox-agent",
        environment="DEV",
        platform="CUSTOM_MCP",
        model_name="gpt-4o-mini",
        billing_model="TOKEN_BASED",
        owner_email="dev@alpha.example",
        seat_count=1,
        monthly_license_cost_usd=Decimal("0.000000"),
        status="ACTIVE",
        last_active_at=stale_date,
    )
    db_session.add_all([prod_zombie, dev_sandbox])
    db_session.commit()
    db_session.refresh(prod_zombie)

    scan_res = client.post("/api/v1/governance/scan-zombies", headers=tenant_alpha["headers"])
    assert scan_res.status_code == 200
    flagged = scan_res.json()
    assert len(flagged) == 1
    assert flagged[0]["id"] == prod_zombie.id

    reclaim_res = client.post(
        f"/api/v1/agents/{prod_zombie.id}/reclaim",
        headers=tenant_alpha["headers"],
    )
    assert reclaim_res.status_code == 200
    assert reclaim_res.json()["status"] == "RECLAIMED"
    assert Decimal(reclaim_res.json()["monthly_license_cost_usd"]) == Decimal("300.00")

    actions = client.get("/api/v1/governance/actions", headers=tenant_alpha["headers"]).json()
    reclaim_actions = [a for a in actions if a["action_type"] == "LICENSE_RECLAIMED"]
    assert len(reclaim_actions) == 1
    assert Decimal(reclaim_actions[0]["estimated_monthly_savings_usd"]) == Decimal("3000.00")
def test_budget_guardrail_warning_autofreeze_and_block(client, tenant_alpha):
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    dept_res = client.post(
        "/api/v1/departments",
        json={
            "department_code": "FIN-AI",
            "department_name": "Finance Automation",
            "monthly_budget_usd": "1000.00",
            "warning_threshold_pct": "80.0",
            "freeze_threshold_pct": "100.0",
            "auto_freeze_enabled": True,
        },
        headers=tenant_alpha["headers"],
    )
    assert dept_res.status_code == 201
    dept_id = dept_res.json()["id"]

    agent_res = client.post(
        "/api/v1/agents",
        json={
            "department_id": dept_id,
            "agent_name": "Claude Audit Bot",
            "agent_slug": "claude-audit-bot",
            "environment": "PROD",
            "platform": "ANTHROPIC_CLAUDE",
            "model_name": "claude-3-7-sonnet",
            "billing_model": "TOKEN_BASED",
            "owner_email": "finops@alpha.example",
            "seat_count": 1,
            "monthly_license_cost_usd": "0.00",
            "monthly_quota_usd": "1000.00",
        },
        headers=tenant_alpha["headers"],
    )
    assert agent_res.status_code == 201
    agent_id = agent_res.json()["id"]

    warn_usage = client.post(
        "/api/v1/usage",
        json={
            "agent_id": agent_id,
            "billing_period": period,
            "prompt_tokens": 50000,
            "completion_tokens": 20000,
            "api_calls_count": 40,
            "api_cost_usd": "850.00",
        },
        headers=tenant_alpha["headers"],
    )
    assert warn_usage.status_code == 201
    actions_after_warn = client.get("/api/v1/governance/actions", headers=tenant_alpha["headers"]).json()
    assert len(actions_after_warn) >= 1

    freeze_usage = client.post(
        "/api/v1/usage",
        json={
            "agent_id": agent_id,
            "billing_period": period,
            "prompt_tokens": 15000,
            "completion_tokens": 5000,
            "api_calls_count": 10,
            "api_cost_usd": "200.00",
        },
        headers=tenant_alpha["headers"],
    )
    assert freeze_usage.status_code == 201

    blocked_usage = client.post(
        "/api/v1/usage",
        json={
            "agent_id": agent_id,
            "billing_period": period,
            "prompt_tokens": 1000,
            "completion_tokens": 500,
            "api_calls_count": 1,
            "api_cost_usd": "10.00",
        },
        headers=tenant_alpha["headers"],
    )
    assert blocked_usage.status_code in (400, 403, 409)

    depts = client.get("/api/v1/departments", headers=tenant_alpha["headers"]).json()
    assert depts[0]["is_frozen"] is True

    agents_after = client.get("/api/v1/agents", headers=tenant_alpha["headers"]).json()
    assert agents_after[0]["status"] == "FROZEN"

    summary = client.get(
        "/api/v1/reports/executive-summary",
        params={"billing_period": period},
        headers=tenant_alpha["headers"],
    ).json()
    assert Decimal(summary["total_token_spend_usd"]) == Decimal("1050.00")
