# Gemini through Vertex AI
Source of truth: SAD v1.3 Cloud Run hosting amendment, ADR-017; language preference en, de, es.

## Current implementation
Phase two implements the Google Gen AI SDK adapter in explicit Vertex mode with project/location/model, ADC, schema-constrained JSON and no sampling overrides. It is invoked by the authenticated PDF upload background pipeline, never startup/health. Digital text and rendered scan/mixed pages use one fused request, with bounded transient retries and one structural repair allowance. See [phase two](phase-two-backend.md) and [explicit testing procedures](TESTING.md#j-phase-two-upload-and-candidate-analysis).
The SDK is pinned to google-genai==3.0.0; no retired Vertex generative modules are used. Updating .env alone does not deploy this source. Authorized local live checks exercised all five synthetic PDFs on 2026-11-08; see the [complete validation record](phase-two-validation-2026-11-08.md) for the per-run results and remaining acceptance checks.

The provider sends a structural generation schema and validates the full constraints with Pydantic after generation. A basic hello-world request can succeed while the PDF pipeline fails with `400 INVALID_ARGUMENT`: that combination occurred when the full validation schema was sent to Vertex. Removing only string constraints was insufficient; projecting out the combined length, pattern, range, array-count and format constraints resolved the rejection. Preserve local validation and the request limits when changing this projection. Prompt `phase2-v2` additionally requests review warnings for cancelled payments and hostile AI instructions found in a document.

## Google Cloud setup
1. Select a Google Cloud project linked to the billing account holding your credits.
2. Confirm credit eligibility, expiry and applicable Vertex AI services in that account. Credit coverage is not guaranteed by selecting Vertex alone.
3. Enable aiplatform.googleapis.com (Vertex AI API) and run.googleapis.com (hosting). See [deployment](cloud-run.md) for image publishing and secret storage.
4. Create the dedicated runtime service account easyamt-backend and grant it roles/aiplatform.user in the Vertex project. Attach it to Cloud Run at deployment; do not create or download a JSON key. Organization restrictions on key creation can remain in force.
5. Deploy the backend in europe-west3 and configure Vertex inference separately: GOOGLE_CLOUD_LOCATION=eu and GEMINI_MODEL=gemini-3.8-flash. Gemini 3.8 Flash is offered at global/us/eu endpoints; a request to its europe-west3 endpoint returned 404 NOT_FOUND. The SDK selects https://aiplatform.eu.rep.googleapis.com for eu. No global fallback is allowed. Verify model access and the applicable processing/residency terms in the project.
6. Set Cloud Billing budgets/alerts and Vertex quotas. Budget alerts do not stop spending; application quotas remain necessary.
7. Confirm residency/caching/abuse-monitoring conditions for that model/location before relying on them.

## Local development
Install Google Cloud CLI, then run (replace YOUR_PROJECT_ID):
```powershell
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```
In your existing .env, remove GEMINI_API_KEY and add:
```dotenv
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID
GOOGLE_CLOUD_LOCATION=eu
GEMINI_MODEL=gemini-3.8-flash
```
A regular gcloud auth login alone does not set up ADC. Do not put OAuth tokens in .env.
Existing .env files are private and were not overwritten by this migration.

## Cloud Run production: ADC and attached service account
Attach easyamt-backend@YOUR_PROJECT_ID.iam.gserviceaccount.com to the Cloud Run service/revision. The deployer needs permission to attach the account; this is separate from the runtime account's Vertex permissions.
ADC discovers the attached identity through the metadata service and obtains short-lived access tokens; the auth library handles refresh. Do not set GOOGLE_APPLICATION_CREDENTIALS on Cloud Run, even to an empty string.
No Google JSON key, external OIDC token exchange, identity pool or provider is needed. Do not define GEMINI_API_KEY or GOOGLE_API_KEY; there is no Developer API fallback. Remove obsolete external-host federation settings from your deployment configuration.
Set the project, verified EU inference location, Vertex switch and model as runtime environment variables. Attaching the account is Cloud Run configuration, not a custom application environment variable. Keep Supabase secrets in Secret Manager, with access limited to the required individual secrets. Do not implement credential selection or manual token exchange in domain or application code.
A mounted credential path on the host is not automatically available inside local Docker; configure an explicit read-only ADC mount if testing cloud access there.

## Acceptance checks when the adapter is implemented
- The existing manual smoke check is `python test_vertex.py`. It uses configured project/location/model and ADC, runs only explicitly, and makes a billable synthetic request; it is not part of tests or image builds.
- Synthetic hello-world call succeeds locally through developer ADC and separately on Cloud Run through the attached easyamt-backend identity.
- No API-key fallback; no permanent service-account key in the repository or image.
- Confirm the revision's runtime identity and token refresh without logging credentials. No local ADC file is copied into production.
- Verify the selected project receives Vertex usage in Cloud Billing and applicable credits are actually applied.
- Exercise unavailable model/region, authentication failures, timeout and bounded retry handling.
- Run L1-L4 regression fixtures before the demo.

## Official references
- https://cloud.google.com/run/docs/securing/service-identity
- https://cloud.google.com/run/docs/configuring/services/service-identity
- https://googleapis.github.io/python-genai/
- https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-8-flash
- https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/locations
- https://cloud.google.com/docs/authentication/provide-credentials-adc
