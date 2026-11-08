import logging

from app.core.logging import configure_logging


def test_application_info_logs_reach_stderr_without_enabling_sdk_logs(monkeypatch, capsys):
    app_logger = logging.getLogger('app')
    sdk_logger = logging.getLogger('google.genai')
    sdk_level = sdk_logger.getEffectiveLevel()
    monkeypatch.setattr(logging.getLogger(), 'handlers', [])
    monkeypatch.setattr(app_logger, 'handlers', [])
    monkeypatch.setattr(app_logger, 'level', app_logger.level)
    configure_logging('INFO')
    configure_logging('INFO')
    assert len(app_logger.handlers) == 1
    logging.getLogger('app.infrastructure.llm.gemini_provider').info('vertex_attempt outcome=success')
    assert capsys.readouterr().err.count('vertex_attempt outcome=success') == 1
    assert sdk_logger.getEffectiveLevel() == sdk_level
