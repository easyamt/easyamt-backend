"""ADR-007: prerequisite -> dependent, stable DAG sanitization and scheduling."""
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
import re

import networkx as nx

from app.domain.text_normalization import normalize

PRIORITIES = {'high': 0, 'medium': 1, 'low': 2}


@dataclass(frozen=True)
class PlannedTask:
    local_id: str
    title: str
    obligation_id: str | None
    priority: str
    original_index: int
    due_date: date | None = None
    position: int = 0
    depends_on: tuple[str, ...] = ()
    description: str | None = None


@dataclass(frozen=True)
class TaskPlan:
    tasks: tuple[PlannedTask, ...] = ()
    warnings: tuple[dict, ...] = ()


def schedule_tasks(tasks: tuple[PlannedTask, ...]) -> TaskPlan:
    """Input dates are fresh obligation dates, never previously propagated dates."""
    indexed = {task.local_id: task for task in tasks}
    graph = nx.DiGraph()
    graph.add_nodes_from(indexed)
    warnings = []
    for task in tasks:
        for dependency in sorted(set(task.depends_on)):
            code = 'dependency_self_removed' if dependency == task.local_id else 'dependency_missing_removed' if dependency not in indexed else None
            if code:
                warnings.append({'code': code, 'ref': task.local_id, 'dependency': dependency})
            else:
                graph.add_edge(dependency, task.local_id)
    while not nx.is_directed_acyclic_graph(graph):
        # Node and successor insertion order above is explicit; DFS and the last
        # edge of its first cycle are reproducible for identical inputs.
        source, target = nx.find_cycle(graph, source=list(indexed))[-1]
        graph.remove_edge(source, target)
        warnings.append({'code': 'dependency_cycle_removed', 'ref': target, 'dependency': source})
    due = {task.local_id: task.due_date for task in tasks}
    for node in reversed(list(nx.topological_sort(graph))):
        dates = [due[item] for item in graph.successors(node) if due[item] is not None]
        if due[node] is not None:
            dates.append(due[node])
        due[node] = min(dates) if dates else None
    def key(node):
        task = indexed[node]
        return (due[node] is None, due[node] or date.max, PRIORITIES[task.priority], task.original_index, node)
    ordered = tuple(replace(indexed[node], due_date=due[node], position=position,
                            depends_on=tuple(sorted(graph.predecessors(node))))
                    for position, node in enumerate(nx.lexicographical_topological_sort(graph, key=key), 1))
    return TaskPlan(ordered, tuple(warnings))


def plan_tasks(obligations: tuple[dict, ...], candidates: tuple[dict, ...]) -> TaskPlan:
    """Canonicalize instructions to their linked obligation; sanitize graph data."""
    obligations_by_id = {item['local_id']: item for item in obligations}
    tasks, warnings = [], []
    if len(candidates) > 30:
        warnings.append({'code': 'task_limit_exceeded'})
    reserved = {item.get('local_id') for item in candidates[:30] if isinstance(item, dict) and isinstance(item.get('local_id'), str)}
    reserved.update(dep for item in candidates[:30] if isinstance(item, dict) and isinstance(item.get('depends_on'), (list, tuple))
                    for dep in item['depends_on'] if isinstance(dep, str))
    counts = Counter()
    for index, item in enumerate(candidates[:30]):
        if (not isinstance(item, dict) or not isinstance(item.get('local_id'), str)
                or not re.fullmatch(r't[1-9][0-9]{0,14}', item['local_id'])
                or not isinstance(item.get('title'), str) or not item['title'].strip() or len(item['title']) > 500
                or not isinstance(item.get('priority'), str) or item['priority'] not in PRIORITIES or not isinstance(item.get('depends_on'), (list, tuple))
                or len(item['depends_on']) > 30 or any(not isinstance(dep, str) for dep in item['depends_on'])):
            warnings.append({'code': 'invalid_task_removed', 'index': index})
            continue
        reference = item.get('obligation_id')
        obligation = obligations_by_id.get(reference) if isinstance(reference, str) else None
        if obligation is None:
            # SAD permits unlinked rows, but without independent supporting
            # evidence this phase cannot establish a safe instruction for one.
            warnings.append({'code': 'task_obligation_missing', 'ref': item['local_id']})
            continue
        local_id = item['local_id']
        counts[local_id] += 1
        if counts[local_id] > 1:
            number = 1
            while f't{number}' in reserved:
                number += 1
            renamed = f't{number}'
            reserved.add(renamed)
            warnings.append({'code': 'duplicate_task_id_renamed', 'ref': local_id, 'replacement': renamed})
            local_id = renamed
        # A deterministic string/graph algorithm cannot prove semantic entailment
        # of a freely generated new instruction. Preserve the validated action and
        # conditions instead of displaying unsupported candidate commands.
        if normalize(item['title']).text != normalize(obligation['action']).text:
            warnings.append({'code': 'task_title_replaced', 'ref': local_id})
        tasks.append(PlannedTask(local_id, obligation['action'], obligation['local_id'], item['priority'], index,
            obligation['deadline']['due_date'] if obligation['deadline']['status'] == 'resolved' else None,
            depends_on=tuple(item['depends_on']), description=obligation.get('conditions')))
    if not tasks and obligations:
        warnings.append({'code': 'tasks_generated_from_obligations'})
        tasks = [PlannedTask(f't{index + 1}', item['action'], item['local_id'], 'medium', index,
            item['deadline']['due_date'] if item['deadline']['status'] == 'resolved' else None,
            description=item.get('conditions')) for index, item in enumerate(obligations)]
    cleaned = []
    for task in tasks:
        ambiguous = tuple(dep for dep in task.depends_on if counts[dep] > 1)
        warnings.extend({'code': 'dependency_ambiguous_removed', 'ref': task.local_id, 'dependency': dep} for dep in sorted(set(ambiguous)))
        cleaned.append(replace(task, depends_on=tuple(dep for dep in task.depends_on if dep not in ambiguous)))
    plan = schedule_tasks(tuple(cleaned))
    return replace(plan, warnings=tuple(warnings) + plan.warnings)


def task_blockers(tasks: tuple[dict, ...]) -> tuple[dict, ...]:
    states = {item['id']: item['status'] for item in tasks}
    return tuple(dict(item, blocked_by=[dep for dep in item['depends_on'] if states.get(dep) != 'done'],
                      blocked=any(states.get(dep) != 'done' for dep in item['depends_on'])) for item in tasks)


def completed_dependents(tasks: tuple[dict, ...], task_id) -> bool:
    graph = nx.DiGraph()
    graph.add_nodes_from(item['id'] for item in tasks)
    graph.add_edges_from((dep, item['id']) for item in tasks for dep in item['depends_on'])
    done = {item['id'] for item in tasks if item['status'] == 'done'}
    return bool(nx.descendants(graph, task_id) & done)
