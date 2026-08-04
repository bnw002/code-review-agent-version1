# Code Review Agent (CRA)

AI system that reviews GitHub Pull Requests, repositories, and files for
bugs, security issues, performance problems, code smells, duplication, and
documentation gaps — learning repository-specific patterns via persistent
memory.

Architecture: `Code_Review_Agent_SPEC.md`.
Delivery plan: `Code_Review_Agent_Implementation_Plan.md`.

## Local development

```bash
cp .env.example .env   # fill in real values before running anything beyond /health
uv sync
docker compose up
```

`GET http://localhost:8000/health` should return `{"status": "ok"}`.

Status: Phase 1 (Project Setup) in progress — see the Implementation Plan,
Epic P1, for current scope.