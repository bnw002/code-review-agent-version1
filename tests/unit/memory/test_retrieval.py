import pytest

from app.core.exceptions import MissingTenantScopeError
from app.memory.retrieval import MemoryRetrieval


async def test_unscoped_query_raises_before_touching_the_session() -> None:
    # `session=None` would blow up on first use if this method ever
    # reached a query without checking `repository_id` first — passing it
    # here proves the guard is structural (SPEC §10.4), not just a
    # convention call sites are expected to follow.
    retrieval = MemoryRetrieval(session=None)  # type: ignore[arg-type]

    with pytest.raises(MissingTenantScopeError):
        await retrieval.search(None, query_embedding=[0.1] * 1536, top_k=10)
