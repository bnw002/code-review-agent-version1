from dataclasses import dataclass

from app.core.ports.access_control import UserRepositoryPort
from app.core.ports.audit_log import AuditLogPort
from app.core.ports.events import EventPublisherPort
from app.core.ports.llm_client import EmbeddingClientPort, LLMClientPort
from app.core.ports.review_repository import ReviewRepositoryPort


@dataclass(frozen=True, slots=True)
class Container:
    """DI composition-root shape (Scaffold §16.2 Trap 2). Fields are typed
    exclusively against `Protocol`s from `app.core.ports` — never a concrete
    class — so `app.core` never gains an outward dependency. Concrete
    wiring (instantiating `OpenAICompatibleClient`, repositories, etc.)
    happens only in `app/main.py` / `app/worker.py` / `app/scheduler.py`,
    the sole modules outside the layered import-linter contract."""

    review_repository: ReviewRepositoryPort
    llm_client: LLMClientPort
    embedding_client: EmbeddingClientPort
    user_repository: UserRepositoryPort
    event_publisher: EventPublisherPort
    audit_log: AuditLogPort
