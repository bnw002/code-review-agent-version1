import os

import pytest
from pydantic import ValidationError

from app.config.settings import Settings


def test_missing_required_field_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("CRA_"):
            monkeypatch.delenv(key, raising=False)

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None)

    missing_sections = {error["loc"][0] for error in exc_info.value.errors()}
    assert {"database", "llm", "github", "mcp", "security"} <= missing_sections
