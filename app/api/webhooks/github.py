import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, Request, Response, status

from app.api import deps
from app.core.entities.review import Review, ReviewStatus, ReviewTargetType
from app.core.exceptions import UnauthorizedError, ValidationError
from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.repository_repository import RepositoryRepositoryPort
from app.core.ports.review_repository import ReviewRepositoryPort
from app.core.ports.task_queue import TaskQueuePort

router = APIRouter(prefix="/webhooks/github", tags=["webhooks"])

_HANDLED_EVENTS = {"pull_request"}
_HANDLED_ACTIONS = {"opened", "synchronize"}
_SYSTEM_ACTOR_SSO_SUBJECT = "system:github-webhook"


def _verify_signature(payload: bytes, signature: str, secret: str) -> bool:
    if not signature.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", signature)


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def receive_webhook(
    request: Request,
    response: Response,
    repositories: RepositoryRepositoryPort = Depends(deps.get_repository_repository),
    reviews: ReviewRepositoryPort = Depends(deps.get_review_repository),
    user_repository: UserRepositoryPort = Depends(deps.get_user_repository),
    task_queue: TaskQueuePort = Depends(deps.get_task_queue),
    webhook_secret: str = Depends(deps.get_webhook_secret),
    x_hub_signature_256: str = Header(default=""),
    x_github_event: str = Header(default=""),
    x_github_delivery: str = Header(default=""),
) -> dict[str, bool]:
    raw_body = await request.body()

    if not _verify_signature(raw_body, x_hub_signature_256, webhook_secret):
        raise UnauthorizedError("invalid webhook signature")

    try:
        payload: dict[str, Any] = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise ValidationError("malformed webhook JSON payload") from exc

    action = payload.get("action", "")
    if x_github_event not in _HANDLED_EVENTS or action not in _HANDLED_ACTIONS:
        response.status_code = status.HTTP_200_OK
        return {"accepted": False}

    repo_payload = payload["repository"]
    owner = repo_payload["owner"]["login"]
    name = repo_payload["name"]
    repository = await repositories.get_by_owner_and_name(owner, name)
    if repository is None:
        response.status_code = status.HTTP_200_OK
        return {"accepted": False}

    pr_payload = payload["pull_request"]
    pr_number = pr_payload["number"]
    head_sha = pr_payload["head"]["sha"]
    branch = pr_payload["head"]["ref"]

    # Idempotent per (repository_id, pr_number, head_sha) — FR-CORE-01. A
    # re-delivered webhook for an already-reviewed commit (GitHub does
    # redeliver) is a no-op, not a duplicate review.
    existing = await reviews.find_by_pr_head_sha(repository.id, pr_number, head_sha)
    if existing is not None:
        return {"accepted": True}

    system_actor = await user_repository.get_or_create_by_sso_subject(
        sso_subject=_SYSTEM_ACTOR_SSO_SUBJECT,
        email="",
        display_name="GitHub Webhook",
    )
    review = await reviews.create(
        Review(
            # id is a throwaway placeholder: SqlAlchemyReviewRepository.create()
            # never reads it — the real id comes from the DB's server-side
            # uuid_generate_v7() default and is what _to_entity() returns.
            id=uuid4(),
            repository_id=repository.id,
            requested_by=system_actor.id,
            target_type=ReviewTargetType.PULL_REQUEST,
            status=ReviewStatus.QUEUED,
            started_at=datetime.now(UTC),
            pull_request_number=pr_number,
            branch=branch,
            head_sha=head_sha,
        )
    )
    await task_queue.enqueue_job(
        "run_pr_review",
        queue_name="reviews.pr",
        review_id=str(review.id),
        repository_id=str(repository.id),
    )
    return {"accepted": True}
