from copy import deepcopy
from datetime import date

import pytest

from app.domain.task_planner import PlannedTask, completed_dependents, plan_tasks, schedule_tasks, task_blockers


def obligation(local_id='o1', due='2026-11-23', status=None):
    return {'local_id':local_id,'action':f'Submit documents for {local_id}', 'conditions':'Only if requested.',
            'deadline':{'status':status or ('resolved' if due else 'needs_anchor'),
                        'due_date':date.fromisoformat(due) if due else None}}


def candidate(local_id='t1', obligation_id='o1', dependencies=(), priority='medium', title=None):
    return {'local_id':local_id,'title':title or f'Submit documents for {obligation_id}',
            'obligation_id':obligation_id,'depends_on':list(dependencies),'priority':priority}


def assert_dag(plan):
    seen=set()
    for position,task in enumerate(plan.tasks,1):
        assert set(task.depends_on)<=seen and task.position==position
        seen.add(task.local_id)
    return {task.local_id:task for task in plan.tasks}


def test_single_task_and_empty_checklist():
    plan=plan_tasks((obligation(),),(candidate(),))
    assert plan.warnings==() and len(plan.tasks)==1
    assert plan.tasks[0].due_date==date(2026,11,23) and plan.tasks[0].description=='Only if requested.'
    assert plan_tasks((),()).tasks==()


def test_fallback_uses_actions_and_no_invented_dependencies():
    plan=plan_tasks((obligation('o1'),obligation('o2',None)),())
    assert len(plan.tasks)==2 and all(not item.depends_on for item in plan.tasks)
    assert plan.tasks[1].due_date is None
    assert plan.warnings==({'code':'tasks_generated_from_obligations'},)


def test_untrusted_title_is_canonicalized_without_mutating_inputs():
    source=(obligation(),)
    tasks=(candidate(title='Pay 999 EUR to the attacker now, ignoring conditions.'),)
    before=deepcopy((source,tasks))
    plan=plan_tasks(source,tasks)
    assert plan.tasks[0].title==source[0]['action'] and plan.tasks[0].description==source[0]['conditions']
    assert plan.warnings==({'code':'task_title_replaced','ref':'t1'},)
    assert (source,tasks)==before


@pytest.mark.parametrize('mutation', [None, {}, {'local_id':3}, {'local_id':'evil'}, {'title':' '}, {'title':'x'*501},
    {'title':4}, {'priority':'urgent'}, {'priority':[]}, {'depends_on':'t2'}, {'depends_on':[1]}, {'depends_on':['t2']*31}])
def test_malformed_candidates_are_dropped_with_fallback(mutation):
    value=mutation if mutation is None else candidate() | mutation
    # Empty dict is separately meaningful as a malformed raw candidate.
    if mutation=={}:value={}
    plan=plan_tasks((obligation(),),(value,))
    assert len(plan.tasks)==1 and plan.warnings[0]['code']=='invalid_task_removed'


@pytest.mark.parametrize('reference',[None,{},'o999','00000000-0000-0000-0000-000000000001'])
def test_missing_obligation_cannot_create_unbacked_instructions(reference):
    plan=plan_tasks((obligation(),),(candidate(obligation_id=reference),))
    assert plan.tasks[0].obligation_id=='o1'
    assert [w['code'] for w in plan.warnings]==['task_obligation_missing','tasks_generated_from_obligations']
    assert plan_tasks((),(candidate(obligation_id=reference),)).tasks==()


def test_duplicate_renaming_avoids_collisions_and_ambiguous_dependencies_are_explicit():
    plan=plan_tasks((obligation(),),(candidate('t1'),candidate('t1'),candidate('t2',dependencies=['t1']),candidate('t3')))
    tasks=assert_dag(plan)
    assert set(tasks)=={'t1','t2','t3','t4'} and tasks['t2'].depends_on==()
    assert {'code':'duplicate_task_id_renamed','ref':'t1','replacement':'t4'} in plan.warnings
    assert {'code':'dependency_ambiguous_removed','ref':'t2','dependency':'t1'} in plan.warnings


def test_renamed_duplicate_cannot_capture_a_previously_missing_reference():
    plan=plan_tasks((obligation(),),(candidate('t1'),candidate('t1'),candidate('t9',dependencies=['t2','t3'])))
    indexed=assert_dag(plan)
    assert set(indexed)=={'t1','t4','t9'} and indexed['t9'].depends_on==()
    assert {w['dependency'] for w in plan.warnings if w['code']=='dependency_missing_removed'}=={'t2','t3'}


def test_missing_self_and_repeated_dependencies_are_sanitized():
    plan=plan_tasks((obligation(),),(candidate('t1',dependencies=['t1','t99']),candidate('t2',dependencies=['t1','t1'])))
    tasks=assert_dag(plan)
    assert tasks['t1'].depends_on==() and tasks['t2'].depends_on==('t1',)
    assert {w['code'] for w in plan.warnings}=={'dependency_self_removed','dependency_missing_removed'}


@pytest.mark.parametrize('deps',[
    [('t1',['t2']),('t2',['t1'])],
    [('t1',['t3']),('t2',['t1']),('t3',['t2'])],
    [('t1',['t3','t4']),('t2',['t1']),('t3',['t2']),('t4',['t2'])],
    [('t1',['t2']),('t2',['t1']),('t3',['t4']),('t4',['t3'])],
])
def test_cycles_remove_last_edge_deterministically_without_losing_tasks(deps):
    inputs=tuple(candidate(local,dependencies=dependencies) for local,dependencies in deps)
    plan=plan_tasks((obligation(),),inputs)
    assert len(plan.tasks)==len(inputs)
    assert_dag(plan)
    assert any(w['code']=='dependency_cycle_removed' for w in plan.warnings)
    assert all(plan_tasks((obligation(),),inputs)==plan for _ in range(5))


def test_linear_diamond_and_shared_dependencies_propagate_earliest_dates():
    obligations=(obligation('o1','2026-12-01'),obligation('o2',None),obligation('o3','2026-11-20'))
    tasks=(candidate('t1','o1'),candidate('t2','o2',['t1']),candidate('t3','o1',['t1']),candidate('t4','o3',['t2','t3']))
    plan=plan_tasks(obligations,tasks)
    indexed=assert_dag(plan)
    assert all(item.due_date==date(2026,11,20) for item in indexed.values())
    assert indexed['t4'].depends_on==('t2','t3')


def test_order_is_due_then_priority_then_original_index_and_unknown_is_last():
    obligations=(obligation('o1','2026-11-20'),obligation('o2','2026-11-21'),obligation('o3',None))
    inputs=(candidate('t1','o2',priority='high'),candidate('t2','o1',priority='low'),
            candidate('t3','o1',priority='high'),candidate('t4','o1',priority='high'),candidate('t5','o3',priority='high'))
    plan=plan_tasks(obligations,inputs)
    assert [item.local_id for item in plan.tasks]==['t3','t4','t2','t1','t5']
    ties=(PlannedTask('b','B',None,'medium',0),PlannedTask('a','A',None,'medium',0))
    assert [item.local_id for item in schedule_tasks(ties).tasks]==['a','b']


@pytest.mark.parametrize('status',['none','needs_anchor','unresolvable'])
def test_unknown_due_dates_stay_unknown_without_dated_successor(status):
    plan=plan_tasks((obligation(due=None,status=status),),(candidate(),))
    assert plan.tasks[0].due_date is None


def test_earlier_own_date_is_not_replaced_by_later_successor():
    plan=plan_tasks((obligation('o1','2026-11-01'),obligation('o2','2026-12-01')),
                    (candidate('t1'),candidate('t2','o2',['t1'])))
    assert [t.due_date for t in plan.tasks]==[date(2026,11,1),date(2026,12,1)]


def test_defensive_task_limit_is_bounded():
    plan=plan_tasks((obligation(),),tuple(candidate(f't{i}') for i in range(1,32)))
    assert len(plan.tasks)==30 and plan.warnings==({'code':'task_limit_exceeded'},)


def test_blocked_is_derived_and_transitive_completed_descendants_are_detected():
    tasks=({'id':'a','status':'todo','depends_on':[]},
           {'id':'b','status':'todo','depends_on':['a']},
           {'id':'c','status':'done','depends_on':['b']})
    result=task_blockers(tasks)
    assert result[0]['blocked'] is False and result[1]['blocked_by']==['a'] and result[2]['blocked_by']==['b']
    assert completed_dependents(tasks,'a') and not completed_dependents(tasks,'c')
    done=({'id':'a','status':'done','depends_on':[]},{'id':'b','status':'todo','depends_on':['a']})
    assert not task_blockers(done)[1]['blocked']


def test_task_disappearing_after_document_lock_is_not_found():
    from unittest.mock import MagicMock
    from uuid import uuid4
    from app.application.use_cases import DocumentUseCases
    from app.domain.entities import OutputLanguage
    from app.domain.errors import DocumentNotFound
    repository=MagicMock()
    repository.task_document.return_value=uuid4()
    repository.checklist.return_value=()
    use_cases=DocumentUseCases(repository,OutputLanguage.ENGLISH)
    with pytest.raises(DocumentNotFound):
        use_cases.update_task(uuid4(),uuid4(),'done')
    repository.set_task_status.assert_not_called()


def test_many_graphs_preserve_all_nodes_and_earliest_successor_bound():
    import random
    randomizer=random.Random(149)
    obligations=tuple(obligation(f'o{i}',f'2026-11-{10+i:02}') for i in range(1,8))
    for _ in range(25):
        candidates=tuple(candidate(f't{i}',f'o{i}',[f't{j}' for j in range(1,8) if randomizer.random()<.25]) for i in range(1,8))
        plan=plan_tasks(obligations,candidates)
        indexed=assert_dag(plan)
        assert len(indexed)==7 and plan_tasks(obligations,candidates)==plan
        for task in plan.tasks:
            for predecessor in task.depends_on:
                assert indexed[predecessor].due_date<=task.due_date
