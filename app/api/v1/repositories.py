from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, status

from app.api import deps
from app.core.entities.repository import Repository
from app.core.entities.user import User
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.github_integration import GitHubIntegrationPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.core.ports.stats_service import StatsServicePort
from app.models.dto.repository import (
    BranchListResponse,
    PullRequestItem,
    PullRequestListResponse,
    RepositoryCreateRequest,
    RepositoryListResponse,
    RepositoryResponse,
    RepositoryStatsResponse,
)
from app.security.rbac import require_platform_admin

router = APIRouter(prefix="/repositories", tags=["repositories"])


@router.post("", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
@require_platform_admin()
async def register_repository(
    payload: RepositoryCreateRequest,
    current_user: User = Depends(deps.get_current_user),
    audit_log: AuditLogPort = Depends(deps.get_audit_log),
    repositories: RepositoryRepositoryPort = Depends(deps.get_repository_repository),
    github: GitHubIntegrationPort = Depends(deps.get_github_integration),
) -> RepositoryResponse:
    existing = await repositories.get_by_owner_and_name(payload.owner, payload.name)
    if existing is not None:
        raise ConflictError(f"{payload.owner}/{payload.name} is already registered")

    try:
        await github.get_installation_token(payload.installation_id)
    except Exception as exc:
        # 422, not ValidationError's class-default 400 — Plan CRA-P3-04's
        # literal acceptance criterion for this specific business rule.
        raise ValidationError(
            f"GitHub App is not installed on {payload.owner}/{payload.name} "
            f"(installation_id={payload.installation_id})",
            http_status=422,
        ) from exc

    repository = await repositories.create(
        Repository(
            # id/created_at are throwaway placeholders: SqlAlchemyRepositoryRepository
            # .create() never reads them — the DB's own defaults (uuid_generate_v7(),
            # server_default=func.now()) are what the returned entity actually carries.
            id=uuid4(),
            owner=payload.owner,
            name=payload.name,
            default_branch=payload.default_branch,
            installation_id=payload.installation_id,
            created_at=datetime.now(UTC),
        )
    )
    return RepositoryResponse.from_entity(repository)


@router.get("", response_model=RepositoryListResponse)
async def list_repositories(
    search: str | None = None,
    current_user: User = Depends(deps.get_current_user),
    repositories: RepositoryRepositoryPort = Depends(deps.get_repository_repository),
) -> RepositoryListResponse:
    items = await repositories.list_all(search=search)
    return RepositoryListResponse(
        items=[RepositoryResponse.from_entity(r) for r in items]
    )


async def _get_or_404(
    repositories: RepositoryRepositoryPort, repository_id: UUID
) -> Repository:
    repository = await repositories.get(repository_id)
    if repository is None:
        raise NotFoundError(f"repository {repository_id} not found")
    return repository


@router.get("/{repository_id}/branches", response_model=BranchListResponse)
async def list_branches(
    repository_id: UUID,
    repositories: RepositoryRepositoryPort = Depends(deps.get_repository_repository),
    github: GitHubIntegrationPort = Depends(deps.get_github_integration),
    current_user: User = Depends(deps.get_current_user),
) -> BranchListResponse:
    repository = await _get_or_404(repositories, repository_id)
    try:
        branches = await github.list_branches(
            repository.installation_id, repository.owner, repository.name
        )
    except Exception:
        # Unlike POST /repositories (a one-time registration action where
        # a broken GitHub App installation is itself the thing being
        # reported, as a 422), this is a browse/list route — the
        # repository is already registered, so a GitHub-side failure
        # (invalid/expired App credentials, rate limit, network) degrades
        # to "no branches to show" rather than a 500, the same
        # fail-open-to-empty pattern this codebase already uses for
        # config-fetch and per-engine review failures.
        return BranchListResponse(items=[])
    return BranchListResponse(items=branches)


@router.get("/{repository_id}/pull-requests", response_model=PullRequestListResponse)
async def list_pull_requests(
    repository_id: UUID,
    state: str = "open",
    repositories: RepositoryRepositoryPort = Depends(deps.get_repository_repository),
    github: GitHubIntegrationPort = Depends(deps.get_github_integration),
    current_user: User = Depends(deps.get_current_user),
) -> PullRequestListResponse:
    repository = await _get_or_404(repositories, repository_id)
    try:
        prs = await github.list_pull_requests(
            repository.installation_id, repository.owner, repository.name, state=state
        )
    except Exception:
        # See list_branches above for why this degrades to empty rather
        # than a 500.
        return PullRequestListResponse(items=[])
    return PullRequestListResponse(
        items=[
            PullRequestItem(
                number=int(pr["number"]),
                title=str(pr["title"]),
                author=str(pr["author"]),
                # `.get`, not `[...]`, unlike the required fields above —
                # see PullRequestItem.branch's own comment for why this one
                # field can't assume every GitHubIntegrationPort
                # implementation supplies it.
                branch=str(pr["branch"]) if pr.get("branch") is not None else None,
            )
            for pr in prs
        ]
    )


@router.get("/{repository_id}/stats", response_model=RepositoryStatsResponse)
async def get_repository_stats(
    repository_id: UUID,
    window_days: int = 90,
    stats_service: StatsServicePort = Depends(deps.get_stats_service),
    current_user: User = Depends(deps.get_current_user),
) -> RepositoryStatsResponse:
    stats = await stats_service.compute(repository_id, window_days=window_days)
    return RepositoryStatsResponse(**stats)
