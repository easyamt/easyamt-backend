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
