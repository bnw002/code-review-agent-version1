from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.core.entities.repository import Repository


class RepositoryCreateRequest(BaseModel):
    owner: str
    name: str
    installation_id: str
    default_branch: str = "main"


class RepositoryResponse(BaseModel):
    id: UUID
    owner: str
    name: str
    default_branch: str
    installation_id: str
    status: str
    languages: list[str]
    created_at: datetime

    @classmethod
    def from_entity(cls, repository: Repository) -> "RepositoryResponse":
        return cls(
            id=repository.id,
            owner=repository.owner,
            name=repository.name,
            default_branch=repository.default_branch,
            installation_id=repository.installation_id,
            status=repository.status,
            languages=list(repository.languages),
            created_at=repository.created_at,
        )


class RepositoryListResponse(BaseModel):
    items: list[RepositoryResponse]


class BranchListResponse(BaseModel):
    items: list[str]


class PullRequestItem(BaseModel):
    number: int
    title: str
    author: str


class PullRequestListResponse(BaseModel):
    items: list[PullRequestItem]


class RepositoryStatsResponse(BaseModel):
    findings_by_category: dict[str, int]
    acceptance_rate: float | None
    window_days: int
