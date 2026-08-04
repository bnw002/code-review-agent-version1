from pathlib import Path

import pytest
import yaml

from app.prompts.manager import PromptManager, PromptTemplateError

_LIBRARY_DIR = Path(__file__).parent.parent.parent / "app" / "prompts" / "library"


def test_all_required_templates_load() -> None:
    manager = PromptManager(_LIBRARY_DIR)
    assert len(manager._templates) == len(PromptManager.REQUIRED_TEMPLATES)


def test_refactoring_template_present() -> None:
    manager = PromptManager(_LIBRARY_DIR)
    rendered = manager.render("refactoring.v1", diff="+ x = 1")
    assert rendered.system
    assert rendered.messages[0]["content"]


def test_malformed_template_fails_at_construction(tmp_path: Path) -> None:
    for name in PromptManager.REQUIRED_TEMPLATES:
        (tmp_path / f"{name}.yaml").write_text(
            yaml.safe_dump({"system": "s", "user_template": "u {diff}"}),
            encoding="utf-8",
        )
    # Corrupt exactly one required template — missing user_template key.
    (tmp_path / "refactoring.v1.yaml").write_text(
        yaml.safe_dump({"system": "s"}), encoding="utf-8"
    )

    with pytest.raises(PromptTemplateError):
        PromptManager(tmp_path)


def test_parse_action_rejects_json_array() -> None:
    manager = PromptManager(_LIBRARY_DIR)
    with pytest.raises(PromptTemplateError):
        manager.parse_action("[1, 2, 3]")


def test_parse_findings_rejects_json_object() -> None:
    manager = PromptManager(_LIBRARY_DIR)
    with pytest.raises(PromptTemplateError):
        manager.parse_findings('{"not": "an array"}')


def test_parse_findings_strips_fenced_code_block() -> None:
    manager = PromptManager(_LIBRARY_DIR)
    content = '```json\n[{"file_path": "a.py"}]\n```'
    assert manager.parse_findings(content) == [{"file_path": "a.py"}]
