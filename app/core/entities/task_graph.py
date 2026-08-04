from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Task:
    task_id: str
    engine_id: str
    target_files: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class TaskGraph:
    # An ordered list, not a DAG, for v1 (SPEC §11.3/§8.3) — engines run
    # independently, so sequencing is enough; no inter-task dependencies
    # are expressed yet.
    tasks: tuple[Task, ...] = field(default_factory=tuple)
