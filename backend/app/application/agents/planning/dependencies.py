from collections.abc import Mapping
from graphlib import CycleError, TopologicalSorter

from app.application.errors import ContractError
from app.application.schemas.agent.common import Dependency, RemainingTask
from app.application.schemas.agent.planning import TaskCandidate


def confirmed_predecessors(
    remaining: dict[str, RemainingTask], completed_keys: set[str], dependencies: list[Dependency]
) -> dict[str, set[str]]:
    """Collect confirmed predecessors of pending tasks from both snapshot lists."""
    predecessors = {key: set(task.dependency_task_keys) for key, task in remaining.items()}
    edges = {(edge.predecessor_key, edge.successor_key) for edge in dependencies}
    if len(edges) != len(dependencies):
        raise ContractError("INVALID_INPUT", "规划快照包含重复的已确认依赖。")

    known_keys = remaining.keys() | completed_keys
    for predecessor, successor in edges:
        if predecessor not in known_keys or successor not in known_keys:
            raise ContractError("INVALID_INPUT", "已确认依赖涉及未知或已排除任务。")
        if successor in remaining:
            predecessors[successor].add(predecessor)
    validate_graph(remaining, predecessors, completed_keys, error_code="INVALID_INPUT")
    return predecessors


def validate_graph(
    tasks: Mapping[str, RemainingTask | TaskCandidate],
    predecessors: dict[str, set[str]],
    completed_keys: set[str],
    *,
    error_code: str,
) -> None:
    """Validate pending task edges, treating completed prerequisites as already satisfied."""
    known_keys = tasks.keys() | completed_keys
    if any(keys - known_keys for keys in predecessors.values()):
        raise ContractError(error_code, "任务依赖涉及未知或已排除任务。")

    pending_edges = {key: keys & tasks.keys() for key, keys in predecessors.items()}
    diagnostic_path: set[str] = set()
    try:
        for key in TopologicalSorter(pending_edges).static_order():
            task = tasks[key]
            depends_on_diagnostic = bool(pending_edges[key] & diagnostic_path)
            if task.required and depends_on_diagnostic:
                raise ContractError(error_code, "必做任务依赖未完成的可选诊断。")
            if task.kind == "optional_diagnostic" or depends_on_diagnostic:
                diagnostic_path.add(key)
    except CycleError:
        raise ContractError(error_code, "任务依赖存在环。") from None


def validate_candidate_dependencies(
    tasks: dict[str, TaskCandidate],
    completed_keys: set[str],
    confirmed: dict[str, set[str]],
) -> None:
    predecessors = {key: set(task.dependency_keys) for key, task in tasks.items()}
    validate_graph(tasks, predecessors, completed_keys, error_code="MODEL_OUTPUT_INVALID")

    pending_locals = {
        task.existing_task_key: task.local_key
        for task in tasks.values()
        if task.existing_task_key is not None
    }
    for successor, keys in confirmed.items():
        expected = {pending_locals.get(predecessor, predecessor) for predecessor in keys}
        if not expected <= predecessors[pending_locals[successor]]:
            raise ContractError("MODEL_OUTPUT_INVALID", "生成候选遗漏了已确认的前置依赖。")
