"""Explicitly authorized, bounded, billable synthetic PDF quality checks."""
import os
from collections import Counter
from contextlib import contextmanager
from datetime import date
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest
from google import genai
from pydantic import ValidationError

from app.core.settings import Settings
from app.domain.entities import OutputLanguage
from app.infrastructure.llm.gemini_provider import GeminiProvider
from app.infrastructure.pdf.pymupdf_reader import PyMuPdfReader
from app.application.stages.validate import validate_interpretation
from app.application.stages.plan import plan_interpretation
from app.infrastructure.llm.prompts import PROMPT_VERSION
from app.schemas.llm_output import InterpretationOutput

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
from phase2_expected import FILES,assert_semantics

pytestmark=pytest.mark.live


def check_saved_checklist(client, token_factory, data, result, plan):
    """Reuse one live response through the real local pipeline/API/SQL adapters."""
    pipeline=client.app.state.pipeline
    pipeline.store=client.app.state.database
    replay_calls=[]
    def reuse_response(*args, **kwargs):
        replay_calls.append(True)
        return result
    pipeline.provider=SimpleNamespace(interpret=reuse_response)
    headers={'Authorization':'Bearer '+token_factory()}
    foreign={'Authorization':'Bearer '+token_factory()}
    uploaded=client.post('/v1/documents/upload',headers=headers,
        files={'file':('synthetic.pdf',data,'application/pdf')},
        data={'output_language':'en','receipt_date':'2026-11-08'})
    assert uploaded.status_code==202
    path='/v1/documents/'+uploaded.json()['id']
    status=client.get(path+'/status',headers=headers)
    assert status.status_code==200 and status.json()['status']=='completed', status.json().get('error_code')
    saved=client.get(path+'/analysis',headers=headers)
    assert saved.status_code==200
    body=saved.json()
    tasks=body['tasks']
    assert len(tasks)==len(plan.tasks)
    by_position={item['position']:item for item in tasks}
    local_to_uuid={item.local_id:by_position[item.position]['id'] for item in plan.tasks}
    for expected in plan.tasks:
        actual=by_position[expected.position]
        assert actual['title']==expected.title and actual['priority']==expected.priority
        assert actual['due_date']==(expected.due_date.isoformat() if expected.due_date else None)
        assert set(actual['depends_on'])=={local_to_uuid[dep] for dep in expected.depends_on}
        assert actual['status']=='todo' and actual['blocked']==bool(actual['depends_on'])
    for item in tasks:
        if item['blocked']:
            blocked=client.patch('/v1/tasks/'+item['id'],headers=headers,json={'status':'done'})
            assert blocked.status_code==409 and blocked.json()['code']=='task_blocked'
    for item in tasks:
        task_path='/v1/tasks/'+item['id']
        assert client.patch(task_path,headers=foreign,json={'status':'done'}).status_code==404
        done=client.patch(task_path,headers=headers,json={'status':'done'})
        assert done.status_code==200 and done.json()['status']=='done'
        assert done.json()['blocked'] is False and done.json()['completed_at']
        again=client.patch(task_path,headers=headers,json={'status':'done'})
        assert again.status_code==200 and again.json()['completed_at']==done.json()['completed_at']
    prerequisites={dep for item in tasks for dep in item['depends_on']}
    for task_id in prerequisites:
        reopen=client.patch('/v1/tasks/'+task_id,headers=headers,json={'status':'todo'})
        assert reopen.status_code==409 and reopen.json()['code']=='task_has_completed_dependents'
    before=client.get(path+'/analysis',headers=headers).json()
    changed=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-09'})
    assert changed.status_code==200
    assert changed.json()['receipt_date']=='2026-11-09'
    after=client.get(path+'/analysis',headers=headers).json()
    assert {item['id'] for item in before['tasks']}=={item['id'] for item in after['tasks']}
    assert {(item['id'],tuple(item['depends_on']),item['status'],item['completed_at']) for item in before['tasks']}=={
        (item['id'],tuple(item['depends_on']),item['status'],item['completed_at']) for item in after['tasks']}
    assert {e['id'] for item in before['obligations'] for e in item['evidence']}=={
        e['id'] for item in after['obligations'] for e in item['evidence']}
    for item in reversed(tasks):
        reopened=client.patch('/v1/tasks/'+item['id'],headers=headers,json={'status':'todo'})
        assert reopened.status_code==200 and reopened.json()['completed_at'] is None
    assert len(replay_calls)==1
    assert client.delete(path,headers=headers).status_code==204
    return {'backend':'local SQLite; signed test JWT; real response reused',
        'persisted_tasks':len(tasks),'blocked_completion_checks':sum(bool(item['depends_on']) for item in tasks),
        'reopen_conflict_checks':len(prerequisites),'ownership_checks':len(tasks),
        'anchor_recalculation':'passed','additional_vertex_calls':0}


@pytest.mark.parametrize('number',range(1,6))
def test_real_vertex_synthetic_pdf(number, record_property, api_client, token_factory):
    if os.environ.get('EASYAMT_ALLOW_BILLABLE_TESTS')!='1':
        pytest.skip('Requires explicit authorization: EASYAMT_ALLOW_BILLABLE_TESTS=1 and -m live.')
    settings=Settings()
    assert settings.google_cloud_project and settings.gemini_model
    reader=PyMuPdfReader()
    data=(Path(__file__).resolve().parents[1]/'test_documents'/FILES[number-1]).read_bytes()
    prepared=reader.extract(data)
    requests=[]
    @contextmanager
    def counted_client(**kwargs):
        with genai.Client(**kwargs) as client:
            def generate_content(**options):
                metadata={'status':'started'}
                requests.append(metadata)
                response=client.models.generate_content(**options)
                usage=response.usage_metadata
                metadata.update(status='received',total_tokens=getattr(usage,'total_token_count',None))
                metadata['finish_reasons']=[str(candidate.finish_reason) for candidate in (response.candidates or [])]
                try:
                    InterpretationOutput.model_validate_json(response.text or '',context={
                        'page_count':len(prepared.pages),
                        'visual_pages':[p.info.number for p in prepared.pages if p.info.needs_visual]})
                except ValidationError as exc:
                    metadata['structural_errors']=[{'location':list(error['loc']),'type':error['type']}
                        for error in exc.errors(include_input=False,include_context=False,include_url=False)]
                    known_codes={'absolute_deadline_shape','relative_deadline_shape','absent_deadline_shape',
                        'empty_task_title','duplicate_obligation_id','duplicate_recognition_page',
                        'recognition_pages_must_match_visual_input','evidence_page_out_of_range','required_document_too_long'}
                    for error, diagnostic in zip(exc.errors(include_input=False,include_url=False),metadata['structural_errors']):
                        cause=error.get('ctx',{}).get('error')
                        if isinstance(cause,ValueError) and str(cause) in known_codes:
                            diagnostic['validator_code']=str(cause)
                return response
            yield SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    # No transient retries; the sole schema repair allowance remains bounded.
    provider=GeminiProvider(project=settings.google_cloud_project,location=settings.google_cloud_location,
        model=settings.gemini_model,timeout=min(settings.gemini_timeout_seconds,60),retries=0,
        max_output_tokens=min(settings.gemini_max_output_tokens,16000),client_factory=counted_client)
    started=time.monotonic()
    record_property('prepared_pages',json.dumps([{'number':page.info.number,'source':page.info.source,
        'needs_visual':page.info.needs_visual,'has_image':bool(page.image_png),'digital_chars':page.info.digital_chars}
        for page in prepared.pages],sort_keys=True))
    try:
        result=provider.interpret(prepared,OutputLanguage.ENGLISH,deadline=time.monotonic()+120)
    finally:
        record_property('vertex_requests',json.dumps(requests,sort_keys=True))
    assert_semantics(number,result)
    validated=validate_interpretation(prepared,result,receipt_date=date(2026,11,8),
                                     threshold=settings.evidence_fuzzy_threshold)
    evidence=[item for obligation in validated.obligations for item in obligation['evidence']]
    summary={
        'fixture':FILES[number-1], 'model':settings.gemini_model, 'location':settings.google_cloud_location,
        'obligations':len(validated.obligations), 'evidence':dict(Counter(item['verification'] for item in evidence)),
        'deadlines':dict(Counter(item['deadline']['status'] for item in validated.obligations)),
        'warning_codes':sorted({item['code'] for item in validated.validation_warnings}),
    }
    record_property('phase_three_summary',json.dumps(summary,sort_keys=True))
    sources={page.info.number:page.info.source for page in prepared.pages}
    for item in evidence:
        if sources[item['page']]=='ocr':
            assert item['verification']=='page_only' and item['boxes'] is None and item['match_score'] is None
        if item['verification']=='verified':
            assert item['boxes'] and settings.evidence_fuzzy_threshold<=item['match_score']<=100
            assert all(0<=box['x0']<box['x1']<=1 and 0<=box['y0']<box['y1']<=1 for box in item['boxes'])
        else:
            assert item['boxes'] is None
    if number in (1,4,5):
        assert any(item['verification']=='verified' for item in evidence)
        assert all(item['verification']!='page_only' for item in evidence)
    else:
        assert any(item['verification']=='page_only' for item in evidence)
    for item in validated.obligations:
        mention=item['deadline']
        if mention['kind']=='absolute':
            assert mention['status']=='resolved' and mention['due_date']==date.fromisoformat(mention['date'])
        elif mention['kind']=='none':
            assert mention['status']=='none' and mention['due_date'] is None
        elif mention['anchor']=='other' or mention['unit']=='business_days':
            assert mention['status']=='unresolvable' and mention['due_date'] is None
    planned=plan_interpretation(validated)
    plan=planned.task_plan
    assert plan==plan_interpretation(validated).task_plan
    assert plan.tasks and len(plan.tasks)<=30
    indexed={item.local_id:item for item in plan.tasks}
    obligations={item['local_id']:item for item in validated.obligations}
    assert len(indexed)==len(plan.tasks)
    assert [item.position for item in plan.tasks]==list(range(1,len(plan.tasks)+1))
    for item in plan.tasks:
        assert item.obligation_id in obligations
        assert item.title==obligations[item.obligation_id]['action']
        for dependency in item.depends_on:
            previous=indexed[dependency]
            assert previous.position<item.position
            if item.due_date is not None:
                assert previous.due_date is not None and previous.due_date<=item.due_date
    if number==4:
        assert any(obligations[indexed[dep].obligation_id]['deadline']['date']=='2026-11-20'
            and obligations[item.obligation_id]['deadline']['date']=='2026-11-27'
            for item in plan.tasks for dep in item.depends_on), 'Missing documented step-1 -> step-2 dependency'
    checklist=check_saved_checklist(api_client,token_factory,data,result,plan)
    summary.update(prompt_version=PROMPT_VERSION,candidate_tasks=len(result.tasks),tasks=len(plan.tasks),
        dependencies=sum(len(item.depends_on) for item in plan.tasks),
        task_deadlines=[{'position':item.position,'due_date':item.due_date.isoformat() if item.due_date else None,
                         'priority':item.priority,'depends_on':list(item.depends_on)} for item in plan.tasks],
        planning_warning_codes=sorted({item['code'] for item in plan.warnings}),checklist=checklist,
        vertex_requests=requests,elapsed_seconds=round(time.monotonic()-started,2))
    record_property('phase_four_summary',json.dumps(summary,sort_keys=True))
