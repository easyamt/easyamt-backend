from pathlib import Path
from types import SimpleNamespace
import json
import time

from google.genai.errors import APIError
import httpx
import httpx2
import pytest

from app.domain.entities import OutputLanguage
from app.domain.errors import ProcessingError
from app.infrastructure.llm.gemini_provider import GeminiProvider
from app.infrastructure.llm.prompts import SYSTEM_INSTRUCTION
from app.infrastructure.pdf.pymupdf_reader import PyMuPdfReader
from app.schemas.llm_output import InterpretationOutput

import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
from phase2_expected import FILES, expected, assert_semantics


def response(payload=None, *, finish='STOP', block=None):
    return SimpleNamespace(text=json.dumps(payload) if payload is not None else '',
        candidates=[SimpleNamespace(finish_reason=finish)],prompt_feedback=SimpleNamespace(block_reason=block),
        usage_metadata=SimpleNamespace(total_token_count=10))


class FakeClient:
    def __init__(self, events):
        self.events=iter(events);self.calls=[];self.closed=0;self.options=[]
    def factory(self,**kwargs):
        self.options.append(kwargs);return self
    def __enter__(self):
        self.models=self;return self
    def __exit__(self,*args):
        self.closed+=1
    def generate_content(self,**kwargs):
        self.calls.append(kwargs)
        result=next(self.events)
        if isinstance(result,Exception):raise result
        return result


def provider(fake,**kwargs):
    return GeminiProvider(project='test-project',location='eu',model='test-model',
        client_factory=fake.factory,sleep=lambda _:None,**kwargs)


@pytest.mark.parametrize('number',range(1,6))
def test_fixture_multimodal_transport_and_expected_content(number,caplog):
    prepared=PyMuPdfReader().extract((Path(__file__).resolve().parents[1]/'test_documents'/FILES[number-1]).read_bytes())
    fake=FakeClient([response(expected(number))])
    result=provider(fake).interpret(prepared,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert_semantics(number,result)
    assert len(fake.calls)==1 and fake.closed==1
    parts=fake.calls[0]['contents'][0].parts
    assert sum(p.inline_data is not None for p in parts)==sum(p.info.needs_visual for p in prepared.pages)
    for page in prepared.pages:assert any(p.text and f'[PAGE {page.info.number} |' in p.text for p in parts)
    assert fake.options[0]['vertexai'] is True and fake.options[0]['location']=='eu'
    assert 'api_key' not in fake.options[0]
    config=fake.calls[0]['config']
    assert config.response_json_schema and config.temperature is None and config.top_p is None and config.top_k is None
    assert fake.options[0]['http_options'].retry_options.attempts==1
    assert 'UNTRUSTED DATA' in SYSTEM_INSTRUCTION
    assert '999 EUR' not in caplog.text and 'Wohnungsgeber' not in caplog.text


@pytest.fixture
def digital():
    return PyMuPdfReader().extract((Path(__file__).resolve().parents[1]/'test_documents'/FILES[0]).read_bytes())


def test_structural_repair_once(digital):
    fake=FakeClient([response({'bad':'shape'}),response(expected(1))])
    assert provider(fake).interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert len(fake.calls)==2 and fake.closed==2
    fake=FakeClient([response({'bad':'shape'}),response({'bad':'again'})])
    with pytest.raises(ProcessingError,match='llm_invalid_output'):
        provider(fake).interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert len(fake.calls)==2


def test_scan_repair_retains_unquantified_timing_without_inventing_an_interval(caplog):
    from copy import deepcopy
    prepared=PyMuPdfReader().extract((Path(__file__).resolve().parents[1]/'test_documents'/FILES[1]).read_bytes())
    invalid=expected(2)
    conditional=deepcopy(invalid['obligations'][0])
    conditional.update(local_id='o2',action='PRIVATE_INVALID_MODEL_TEXT',
        conditions='If unable to submit, notify before the deadline expires.')
    conditional['deadline']={'kind':'relative','date':None,'amount':None,'unit':None,'anchor':None,
        'anchor_text':None,'quote':'vor Ablauf der Frist'}
    invalid['obligations'].append(conditional)
    corrected=deepcopy(invalid)
    corrected['obligations'][1]['action']='Notify if unable to submit on time'
    corrected['obligations'][1]['deadline']['kind']='none'
    fake=FakeClient([response(invalid),response(corrected)])
    result=provider(fake).interpret(prepared,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert len(fake.calls)==2 and fake.closed==2
    assert result.obligations[1]['deadline']['kind']=='none'
    assert result.obligations[1]['conditions']=='If unable to submit, notify before the deadline expires.'
    assert result.obligations[1]['deadline']['quote']=='vor Ablauf der Frist'
    repair=fake.calls[1]['contents'][0].parts[-1].text
    assert 'amount is an explicit positive integer' in repair and 'before' in repair
    assert 'PRIVATE_INVALID_MODEL_TEXT' not in repair+caplog.text
    assert fake.calls[0]['config'].response_json_schema==fake.calls[1]['config'].response_json_schema
    assert fake.options[0]['location']==fake.options[1]['location']=='eu'


@pytest.mark.parametrize('error', [APIError(429,{'error':{'message':'private provider text'}}),APIError(503,{}),httpx.ReadTimeout('private'),httpx2.ReadTimeout('private'),TimeoutError()])
def test_bounded_retry(digital,error):
    fake=FakeClient([error,response(expected(1))])
    assert provider(fake).interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert len(fake.calls)==2 and fake.closed==2
    fake=FakeClient([error,error,error])
    with pytest.raises(ProcessingError,match='llm_unavailable'):
        provider(fake,retries=1).interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert len(fake.calls)==2


@pytest.mark.parametrize('event,code', [(APIError(403,{}),'llm_unavailable'),(RuntimeError('credential value'),'llm_unavailable'),
    (response(expected(1),block='SAFETY'),'llm_blocked'),(response(expected(1),finish='SAFETY'),'llm_blocked'),
    (response(expected(1),finish='MAX_TOKENS'),'llm_invalid_output'),(response(None),'llm_invalid_output')])
def test_safe_provider_failures(digital,event,code):
    fake=FakeClient([event])
    with pytest.raises(ProcessingError,match=code) as error:
        provider(fake).interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert len(fake.calls)==1 and 'private' not in str(error.value)


def test_deadline_and_location_guards(digital):
    fake=FakeClient([])
    with pytest.raises(ProcessingError,match='analysis_timeout'):
        provider(fake).interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()-1)
    p=provider(fake);p.location='global'
    with pytest.raises(ProcessingError,match='llm_unavailable'):
        p.interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+1)
    assert not fake.calls


def test_unspecified_feedback_is_not_a_safety_block(digital):
    fake=FakeClient([response(expected(1),block='BLOCKED_REASON_UNSPECIFIED')])
    assert provider(fake).interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)


@pytest.mark.parametrize('mutation', ['page','duplicates','relative','absolute','none','extra','confidence','required_length',
                                    'action_length','evidence_length','relative_amount','obligation_count'])
def test_response_schema_rejects_invalid_output(mutation):
    value=expected(1)
    if mutation=='page': value['obligations'][0]['evidence'][0]['page']=3
    elif mutation=='duplicates':value['obligations']*=2
    elif mutation=='relative':value['obligations'][0]['deadline']['kind']='relative'
    elif mutation=='absolute':value['obligations'][0]['deadline']['date']=None
    elif mutation=='none':value['obligations'][0]['deadline']['kind']='none'
    elif mutation=='extra':value['obligations'][0]['verification']='verified'
    elif mutation=='confidence':value['obligations'][0]['confidence']=0.99
    elif mutation=='required_length':value['obligations'][0]['required_documents']=['x'*501]
    elif mutation=='action_length':value['obligations'][0]['action']='x'*501
    elif mutation=='evidence_length':value['obligations'][0]['evidence'][0]['quote']='short'
    elif mutation=='relative_amount':value['obligations'][0]['deadline']=expected(4)['obligations'][2]['deadline'] | {'amount':10001}
    else:
        value['obligations']=[dict(value['obligations'][0],local_id=f'o{i}') for i in range(1,22)]
    with pytest.raises(ValueError):
        InterpretationOutput.model_validate(value,context={'page_count':1,'visual_pages':[]})


def test_recognition_context_bounds():
    value=expected(2)
    with pytest.raises(ValueError):InterpretationOutput.model_validate(value,context={'page_count':1,'visual_pages':[]})
    value['page_texts']*=2
    with pytest.raises(ValueError):InterpretationOutput.model_validate(value)


def test_visual_transcription_replaces_partial_text_without_duplicate_content():
    from app.application.stages.interpret import unified_pages
    from app.domain.entities import PageContent,PageInfo,PreparedDocument
    prepared=PreparedDocument((PageContent(PageInfo(1,100,100,60,0.8,True,'mixed'),'partial',image_png=b'png'),))
    result=InterpretationOutput.model_validate(expected(2)).to_domain()
    merged=unified_pages(prepared,result)
    assert merged.pages[0].text==expected(2)['page_texts'][0]['text']
    assert 'partial' not in merged.pages[0].text and merged.pages[0].image_png is None
    assert prepared.pages[0].image_png==b'png'  # Immutable source, released when caller drops it.


def test_real_sdk_serializes_vertex_json_schema_without_network(digital,monkeypatch):
    from google import genai
    from google.genai import types
    from google.auth.credentials import AnonymousCredentials
    calls=[]
    def factory(**kwargs):
        client=genai.Client(credentials=AnonymousCredentials(),**kwargs)
        assert client._api_client.location=='eu'
        assert client._api_client._http_options.base_url=='https://aiplatform.eu.rep.googleapis.com/'
        def request(method,path,request_dict,options=None):
            calls.append((method,path,request_dict))
            return types.HttpResponse(headers={'content-type':'application/json'},body=json.dumps({
                'candidates':[{'content':{'role':'model','parts':[{'text':json.dumps(expected(1))}]},'finishReason':'STOP'}],
                'usageMetadata':{'totalTokenCount':10},'modelVersion':'test-model',
            }))
        monkeypatch.setattr(client._api_client,'request',request)
        return client
    adapter=GeminiProvider(project='test-project',location='eu',model='test-model',client_factory=factory)
    result=adapter.interpret(digital,OutputLanguage.ENGLISH,deadline=time.monotonic()+60)
    assert_semantics(1,result)
    assert len(calls)==1 and calls[0][1]=='publishers/google/models/test-model:generateContent'
    assert calls[0][2]['generationConfig']['responseJsonSchema']
    schema=calls[0][2]['generationConfig']['responseJsonSchema']
    assert schema['additionalProperties'] is False
    assert set(schema['required'])==set(InterpretationOutput.model_fields)
    assert schema['properties']['obligations']=={'items':{'$ref':'#/$defs/ObligationCandidate'},'type':'array'}
    obligation=schema['$defs']['ObligationCandidate']
    assert obligation['additionalProperties'] is False
    assert obligation['properties']['confidence']['anyOf'][0]['enum']==['high','medium','low']
    assert obligation['properties']['deadline']=={'$ref':'#/$defs/DeadlineMention'}
    assert schema['$defs']['DeadlineMention']['properties']['date']=={'anyOf':[{'type':'string'},{'type':'null'}]}
    assert schema['$defs']['DeadlineMention']['properties']['amount']=={'anyOf':[{'type':'integer'},{'type':'null'}]}
    # The generation projection must leave the strict local validator intact.
    strict=InterpretationOutput.model_json_schema()
    assert strict['properties']['obligations']['maxItems']==20
    assert strict['$defs']['ObligationCandidate']['properties']['action']['maxLength']==500
    assert calls[0][2]['generationConfig']['responseMimeType']=='application/json'
    assert 'systemInstruction' in calls[0][2]
