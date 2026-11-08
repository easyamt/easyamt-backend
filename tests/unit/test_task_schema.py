from copy import deepcopy
from pathlib import Path
import sys

import pytest
from pydantic import ValidationError

from app.schemas.llm_output import InterpretationOutput
from app.infrastructure.llm.response_schema import vertex_response_schema

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
from phase2_expected import expected


def task():
    return {'local_id':'t1','title':'Submit the requested document','obligation_id':'o1','depends_on':[],'priority':'high'}


@pytest.mark.parametrize('change',[{'local_id':'o1'}, {'local_id':'t0'}, {'title':''}, {'title':'   '}, {'title':'x'*501},
    {'priority':'urgent'}, {'obligation_id':'foreign-uuid'}, {'depends_on':['x']*31},
    {'due_date':'2026-01-01'}, {'user_id':'attacker'}, {'is_completed':True}])
def test_schema_rejects_untrusted_or_unsupported_task_fields(change):
    value=expected(1);value['tasks']=[task()|change]
    with pytest.raises(ValidationError):InterpretationOutput.model_validate(value)


def test_task_count_limit_and_nonunique_candidates_are_left_for_sanitization():
    value=expected(1);value['tasks']=[task()]*31
    with pytest.raises(ValidationError):InterpretationOutput.model_validate(value)
    value['tasks']=[task(),task()|{'depends_on':['t1','t999']}]
    result=InterpretationOutput.model_validate(value).to_domain()
    assert len(result.tasks)==2 and result.tasks[0]['local_id']==result.tasks[1]['local_id']=='t1'
    assert result.tasks[1]['depends_on']==['t1','t999']
    assert InterpretationOutput.model_validate(expected(1)).to_domain().tasks==()


def test_generation_contract_requires_explicit_tasks_and_preserves_constraints_locally():
    schema=vertex_response_schema()
    assert 'tasks' in schema['required']
    assert schema['properties']['tasks']['items']=={'$ref':'#/$defs/TaskCandidate'}
    strict=InterpretationOutput.model_json_schema()
    assert strict['properties']['tasks']['maxItems']==30
    assert strict['$defs']['TaskCandidate']['additionalProperties'] is False
