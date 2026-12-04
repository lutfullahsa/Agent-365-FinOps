from datetime import datetime
from decimal import Decimal
from typing import Optional, Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator


class DepartmentCreate(BaseModel):
    department_code: str = Field(..., min_length=2, max_length=50, pattern=r"^[A-Za-z0-9_-]+$", examples=["FIN-01"])
    department_name: str = Field(..., min_length=2, max_length=120, examples=["Corporate Finance"])
    monthly_budget_usd: Decimal = Field(..., gt=0, examples=[2500.00])
    warning_threshold_pct: Decimal = Field(default=Decimal("80.00"), ge=1, le=99)
    freeze_threshold_pct: Decimal = Field(default=Decimal("100.00"), ge=50, le=200)
    auto_freeze_enabled: bool = True

    @field_validator("department_code")
    @classmethod
    def normalize_code(cls, v: str) -> str:
        return v.strip().upper()


class DepartmentResponse(BaseModel):
    id: str
    tenant_id: str
    department_code: str
    department_name: str
    monthly_budget_usd: Decimal
    warning_threshold_pct: Decimal
    freeze_threshold_pct: Decimal
    auto_freeze_enabled: bool
    is_frozen: bool
    current_spend_usd: Decimal = Decimal("0.000000")
    utilization_pct: float = 0.0

    model_config = ConfigDict(from_attributes=True)


class AgentCreate(BaseModel):
    department_id: Optional[str] = None
    agent_name: str = Field(..., min_length=2, max_length=150, examples=["M365 Executive Copilot"])
    agent_slug: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$", examples=["m365-exec-copilot"])
    external_agent_id: Optional[str] = Field(default=None, max_length=150)
    environment: Literal["PROD", "STAGING", "DEV"] = "PROD"
    platform: Literal[
        "M365_COPILOT",
        "AZURE_OPENAI",
        "ANTHROPIC_CLAUDE",
        "CURSOR",
        "CUSTOM_MCP",
    ]
    model_name: str = Field(..., min_length=2, max_length=100, examples=["gpt-4o"])
    billing_model: Literal["LICENSE_BASED", "TOKEN_BASED", "HYBRID"] = "HYBRID"
    owner_email: str = Field(..., max_length=150, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", examples=["finops@acme.com"])
    seat_count: int = Field(default=1, ge=1)
    monthly_license_cost_usd: Decimal = Field(default=Decimal("0.00"), ge=0)
    monthly_quota_usd: Decimal = Field(default=Decimal("250.00"), gt=0)
class AgentResponse(BaseModel):
    id: str
    tenant_id: str
    department_id: Optional[str]
    agent_name: str
    agent_slug: str
    external_agent_id: Optional[str]
    environment: str
    platform: str
    model_name: str
    billing_model: str
    owner_email: str
    seat_count: int
    monthly_license_cost_usd: Decimal
    monthly_quota_usd: Decimal
    status: str
    frozen_reason: Optional[str]
    last_active_at: datetime
    current_month_spend_usd: Decimal = Decimal("0.000000")

    model_config = ConfigDict(from_attributes=True)


class UsageLogCreate(BaseModel):
    agent_id: str
    billing_period: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-12"])
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    api_calls_count: int = Field(default=1, ge=1)
    api_cost_usd: Decimal = Field(..., ge=0, examples=[14.50])


class UsageLogResponse(BaseModel):
    id: str
    tenant_id: str
    agent_id: str
    billing_period: str
    prompt_tokens: int
    completion_tokens: int
    api_calls_count: int
    api_cost_usd: Decimal
    recorded_at: datetime
    governance_triggered: list[str] = []

    model_config = ConfigDict(from_attributes=True)


class GovernanceActionResponse(BaseModel):
    id: str
    tenant_id: str
    agent_id: Optional[str]
    department_id: Optional[str]
    billing_period: Optional[str]
    action_type: str
    severity: str
    estimated_monthly_savings_usd: Decimal
    message_en: str
    message_tr: str
    is_resolved: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ExecutiveFinOpsSummary(BaseModel):
    tenant_name: str
    billing_period: str
    global_budget_usd: Decimal
    total_license_spend_usd: Decimal
    total_token_spend_usd: Decimal
    total_combined_spend_usd: Decimal
    budget_utilization_pct: float
    active_agents_count: int
    zombie_agents_count: int
    frozen_agents_count: int
    reclaimed_agents_count: int
    potential_monthly_savings_usd: Decimal
    realized_monthly_savings_usd: Decimal
    unresolved_alerts_count: int
