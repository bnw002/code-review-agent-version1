import inspect

from app.core import exceptions as exc_module
from app.core.exceptions import (
    CRAError,
    DatabaseConnectionError,
    DatabaseError,
    DatabaseTimeoutError,
    ExternalServiceError,
    GitHubAuthError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubServiceError,
    LLMInvalidResponseError,
    LLMRateLimitError,
    LLMServiceError,
    LLMTimeoutError,
    MCPServiceError,
    MCPUnavailableError,
)


def _all_craerror_subclasses() -> list[type[CRAError]]:
    return [
        obj
        for _, obj in inspect.getmembers(exc_module, inspect.isclass)
        if issubclass(obj, CRAError)
    ]


def test_every_craerror_subtype_has_documented_status() -> None:
    subclasses = _all_craerror_subclasses()
    assert len(subclasses) >= 20
    for cls in subclasses:
        assert isinstance(cls.http_status, int)
        assert isinstance(cls.error_code, str) and cls.error_code


def test_github_llm_mcp_database_subtrees_present() -> None:
    assert issubclass(GitHubServiceError, ExternalServiceError)
    assert issubclass(GitHubAuthError, GitHubServiceError)
    assert issubclass(GitHubRateLimitError, GitHubServiceError)
    assert issubclass(GitHubNotFoundError, GitHubServiceError)

    assert issubclass(LLMServiceError, ExternalServiceError)
    assert issubclass(LLMTimeoutError, LLMServiceError)
    assert issubclass(LLMInvalidResponseError, LLMServiceError)
    assert issubclass(LLMRateLimitError, LLMServiceError)

    assert issubclass(MCPServiceError, ExternalServiceError)
    assert issubclass(MCPUnavailableError, MCPServiceError)

    assert issubclass(DatabaseError, ExternalServiceError)
    assert issubclass(DatabaseTimeoutError, DatabaseError)
    assert issubclass(DatabaseConnectionError, DatabaseError)
