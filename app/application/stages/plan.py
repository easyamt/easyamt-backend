"""Pure planning stage; reuses candidates from the existing interpretation."""
from dataclasses import replace

from app.domain.task_planner import plan_tasks


def plan_interpretation(result):
    return replace(result, task_plan=plan_tasks(result.obligations, result.tasks))
