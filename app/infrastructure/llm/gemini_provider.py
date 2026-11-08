<<<<<<< HEAD
"""One bounded multimodal Vertex request, with explicit transient/repair allowances."""
import logging
import random
import time

from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError
import httpx
import httpx2

from app.domain.entities import OutputLanguage, PreparedDocument
from app.domain.errors import ProcessingError
from app.infrastructure.llm.prompts import PROMPT_VERSION, SYSTEM_INSTRUCTION
from app.schemas.llm_output import InterpretationOutput

logger = logging.getLogger(__name__)


class GeminiProvider:
    def __init__(self, *, project, location, model, timeout=60, retries=2, max_output_tokens=16000,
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
        repair = False
        transient_attempt = 0
        while True:
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise ProcessingError('analysis_timeout')
            try:
                with self.client_factory(
                    vertexai=True, project=self.project, location=self.location,
                    http_options=types.HttpOptions(api_version='v1', timeout=int(min(self.timeout, remaining) * 1000),
                                                  retry_options=types.HttpRetryOptions(attempts=1)),
                ) as client:
                    response = client.models.generate_content(
                        model=self.model, contents=[types.Content(role='user', parts=parts)],
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_INSTRUCTION, response_mime_type='application/json',
                            response_json_schema=InterpretationOutput.model_json_schema(), max_output_tokens=self.max_output_tokens,
                        ),
                    )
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
                    repair = True
                    # Do not echo model output or validation inputs into a second prompt/log.
                    parts = parts + [types.Part.from_text(text='Your previous output failed structural validation. Return a complete valid JSON object matching the schema and the numbered input pages. Do not add fields or change evidence language.')]
                    continue
                usage = response.usage_metadata
                logger.info('vertex_result model=%s prompt_version=%s attempts=%s repair=%s total_tokens=%s',
                            self.model, PROMPT_VERSION, transient_attempt + 1, repair,
                            getattr(usage, 'total_token_count', None))
                return result.to_domain()
            except APIError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or transient_attempt >= self.retries:
                    raise ProcessingError('llm_unavailable') from None
            except (httpx.TransportError, httpx2.TransportError, TimeoutError):
                if transient_attempt >= self.retries:
                    raise ProcessingError('llm_unavailable') from None
            except ProcessingError:
                raise
            except Exception:
                # ADC/transport exceptions must not leak provider bodies or credentials.
                raise ProcessingError('llm_unavailable') from None
            delay = min(2 ** transient_attempt + random.uniform(0, 0.25), max(0, deadline - self.clock()))
            self.sleep(delay)
            transient_attempt += 1
=======
"""Gemini on Vertex AI adapter boundary (SAD Cloud Run amendment, ADR-017).

Implementation pending with the LLM response schema and domain port.
Use google-genai Client(vertexai=True, project=..., location=...) with ADC.
Never provide an API key or load service-account private keys in application code.
Local ADC: developer OAuth. Cloud Run ADC: the attached easyamt-backend service
account with roles/aiplatform.user. ADC obtains short-lived metadata credentials;
do not set GOOGLE_APPLICATION_CREDENTIALS on Cloud Run.
Service identity is configured at deployment, not selected by application code.
Inject project/location/model/timeouts; keep sampling parameters unset.
Hosting and inference locations are separate: Cloud Run europe-west3, Vertex eu.
The SDK routes eu to https://aiplatform.eu.rep.googleapis.com automatically.
Preserve one structured multimodal call, typed errors, bounded retries and repair.
No client is created at import or server startup, so health checks need no Google access.
"""
>>>>>>> 939a65438673ccc4b1c06b9cfd8e4ee8e1b5504f
