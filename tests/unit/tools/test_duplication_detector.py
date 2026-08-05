import time

from app.tools.duplication.detector import DuplicationDetector


class _FakeEmbeddingClient:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        # Identical text -> identical embedding, otherwise distinct —
        # enough for cosine-similarity confirmation to behave sensibly
        # without a real embedding model.
        return [[float(hash(text) % 997)] for text in texts]


def _make_files(count: int) -> dict[str, str]:
    files = {
        f"unique_{i}.py": f"def unique_function_{i}():\n    return {i}\n"
        for i in range(count)
    }
    # A genuine near-duplicate pair, byte-for-byte identical content
    # under a different filename.
    files["dup_a.py"] = "def shared_helper():\n    return 42\n" * 5
    files["dup_b.py"] = "def shared_helper():\n    return 42\n" * 5
    return files


async def test_finds_the_planted_duplicate_pair() -> None:
    detector = DuplicationDetector(_FakeEmbeddingClient())
    files = _make_files(50)

    duplicates = await detector.find_duplicates(files)

    assert ("dup_a.py", "dup_b.py") in duplicates


async def test_runs_in_sub_quadratic_time_on_a_500_file_fixture() -> None:
    """Plan CRA-P5-07 acceptance check. A naive O(n^2) full-pair embedding
    comparison over 500 files would be the thing this LSH pre-filter
    exists to avoid — bounding wall-clock time here catches a regression
    back to that, without asserting a specific complexity class."""
    detector = DuplicationDetector(_FakeEmbeddingClient())
    files = _make_files(500)

    start = time.monotonic()
    await detector.find_duplicates(files)
    elapsed = time.monotonic() - start

    assert elapsed < 5.0
