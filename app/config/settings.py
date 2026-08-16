from functools import lru_cache

from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseModel):
    # `dsn`: admin/migration identity (DDL privileges — Alembic uses this).
    # `app_dsn`: the restricted, non-superuser role the running application
    # itself connects as (app/api/deps.py) — the connection RLS actually
    # has to apply to. Deliberately separate: PostgreSQL superusers bypass
    # RLS unconditionally, so if the app ran queries via the same identity
    # that owns/migrates the schema, RLS would provide no protection at
    # all — confirmed by direct testing during Epic P3 (see migration
    # 0f74bcc48afb's changelog note).
    dsn: str
    app_dsn: str
    pool_size: int = 10
    pool_max_overflow: int = 10
    statement_timeout_s: int = 30


class RedisSettings(BaseModel):
    dsn: str
    max_connections: int = 50


class LLMSettings(BaseModel):
    provider_base_url: str
    api_key: SecretStr
    primary_model: str
    fallback_model: str
    embedding_model: str
    max_output_tokens: int = 4096
    default_timeout_s: int = 60


class GithubSettings(BaseModel):
    app_id: str
    private_key: SecretStr
    webhook_secret: SecretStr
    api_base_url: str = "https://api.github.com"
    # Manual-testing-only escape hatch — same spirit as `dev-jwks` standing
    # in for a real OIDC IdP (`scripts/dev_login.py`). Without a real
    # GitHub App installed anywhere, `app_id`/`private_key` are unusable
    # placeholders (see `.env.example`), so every branch/PR-list call
    # fails and silently degrades to empty (app/api/v1/repositories.py's
    # deliberate fail-open behavior) — correct for a real GitHub hiccup,
    # but it also means there is nothing to click through locally. Set
    # `CRA_GITHUB__USE_FAKE_INTEGRATION=true` to swap in
    # `app/tools/github/fake_integration.py`'s synthetic branches/PRs/diff
    # instead of ever calling MCP or the real GitHub REST API. Must never
    # be true outside local dev — `docker-compose.prod.yml` has no
    # equivalent override, same as `dev-jwks`.
    use_fake_integration: bool = False


class MCPSettings(BaseModel):
    server_url: str
    timeout_s: int = 20
    rate_limit_per_minute: int = 60


class MemorySettings(BaseModel):
    max_chunks_per_repository: int = 50000
    retention_months: int = 24
    retrieval_top_k: int = 8


class LoggingSettings(BaseModel):
    level: str = "INFO"
    debug_payloads: bool = False
    json_format: bool = False


class SecuritySettings(BaseModel):
    # jwks_url/audience: validate externally-issued OIDC JWTs from the org
    # identity provider (SPEC §19.9, JWKS-based — asymmetric, no shared
    # secret). jwt_secret: reserved for CRA's own internally-signed
    # tokens (SEC-02 service-to-service credentials), a separate concern
    # from validating user-facing OIDC tokens; not yet consumed by any
    # component as of Epic P2.
    jwks_url: str
    audience: str
    jwt_secret: SecretStr
    jwt_ttl_s: int = 3600
    rbac_roles_source: str = "database"


class ReviewSettings(BaseModel):
    max_wall_clock_s: int = 1800
    max_parallel_engines: int = 4
    max_cost_usd_per_review: float = 5.00


class FeatureFlagsSettings(BaseModel):
    enabled_engines: list[str] = ["security", "performance", "documentation"]
    enable_duplicate_detection: bool = False
    enable_auto_patch_suggestions: bool = False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CRA_", env_nested_delimiter="__", env_file=".env"
    )

    env: str = "local"
    database: DatabaseSettings
    redis: RedisSettings
    llm: LLMSettings
    github: GithubSettings
    mcp: MCPSettings
    memory: MemorySettings = MemorySettings()
    logging: LoggingSettings = LoggingSettings()
    security: SecuritySettings
    review: ReviewSettings = ReviewSettings()
    feature_flags: FeatureFlagsSettings = FeatureFlagsSettings()


@lru_cache
def get_settings() -> Settings:
    return Settings()
