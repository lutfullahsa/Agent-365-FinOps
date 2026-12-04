from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.models import (
    Tenant,
    DepartmentBudget,
    AIAgentInventory,
    AgentUsageLog,
    FinOpsGovernanceAction,
)


def get_bulk_token_spend_map(db: Session, tenant_id: str, billing_period: str) -> dict[str, Decimal]:
    """Fetches token spend for all tenant agents in a single GROUP BY query (eliminates N+1)."""
    rows = (
        db.query(
            AgentUsageLog.agent_id,
            func.coalesce(func.sum(AgentUsageLog.api_cost_usd), Decimal("0.000000")),
        )
        .filter(
            AgentUsageLog.tenant_id == tenant_id,
            AgentUsageLog.billing_period == billing_period,
        )
        .group_by(AgentUsageLog.agent_id)
        .all()
    )
    return {agent_id: Decimal(str(total)) for agent_id, total in rows}


def calculate_agent_spend(agent: AIAgentInventory, token_spend: Decimal) -> Decimal:
    """Computes hybrid spend (active seat licenses + token API spend) for an agent."""
    license_spend = (
        Decimal("0.000000")
        if agent.status == "RECLAIMED"
        else Decimal(str(agent.monthly_license_cost_usd)) * Decimal(agent.seat_count)
    )
    return (license_spend + token_spend).quantize(Decimal("0.000001"))


def get_department_period_spend(db: Session, tenant_id: str, dept_id: str, billing_period: str) -> Decimal:
    """Aggregates total monthly spend across all agents in a department without N+1 queries."""
    agents = (
        db.query(AIAgentInventory)
        .filter(AIAgentInventory.tenant_id == tenant_id, AIAgentInventory.department_id == dept_id)
        .all()
    )
    token_map = get_bulk_token_spend_map(db, tenant_id, billing_period)
    total = sum(
        (calculate_agent_spend(a, token_map.get(a.id, Decimal("0.000000"))) for a in agents),
        Decimal("0.000000"),
    )
    return total.quantize(Decimal("0.000001"))


def ingest_usage_and_enforce_governance(
    db: Session,
    tenant: Tenant,
    agent: AIAgentInventory,
    billing_period: str,
    prompt_tokens: int,
    completion_tokens: int,
    api_calls_count: int,
    api_cost_usd: Decimal,
) -> tuple[AgentUsageLog, list[str]]:
    """Records token telemetry and enforces agent & department budget guardrails in real time."""
    if agent.status in ("FROZEN", "RECLAIMED"):
        raise ValueError(f"Agent '{agent.agent_slug}' is {agent.status}: {agent.frozen_reason or 'Blocked by FinOps policy'}")

    if agent.department and agent.department.is_frozen:
        raise ValueError(f"Department '{agent.department.department_code}' is FROZEN due to budget limit.")

    log_entry = AgentUsageLog(
        tenant_id=tenant.id,
        agent_id=agent.id,
        billing_period=billing_period,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        api_calls_count=api_calls_count,
        api_cost_usd=api_cost_usd,
    )
    agent.last_active_at = datetime.now(timezone.utc)
    if agent.status == "ZOMBIE":
        agent.status = "ACTIVE"

    db.add(log_entry)
    db.flush()

    triggered_actions: list[str] = []
    token_map = get_bulk_token_spend_map(db, tenant.id, billing_period)
    agent_spend = calculate_agent_spend(agent, token_map.get(agent.id, Decimal("0.000000")))

    if agent_spend >= Decimal(str(agent.monthly_quota_usd)):
        agent.status = "FROZEN"
        agent.frozen_reason = f"Monthly quota (${agent.monthly_quota_usd:.2f}) exceeded (${agent_spend:.2f})."
        db.add(
            FinOpsGovernanceAction(
                tenant_id=tenant.id,
                agent_id=agent.id,
                department_id=agent.department_id,
                billing_period=billing_period,
                action_type="AGENT_FROZEN",
                severity="CRITICAL",
                message_en=f"Agent '{agent.agent_name}' auto-frozen at ${agent_spend:.2f} / ${agent.monthly_quota_usd:.2f}.",
                message_tr=f"'{agent.agent_name}' ajanı ${agent_spend:.2f} / ${agent.monthly_quota_usd:.2f} kotasını aştığı için otomatik donduruldu.",
            )
        )
        triggered_actions.append("AGENT_FROZEN")

    if agent.department:
        dept = agent.department
        dept_spend = get_department_period_spend(db, tenant.id, dept.id, billing_period)
        util_pct = (dept_spend / Decimal(str(dept.monthly_budget_usd))) * Decimal("100")

        if util_pct >= Decimal(str(dept.freeze_threshold_pct)) and dept.auto_freeze_enabled and not dept.is_frozen:
            dept.is_frozen = True
            db.add(
                FinOpsGovernanceAction(
                    tenant_id=tenant.id,
                    department_id=dept.id,
                    billing_period=billing_period,
                    action_type="DEPT_FROZEN",
                    severity="CRITICAL",
                    message_en=f"Department '{dept.department_name}' reached {util_pct:.1f}% budget and was auto-frozen.",
                    message_tr=f"'{dept.department_name}' departmanı bütçenin %{util_pct:.1f} seviyesine ulaştı ve otomatik donduruldu.",
                )
            )
            triggered_actions.append("DEPT_FROZEN")
        elif util_pct >= Decimal(str(dept.warning_threshold_pct)) and dept.last_warned_period != billing_period:
            dept.last_warned_period = billing_period
            db.add(
                FinOpsGovernanceAction(
                    tenant_id=tenant.id,
                    department_id=dept.id,
                    billing_period=billing_period,
                    action_type="BUDGET_WARNING",
                    severity="WARNING",
                    message_en=f"Department '{dept.department_name}' crossed {util_pct:.1f}% of monthly budget.",
                    message_tr=f"'{dept.department_name}' departmanı aylık bütçesinin %{util_pct:.1f} sınırını aştı.",
                )
            )
            triggered_actions.append("BUDGET_WARNING")

    db.commit()
    db.refresh(log_entry)
    return log_entry, triggered_actions
def scan_and_flag_zombie_agents(
    db: Session,
    tenant: Tenant,
    inactive_days: int | None = None,
    prod_only: bool = True,
) -> list[AIAgentInventory]:
    """Detects idle licensed agents (zombies) and logs monthly FinOps savings opportunities."""
    threshold_days = inactive_days or settings.ZOMBIE_AGENT_INACTIVE_DAYS
    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=threshold_days)

    query = db.query(AIAgentInventory).filter(
        AIAgentInventory.tenant_id == tenant.id,
        AIAgentInventory.status == "ACTIVE",
        AIAgentInventory.last_active_at < cutoff_dt,
    )
    if prod_only:
        query = query.filter(AIAgentInventory.environment == "PROD")

    candidates = query.all()
    newly_flagged: list[AIAgentInventory] = []

    for agent in candidates:
        monthly_waste = (Decimal(str(agent.monthly_license_cost_usd)) * Decimal(agent.seat_count)).quantize(
            Decimal("0.000001")
        )
        agent.status = "ZOMBIE"
        db.add(
            FinOpsGovernanceAction(
                tenant_id=tenant.id,
                agent_id=agent.id,
                department_id=agent.department_id,
                action_type="ZOMBIE_DETECTED",
                severity="WARNING",
                estimated_monthly_savings_usd=monthly_waste,
                message_en=f"Zombie agent '{agent.agent_name}' inactive >{threshold_days}d. Reclaim saves ${monthly_waste:.2f}/mo.",
                message_tr=f"'{agent.agent_name}' ajanı {threshold_days} günden fazladır atıl (zombi). Lisans iptali ayda ${monthly_waste:.2f} tasarruf sağlar.",
            )
        )
        newly_flagged.append(agent)

    if newly_flagged:
        db.commit()
    return newly_flagged


def reclaim_zombie_agent_license(db: Session, tenant: Tenant, agent: AIAgentInventory) -> AIAgentInventory:
    """Reclaims an idle/zombie agent license, realizing permanent monthly FinOps savings."""
    saved_amount = (Decimal(str(agent.monthly_license_cost_usd)) * Decimal(agent.seat_count)).quantize(
        Decimal("0.000001")
    )
    agent.status = "RECLAIMED"
    agent.frozen_reason = f"License reclaimed by FinOps admin (Saved ${saved_amount:.2f}/mo)."

    db.add(
        FinOpsGovernanceAction(
            tenant_id=tenant.id,
            agent_id=agent.id,
            department_id=agent.department_id,
            action_type="LICENSE_RECLAIMED",
            severity="INFO",
            estimated_monthly_savings_usd=saved_amount,
            is_resolved=True,
            message_en=f"Reclaimed license for '{agent.agent_name}', realizing ${saved_amount:.2f}/mo savings.",
            message_tr=f"'{agent.agent_name}' ajanının lisansı iptal edilerek ayda ${saved_amount:.2f} kalıcı tasarruf sağlandı.",
        )
    )
    db.commit()
    db.refresh(agent)
    return agent


def build_executive_summary(db: Session, tenant: Tenant, billing_period: str) -> dict:
    """Builds C-level FinOps governance & cost optimization summary for the tenant."""
    agents = db.query(AIAgentInventory).filter(AIAgentInventory.tenant_id == tenant.id).all()

    total_license = sum(
        (Decimal(str(a.monthly_license_cost_usd)) * Decimal(a.seat_count) for a in agents if a.status != "RECLAIMED"),
        Decimal("0.000000"),
    )
    realized_savings = sum(
        (Decimal(str(a.monthly_license_cost_usd)) * Decimal(a.seat_count) for a in agents if a.status == "RECLAIMED"),
        Decimal("0.000000"),
    )
    token_map = get_bulk_token_spend_map(db, tenant.id, billing_period)
    total_token = sum(token_map.values(), Decimal("0.000000"))

    combined = (total_license + total_token).quantize(Decimal("0.000001"))
    global_budget = Decimal(str(tenant.monthly_global_budget_usd))
    util_pct = float((combined / global_budget) * Decimal("100")) if global_budget > 0 else 0.0

    zombie_agents = [a for a in agents if a.status == "ZOMBIE"]
    potential_savings = sum(
        (Decimal(str(a.monthly_license_cost_usd)) * Decimal(a.seat_count) for a in zombie_agents),
        Decimal("0.000000"),
    ).quantize(Decimal("0.000001"))

    unresolved_alerts = (
        db.query(func.count(FinOpsGovernanceAction.id))
        .filter(FinOpsGovernanceAction.tenant_id == tenant.id, FinOpsGovernanceAction.is_resolved.is_(False))
        .scalar()
    )

    return {
        "tenant_name": tenant.name,
        "billing_period": billing_period,
        "global_budget_usd": global_budget,
        "total_license_spend_usd": total_license.quantize(Decimal("0.000001")),
        "total_token_spend_usd": total_token.quantize(Decimal("0.000001")),
        "total_combined_spend_usd": combined,
        "budget_utilization_pct": round(util_pct, 2),
        "active_agents_count": sum(1 for a in agents if a.status == "ACTIVE"),
        "zombie_agents_count": len(zombie_agents),
        "frozen_agents_count": sum(1 for a in agents if a.status == "FROZEN"),
        "reclaimed_agents_count": sum(1 for a in agents if a.status == "RECLAIMED"),
        "potential_monthly_savings_usd": potential_savings,
        "realized_monthly_savings_usd": realized_savings.quantize(Decimal("0.000001")),
        "unresolved_alerts_count": unresolved_alerts or 0,
    }
