from datasketch import MinHash, MinHashLSH

from app.core.ports.llm_client import EmbeddingClientPort

_SHINGLE_SIZE = 5
_NUM_PERM = 128


class DuplicationDetector:
    """Two-phase duplicate/near-duplicate detection (SPEC §11.3 Duplicate
    Detector, AI-25): MinHash/LSH bucketing narrows candidate pairs to
    sub-quadratic time before the expensive embedding-similarity
    confirmation step runs only on LSH-flagged pairs, avoiding the O(n^2)
    full file-pair space (SPEC §5.6)."""

    def __init__(
        self,
        embedding_client: EmbeddingClientPort,
        *,
        lsh_threshold: float = 0.7,
        similarity_threshold: float = 0.92,
    ) -> None:
        self._embedding_client = embedding_client
        self._lsh_threshold = lsh_threshold
        self._similarity_threshold = similarity_threshold

    def _minhash(self, content: str) -> MinHash:
        mh = MinHash(num_perm=_NUM_PERM)
        shingles = {
            content[i : i + _SHINGLE_SIZE]
            for i in range(max(len(content) - _SHINGLE_SIZE + 1, 0))
        }
        for shingle in shingles:
            mh.update(shingle.encode())
        return mh

    async def find_duplicates(self, files: dict[str, str]) -> list[tuple[str, str]]:
        lsh = MinHashLSH(threshold=self._lsh_threshold, num_perm=_NUM_PERM)
        minhashes = {path: self._minhash(content) for path, content in files.items()}
        for path, mh in minhashes.items():
            lsh.insert(path, mh)

        candidate_pairs: set[tuple[str, str]] = set()
        for path, mh in minhashes.items():
            for match in lsh.query(mh):
                if match != path:
                    candidate_pairs.add(tuple(sorted((path, match))))

        if not candidate_pairs:
            return []

        confirmed: list[tuple[str, str]] = []
        for a, b in candidate_pairs:
            embeddings = await self._embedding_client.embed([files[a], files[b]])
            if (
                self._cosine_similarity(embeddings[0], embeddings[1])
                > self._similarity_threshold
            ):
                confirmed.append((a, b))
        return confirmed

    @staticmethod
    def _cosine_similarity(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b, strict=True))
        norm_a = sum(x * x for x in a) ** 0.5
        norm_b = sum(y * y for y in b) ** 0.5
        return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0
