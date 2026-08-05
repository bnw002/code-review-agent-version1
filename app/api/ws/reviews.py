from uuid import UUID

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.api import deps
from app.core.exceptions import NotFoundError, UnauthorizedError
from app.core.ports.events import EventPublisherPort

router = APIRouter()


@router.websocket("/ws/reviews/{review_id}")
async def review_progress_socket(
    websocket: WebSocket,
    review_id: UUID,
    token: str,
    events: EventPublisherPort = Depends(deps.get_event_publisher),
) -> None:
    """Live review-progress relay (SPEC §15.4/§17.7) — closes with
    `4401`/`4404` for auth failure / not-found rather than silently
    accepting the connection regardless, per SPEC's documented close
    codes. The frontend (`reviewSocket.ts`) falls back to polling
    `GET /api/v1/reviews/{id}` on any *other* close reason, but treats
    these two as terminal errors to surface, not to retry past."""
    try:
        deps.get_jwt_validator().validate(token)
    except UnauthorizedError:
        await websocket.close(code=4401)
        return

    try:
        await deps.resolve_repository_id_for_review(review_id)
    except NotFoundError:
        await websocket.close(code=4404)
        return

    await websocket.accept()
    try:
        async for update in events.subscribe(f"review.{review_id}"):
            await websocket.send_json(update)
    except WebSocketDisconnect:
        pass
