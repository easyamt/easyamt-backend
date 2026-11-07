"""Gemini on Vertex AI adapter boundary (SAD v1.1, ADR-017).

Implementation pending with the LLM response schema and domain port.
Use google-genai Client(vertexai=True, project=..., location=...) with ADC.
Never provide an API key or load service-account private keys in application code.
Local ADC: developer OAuth. Render ADC: Workload Identity Federation.
Inject project/location/model/timeouts; keep sampling parameters unset.
Preserve one structured multimodal call, typed errors, bounded retries and repair.
No client is created at import or server startup, so health checks need no Google access.
"""
