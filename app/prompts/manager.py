import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.core.exceptions import CRAError


class PromptTemplateError(CRAError):
    http_status = 500
    error_code = "prompt_template_error"


@dataclass(frozen=True, slots=True)
class RenderedPrompt:
    system: str
    messages: list[dict[str, str]]


class PromptManager:
    """Loads/validates the 6 v1 prompt templates (SPEC §18) at
    construction time — a malformed template fails app startup, not a
    live review (Plan `CRA-P4-04` AC)."""

    REQUIRED_TEMPLATES = {
        "react_planner.v1",
        "security_review.v1",
        "performance_review.v1",
        "documentation_review.v1",
        "refactoring.v1",
        "report_summary.v1",
    }

    def __init__(self, library_dir: Path) -> None:
        self._templates: dict[str, dict[str, str]] = {}
        for name in self.REQUIRED_TEMPLATES:
            path = library_dir / f"{name}.yaml"
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError) as exc:
                raise PromptTemplateError(
                    f"failed to load prompt template {name!r}: {exc}"
                ) from exc

            if (
                not isinstance(raw, dict)
                or "system" not in raw
                or "user_template" not in raw
            ):
                raise PromptTemplateError(
                    f"prompt template {name!r} missing required "
                    f"'system'/'user_template' keys"
                )
            self._templates[name] = raw

    def render(self, name: str, **kwargs: Any) -> RenderedPrompt:
        template = self._templates.get(name)
        if template is None:
            raise PromptTemplateError(f"unknown prompt template: {name!r}")
        user_content = template["user_template"].format(**kwargs)
        return RenderedPrompt(
            system=template["system"],
            messages=[{"role": "user", "content": user_content}],
        )

    def parse_action(self, content: str) -> dict[str, Any]:
        """Parses the ReAct planner's structured-output response (SPEC
        §18.3): a single JSON object (`{"action": ...}` or
        `{"final_answer": ...}`)."""
        parsed = self._parse_json(content)
        if not isinstance(parsed, dict):
            raise PromptTemplateError("expected a JSON object for an action, got array")
        return parsed

    def parse_findings(self, content: str) -> list[dict[str, Any]]:
        """Parses a review engine's structured-output response: a JSON
        array of finding objects (SPEC §18.4-18.7)."""
        parsed = self._parse_json(content)
        if not isinstance(parsed, list):
            raise PromptTemplateError("expected a JSON array of findings, got object")
        return parsed

    @staticmethod
    def _parse_json(content: str) -> Any:
        """A fenced code block around the JSON is tolerated and stripped —
        models frequently wrap structured output in ```json ... ``` even
        when told not to."""
        text = content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[len("json") :]
            text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise PromptTemplateError(f"could not parse JSON response: {exc}") from exc
