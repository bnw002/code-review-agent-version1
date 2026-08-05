from typing import Any, Protocol


class SettingsRepositoryPort(Protocol):
    """Global (non-tenant-scoped) settings, persisted via
    `feature_flag_override` with `repository_id=NULL` (SPEC UI-10) —
    no dedicated settings table, per SPEC §16.8's note that new tables
    are added only when an existing one genuinely can't represent the
    data."""

    async def get_global(self) -> dict[str, Any]: ...

    async def set_global(self, values: dict[str, Any]) -> dict[str, Any]: ...
