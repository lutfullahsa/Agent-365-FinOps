from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Agent365 FinOps Shield"
    API_V1_PREFIX: str = "/api/v1"
    DATABASE_URL: str = "sqlite:///./agent365_finops.db"
    DB_SCHEMA_NAME: str = "schema_agent365"
    API_KEY_SALT: str = "aegis_agent365_default_salt_change_in_prod"

    DEFAULT_DEMO_TENANT_SLUG: str = "acme-corp-global"
    DEFAULT_DEMO_API_KEY: str = "a365_live_demo_key_9988776655"

    ZOMBIE_AGENT_INACTIVE_DAYS: int = 30
    DEFAULT_BUDGET_WARNING_PCT: float = 80.0
    DEFAULT_BUDGET_FREEZE_PCT: float = 100.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
