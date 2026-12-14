from collections.abc import Set
from itertools import count

from app.application.schemas.agent import PlanningOutput


def split_new_tasks(output: PlanningOutput, target: int, reserved: Set[str]) -> PlanningOutput:
    # One knowledge point belongs to one part, so completing an early part cannot
    # mark the entire original task's coverage as complete during replanning.
    used = set(reserved) | {task.local_key for task in output.tasks}
    keys = (f"part_{i}" for i in count(1) if f"part_{i}" not in used)
    spare = 200 - len(output.tasks)
    tasks = []
    for task in output.tasks:
        minutes = task.estimated_minutes
        points = task.knowledge_point_ids
        parts = min((minutes + target // 2) // target, len(points), spare + 1)
        if task.existing_task_key is not None or parts < 2:
            tasks.append(task)
            continue
        spare -= parts - 1
        deps = task.dependency_keys
        for i in range(parts):
            # Keep the original key on the last part so all downstream tasks wait.
            key = task.local_key if i == parts - 1 else next(keys)
            suffix = f"（{i + 1}/{parts}）"
            tasks.append(
                task.model_copy(
                    update={
                        "local_key": key,
                        "title": task.title[: 120 - len(suffix)] + suffix,
                        "estimated_minutes": minutes // parts + int(i < minutes % parts),
                        "knowledge_point_ids": points[
                            i * len(points) // parts : (i + 1) * len(points) // parts
                        ],
                        "dependency_keys": deps,
                    }
                )
            )
            deps = [key]
    return output.model_copy(update={"tasks": tasks})
