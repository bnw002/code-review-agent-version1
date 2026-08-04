import asyncio
import shutil
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StaticAnalysisResult:
    tool: str
    ran: bool
    output: str = ""
    skipped_reason: str = ""


class StaticAnalysisLayer:
    """Runs language-specific analyzer subprocesses (SPEC §11.3). Never
    fails the review — a missing binary, crash, or timeout degrades to a
    skipped result for that tool only (Plan `CRA-P4-05` AC)."""

    _TOOLS = ("ruff", "mypy", "bandit")
    _TIMEOUT_S = 60.0

    async def run_all(self, target_path: str) -> list[StaticAnalysisResult]:
        return list(
            await asyncio.gather(
                *(self._run_one(tool, target_path) for tool in self._TOOLS)
            )
        )

    async def _run_one(self, tool: str, target_path: str) -> StaticAnalysisResult:
        if shutil.which(tool) is None:
            return StaticAnalysisResult(
                tool=tool, ran=False, skipped_reason=f"{tool} binary not found"
            )

        try:
            process = await asyncio.create_subprocess_exec(
                tool,
                target_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, _stderr = await asyncio.wait_for(
                    process.communicate(), timeout=self._TIMEOUT_S
                )
            except TimeoutError:
                if process.returncode is None:
                    process.kill()
                return StaticAnalysisResult(
                    tool=tool, ran=False, skipped_reason=f"{tool} timed out"
                )
        except OSError as exc:
            return StaticAnalysisResult(
                tool=tool, ran=False, skipped_reason=f"{tool} failed to start: {exc}"
            )

        return StaticAnalysisResult(
            tool=tool, ran=True, output=stdout.decode(errors="replace")
        )
