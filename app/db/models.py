import uuid
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    Column,
    String,
    Numeric,
    Integer,
    Boolean,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import relationship
from app.core.config import settings
from app.db.session import Base, UTCDateTime

SCHEMA = settings.DB_SCHEMA_NAME


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def generate_uuid() -> str:
    return str(uuid.uuid4())


class Tenant(Base):
    """Multi-tenant organization entity compatible with AegisData-Core."""
    __tablename__ = "tenants"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(150), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    api_key_hash = Column(String(64), unique=True, nullable=False, index=True)
    monthly_global_budget_usd = Column(Numeric(14, 6), nullable=False, default=Decimal("5000.000000"))
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)

    departments = relationship("DepartmentBudget", back_populates="tenant", cascade="all, delete-orphan")
    agents = relationship("AIAgentInventory", back_populates="tenant", cascade="all, delete-orphan")


class DepartmentBudget(Base):
    """Department-level monthly budget, warning thresholds, and freeze controls."""
    __tablename__ = "department_budgets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "department_code", name="uq_tenant_dept_code"),
        UniqueConstraint("tenant_id", "id", name="uq_tenant_dept_id"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    tenant_id = Column(String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    department_code = Column(String(50), nullable=False)
    department_name = Column(String(120), nullable=False)
    monthly_budget_usd = Column(Numeric(14, 6), nullable=False, default=Decimal("1000.000000"))
    warning_threshold_pct = Column(Numeric(5, 2), nullable=False, default=Decimal("80.00"))
    freeze_threshold_pct = Column(Numeric(5, 2), nullable=False, default=Decimal("100.00"))
    auto_freeze_enabled = Column(Boolean, nullable=False, default=True)
    is_frozen = Column(Boolean, nullable=False, default=False)
    last_warned_period = Column(String(7), nullable=True)  # Prevents duplicate alerts in same YYYY-MM
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False)

    tenant = relationship("Tenant", back_populates="departments")
    agents = relationship("AIAgentInventory", back_populates="department")
class AIAgentInventory(Base):
    """Centralized inventory of enterprise AI agents, copilots, and MCP bots."""
    __tablename__ = "ai_agent_inventory"
    __table_args__ = (
        UniqueConstraint("tenant_id", "agent_slug", name="uq_tenant_agent_slug"),
        UniqueConstraint("tenant_id", "id", name="uq_tenant_agent_id"),
        Index("ix_agent_tenant_status", "tenant_id", "status"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    tenant_id = Column(String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(String(36), ForeignKey(f"{SCHEMA}.department_budgets.id", ondelete="SET NULL"), nullable=True, index=True)

    agent_name = Column(String(150), nullable=False)
    agent_slug = Column(String(120), nullable=False)
    external_agent_id = Column(String(150), nullable=True)  # Entra ID / MCP Server ID / Azure Deployment ID
    environment = Column(String(20), nullable=False, default="PROD")  # PROD, STAGING, DEV
    platform = Column(String(60), nullable=False)  # M365_COPILOT, AZURE_OPENAI, ANTHROPIC_CLAUDE, CURSOR, CUSTOM_MCP
    model_name = Column(String(100), nullable=False)
    billing_model = Column(String(30), nullable=False, default="HYBRID")  # LICENSE_BASED, TOKEN_BASED, HYBRID
    owner_email = Column(String(150), nullable=False)

    seat_count = Column(Integer, nullable=False, default=1)
    monthly_license_cost_usd = Column(Numeric(14, 6), nullable=False, default=Decimal("0.000000"))
    monthly_quota_usd = Column(Numeric(14, 6), nullable=False, default=Decimal("250.000000"))

    status = Column(String(30), nullable=False, default="ACTIVE")  # ACTIVE, ZOMBIE, FROZEN, RECLAIMED
    frozen_reason = Column(String(250), nullable=True)
    last_active_at = Column(UTCDateTime, default=utc_now, nullable=False)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)

    tenant = relationship("Tenant", back_populates="agents")
    department = relationship("DepartmentBudget", back_populates="agents")
    usage_logs = relationship("AgentUsageLog", back_populates="agent", cascade="all, delete-orphan")


class AgentUsageLog(Base):
    """Granular token, request, and API cost telemetry per agent with strict tenant isolation."""
    __tablename__ = "agent_usage_logs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "agent_id"],
            [f"{SCHEMA}.ai_agent_inventory.tenant_id", f"{SCHEMA}.ai_agent_inventory.id"],
            ondelete="CASCADE",
            name="fk_usage_tenant_agent_strict",
        ),
        Index("ix_usage_tenant_period", "tenant_id", "billing_period"),
        Index("ix_usage_agent_period", "agent_id", "billing_period"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    tenant_id = Column(String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False)
    agent_id = Column(String(36), nullable=False)

    billing_period = Column(String(7), nullable=False)  # Format: YYYY-MM
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    api_calls_count = Column(Integer, nullable=False, default=1)
    api_cost_usd = Column(Numeric(14, 6), nullable=False, default=Decimal("0.000000"))
    recorded_at = Column(UTCDateTime, default=utc_now, nullable=False)

    agent = relationship("AIAgentInventory", back_populates="usage_logs")


class FinOpsGovernanceAction(Base):
    """Audit trail for automated budget alerts, agent freezes, and zombie license savings."""
    __tablename__ = "finops_governance_actions"
    __table_args__ = (
        Index("ix_gov_tenant_resolved", "tenant_id", "is_resolved"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    tenant_id = Column(String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(String(36), ForeignKey(f"{SCHEMA}.ai_agent_inventory.id", ondelete="SET NULL"), nullable=True)
    department_id = Column(String(36), ForeignKey(f"{SCHEMA}.department_budgets.id", ondelete="SET NULL"), nullable=True)

    billing_period = Column(String(7), nullable=True)
    action_type = Column(String(50), nullable=False)  # BUDGET_WARNING, AGENT_FROZEN, DEPT_FROZEN, ZOMBIE_DETECTED
    severity = Column(String(20), nullable=False, default="WARNING")  # INFO, WARNING, CRITICAL
    estimated_monthly_savings_usd = Column(Numeric(14, 6), nullable=False, default=Decimal("0.000000"))
    message_en = Column(String(500), nullable=False)
    message_tr = Column(String(500), nullable=False)
    is_resolved = Column(Boolean, nullable=False, default=False)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)
