class CRAError(Exception):
    """Root of the CRA exception hierarchy (SPEC §20.3). `http_status` can
    be overridden per-instance where a specific business rule needs a
    different code than the subtype's class-level default — e.g. a
    repository registration naming an uninstalled GitHub App is a
    `ValidationError` semantically, but SPEC's own acceptance criterion
    for that specific case requires 422, not the class default 400."""

    http_status: int = 500
    error_code: str = "internal_error"

    def __init__(self, message: str = "", *, http_status: int | None = None) -> None:
        super().__init__(message)
        if http_status is not None:
            self.http_status = http_status


class ValidationError(CRAError):
    http_status = 400
    error_code = "validation_error"


class NotFoundError(CRAError):
    http_status = 404
    error_code = "not_found"


class PolicyError(CRAError):
    """Base for authorization/rate-limit style failures. `http_status`
    can be overridden per-instance (e.g. `CostBudgetExceededError` isn't
    itself an HTTP failure when raised inside a Worker task) — inherited
    from `CRAError.__init__` above."""

    http_status = 403
    error_code = "policy_error"


class ForbiddenError(PolicyError):
    http_status = 403
    error_code = "forbidden"


class RateLimitedError(PolicyError):
    http_status = 429
    error_code = "rate_limited"


class ConflictError(CRAError):
    http_status = 409
    error_code = "conflict"


class UnauthorizedError(CRAError):
    http_status = 401
    error_code = "unauthorized"


class MissingTenantScopeError(CRAError):
    http_status = 500
    error_code = "missing_tenant_scope"


class CostBudgetExceededError(PolicyError):
    # Not itself an HTTP failure when raised inside a Worker review task —
    # the orchestrator catches it and transitions the Review to
    # `partial_budget_exceeded` rather than surfacing an HTTP error.
    http_status = 200
    error_code = "cost_budget_exceeded"


class ExternalServiceError(CRAError):
    http_status = 502
    error_code = "external_service_error"


class GitHubServiceError(ExternalServiceError):
    error_code = "github_service_error"


class GitHubAuthError(GitHubServiceError):
    error_code = "github_auth_error"


class GitHubRateLimitError(GitHubServiceError):
    error_code = "github_rate_limit_error"


class GitHubNotFoundError(GitHubServiceError):
    http_status = 404
    error_code = "github_not_found"


class LLMServiceError(ExternalServiceError):
    error_code = "llm_service_error"


class LLMTimeoutError(LLMServiceError):
    error_code = "llm_timeout_error"


class LLMInvalidResponseError(LLMServiceError):
    error_code = "llm_invalid_response_error"


class LLMRateLimitError(LLMServiceError):
    error_code = "llm_rate_limit_error"


class MCPServiceError(ExternalServiceError):
    error_code = "mcp_service_error"


class MCPUnavailableError(MCPServiceError):
    http_status = 503
    error_code = "mcp_unavailable"


class DatabaseError(ExternalServiceError):
    error_code = "database_error"


class DatabaseTimeoutError(DatabaseError):
    http_status = 503
    error_code = "database_timeout"


class DatabaseConnectionError(DatabaseError):
    http_status = 503
    error_code = "database_connection_error"
