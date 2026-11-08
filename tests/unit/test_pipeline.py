from contextlib import contextmanager
from datetime import timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.application.pipeline import Pipeline
from app.domain.entities import Interpretation, OutputLanguage, PageInfo, PreparedDocument, ProcessingLimits
from app.domain.errors import DocumentNotFound, PersistenceUnavailable, ProcessingError, UploadRejected


@pytest.fixture
def setup_pipeline():
    repo=MagicMock()
    repo.claim.return_value=repo.set_stage.return_value=True
    document=SimpleNamespace(id=uuid4(),output_language=OutputLanguage.ENGLISH,receipt_date=None)
    repo.get.return_value=repo.create_upload.return_value=document
    @contextmanager
    def documents():yield repo
    reader=MagicMock()
    reader.inspect.return_value=(PageInfo(1,100,100,100,0,False,'digital'),)
    reader.extract.return_value=PreparedDocument(())
    provider=MagicMock()
    provider.interpret.return_value=Interpretation('other','de',None,None,None,'Synthetic summary',(),(),())
    pipeline=Pipeline(SimpleNamespace(documents=documents),reader,provider,ProcessingLimits(max_bytes=10,concurrent_jobs=1),clock=lambda:0)
    return pipeline,repo,reader,provider,document


def submit(setup):
    pipeline,repo,reader,provider,document=setup
    user=uuid4()
    assert pipeline.submit(user,b'%PDF-test',OutputLanguage.ENGLISH,None) is document
    return user


def test_happy_path_and_capacity_release(setup_pipeline):
    pipeline,repo,reader,provider,document=setup_pipeline
    user=submit(setup_pipeline)
    with pytest.raises(UploadRejected,match='service_busy'):
        pipeline.submit(user,b'x',OutputLanguage.ENGLISH,None)
    pipeline.run(user,document.id,b'%PDF-test')
    assert [call.args[2] for call in repo.set_stage.call_args_list]==['extracting','interpreting','validating','planning','persisting']
    assert repo.complete.call_args.args[3].task_plan.tasks==()
    repo.complete.assert_called_once()
    assert pipeline.slots.acquire(blocking=False)


@pytest.mark.parametrize('failure', ['oversize','inspect','database'])
def test_submission_rejections_release_slots(setup_pipeline,failure):
    pipeline,repo,reader,_,_=setup_pipeline
    if failure=='inspect':reader.inspect.side_effect=UploadRejected('invalid_file')
    if failure=='database':repo.create_upload.side_effect=PersistenceUnavailable
    with pytest.raises((UploadRejected,PersistenceUnavailable)):
        pipeline.submit(uuid4(),b'x'*11 if failure=='oversize' else b'x',OutputLanguage.ENGLISH,None)
    assert pipeline.slots.acquire(blocking=False)


@pytest.mark.parametrize('failure,code', [('pdf','invalid_file'),('llm','llm_unavailable'),('timeout','analysis_timeout'),('persist','persist_failed'),('unexpected','internal_error')])
def test_processing_failures_and_no_partial_completion(setup_pipeline,failure,code):
    pipeline,repo,reader,provider,document=setup_pipeline
    user=submit(setup_pipeline)
    if failure=='pdf':reader.extract.side_effect=UploadRejected('invalid_file')
    elif failure=='llm':provider.interpret.side_effect=ProcessingError('llm_unavailable')
    elif failure=='timeout':pipeline.clock=iter([0,pipeline.limits.stale_seconds]).__next__
    elif failure=='persist':repo.complete.side_effect=PersistenceUnavailable
    else:provider.interpret.side_effect=RuntimeError('private document text')
    pipeline.run(user,document.id,b'bytes')
    repo.fail.assert_called_once_with(user,document.id,code)
    assert pipeline.slots.acquire(blocking=False)


@pytest.mark.parametrize('where',['claim','stage'])
def test_deletion_or_duplicate_worker_does_not_recreate(setup_pipeline,where):
    pipeline,repo,reader,provider,document=setup_pipeline
    user=submit(setup_pipeline)
    if where=='claim':repo.claim.return_value=False
    else:repo.set_stage.return_value=False
    pipeline.run(user,document.id,b'bytes')
    provider.interpret.assert_not_called()
    repo.complete.assert_not_called()
    repo.fail.assert_not_called()
    assert pipeline.slots.acquire(blocking=False)


def test_failure_recording_outage_is_safe(setup_pipeline,caplog):
    pipeline,repo,reader,provider,document=setup_pipeline
    user=submit(setup_pipeline)
    provider.interpret.side_effect=RuntimeError('sensitive source')
    repo.fail.side_effect=PersistenceUnavailable
    pipeline.run(user,document.id,b'bytes')
    assert 'pipeline_failure_record_unavailable' in caplog.text and 'sensitive' not in caplog.text


def test_status_expires_stale_and_is_owner_scoped(setup_pipeline):
    pipeline,repo,_,_,document=setup_pipeline
    user=uuid4()
    assert pipeline.status(user,document.id) is document
    assert repo.expire_stale.call_args.args[:2]==(user,document.id)
    assert repo.expire_stale.call_args.args[2].tzinfo==timezone.utc
    repo.get.return_value=None
    with pytest.raises(DocumentNotFound):pipeline.status(user,document.id)


def test_extraction_consumes_the_shared_job_budget(setup_pipeline):
    pipeline, repo, reader, provider, document = setup_pipeline
    user = submit(setup_pipeline)
    elapsed = [0]
    pipeline.clock = lambda: elapsed[0]

    def extract(_):
        elapsed[0] += 30
        return PreparedDocument(())

    reader.extract.side_effect = extract
    pipeline.run(user, document.id, b'bytes')
    assert provider.interpret.call_args.kwargs['deadline'] == 180
    repo.complete.assert_called_once()
