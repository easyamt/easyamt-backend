# Gemini through Vertex AI
Source of truth: SAD v1.1 Appendix A, ADR-017; language preference en, de, es.

## Current implementation
This repository is still a scaffold. Settings and the adapter boundary now target Vertex AI.
No LLM SDK client, inference endpoint or pipeline is implemented yet. Updating .env does not make analysis available.
The future adapter uses the Google Gen AI SDK in explicit Vertex mode with project and location, ADC, schema-constrained JSON and no sampling overrides.
Pin and validate the SDK version when implementing that adapter. Do not use the retired Vertex generative SDK modules.

## Google Cloud setup
1. Select a Google Cloud project linked to the billing account holding your credits.
2. Confirm credit eligibility, expiry and applicable Vertex AI services in that account. Credit coverage is not guaranteed by selecting Vertex alone.
3. Enable aiplatform.googleapis.com (Vertex AI API).
4. Grant the calling identity the Vertex AI User role (roles/aiplatform.user); grant service usage permissions if required by the quota project.
5. Choose a model available to this project in an EU region. Set GOOGLE_CLOUD_LOCATION and GEMINI_MODEL accordingly. Do not silently fall back to global.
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
GOOGLE_CLOUD_LOCATION=YOUR_VERIFIED_EU_LOCATION
GEMINI_MODEL=YOUR_VERIFIED_MODEL_ID
```
A regular gcloud auth login alone does not set up ADC. Do not put OAuth tokens in .env.
Existing .env files are private and were not overwritten by this migration.

## Render production: WIF
Verify OIDC availability for your Render plan before deployment.
Follow Render's OIDC guide to create a Google workload identity pool/provider with the exact workspace issuer and attribute mappings.
Restrict the provider's attribute condition to the intended workspace and service.
Grant the federated principal only the required Vertex permissions, or configure impersonation of a dedicated service account with roles/aiplatform.user and the appropriate workloadIdentityUser binding.
Set GCP_WORKLOAD_IDENTITY_PROVIDER to the full provider resource name in Render, plus project, EU location, Vertex switch and model.
On deployment Render creates the external-account credential configuration and sets GOOGLE_APPLICATION_CREDENTIALS to its path. Do not override this with a blank value or bake credentials into Docker.
ADC handles token renewal. Do not implement manual token exchange in domain or application code.
A mounted credential path on the host is not automatically available inside local Docker; configure an explicit read-only ADC mount if testing cloud access there.

## Acceptance checks when the adapter is implemented
- Synthetic hello-world call succeeds locally through ADC and separately on Render through WIF.
- No API-key fallback; no permanent service-account key in the repository or image.
- Verify the selected project receives Vertex usage in Cloud Billing and applicable credits are actually applied.
- Exercise unavailable model/region, authentication failures, timeout and bounded retry handling.
- Run L1-L4 regression fixtures before the demo.

## Official references
- https://render.com/docs/oidc
- https://googleapis.github.io/python-genai/
- https://cloud.google.com/docs/authentication/provide-credentials-adc
- https://cloud.google.com/iam/docs/workload-identity-federation-with-other-providers
