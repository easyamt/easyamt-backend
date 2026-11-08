"""Stateless generate_content calls; no SDK conversation/session is created."""
import logging
import random
import time
from typing import Any

import httpx
import httpx2
from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError

from app.domain.chat.entities import ChatModelRequest, ChatProviderResult
from app.domain.errors import ProcessingError
from app.infrastructure.llm.prompts import CHAT_SYSTEM_INSTRUCTION_V1
from app.schemas.chat import ChatModelOutput

logger = logging.getLogger(__name__)


def chat_response_schema() -> dict:
    # Inline the one nested citation definition; no recursive references.
    schema = ChatModelOutput.model_json_schema()
    citation = schema.pop('$defs')['ChatCitationOut']
    schema['properties']['citations']['items'] = citation
    return schema


def generate_chat(request: ChatModelRequest, *, project: str, location: str, model: str,
                  timeout: int, retries: int, max_output_tokens: int, client_factory: Any,
                  sleep: Any = time.sleep, clock: Any = time.monotonic) -> ChatProviderResult:
    if not project or not model or (location != 'eu' and not location.startswith('europe-')):
        raise ProcessingError('llm_unavailable')
    contents = [types.Content(role='user', parts=[types.Part.from_text(text=request.context.text)])]
    contents.extend(types.Content(role='model' if turn.role == 'assistant' else 'user',
        parts=[types.Part.from_text(text=turn.content)]) for turn in request.question.history)
    contents.append(types.Content(role='user', parts=[types.Part.from_text(text=request.question.message)]))
    repair, failures, attempts, tokens = False, 0, 0, 0
    started = clock()
    while True:
        attempts += 1
        try:
            with client_factory(vertexai=True, project=project, location=location,
                http_options=types.HttpOptions(api_version='v1', timeout=timeout * 1000,
                    retry_options=types.HttpRetryOptions(attempts=1))) as client:
                response = client.models.generate_content(model=model, contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=CHAT_SYSTEM_INSTRUCTION_V1.format(output_language=request.question.output_language),
                        response_mime_type='application/json', response_json_schema=chat_response_schema(),
                        max_output_tokens=max_output_tokens, automatic_continuation=False))
            tokens += getattr(response.usage_metadata, 'total_token_count', None) or 0
            candidates = response.candidates or []
            blocked = getattr(getattr(response, 'prompt_feedback', None), 'block_reason', None)
            reasons = [str(candidate.finish_reason).split('.')[-1] for candidate in candidates]
            if ((blocked and not str(blocked).endswith('UNSPECIFIED'))
                    or any(reason in ('SAFETY', 'BLOCKLIST', 'PROHIBITED_CONTENT') for reason in reasons)):
                raise ProcessingError('llm_blocked')
            if not candidates or reasons[0] != 'STOP' or not response.text:
                raise ProcessingError('llm_invalid_output')
            try:
                parsed = ChatModelOutput.model_validate_json(response.text)
            except ValidationError:
                if repair:
                    raise ProcessingError('llm_invalid_output') from None
                repair = True
                contents = contents + [types.Content(role='user', parts=[types.Part.from_text(text=
                    'Return a complete JSON object matching the response schema. '
                    'Use at most three citations and three followups, each followup at most 120 characters. '
                    'The answer must be at most 3000 characters. Do not add fields or invent document content.')])]
                continue
            return ChatProviderResult(parsed.to_domain(), tokens)
        except APIError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or failures >= retries:
                raise ProcessingError('llm_unavailable') from None
        except (httpx.TransportError, httpx2.TransportError, TimeoutError):
            if failures >= retries:
                raise ProcessingError('llm_unavailable') from None
        except ProcessingError:
            raise
        except Exception:
            raise ProcessingError('llm_unavailable') from None
        finally:
            logger.info('vertex_chat model=%s attempts=%s latency_ms=%s total_tokens=%s',
                        model, attempts, round((clock() - started) * 1000), tokens)
        sleep(2 ** failures + random.uniform(0, 0.25))
        failures += 1
