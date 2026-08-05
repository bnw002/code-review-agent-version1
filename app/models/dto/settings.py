from typing import Any

from pydantic import BaseModel


class GlobalSettingsRequest(BaseModel):
    llm_provider: str | None = None
    llm_model: str | None = None
    notifications_enabled: bool | None = None


class LLMSettingsView(BaseModel):
    provider: str
    model: str


class GitHubSettingsView(BaseModel):
    connected: bool


class GlobalSettingsResponse(BaseModel):
    llm: LLMSettingsView
    github: GitHubSettingsView
    notifications_enabled: bool

    @classmethod
    def from_stored(
        cls,
        stored: dict[str, Any],
        *,
        default_llm_model: str,
        github_app_configured: bool,
    ) -> "GlobalSettingsResponse":
        # Secrets (API keys, private keys) are never read from `stored`
        # (the settings_repository never persists them — `set_global`
        # only accepts the three overridable fields in
        # `GlobalSettingsRequest`) and never surfaced here; the caller
        # passes only the two non-secret process-config values this DTO
        # needs, rather than the whole `Settings` object — `app.models`
        # sits below `app.config` in the layers contract (SPEC §7.3.4),
        # so this module can't import `app.config` itself.
        return cls(
            llm=LLMSettingsView(
                provider=stored.get("llm_provider", "openai-compatible"),
                model=stored.get("llm_model", default_llm_model),
            ),
            github=GitHubSettingsView(connected=github_app_configured),
            notifications_enabled=stored.get("notifications_enabled", True),
        )
