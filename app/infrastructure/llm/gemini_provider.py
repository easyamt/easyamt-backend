"""One bounded multimodal Vertex request, with explicit transient/repair allowances."""
import logging
import random
import time
from uuid import uuid4

from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError
import httpx
import httpx2

from app.domain.entities import OutputLanguage, PreparedDocument
from app.domain.errors import ProcessingError
from app.infrastructure.llm.prompts import PROMPT_VERSION, SYSTEM_INSTRUCTION, SCHEMA_REPAIR_INSTRUCTION
from app.infrastructure.llm.response_schema import vertex_response_schema
from app.schemas.llm_output import InterpretationOutput
from app.domain.chat.entities import ChatModelRequest, ChatProviderResult
from app.infrastructure.llm.chat_provider import generate_chat

logger = logging.getLogger(__name__)


class GeminiProvider:
    def chat(self, request: ChatModelRequest) -> ChatProviderResult:
        return generate_chat(request, project=self.project, location=self.location, model=self.model,
            timeout=self.timeout, retries=self.retries, max_output_tokens=self.max_output_tokens,
            client_factory=self.client_factory, sleep=self.sleep, clock=self.clock)

    def __init__(self, *, project, location, model, timeout=90, retries=1, max_output_tokens=16000,
                 client_factory=genai.Client, sleep=time.sleep, clock=time.monotonic):
        self.project, self.location, self.model = project, location, model
        self.timeout, self.retries, self.max_output_tokens = timeout, retries, max_output_tokens
        self.client_factory, self.sleep, self.clock = client_factory, sleep, clock

    def interpret(self, document: PreparedDocument, language: OutputLanguage, *, deadline: float):
        if not self.project or not self.model or (self.location != 'eu' and not self.location.startswith('europe-')):
            raise ProcessingError('llm_unavailable')
        parts = [types.Part.from_text(text=f'Output language: {language.value}. Prompt version: {PROMPT_VERSION}.')]
        for page in document.pages:
            parts.append(types.Part.from_text(text=f'[PAGE {page.info.number} | {page.info.source}]\n' + page.text))
            if page.image_png:
                parts.append(types.Part.from_bytes(data=page.image_png, mime_type='image/png'))
        context = {'page_count': len(document.pages), 'visual_pages': [p.info.number for p in document.pages if p.info.needs_visual]}
        response_schema = vertex_response_schema()
        repair = False
        transient_attempt = 0
        attempts = 0
        operation_id = uuid4().hex
        while True:
            started = self.clock()
            remaining = deadline - started
            if remaining <= 0:
                raise ProcessingError('analysis_timeout')
            attempts += 1
            attempt_repair = repair
            outcome, http_status, exception_type, tokens = 'llm_unavailable', None, None, None
            request_timeout = max(1, int(min(self.timeout, remaining) * 1000))
            try:
                with self.client_factory(
                    vertexai=True, project=self.project, location=self.location,
                    http_options=types.HttpOptions(api_version='v1', timeout=request_timeout,
                                                  retry_options=types.HttpRetryOptions(attempts=1)),
                ) as client:
                    response = client.models.generate_content(
                        model=self.model, contents=[types.Content(role='user', parts=parts)],
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_INSTRUCTION, response_mime_type='application/json',
                            response_json_schema=response_schema, max_output_tokens=self.max_output_tokens,
                            automatic_continuation=False,
                        ),
                    )
                http_status = 200
                tokens = getattr(response.usage_metadata, 'total_token_count', None)
                if self.clock() >= deadline:
                    raise ProcessingError('analysis_timeout')
                candidates = response.candidates or []
                blocked = getattr(getattr(response, 'prompt_feedback', None), 'block_reason', None)
                if (blocked and not str(blocked).endswith('UNSPECIFIED')) or any(str(c.finish_reason).split('.')[-1] in ('SAFETY', 'BLOCKLIST', 'PROHIBITED_CONTENT') for c in candidates):
                    raise ProcessingError('llm_blocked')
                if not candidates or str(candidates[0].finish_reason).split('.')[-1] != 'STOP' or not response.text:
                    raise ProcessingError('llm_invalid_output')
                try:
                    result = InterpretationOutput.model_validate_json(response.text, context=context)
                except ValidationError:
                    if repair:
                        raise ProcessingError('llm_invalid_output') from None
                    outcome = 'schema_repair'
                    repair = True
                    # Do not echo model output or validation inputs into a second prompt/log.
                    parts = parts + [types.Part.from_text(text=SCHEMA_REPAIR_INSTRUCTION)]
                    continue
                result = result.to_domain()
                outcome = 'success'
                return result
            except APIError as exc:
                http_status, exception_type = exc.code, type(exc).__name__
                if self.clock() >= deadline:
                    outcome = 'analysis_timeout'
                    raise ProcessingError(outcome) from None
                if exc.code not in (429, 500, 502, 503, 504) or transient_attempt >= self.retries:
                    raise ProcessingError('llm_unavailable') from None
                outcome = 'retry'
            except (httpx.TransportError, httpx2.TransportError, TimeoutError) as exc:
                exception_type = type(exc).__name__
                if self.clock() >= deadline:
                    outcome = 'analysis_timeout'
                    raise ProcessingError(outcome) from None
                if transient_attempt >= self.retries:
                    raise ProcessingError('llm_unavailable') from None
                outcome = 'retry'
            except ProcessingError as exc:
                outcome = exc.code
                raise
            except Exception as exc:
                # Log only the class, never exception messages, bodies, or tracebacks.
                exception_type = type(exc).__name__
                raise ProcessingError('llm_unavailable') from None
            finally:
                logger.log(logging.INFO if outcome in ('success', 'schema_repair') else logging.WARNING,
                    'vertex_attempt operation_id=%s model=%s location=%s prompt_version=%s '
                    'attempt=%s repair=%s duration_ms=%s timeout_ms=%s outcome=%s '
                    'http_status=%s exception_type=%s total_tokens=%s',
                    operation_id, self.model, self.location, PROMPT_VERSION, attempts, attempt_repair,
                    round((self.clock() - started) * 1000), request_timeout, outcome,
                    http_status, exception_type, tokens)
            delay = min(2 ** transient_attempt + random.uniform(0, 0.25), max(0, deadline - self.clock()))
            self.sleep(delay)
            transient_attempt += 1
