import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from sqlalchemy import (
    String,
    Numeric,
    Integer,
    Boolean,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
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

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    monthly_global_budget_usd: Mapped[Decimal] = mapped_column(
        Numeric(14, 6), nullable=False, default=Decimal("5000.000000")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)

    departments: Mapped[list["DepartmentBudget"]] = relationship(
        "DepartmentBudget", back_populates="tenant", cascade="all, delete-orphan"
    )
    agents: Mapped[list["AIAgentInventory"]] = relationship(
        "AIAgentInventory", back_populates="tenant", cascade="all, delete-orphan"
    )


class DepartmentBudget(Base):
    """Department-level monthly budget, warning thresholds, and freeze controls."""
    __tablename__ = "department_budgets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "department_code", name="uq_tenant_dept_code"),
        UniqueConstraint("tenant_id", "id", name="uq_tenant_dept_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_code: Mapped[str] = mapped_column(String(50), nullable=False)
    department_name: Mapped[str] = mapped_column(String(120), nullable=False)
    monthly_budget_usd: Mapped[Decimal] = mapped_column(
        Numeric(14, 6), nullable=False, default=Decimal("1000.000000")
    )
    warning_threshold_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("80.00")
    )
    freeze_threshold_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("100.00")
    )
    auto_freeze_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_warned_period: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )

    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="departments")
    agents: Mapped[list["AIAgentInventory"]] = relationship("AIAgentInventory", back_populates="department")
class AIAgentInventory(Base):
    """Centralized inventory of enterprise AI agents, copilots, and MCP bots."""
    __tablename__ = "ai_agent_inventory"
    __table_args__ = (
        UniqueConstraint("tenant_id", "agent_slug", name="uq_tenant_agent_slug"),
        UniqueConstraint("tenant_id", "id", name="uq_tenant_agent_id"),
        Index("ix_agent_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey(f"{SCHEMA}.department_budgets.id", ondelete="SET NULL"), nullable=True, index=True
    )

    agent_name: Mapped[str] = mapped_column(String(150), nullable=False)
    agent_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    external_agent_id: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    environment: Mapped[str] = mapped_column(String(20), nullable=False, default="PROD")
    platform: Mapped[str] = mapped_column(String(60), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    billing_model: Mapped[str] = mapped_column(String(30), nullable=False, default="HYBRID")
    owner_email: Mapped[str] = mapped_column(String(150), nullable=False)

    seat_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    monthly_license_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(14, 6), nullable=False, default=Decimal("0.000000")
    )
    monthly_quota_usd: Mapped[Decimal] = mapped_column(
        Numeric(14, 6), nullable=False, default=Decimal("250.000000")
    )

    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")
    frozen_reason: Mapped[Optional[str]] = mapped_column(String(250), nullable=True)
    last_active_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)

    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="agents")
    department: Mapped[Optional["DepartmentBudget"]] = relationship("DepartmentBudget", back_populates="agents")
    usage_logs: Mapped[list["AgentUsageLog"]] = relationship(
        "AgentUsageLog", back_populates="agent", cascade="all, delete-orphan"
    )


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

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[str] = mapped_column(String(36), nullable=False)

    billing_period: Mapped[str] = mapped_column(String(7), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    api_calls_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    api_cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False, default=Decimal("0.000000"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)

    agent: Mapped["AIAgentInventory"] = relationship("AIAgentInventory", back_populates="usage_logs")


class FinOpsGovernanceAction(Base):
    """Audit trail for automated budget alerts, agent freezes, and zombie license savings."""
    __tablename__ = "finops_governance_actions"
    __table_args__ = (
        Index("ix_gov_tenant_resolved", "tenant_id", "is_resolved"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey(f"{SCHEMA}.tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey(f"{SCHEMA}.ai_agent_inventory.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey(f"{SCHEMA}.department_budgets.id", ondelete="SET NULL"), nullable=True
    )

    billing_period: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="WARNING")
    estimated_monthly_savings_usd: Mapped[Decimal] = mapped_column(
        Numeric(14, 6), nullable=False, default=Decimal("0.000000")
    )
    message_en: Mapped[str] = mapped_column(String(500), nullable=False)
    message_tr: Mapped[str] = mapped_column(String(500), nullable=False)
    is_resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
