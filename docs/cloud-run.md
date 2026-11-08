# Cloud Run deployment

The React/TypeScript SPA remains on Vercel. FastAPI runs on Google Cloud Run in `europe-west3`, with Supabase PostgreSQL/Auth and the existing PyMuPDF/Pydantic/NetworkX boundaries unchanged. Gemini is called through Vertex AI. The runtime identity is the attached `easyamt-backend` service account, discovered through ADC; no Google JSON key or external federation is required.

<<<<<<< HEAD
The deployment template and `cloudbuild.yaml` configure container deployment. Source now implements user JWT/document CRUD and phase-two PDF candidate processing; it still needs the normal reviewed release. Deterministic evidence/date/task processing remains pending. A successful deployment does not prove PDF model quality or application readiness. See [phase one](phase-one-backend.md) and [phase two](phase-two-backend.md).
=======
The deployment template and `cloudbuild.yaml` configure container deployment. The PDF/LLM pipeline and user JWT verification remain pending; a successful deployment does not prove inference or application readiness.
>>>>>>> 939a65438673ccc4b1c06b9cfd8e4ee8e1b5504f

## 1. Project and runtime identity

An authorized administrator enables Cloud Run, Vertex AI, Artifact Registry and Secret Manager APIs in the chosen billed project. Create `easyamt-backend` and grant it `roles/aiplatform.user` in the Vertex project. Do not weaken the organization policy blocking service-account key creation.

The deployer needs permission to deploy the image and `roles/iam.serviceAccountUser` on the runtime account to attach it. Do not give the runtime account deployment/admin roles. Image build/publish permissions belong to the build/deploy identity; building must not invoke Vertex or require runtime credentials.

## 2. Environment and secrets

Use `.env.example` locally. On Cloud Run set `APP_ENV=production`, the exact Vercel origin in `CORS_ORIGINS`, `SUPABASE_URL`, the Vertex switch, project, location and verified model.

<<<<<<< HEAD
JWT validation derives its issuer/JWKS endpoint from SUPABASE_URL. Optional ordinary variables are SUPABASE_JWT_AUDIENCE=authenticated, SUPABASE_JWKS_TIMEOUT_SECONDS=5 and SUPABASE_JWKS_CACHE_SECONDS=300. No new signing secret is needed for the verified ES256 project. The backend service-role secret remains reserved for future authorized administrative operations, not user authentication.

=======
>>>>>>> 939a65438673ccc4b1c06b9cfd8e4ee8e1b5504f
Cloud Run hosting uses `europe-west3`; Vertex inference uses `GOOGLE_CLOUD_LOCATION=eu` with `GEMINI_MODEL=gemini-3.8-flash`. The model is offered at global/us/eu endpoints, not at europe-west3. The SDK routes eu to `https://aiplatform.eu.rep.googleapis.com`. The backend remains in Frankfurt; inference uses the European Union multi-region. No implicit global fallback is allowed. Set the runtime account on the service; putting an email in `.env` does not attach an identity.

Create `easyamt-database-url` and `easyamt-supabase-service-role-key` in Secret Manager. Grant `roles/secretmanager.secretAccessor` to the runtime account on those individual secrets only. The template pins secret version `1`; replace it deliberately if needed. Database access retains the existing Supabase session pooler with TLS.

Do not set `GOOGLE_APPLICATION_CREDENTIALS`, Google API keys or external identity-provider variables. Do not copy `.env`, local OAuth credentials or Google private keys into the image. ADC obtains short-lived credentials from the Cloud Run metadata service.

## 3. Container and background work

The Dockerfile uses the platform-provided `PORT`, listens on `0.0.0.0` and runs one uvicorn worker. Cloud Run startup/liveness probes use `/health`; Docker `HEALTHCHECK` does not configure Cloud Run probes. `/ready` checks PostgreSQL separately during release verification. Existing `/healthz` and `/readyz` aliases are retained locally; use the new aliases externally because Cloud Run reserves some URL paths ending in `z` and may return its own 404 before reaching FastAPI.

<<<<<<< HEAD
The phase-two /upload endpoint returns 202 while an in-process task continues; phase-one JSON metadata creation returns 201 without scheduling work. The template uses instance-based billing (CPU throttling disabled), one minimum instance and one maximum instance. This prevents CPU suspension after the response and supports the implemented in-memory job cap. Idle charges apply; free hosting is not promised. External keep-alive pings are unnecessary.
=======
The MVP upload returns 202 while an in-process task continues. To preserve this, the template uses instance-based billing (CPU throttling disabled), one minimum instance and one maximum instance. This prevents CPU suspension after the response and preserves the in-memory job cap. Idle charges apply; free hosting is not promised. External keep-alive pings are unnecessary.
>>>>>>> 939a65438673ccc4b1c06b9cfd8e4ee8e1b5504f

The template starts with one CPU, 1 GiB memory and HTTP concurrency 8 so polling can coexist with work; measure memory against the existing upload/page/job limits. HTTP concurrency is distinct from `MAX_CONCURRENT_JOBS=2`. The 300-second HTTP timeout does not supervise post-response work: the pipeline timeout/watchdog remains required. Restarts and revision replacement can lose PDF bytes and tasks; persisted status and user retry remain the recovery mechanism. Avoid multiple workers/instances and split-revision traffic without revisiting quotas/job coordination. A durable queue remains deferred.

## 4. Build and release

Run existing checks and build the existing Dockerfile. Publish to the Artifact Registry Docker repository `easyamt-images` in `europe-west3` using the dedicated build identity; record the immutable image digest.

Make a deployment-specific copy of `deploy/cloud-run.yaml`. Replace `PROJECT_ID`, `IMAGE_DIGEST`, Vercel origin, Supabase URL and verified model. Keep secrets out of YAML/Git. Review the identity, IAM grants, secret versions, CPU allocation and instance limits. An authorized deployer can then apply the reviewed file:

```powershell
gcloud run services replace PATH_TO_REVIEWED_SERVICE.yaml --project YOUR_PROJECT_ID --region europe-west3
```

<<<<<<< HEAD
The template does not change invoker IAM. Keep the current service private until phase-one JWT/document isolation is released and verified and a separate access decision is made. Browser calls from Vercel ultimately require a compatible invocation design plus backend validation of Supabase bearer JWTs; a Supabase token is not a Google invoker token. An authorized private-service tester can use X-Serverless-Authorization for the Google identity token alongside Authorization for the Supabase user token. Paid analysis endpoints remain deferred until their quotas/user controls exist. Redeploying an already-public service does not revoke its invoker policy.
=======
The template does not change invoker IAM. Keep the service private while user authentication is pending. Browser calls from Vercel ultimately require public Cloud Run invocation plus backend validation of Supabase bearer JWTs; a Supabase token is not a Google invoker token. Do not publish document/account endpoints before JWT verification, user scoping and quotas exist. Redeploying an already-public service does not revoke its invoker policy.
>>>>>>> 939a65438673ccc4b1c06b9cfd8e4ee8e1b5504f

## 5. Release verification

Confirm the revision's `easyamt-backend` account, region, image digest, CPU allocation and instance limits. Check `/health` and `/ready` with the invocation method allowed by the service IAM policy. After the adapter exists, make a synthetic Vertex request using runtime ADC and verify usage/credits. Exercise token renewal, model/region failures and watchdog recovery. Logs go to Cloud Logging under the existing content-free policy. Verify Cloud Run/Vertex budget alerts and application quotas; alerts do not stop spending.

## 6. Automatic deployment from GitHub main

`cloudbuild.yaml` implements `main push -> Cloud Build -> image build -> isolated tests -> Artifact Registry -> Cloud Run`. The regional second-generation connection is `easyamt-github`, linked repository resource `easyamt-easyamt-backend` (GitHub `easyamt/easyamt-backend`), and trigger `easyamt-deploy` with branch pattern `^main$`. These regional resources use `europe-west3` in project `gen-lang-client-0222987100`.

The build identity is `easyamt-cloud-build@gen-lang-client-0222987100.iam.gserviceaccount.com`, separate from FastAPI's `easyamt-backend` runtime account. Build permissions: `roles/run.developer` and `roles/logging.logWriter` on the project; `roles/artifactregistry.writer` only on `easyamt-images`; `roles/iam.serviceAccountUser` only on `easyamt-backend`. The build account does not receive runtime Vertex or Supabase secret access.

Official builder images are pinned by digest. Tests run inside the newly built Python 3.13 container with test files mounted read-only; no production secrets or ADC credentials are injected into that test container. A test failure prevents the push/deploy steps. The image is tagged with `COMMIT_SHA`, resolved to its digest, and deployed by digest. Cloud Run receives the existing single-instance, always-allocated CPU settings and HTTP probes. CPU/minimum-instance idle costs apply.

The deployment never disables the invoker IAM check or grants public invocation. New services stay private. `_REGION=europe-west3` controls Cloud Run and Artifact Registry; `_VERTEX_LOCATION=eu` independently controls inference. Supabase secret references, the verified model and CORS settings are preserved across image deployments. The initial scaffold can serve `/health` while `/ready` returns 503 until the database configuration exists.

For the initial GitHub connection, the Cloud Build service agent temporarily needs Secret Manager Admin to create its OAuth secret. After installation reaches `COMPLETE`, restrict it to Secret Accessor on that connection's specific secret and remove the temporary project-wide Admin grant. Never read or copy the OAuth token into source code. GitHub authorization/application installation must be completed by an authorized user and can require organization approval.

Once `cloudbuild.yaml` is present in remote `main` and the connection is complete, the trigger uses:

```powershell
gcloud builds triggers create github --name=easyamt-deploy --repository=projects/gen-lang-client-0222987100/locations/europe-west3/connections/easyamt-github/repositories/easyamt-easyamt-backend --branch-pattern='^main$' --build-config=cloudbuild.yaml --region=europe-west3 --project=gen-lang-client-0222987100 --service-account=projects/gen-lang-client-0222987100/serviceAccounts/easyamt-cloud-build@gen-lang-client-0222987100.iam.gserviceaccount.com
```

Pushing to `main` after trigger creation runs it automatically. If the configuration was pushed before the trigger existed, verify the first release with `gcloud builds triggers run easyamt-deploy --branch=main --region=europe-west3 --project=gen-lang-client-0222987100`. This starts a billable build/deployment; no Google model inference is part of the pipeline.

## Official references

- https://cloud.google.com/run/docs/configuring/services/service-identity
- https://cloud.google.com/run/docs/securing/service-identity
- https://cloud.google.com/run/docs/configuring/billing-settings
- https://cloud.google.com/run/docs/configuring/min-instances
- https://cloud.google.com/run/docs/container-contract
- https://cloud.google.com/run/docs/configuring/secrets
- https://cloud.google.com/run/docs/configuring/healthchecks
- https://cloud.google.com/run/docs/known-issues#reserved-url-paths
- https://cloud.google.com/build/docs/automating-builds/github/connect-repo-github
- https://cloud.google.com/build/docs/deploying-builds/deploy-cloud-run
