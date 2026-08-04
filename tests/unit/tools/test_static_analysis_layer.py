from unittest.mock import patch

from app.tools.static_analysis.layer import StaticAnalysisLayer


async def test_missing_binary_degrades_to_skipped_not_a_failure() -> None:
    layer = StaticAnalysisLayer()
    with patch("shutil.which", return_value=None):
        results = await layer.run_all(".")

    assert len(results) == 3
    for result in results:
        assert result.ran is False
        assert "not found" in result.skipped_reason


async def test_ruff_runs_for_real_and_produces_output() -> None:
    # ruff is a real project dependency, guaranteed present in this venv —
    # exercises the actual subprocess path, not just the missing-binary
    # degrade path.
    layer = StaticAnalysisLayer()
    results = await layer.run_all(".")
    ruff_result = next(r for r in results if r.tool == "ruff")
    assert ruff_result.ran is True
