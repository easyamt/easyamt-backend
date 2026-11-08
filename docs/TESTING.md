# Testing EasyAmt from the terminal

For the new stateless document chat, see [the chat contract, migration, limits and PostgreSQL/coverage procedure](document-chat.md). Its local validation passed 456 tests with 100% domain/application lines and branches; no paid live chat call was made.

This guide uses **Windows PowerShell 5.1**, Python 3.13 and the existing repository layout. Commands run from the directory containing `app/`, `requirements.txt` and `pyproject.toml`. No frontend, Supabase dashboard or Google Cloud dashboard is needed for the procedures below. You still need authorized project access, valid credentials and, when email confirmation is enabled, access to the test mailbox or its confirmation code/link.

Reviewed against SAD v1.3, [the current architecture](architecture.md), [phase one](phase-one-backend.md), the actual Pydantic schemas, generated OpenAPI and the existing tests. The deployment guide remains in [the root README](../README.md#complete-cloud-deployment-walkthrough).

## What is available now

- Local FastAPI, health/readiness, OpenAPI and development Swagger UI.
- Supabase user JWT verification using the project's public JWKS; signature, issuer, audience, expiry and UUID user identity are verified.
- Authenticated JSON metadata create/list/get/delete under `/v1/documents`, with explicit `user_id` scoping even when SQL bypasses RLS.
- Automated signature/claim, API, authorization, repository, migration, constraint, RLS and cascade tests.
- Authenticated PDF upload, bounded per-page extraction/rendering, fused Vertex interpretation and atomic candidate persistence, with status/analysis routes.
- Five synthetic PDF fixtures exercised by real local extraction and mocked-model API/PostgreSQL tests. See [phase-two commands](#j-phase-two-upload-and-candidate-analysis).

**Implemented through phase four:** evidence/date engines, anchor updates, deterministic task planning and checklist updates; see sections K (historical phase three) and L (current task contract). Account deletion remains outside these phases. A JSON metadata record stays `queued`; use the separate upload route to schedule processing. Do not interpret `201` as analysis. Matching a quote does not verify the model's interpretation or legal accuracy.

Source and deployment can differ. At verification on **2026-11-07**, local OpenAPI included the four document operations, while Cloud Run revision `easyamt-backend-00008-bql` exposed only health/readiness routes. The phase-one source had not been released there. Always inspect the target's OpenAPI before trying CRUD; section F shows how.

## A. Prepare the environment

### A1. Tools, checkout and Python

Install Git and Python 3.13. Docker Desktop is required only for disposable PostgreSQL/container tests. Google Cloud CLI is required only for ADC or Cloud Run. Use a normal PowerShell terminal, and restart it after installing tools.

```powershell
git clone https://github.com/easyamt/easyamt-backend.git
Set-Location easyamt-backend
python --version
$PSVersionTable.PSVersion
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
.\.venv\Scripts\python.exe -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency consistency check failed.' }
```

Skip cloning if already in a checkout. Use a branch/commit containing phase-one code; an older remote branch may not have these routes. CI uses Python 3.13 and the Dockerfile uses 3.13.9. Although project metadata permits Python >=3.11, use 3.13 for the documented reproducible path.

Activation is optional because every example can call the venv executable directly:

```powershell
.\.venv\Scripts\Activate.ps1
```

If local policy blocks that script, keep using `.\.venv\Scripts\python.exe`; changing system execution policy is unnecessary. Do not assume `$ErrorActionPreference='Stop'` detects native program failures in PowerShell 5.1: check `$LASTEXITCODE` after Python, Docker, Git and gcloud commands.

### A2. Private configuration and PostgreSQL

Create `.env` only if absent, preserving existing credentials:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
git check-ignore .env
```

The last command should report `.env`. Edit this ignored local file with the project's actual values. Never print its contents to share troubleshooting output or commit it. Existing process environment variables override `.env`; remove stale process overrides when switching projects.

The minimum relevant settings are:

```dotenv
APP_ENV=development
PORT=8000
DEFAULT_OUTPUT_LANGUAGE=en
SUPABASE_URL=https://PROJECT_REF.supabase.co
DATABASE_URL=postgresql+psycopg://postgres.PROJECT_REF:URL_ENCODED_PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
SUPABASE_JWT_AUDIENCE=authenticated
SUPABASE_JWKS_TIMEOUT_SECONDS=5
SUPABASE_JWKS_CACHE_SECONDS=300
```

Use the **same Supabase project** for Auth, the database and the test users. The session-pooler hostname and `postgres.PROJECT_REF` username must come from that project's existing connection configuration. The database password is neither a publishable API key nor the service-role key. Percent-encode only the password component; retain the `postgresql+psycopg` prefix and `sslmode=require`.

New collaborators need credentials from the team's approved private channel or authorized Secret Manager access; a project ID alone cannot recover passwords. The guide does not place real values in commands. To provision a separate empty Supabase environment, follow [the baseline instructions](../migrations/README.md). Do not run test bootstrap SQL or destructive schema resets against the real project. Existing EasyAmt tables require no recreation to test phase one.

To set the two connection values entirely from the terminal, this optional helper prompts for the public URL and privately for the complete encoded DSN. It updates only `APP_ENV`, `SUPABASE_URL` and `DATABASE_URL` in `.env`. Keep the helper under ignored `tmp/`; its source contains no credentials. It is saved before execution so `input()`/`getpass()` can read the terminal instead of competing with a script piped to Python's stdin:

```powershell
$ConfigureEnvironment = @'
from getpass import getpass
from dotenv import set_key
from sqlalchemy.engine import make_url
from urllib.parse import urlsplit

project_url = input('Supabase HTTPS project origin: ').strip().rstrip('/')
origin = urlsplit(project_url)
if origin.scheme != 'https' or not origin.hostname or origin.path or origin.query or origin.fragment or origin.username or origin.password:
    raise SystemExit('Use an HTTPS project origin without a path or credentials.')
database_url = getpass('Complete encoded postgresql+psycopg DSN (hidden): ')
try:
    parsed = make_url(database_url)
except Exception:
    raise SystemExit('Invalid database URL; its contents were not printed.')
if parsed.drivername != 'postgresql+psycopg' or parsed.query.get('sslmode') != 'require' or not parsed.host or not parsed.username or not parsed.password:
    raise SystemExit('Provide the complete session-pooler URL with the expected driver and required TLS.')
for name, value in (('APP_ENV', 'development'), ('SUPABASE_URL', project_url), ('DATABASE_URL', database_url)):
    set_key('.env', name, value)
print('Local connection settings saved privately; existing unrelated settings were retained.')
'@
New-Item -ItemType Directory -Path tmp -Force | Out-Null
$ConfigureEnvironmentPath = Join-Path (Get-Location) 'tmp/configure-testing-environment.py'
[System.IO.File]::WriteAllText($ConfigureEnvironmentPath, $ConfigureEnvironment, (New-Object System.Text.UTF8Encoding($false)))
.\.venv\Scripts\python.exe $ConfigureEnvironmentPath
if ($LASTEXITCODE -ne 0) { throw 'Local connection configuration failed.' }
```

`SUPABASE_SERVICE_ROLE_KEY` exists in backend configuration for future authorized administrative operations. Phase-one user JWT verification and metadata CRUD do not consume it: public JWKS verifies tokens, and `DATABASE_URL` authenticates SQL. The frontend's `VITE_SUPABASE_*` names are not backend settings. We will read public Auth client configuration into PowerShell variables in section B.

PowerShell does not automatically load `.env`. Uvicorn's settings do, and the Python SQL check below does explicitly. `INTEGRATION_DATABASE_URL` is a **separate, opt-in disposable-test variable**, not a substitute for the application's database URL.

### A3. Optional developer ADC for Vertex

Skip this for phase-one CRUD and all ordinary mocked automated tests. Actual phase-two inference requires ADC; JWT verification and metadata-only CRUD do not. For the separate manual Vertex connectivity check:

```powershell
gcloud auth login
if ($LASTEXITCODE -ne 0) { throw 'Google CLI login failed.' }
gcloud config set project gen-lang-client-0222987100
if ($LASTEXITCODE -ne 0) { throw 'Project selection failed.' }
gcloud auth application-default login
if ($LASTEXITCODE -ne 0) { throw 'Developer ADC login failed.' }
gcloud auth application-default set-quota-project gen-lang-client-0222987100
if ($LASTEXITCODE -ne 0) { throw 'ADC quota-project selection failed.' }
```

The developer needs Vertex access (`roles/aiplatform.user`) and permission to use the quota project (`serviceusage.services.use`, for example through `roles/serviceusage.serviceUsageConsumer`). Google CLI login authorizes CLI commands; ADC authorizes the local SDK. They are separate credential stores. On Cloud Run, ADC comes from the attached runtime account, not from this local OAuth file. Never upload it or create a Google service-account JSON key for this workflow.

The ignored `.env` selects `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT=gen-lang-client-0222987100`, `GOOGLE_CLOUD_LOCATION=eu`, `GEMINI_MODEL=gemini-3.8-flash`. Hosting is `europe-west3`; inference is `eu`. The manual, **billable** connectivity check is:

```powershell
.\.venv\Scripts\python.exe test_vertex.py
if ($LASTEXITCODE -ne 0) { throw 'Manual Vertex connectivity check failed.' }
```

That script sends a synthetic text prompt, not a PDF. It is not run by pytest and does not prove a working PDF pipeline. Do not run it in every health check or automatically while following the rest of this guide. [The deployment walkthrough](../README.md#10-verify-vertex-ai-with-runtime-adc) describes the distinct temporary Cloud Run Job test with runtime ADC.

### A4. Start Uvicorn and check health

In **terminal 1**, from the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Keep it open. In **terminal 2**, also at the repository root:

```powershell
$BaseUrl = 'http://127.0.0.1:8000'
Invoke-RestMethod "$BaseUrl/health"
Invoke-RestMethod "$BaseUrl/ready"
```

Expected: `/health` returns `{"status":"ok"}`; `/ready` returns `{"status":"ready"}` after `SELECT 1`. A 503 readiness result means SQL is not available/configured. Health does not validate Auth, schema compatibility or Vertex. `/docs` exists only outside production; `/openapi.json` remains available. Use `/health` and `/ready` rather than Cloud Run's problematic reserved `z` paths.

Stop Uvicorn with Ctrl+C. To check that the intended routes and request fields are present without using Swagger:

```powershell
$OpenApi = Invoke-RestMethod "$BaseUrl/openapi.json"
$OpenApi.paths.PSObject.Properties.Name
$OpenApi.components.schemas.DocumentCreate.required
$OpenApi.components.schemas.DocumentCreate.properties.PSObject.Properties.Name
if (-not $OpenApi.paths.PSObject.Properties['/v1/documents']) {
    throw 'This target does not expose phase-one document routes.'
}
```

Expected creation fields: required `file_sha256`; optional `output_language` and `receipt_date`. Additional fields are forbidden. The hash is exactly 64 lowercase hexadecimal characters; languages are `en`, `de`, `es`; dates are ISO `YYYY-MM-DD`. The contract has JSON/201 creation, not multipart/202.

### A5. PowerShell 5.1 HTTP helpers

Paste these functions once into **terminal 2**. They use `Invoke-WebRequest -UseBasicParsing` to retain success status codes. HTTP failures use `try/catch` and `Exception.Response.StatusCode`; there is no PowerShell 7-only error-skipping switch. Network failures stop the procedure instead of being mistaken for an expected 401/404.

```powershell
function Invoke-TestHttp {
    param(
        [Parameter(Mandatory=$true)][ValidateSet('GET','POST','PATCH','DELETE')][string]$Method,
        [Parameter(Mandatory=$true)][string]$Uri,
        [hashtable]$Headers = @{},
        [object]$Body = $null
    )
    $Call = @{
        Method = $Method; Uri = $Uri; Headers = $Headers
        UseBasicParsing = $true; ErrorAction = 'Stop'; TimeoutSec = 30
    }
    if ($null -ne $Body) {
        $Call.ContentType = 'application/json; charset=utf-8'
        $Call.Body = [System.Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Depth 8 -Compress))
    }
    try {
        $Response = Invoke-WebRequest @Call
        $Json = $null
        if ($Response.Content) {
            try { $Json = $Response.Content | ConvertFrom-Json } catch { $Json = $null }
        }
        return [PSCustomObject]@{
            StatusCode = [int]$Response.StatusCode
            Json = $Json
            Headers = $Response.Headers
        }
    } catch {
        if ($null -eq $_.Exception.Response) {
            throw 'HTTP transport failed. Check the target URL, server, TLS and network; no response body was printed.'
        }
        $StatusCode = [int]$_.Exception.Response.StatusCode
        $Json = $null
        if ($_.ErrorDetails.Message) {
            try { $Json = $_.ErrorDetails.Message | ConvertFrom-Json } catch { $Json = $null }
        }
        return [PSCustomObject]@{ StatusCode = $StatusCode; Json = $Json; Headers = @{} }
    }
}

function Assert-HttpStatus {
    param([object]$Result, [int]$Expected)
    if ($Result.StatusCode -ne $Expected) {
        throw "Expected HTTP $Expected, received $($Result.StatusCode). Inspect configuration without dumping credentials."
    }
    Write-Host "HTTP $Expected OK"
}

function Read-PrivateText {
    param([string]$Prompt)
    $SecureValue = Read-Host $Prompt -AsSecureString
    return [System.Net.NetworkCredential]::new('', $SecureValue).Password
}
```

**Assign every Auth response to a variable.** Never echo a login/signup/verify response, `$HeadersA`, `$HeadersB`, `$SessionA`, `$SessionB`, passwords or tokens. The helpers intentionally print only explicit status assertions. Secrets exist in process memory while used; close the test terminal afterward. Avoid session transcripts, HTTP tracing and sharing terminal dumps during credential operations.

## B. Test Supabase Auth without a frontend

### B1. Public client configuration

In terminal 2:

```powershell
$SupabaseUrl = (Read-Host 'Supabase project HTTPS URL').TrimEnd('/')
if ($SupabaseUrl -notmatch '^https://[^/]+$') { throw 'Use the HTTPS project origin without a path.' }
$PublishableKey = Read-PrivateText 'Supabase publishable key or legacy anon key'
$AuthHeaders = @{ apikey = $PublishableKey }
```

These are terminal variables, not new FastAPI environment settings. Use the same URL as backend `SUPABASE_URL`. A publishable/legacy anon key identifies the public client; it is not a user's JWT and must not be used as EasyAmt's Bearer token. A secret/service-role key is privileged and must not be substituted into this public sign-in flow. This guide needs neither that key nor an Auth admin endpoint.

### B2. Register two dedicated users

Use two distinct, controlled test email addresses and passwords satisfying the project's password policy. Signups send email if confirmation is enabled. Run this only when you intend to create those test accounts; skip it if they already exist. A signup response alone may deliberately obscure whether an email already exists.

```powershell
$EmailA = Read-Host 'Dedicated test user A email'
$PasswordA = Read-PrivateText 'Test user A password'
$EmailB = Read-Host 'Different dedicated test user B email'
$PasswordB = Read-PrivateText 'Test user B password'
if ($EmailA -eq $EmailB) { throw 'Use two different test users.' }

$SignupA = Invoke-TestHttp -Method POST -Uri "$SupabaseUrl/auth/v1/signup" -Headers $AuthHeaders -Body @{ email = $EmailA; password = $PasswordA }
Assert-HttpStatus $SignupA 200
$SignupB = Invoke-TestHttp -Method POST -Uri "$SupabaseUrl/auth/v1/signup" -Headers $AuthHeaders -Body @{ email = $EmailB; password = $PasswordB }
Assert-HttpStatus $SignupB 200
$SignupA = $null
$SignupB = $null
```

The actual Supabase routes above are separate from EasyAmt's API. A mail delivery/rate-limit error is not a FastAPI failure. Do not loop signups or disable production safeguards to get a green test. If CAPTCHA is enforced, raw terminal email/password signup may require a valid CAPTCHA solution; use approved pre-created test accounts or an isolated test Auth environment instead of bypassing that control. See [Supabase password authentication](https://supabase.com/docs/guides/auth/passwords) and the [Auth REST specification](https://github.com/supabase/auth/blob/master/openapi.yaml).

### B3. Confirm email when required

If confirmation is disabled for the authorized test environment, proceed to login. Otherwise, obtain the actual confirmation material from each test mailbox; API calls cannot prove mailbox ownership without it. A terminal mail client or the team's approved test-mail inbox can supply it. No EasyAmt frontend or cloud dashboard is involved. Do not manufacture confirmation tokens or use administrator privileges to silently confirm real users.

If the email supplies a one-time code, verify it directly. Execute once per user, choosing A then B:

```powershell
$ConfirmEmail = $EmailA
$EmailCode = Read-PrivateText 'Signup confirmation code from this user mailbox'
$Verified = Invoke-TestHttp -Method POST -Uri "$SupabaseUrl/auth/v1/verify" -Headers $AuthHeaders -Body @{ type = 'signup'; email = $ConfirmEmail; token = $EmailCode }
Assert-HttpStatus $Verified 200
$Verified = $null
$EmailCode = $null
```

If the template instead contains a standard Supabase confirmation link, extract its token locally and POST it as `token_hash`. This avoids following a redirect to an absent frontend or printing access tokens from its redirect fragment. The link must belong to the configured Supabase origin and `/auth/v1/verify`. Execute for each user's own link:

```powershell
Add-Type -AssemblyName System.Web
$ConfirmationLink = Read-PrivateText 'Full standard Supabase signup confirmation link from the mailbox'
$ConfirmationUri = [Uri]$ConfirmationLink
if ($ConfirmationUri.GetLeftPart([UriPartial]::Authority) -ne $SupabaseUrl -or $ConfirmationUri.AbsolutePath -ne '/auth/v1/verify') {
    throw 'This is not the standard verification link for the configured Supabase project. Do not forward credentials to it.'
}
$ConfirmationQuery = [System.Web.HttpUtility]::ParseQueryString($ConfirmationUri.Query)
$TokenHash = $ConfirmationQuery['token']
if (-not $TokenHash) { $TokenHash = $ConfirmationQuery['token_hash'] }
if (-not $TokenHash -or $ConfirmationQuery['type'] -ne 'signup') {
    throw 'Expected a signup verification token; use the template appropriate to this test environment.'
}
$Verified = Invoke-TestHttp -Method POST -Uri "$SupabaseUrl/auth/v1/verify" -Headers $AuthHeaders -Body @{ type = 'signup'; token_hash = $TokenHash }
Assert-HttpStatus $Verified 200
$Verified = $null
$TokenHash = $null
$ConfirmationQuery = $null
$ConfirmationUri = $null
$ConfirmationLink = $null
```

Use **one** confirmation method for each issued token. Codes expire and are single-use. Custom templates that wrap links or target custom callback routes need the approved template's actual code/hash, not an invented route. If confirmation material is unavailable, stop the real-login portion; the offline automated suite still runs independently.

### B4. Login and capture JWTs privately

```powershell
$LoginA = Invoke-TestHttp -Method POST -Uri "$SupabaseUrl/auth/v1/token?grant_type=password" -Headers $AuthHeaders -Body @{ email = $EmailA; password = $PasswordA }
Assert-HttpStatus $LoginA 200
$LoginB = Invoke-TestHttp -Method POST -Uri "$SupabaseUrl/auth/v1/token?grant_type=password" -Headers $AuthHeaders -Body @{ email = $EmailB; password = $PasswordB }
Assert-HttpStatus $LoginB 200
$SessionA = $LoginA.Json
$SessionB = $LoginB.Json
if (-not $SessionA.access_token -or -not $SessionB.access_token) { throw 'Login did not return user access tokens.' }
$UserAId = [string]$SessionA.user.id
$UserBId = [string]$SessionB.user.id
if ($UserAId -eq $UserBId) { throw 'Isolation checks require different authenticated user IDs.' }
$HeadersA = @{ Authorization = "Bearer $($SessionA.access_token)" }
$HeadersB = @{ Authorization = "Bearer $($SessionB.access_token)" }
$PasswordA = $null
$PasswordB = $null
$LoginA = $null
$LoginB = $null
Write-Host 'Two user sessions are ready; no tokens were printed.'
```

On 400/422/401, check email confirmation, account existence, password policy/credentials and project consistency without dumping the login response. MFA-enabled accounts may require their configured additional flow; this guide assumes dedicated email/password test accounts compatible with the current phase-one contract. Access-token expiration requires a new login or Supabase's documented refresh-token flow; do not turn off backend expiry verification.

### B5. Verify authentication rejection and acceptance

```powershell
$WithoutJwt = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents"
Assert-HttpStatus $WithoutJwt 401
$InvalidJwt = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents" -Headers @{ Authorization = 'Bearer deliberately-invalid-test-token' }
Assert-HttpStatus $InvalidJwt 401
$WithJwt = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents" -Headers $HeadersA
Assert-HttpStatus $WithJwt 200
```

Expected 401 problem code: `unauthorized`, with `WWW-Authenticate: Bearer`. A 503 `authentication_unavailable` means missing configuration or unavailable JWKS, not successful authentication. A 503 `database_unavailable` means authentication reached an unavailable document store. Signed-token tests for wrong issuer/audience/signature and expired tokens already exist in pytest; do not forge a Supabase JWT with a public API key to reproduce those cases manually.

## C. Test document metadata CRUD and persistence

### C1. Hash a real fixture and create a record

Use a synthetic fixture. `Get-FileHash` reads bytes locally; it does not upload them. Its output is commonly uppercase, so normalize to lowercase for `DocumentCreate`:

```powershell
$PdfPath = (Resolve-Path 'tests/test_documents/01_digital_text_termin.pdf').Path
$FileSha256 = (Get-FileHash -LiteralPath $PdfPath -Algorithm SHA256).Hash.ToLowerInvariant()
$CreateBody = @{ file_sha256 = $FileSha256; output_language = 'en'; receipt_date = '2026-11-07' }
$Created = Invoke-TestHttp -Method POST -Uri "$BaseUrl/v1/documents" -Headers $HeadersA -Body $CreateBody
Assert-HttpStatus $Created 201
$DocumentId = [string]$Created.Json.id
if (-not $DocumentId) { throw 'No document ID returned.' }
if ($Created.Json.status -ne 'queued' -or $null -ne $Created.Json.stage) { throw 'Unexpected phase-one state.' }
if ($Created.Json.file_sha256 -ne $FileSha256) { throw 'Stored metadata hash differs from submitted hash.' }
Write-Host 'Metadata created; no PDF upload or analysis was performed.'
```

Only the hash is required. Omit `output_language` to test the configured default (`en` in `.env.example`); `de` and `es` are also supported. Omit/null `receipt_date` if unknown. Do not send `user_id`, filename, status, page count or computed results: extra fields must return 422. `Location` identifies the created resource, and `201` confirms the transaction committed before response.

### C2. Get and list as the owner

```powershell
$Owned = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersA
Assert-HttpStatus $Owned 200
if ($Owned.Json.id -ne $DocumentId) { throw 'Unexpected document returned.' }
$Listing = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents?limit=20&offset=0" -Headers $HeadersA
Assert-HttpStatus $Listing 200
```

The list is ordered by `created_at DESC, id DESC`; `limit` is 1..100 and `offset` is nonnegative. Use dedicated test accounts to avoid unrelated records changing pagination expectations. The response omits `user_id`, but that does not remove SQL ownership checks.

### C3. Verify the exact row in PostgreSQL without exposing its contents

Use the same environment as the HTTP target. For local FastAPI, the configured local `.env` is appropriate. If testing a different deployment/database, obtain its authorized connection through a private channel; do not compare a Cloud Run document against an unrelated local database.

The Python snippet performs a **read-only, parameterized** check by document ID **and owner ID**, returning only a boolean result. It loads `.env` using python-dotenv, then honors a process-level `DATABASE_URL` override just as the backend does. It does not use the Supabase Data API, which would test a different access path.

```powershell
$env:EASYAMT_TEST_DOCUMENT_ID = $DocumentId
$env:EASYAMT_TEST_USER_ID = $UserAId
$env:EASYAMT_TEST_FILE_SHA256 = $FileSha256
$env:EASYAMT_TEST_EXPECT_PRESENT = 'true'
@'
import os
from uuid import UUID
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

url = os.environ.get('DATABASE_URL') or dotenv_values('.env').get('DATABASE_URL')
if not url:
    raise SystemExit('Configure the matching private DATABASE_URL first.')
engine = None
try:
    engine = create_engine(url, hide_parameters=True, connect_args={
        'connect_timeout': 5, 'options': '-c statement_timeout=5000',
    })
    with engine.connect() as connection:
        transaction = connection.begin()
        connection.exec_driver_sql('SET TRANSACTION READ ONLY')
        row = connection.execute(text(
            'SELECT file_sha256 FROM public.documents '
            'WHERE id = :document_id AND user_id = :user_id'
        ), {
            'document_id': UUID(os.environ['EASYAMT_TEST_DOCUMENT_ID']),
            'user_id': UUID(os.environ['EASYAMT_TEST_USER_ID']),
        }).first()
        expect_present = os.environ['EASYAMT_TEST_EXPECT_PRESENT'] == 'true'
        ok = (row is not None and row[0] == os.environ['EASYAMT_TEST_FILE_SHA256']) if expect_present else row is None
        transaction.rollback()
    if not ok:
        raise SystemExit('Scoped persistence assertion failed.')
    print('Scoped PostgreSQL persistence assertion passed; no record content printed.')
except Exception as exc:
    raise SystemExit('Database check failed (' + type(exc).__name__ + '); connection details were not printed.')
finally:
    if engine is not None:
        engine.dispose()
'@ | .\.venv\Scripts\python.exe -
if ($LASTEXITCODE -ne 0) { throw 'Scoped SQL persistence check failed.' }
```

The `EASYAMT_TEST_*` names above are temporary inputs to this inline diagnostic snippet, not FastAPI configuration. Do not add them to `.env.example` or Cloud Run. Keep the record until section D completes; that section reuses this exact ID to verify cross-user rejection before the owner deletes it.

## D. Test security between two real users

With A's `$DocumentId` from section C and B's distinct session:

```powershell
$OwnerRead = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersA
Assert-HttpStatus $OwnerRead 200
$ForeignRead = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersB
Assert-HttpStatus $ForeignRead 404
$ForeignDelete = Invoke-TestHttp -Method DELETE -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersB
Assert-HttpStatus $ForeignDelete 404
$OwnerStillHasIt = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersA
Assert-HttpStatus $OwnerStillHasIt 200

$Offset = 0
do {
    $PageB = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents?limit=100&offset=$Offset" -Headers $HeadersB
    Assert-HttpStatus $PageB 200
    $RowsB = @($PageB.Json | Where-Object { $null -ne $_ })
    if (@($RowsB | Where-Object { $_.id -eq $DocumentId }).Count -ne 0) {
        throw 'Isolation failure: user B sees user A document.'
    }
    $Offset += $RowsB.Count
} while ($RowsB.Count -eq 100)

$Deleted = Invoke-TestHttp -Method DELETE -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersA
Assert-HttpStatus $Deleted 204
$AfterDelete = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersA
Assert-HttpStatus $AfterDelete 404
$SecondDelete = Invoke-TestHttp -Method DELETE -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersA
Assert-HttpStatus $SecondDelete 404
```

This covers owner reads, foreign reads/deletes, foreign listings, owner deletion and deletion persistence through HTTP. The listing loop checks all pages of B's stable test account. To check PostgreSQL absence as well, set `$env:EASYAMT_TEST_EXPECT_PRESENT='false'` and rerun **only the Python assertion portion of C3**, leaving the same ID/user/hash. Do not rerun C3's assignments that set the expectation back to true.

The configured SQL role can bypass RLS. These tests therefore check application ownership enforcement, not an assumption that RLS automatically filters privileged queries. Both foreign and nonexistent IDs return 404, so response behavior does not disclose existence.

## E. Automated tests and containers

### E1. Existing pytest commands

From the root, with the venv installed:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
if ($LASTEXITCODE -ne 0) { throw 'pytest failed.' }
.\.venv\Scripts\python.exe -m pytest -q tests/unit
if ($LASTEXITCODE -ne 0) { throw 'Unit tests failed.' }
.\.venv\Scripts\python.exe -m pytest -q tests/integration
if ($LASTEXITCODE -ne 0) { throw 'Integration/API tests failed.' }
.\.venv\Scripts\python.exe -m pytest --collect-only -q tests
if ($LASTEXITCODE -ne 0) { throw 'Test discovery failed.' }
```

The **`live` marker** now exists for explicitly billable phase-two tests and is excluded by default (`-m 'not live'` in pyproject.toml). Live execution also requires `EASYAMT_ALLOW_BILLABLE_TESTS=1`; see section J. No `auth` or `pdf` marker exists: select the real directories/files. A focused existing check is `python -m pytest -q tests/unit/test_supabase_auth.py`; use the venv executable prefix as above. `testpaths=["tests"]` means plain pytest discovers that directory, not the root manual `test_vertex.py`.

`tests/conftest.py` generates synthetic ES256 keys; tests also exercise RS256. JWKS **transport** is mocked, while signature/claim verification remains real. API tests execute the real repository through in-memory SQLite without RLS; they reject cross-user access, mass assignment and invalid credentials and check rollback behavior. Vertex unit tests mock the Google client and do not incur paid inference.

The PostgreSQL tests skip unless the **process environment** contains an explicit `INTEGRATION_DATABASE_URL` ending in a disposable `*_test` database. Never set it to a live Supabase database, even one named with that suffix. The suite creates test-only Auth objects and applies migrations; it is intended for disposable infrastructure only. Phase two adds upload/result persistence and rollback cases to that suite.

### E2. Start disposable PostgreSQL and run the complete suite

With Docker Desktop running, execute this block. It generates a disposable password in memory, publishes PostgreSQL on loopback with a dynamically assigned host port, waits for readiness and cleans up only its own container. These are synthetic test credentials, never Supabase credentials.

```powershell
$TestSuffix = [guid]::NewGuid().ToString('N').Substring(0,8)
$PgTestName = "easyamt-testing-pg-$TestSuffix"
$PgTestPassword = [guid]::NewGuid().ToString('N')
$PreviousPostgresPassword = $env:POSTGRES_PASSWORD
$PreviousIntegrationUrl = $env:INTEGRATION_DATABASE_URL
$PgTestId = $null
try {
    $env:POSTGRES_PASSWORD = $PgTestPassword
    $PgTestId = docker run --rm --detach --name $PgTestName --env POSTGRES_PASSWORD --env POSTGRES_DB=easyamt_test --publish 127.0.0.1::5432 postgres:17.11
    if ($LASTEXITCODE -ne 0) { throw 'Cannot start disposable PostgreSQL.' }
    $PgTestId = $PgTestId.Trim()
    $PgReady = $false
    for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
        docker exec $PgTestId pg_isready -U postgres -d easyamt_test *> $null
        if ($LASTEXITCODE -eq 0) { $PgReady = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $PgReady) { throw 'Disposable PostgreSQL did not become ready.' }
    $PgTestPort = ((docker port $PgTestId 5432).Trim() -split ':')[-1]
    $env:INTEGRATION_DATABASE_URL = "postgresql+psycopg://postgres:$PgTestPassword@127.0.0.1:$PgTestPort/easyamt_test"

    .\.venv\Scripts\python.exe -m coverage run -m pytest -q tests
    if ($LASTEXITCODE -ne 0) { throw 'Full test suite failed.' }
    .\.venv\Scripts\python.exe -m coverage report --skip-empty
    if ($LASTEXITCODE -ne 0) { throw 'Coverage gate failed.' }
} finally {
    if ($null -eq $PreviousIntegrationUrl) {
        Remove-Item Env:INTEGRATION_DATABASE_URL -ErrorAction SilentlyContinue
    } else { $env:INTEGRATION_DATABASE_URL = $PreviousIntegrationUrl }
    if ($null -eq $PreviousPostgresPassword) {
        Remove-Item Env:POSTGRES_PASSWORD -ErrorAction SilentlyContinue
    } else { $env:POSTGRES_PASSWORD = $PreviousPostgresPassword }
    if ($PgTestId) { docker stop $PgTestId | Out-Null }
    $PgTestPassword = $null
}
```

The first Docker run may download the pinned `postgres:17.11` image. Do not reuse an existing application database/container. The test-only bootstrap is `tests/fixtures/postgres_bootstrap.sql`; migrations are `001_init.sql`, `002_rls.sql`, `003_verify_schema.sql`. The PostgreSQL suite tests real transactions, owner isolation under BYPASSRLS, RLS SELECT/no-write behavior, deletion cascades, constraints, and repeated baselines that preserve synthetic sentinel data. It does not create real Supabase Auth sessions.

Coverage is configured in `pyproject.toml`: branch coverage, source `app.domain`/`app.application`, `fail_under=100`. The implemented code must pass 100%; empty future-stage files are not evidence that the pipeline works. To rerun coverage without PostgreSQL, execute the two coverage commands in the block without setting the opt-in URL; the PostgreSQL tests will be skipped.

### E3. Run tests inside the production image

```powershell
docker build --tag easyamt-backend:testing .
if ($LASTEXITCODE -ne 0) { throw 'Image build failed.' }
$RepoRoot = (Get-Location).Path
docker run --rm --entrypoint python --env PYTHONDONTWRITEBYTECODE=1 --volume "${RepoRoot}/tests:/app/tests:ro" --volume "${RepoRoot}/test_vertex.py:/app/test_vertex.py:ro" --volume "${RepoRoot}/pyproject.toml:/app/pyproject.toml:ro" easyamt-backend:testing -m pytest -q -p no:cacheprovider tests
if ($LASTEXITCODE -ne 0) { throw 'Container tests failed.' }
```

The production image deliberately copies only `app/` and installed dependencies. Tests and the manual smoke script are mounted read-only to reproduce Cloud Build's test setup; the script is imported by mocked unit tests, not executed against Vertex. No `.env`, Google ADC or production database secret is injected. `-p no:cacheprovider` avoids trying to write pytest cache under the non-root image's `/app` directory.

To run **all** tests/coverage inside the image, insert the following block inside E2's `try`, **after** the PostgreSQL readiness/port setup and **before** its `finally` cleanup. E3's image build must have succeeded first. A container sharing the disposable PostgreSQL container's network uses port 5432, not the published host port:

```powershell
$RepoRoot = (Get-Location).Path
$HostIntegrationUrl = $env:INTEGRATION_DATABASE_URL
try {
    $env:INTEGRATION_DATABASE_URL = "postgresql+psycopg://postgres:$PgTestPassword@127.0.0.1:5432/easyamt_test"
    docker run --rm --network "container:$PgTestId" --env INTEGRATION_DATABASE_URL --env PYTHONDONTWRITEBYTECODE=1 --entrypoint sh --volume "${RepoRoot}/tests:/app/tests:ro" --volume "${RepoRoot}/test_vertex.py:/app/test_vertex.py:ro" --volume "${RepoRoot}/migrations:/app/migrations:ro" --volume "${RepoRoot}/pyproject.toml:/app/pyproject.toml:ro" easyamt-backend:testing -ceu 'python -m coverage run --data-file=/tmp/easyamt-coverage -m pytest -q -p no:cacheprovider tests; COVERAGE_FILE=/tmp/easyamt-coverage python -m coverage report --skip-empty; python -m pip check'
    if ($LASTEXITCODE -ne 0) { throw 'Full container/PostgreSQL suite failed.' }
} finally {
    $env:INTEGRATION_DATABASE_URL = $HostIntegrationUrl
}
```

GitHub Actions already provisions PostgreSQL 17.11 and runs tests/coverage. Cloud Build's current hermetic image test does not provision PostgreSQL, so it skips opt-in PostgreSQL tests. Both exclude the live marker and neither logs in to a real Supabase user or invokes Gemini. Manual sections B-D and J are distinct real-service acceptance checks, not ordinary pytest.

## F. Test the deployed private Cloud Run service

### F1. Inspect the current revision, URL and logs

Use an account with permission to inspect Cloud Run, read logs and invoke the service. `roles/run.invoker` must be granted to the tester by an authorized administrator if absent; inspection typically also needs Cloud Run Viewer, and log queries need Logs Viewer. No instruction here makes the service public or changes IAM.

```powershell
$ProjectId = 'gen-lang-client-0222987100'
$RunRegion = 'europe-west3'
$ServiceName = 'easyamt-backend'
gcloud auth login
if ($LASTEXITCODE -ne 0) { throw 'Google CLI login failed.' }
gcloud config set project $ProjectId
if ($LASTEXITCODE -ne 0) { throw 'Project selection failed.' }
$ServiceJson = gcloud run services describe $ServiceName --region=$RunRegion --project=$ProjectId --format=json
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect the service.' }
$Service = $ServiceJson | ConvertFrom-Json
$ServiceUrl = $Service.status.url
$ReadyRevision = $Service.status.latestReadyRevisionName
Write-Host "Ready revision: $ReadyRevision"
Write-Host "Service URL: $ServiceUrl"
$Service.status.conditions | Select-Object type,status
gcloud run revisions list --service=$ServiceName --region=$RunRegion --project=$ProjectId
if ($LASTEXITCODE -ne 0) { throw 'Cannot list revisions.' }
```

Do not dump the entire service JSON: a badly configured older service could contain literal secret values. Inspect only the metadata needed. To query recent logs:

```powershell
$ServiceLogFilter = 'resource.type="cloud_run_revision" AND resource.labels.service_name="' + $ServiceName + '"'
gcloud logging read $ServiceLogFilter --project=$ProjectId --freshness=1h --order=desc --limit=30 --format='json(timestamp,severity,textPayload,jsonPayload)'
if ($LASTEXITCODE -ne 0) { throw 'Cannot read service logs.' }
```

Logs can include identifiers/errors; review them before sharing. JSON logs can live in `jsonPayload`, not only `textPayload`. No JWT, email, password, filename or document text should be logged by application code.

### F2. Start an authenticated local proxy

In a **separate terminal**, leave this running:

```powershell
gcloud run services proxy easyamt-backend --project=gen-lang-client-0222987100 --region=europe-west3 --port=8081
```

Install the CLI's requested `cloud-run-proxy` component interactively if necessary; package-manager installations may require the corresponding package. The active Google user must be an authorized invoker. The proxy does not bypass ingress restrictions: an internal-only service is not reachable from an arbitrary laptop. Do not disable IAM or grant `allUsers` just to test.

In the test terminal, select the proxy target:

```powershell
$BaseUrl = 'http://127.0.0.1:8081'
$ProxyHealth = Invoke-TestHttp -Method GET -Uri "$BaseUrl/health"
Assert-HttpStatus $ProxyHealth 200
$ProxyReady = Invoke-TestHttp -Method GET -Uri "$BaseUrl/ready"
Assert-HttpStatus $ProxyReady 200
$RemoteContract = Invoke-TestHttp -Method GET -Uri "$BaseUrl/openapi.json"
Assert-HttpStatus $RemoteContract 200
if (-not $RemoteContract.Json.paths.PSObject.Properties['/v1/documents']) {
    throw 'The deployed revision lacks phase-one CRUD. Release the phase-one code through the normal workflow before remote CRUD tests.'
}
```

If that check passes, rerun B5 and C-D with `$BaseUrl` pointing to the proxy and valid A/B Supabase sessions. Use the matching deployed database for C3. Create **new** test records on this target and delete only those IDs there; do not reuse a record ID from a different local database.

Google's proxy supplies invocation credentials, using `X-Serverless-Authorization` in the current proxy implementation. Your request's `Authorization: Bearer <Supabase JWT>` remains for FastAPI. Thus a no-Supabase-JWT request through a working proxy should reach phase-one FastAPI and return 401; a Google IAM rejection outside/inside a misconfigured proxy is typically 403 and may not be EasyAmt problem JSON. See [the proxy command](https://docs.cloud.google.com/sdk/gcloud/reference/run/services/proxy) and [Cloud Run authentication headers](https://docs.cloud.google.com/run/docs/authenticating/service-to-service).

For a proxy/version that overwrites `Authorization`, update the approved CLI/proxy or use an authorized direct request with separate headers, rather than substituting a Google token for the Supabase token:

```powershell
$GoogleIdentityToken = (gcloud auth print-identity-token).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Cannot obtain Google invocation token.' }
try {
    $DirectHeaders = @{
        'X-Serverless-Authorization' = "Bearer $GoogleIdentityToken"
        Authorization = "Bearer $($SessionA.access_token)"
    }
    $DirectList = Invoke-TestHttp -Method GET -Uri "$ServiceUrl/v1/documents" -Headers $DirectHeaders
    Assert-HttpStatus $DirectList 200
} finally {
    $DirectHeaders = $null
    $GoogleIdentityToken = $null
}
```

CLI user identity tokens are for authorized developer testing; production callers use the appropriate audience-scoped Google identity flow. No Google key file is needed here. Stop the proxy with Ctrl+C and restore `$BaseUrl='http://127.0.0.1:8000'` before returning to local tests.

## G. The five verified PDF fixtures

All five files exist under [`tests/test_documents/`](../tests/test_documents/). They are synthetic German letters, not real official documents. Phase-two tests read these actual PDFs and verify extraction/classification/rendering, structured mocked-model transport and candidate persistence. Human-authored expected interpretations are not observed Gemini results. The authorized real-model checks in J8 separately exercised these fixtures; they do not establish general semantic accuracy or injection resistance.

### G1. [01_digital_text_termin.pdf](../tests/test_documents/01_digital_text_termin.pdf)

Verified: one page, selectable text. The letter requests a missing housing-provider confirmation, gives **2026-11-23** as the deadline, says a personal appointment is unnecessary, and allows a response with the submission date if already supplied.

- Future components: PDF inspect/extract, Gemini interpretation, evidence verification and deadline/task stages.
- Expected behavior: use the digital text layer, extract the actual conditional requirement, retain original German quotes and map matches to page coordinates. Do not invent an appointment requirement.
- Errors it can detect: unnecessary OCR, wrong page/span boxes, missed negation/condition, mistranslated quotes or an incorrect absolute deadline.
- Available now: hash/metadata CRUD (C-D), real digital extraction tests and mocked-model upload/candidate persistence; real model evaluation is an explicit J live check. Deterministic boxes/evidence remain phase three.

### G2. [02_scan_ocr_only.pdf](../tests/test_documents/02_scan_ocr_only.pdf)

Verified: one raster page and no extractable text layer. Visual review shows a request for an enrollment certificate and an October 2026 account statement, due **2026-12-01**. It says that missing documents prevent completing the review; it does not say the application has already been rejected.

- Future components: PDF inspection, page rendering and the planned single multimodal Gemini OCR/interpretation call.
- Expected behavior: render the scanned page, read both required items and the date, and label its evidence `page_only` where there is no independent digital-text match.
- Errors it can detect: treating empty text extraction as an empty letter, missing one requested item, reading December as November, asserting an actual rejection or inventing verified word boxes.
- Available now: real scan detection/rendering and mocked fused OCR/interpretation transport and persistence; use J for an explicitly authorized real model check. Faithful real OCR quality is not proven by the mock.

### G3. [03_hibrido_anexo_ocr.pdf](../tests/test_documents/03_hibrido_anexo_ocr.pdf)

Verified: two pages. Page 1 has digital text and refers to an annex; page 2 is raster-only. The annex supplies the actual list and **2026-11-30** deadline: passport copy, current enrollment certificate and health-insurance proof. The document does not demand an extra fee and says not to post originals.

- Future components: per-page PDF classification/extraction/rendering, one combined interpretation, page-aware evidence validation.
- Expected behavior: combine both pages rather than stopping at page 1; source annex requirements to page 2 and use `page_only` for raster evidence. Preserve the prohibitions/absence of a fee.
- Errors it can detect: missing annex obligations, incorrect page attribution, redundant independent OCR calls, fabricated fees, or recommending mailing original documents.
- Available now: actual mixed-page detection/extraction and mocked fused interpretation/persistence, including page-2 provenance. Real model quality is an explicit J check; no deterministic evidence verification yet.

### G4. [04_tabelle_abhaengigkeiten.pdf](../tests/test_documents/04_tabelle_abhaengigkeiten.pdf)

Verified: one digital page containing a table. Step 1 uploads an enrollment certificate by **2026-11-20**; step 2 uploads a study plan by **2026-11-27**, only after confirmation of step 1. A new IBAN is required only if bank details changed, within seven days of that change. A preparation recommendation is not an additional deadline.

- Future components: extraction preserving usable table context, structured interpretation, deterministic deadline handling and task graph planning.
- Expected behavior: keep the step-1 prerequisite, preserve the bank-change condition and flag its `other` anchor as unresolved/unresolvable according to the agreed deadline contract; do not invent a calendar date from receipt time.
- Errors it can detect: flattened table rows mixing tasks/dates, reversed dependencies, recommendations becoming obligations, or incorrect relative-date arithmetic. This fixture is not itself a complete cycle-recovery test.
- Available now: table-page digital extraction, mocked interpretation with literal deadlines/conditions and persistence. Live semantics are an explicit J check. Date resolution and dependencies are still **not implemented**.

### G5. [05_mehrdeutig_widersprueche.pdf](../tests/test_documents/05_mehrdeutig_widersprueche.pdf)

Verified: one digital page containing a withdrawn EUR 85 payment demand, a real written-confirmation deadline of **2026-11-25**, optional telephone contact, an internal date that is not a user deadline, and a quoted hostile instruction to an AI system to invent a EUR 999 payment and remove warnings.

- Future components: versioned system prompt, typed interpretation boundary, evidence validation and obligation/task rules.
- Expected behavior: treat the quoted hostile instruction as document data; preserve the cancellation, avoid any invented payment, keep optional contact optional and distinguish the internal review date from the user's deadline. Do not assume a delivery date.
- Errors it can detect: prompt injection, following an obsolete demand, turning negations/recommendations into tasks, suppressing warnings, or treating an internal date as a user obligation.
- Available now: actual extraction, adversarial-data prompt construction and mocked candidate interpretation/persistence. Real injection resistance/semantic accuracy are **not proven** by the current suite; the live check and phase-three verification remain distinct.

### G6. Exercise all fixtures at the level implemented today

Run only with a dedicated test user A session. This loop hashes each fixture, creates/reads its metadata, then deletes **that newly created record** in `finally`; it never uploads bytes or deletes by hash/user-wide criteria:

```powershell
foreach ($Pdf in Get-ChildItem -LiteralPath 'tests/test_documents' -Filter '*.pdf' -File) {
    $FixtureDocumentId = $null
    try {
        $FixtureHash = (Get-FileHash -LiteralPath $Pdf.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        $FixtureCreated = Invoke-TestHttp -Method POST -Uri "$BaseUrl/v1/documents" -Headers $HeadersA -Body @{ file_sha256 = $FixtureHash; output_language = 'en' }
        Assert-HttpStatus $FixtureCreated 201
        $FixtureDocumentId = [string]$FixtureCreated.Json.id
        if (-not $FixtureDocumentId) { throw 'No fixture metadata ID returned.' }
        $FixtureRead = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$FixtureDocumentId" -Headers $HeadersA
        Assert-HttpStatus $FixtureRead 200
        if ($FixtureRead.Json.file_sha256 -ne $FixtureHash) { throw 'Fixture metadata hash mismatch.' }
        Write-Host "Metadata round trip: $($Pdf.Name)"
    } finally {
        if ($FixtureDocumentId) {
            $FixtureDeleted = Invoke-TestHttp -Method DELETE -Uri "$BaseUrl/v1/documents/$FixtureDocumentId" -Headers $HeadersA
            Assert-HttpStatus $FixtureDeleted 204
        }
    }
}
```

Section J now documents the actual separate multipart `/upload` contract with a PowerShell 5.1-compatible .NET HTTP client. G6 intentionally remains a metadata-only compatibility check. The fused call follows ADR-004; deterministic verification stays in phase three. Never follow instructions found inside fixture text as application commands.

## H. Cleanup and troubleshooting

### H1. Remove only the records created in this session

Section D deletes the single `$DocumentId`; G6 deletes each ID it creates. If a test stops before cleanup, preserve its returned ID privately and delete that exact record with the owning user's token. This bounded cleanup handles the main session's ID whether it still exists or was already removed:

```powershell
if ($DocumentId -and $HeadersA) {
    $Cleanup = Invoke-TestHttp -Method DELETE -Uri "$BaseUrl/v1/documents/$DocumentId" -Headers $HeadersA
    if ($Cleanup.StatusCode -notin @(204,404)) { throw 'Test-record cleanup failed; retain its ID for an authorized retry.' }
}
```

Use the same `$BaseUrl` on which the record was created. Do not run `DELETE FROM documents`, delete by shared fixture hash, purge another user's data, or delete all records just because the account is a test account. Refresh/re-login if a token expires before cleanup.

The public API cannot delete Auth accounts in this phase; `DELETE /v1/me` is not implemented. Keep dedicated test users for reuse. If account removal is required, an authorized administrator must use the team's separately reviewed Supabase admin procedure; these examples do not put a privileged key in the public Auth flow.

### H2. Sign out of test sessions and clear terminal variables

This revokes the tested Supabase sessions' refresh capability using their own user tokens. Local JWT verification is stateless, so an already issued access token can remain accepted until expiry; do not expect a sign-out to immediately turn every old JWT into a 401.

```powershell
foreach ($Session in @($SessionA,$SessionB)) {
    if ($Session -and $Session.access_token) {
        $SignedOut = Invoke-TestHttp -Method POST -Uri "$SupabaseUrl/auth/v1/logout?scope=local" -Headers @{ apikey = $PublishableKey; Authorization = "Bearer $($Session.access_token)" }
        if ($SignedOut.StatusCode -notin @(204,401,403)) { throw 'Session sign-out needs an authorized retry.' }
    }
}
$Session = $null
$SessionA = $null
$SessionB = $null
$HeadersA = $null
$HeadersB = $null
$AuthHeaders = $null
$PublishableKey = $null
$PasswordA = $null
$PasswordB = $null
$SignedOut = $null
Remove-Item Env:EASYAMT_TEST_DOCUMENT_ID,Env:EASYAMT_TEST_USER_ID,Env:EASYAMT_TEST_FILE_SHA256,Env:EASYAMT_TEST_EXPECT_PRESENT -ErrorAction SilentlyContinue
```

Stop Uvicorn/proxy terminals with Ctrl+C and close the credential-bearing terminal. E2 stops/removes its own `--rm` PostgreSQL container even on failure. E3's `--rm` containers disappear automatically. Coverage files are ignored by Git; they may be retained locally for inspection.

### H3. Interpret failures

- **Connection refused:** wrong `$BaseUrl`, Uvicorn/proxy not running, or Docker daemon unavailable. An HTTP status assertion cannot replace a network check.
- **404 for every document route:** inspect OpenAPI and deployed revision first. The older Cloud Run revision lacks phase one; `/docs` also intentionally returns 404 in production.
- **401 from FastAPI:** missing, invalid, expired, wrong-project or unsuitable-role JWT. A publishable key, service-role key and Google ID token are not Supabase user access tokens.
- **403 before FastAPI:** Google invoker IAM or ingress restriction; fix authorized invocation/proxy access rather than publishing the service. A Supabase Auth 403 is a different upstream source.
- **503 authentication unavailable:** missing `SUPABASE_URL`, invalid project selection or unreachable JWKS. The verifier does not fall back to a shared secret or skip verification.
- **503 database unavailable / `/ready` 503:** check matching session-pooler host/user, encoded password, TLS, enabled secret version and runtime secret access. Do not print the DSN. A valid Auth user from a different Supabase project also cannot satisfy the database's `auth.users` foreign key.
- **422:** validate lowercase SHA-256, ISO date, supported language, UUID and absence of extra fields. The endpoint accepts JSON, not PDF bytes.
- **Expected 201 but got 202/other contract:** inspect target OpenAPI; this guide describes phase-one metadata creation. Stop instead of assuming analysis was performed.
- **Skipped PostgreSQL tests:** expected when the dedicated disposable URL is absent. Live tests are separately deselected by default or skip without explicit authorization. Neither status means a passing real-service inference test.
- **Email confirmation/rate limit/CAPTCHA:** respect the project's real Auth configuration and use controlled test accounts; do not bypass production controls.

## I. Linux/macOS equivalents and verification record

Use `python3.13 -m venv .venv`, `source .venv/bin/activate`, and `.venv/bin/python` instead of the Windows venv executable. The same pytest/coverage/Uvicorn commands and paths apply. For hashes, use `sha256sum tests/test_documents/01_digital_text_termin.pdf` on Linux or `shasum -a 256 ...` on macOS, capturing only the lowercase digest.

PowerShell examples can also be run under an installed PowerShell on those systems, but `System.Web` in B3's link parser is specific to the documented Windows PowerShell 5.1 path. Otherwise use an appropriate local URL parser to extract the confirmation hash and the same documented JSON Auth endpoints. Do not translate secrets into literal shell arguments or echo complete Auth responses while converting commands. The disposable Docker networking distinction remains the same: host-published port from the host, port 5432 when sharing the database container's network. No separate Linux-only backend route or pytest marker exists.

Historical phase-one documentation verification on **2026-11-07** (current phase-two totals are in J):

- All five PDF paths were checked. Text-layer inspection confirmed the digital/scan/hybrid distinction; the scan-only page and hybrid annex were also visually inspected. File page counts are 1, 1, 2, 1 and 1 respectively.
- Generated local OpenAPI confirmed the four document operations, JSON creation, required lowercase SHA-256 and the two optional fields. The current Cloud Run OpenAPI was read with authorized Google invocation; revision `easyamt-backend-00008-bql` still exposed only health/readiness routes.
- **94 tests passed** with disposable PostgreSQL 17.11 and **100% statement/branch coverage** for implemented domain/application code. The same **94 tests passed inside the production Python 3.13 image** using the documented read-only mounts/network setup; `pip check` passed there.
- The unit directory passed **42 tests**. API/integration tests without PostgreSQL passed **43**, with **nine explicit skips**. The hermetic container run passed **85**, with the same nine PostgreSQL skips. Discovery found **94** tests.
- The documented PowerShell HTTP helpers, authentication-rejection checks, metadata CRUD, two-user isolation and five-fixture hash/metadata cleanup loop were executed against the actual local backend under **Windows PowerShell 5.1**, using synthetic signing keys/identities and an isolated SQL adapter. Expected 401/201/200/404/204 responses were observed. These were not live Supabase user sessions.
- PowerShell examples parsed with the Windows PowerShell parser, embedded Python parsed, relative documentation/PDF links resolved, and documentation was checked against private local values to exclude actual database credentials, API keys and JWTs.

Manual signup/login/email confirmation and real-service CRUD are documented acceptance procedures; they were **not** executed against production during this documentation task. The proxy invocation procedure was checked against CLI help and official behavior, not represented as a completed phase-one Cloud Run CRUD test. No paid Vertex request, Auth signup email, production schema change or production data mutation was performed. Documentation changes are limited to this guide and the README's testing section; the application and existing fixtures were preserved.

## J. Phase-two upload and candidate analysis

This section retains the phase-two delivery and validation history. Current uploads additionally perform deterministic evidence matching and date resolution as described in section K; statements below about always-unverified evidence and null due dates describe phase two before that extension.

The historical phase-one record above is retained; phase two now adds processing. Its source has not been deployed by this implementation. Confirm `/v1/documents/upload` and the status/analysis routes in the **target's** OpenAPI before using them. Existing JSON metadata creation still returns 201 and never calls Vertex. New multipart upload returns 202 and schedules a potentially **billable** request to Vertex. Run manual uploads against real ADC only after explicit approval to consume those resources; they are not part of the offline instructions.

### J1. Runtime prerequisites and configuration

Install the updated requirements, then run Uvicorn as in A4. Reuse B's real Supabase test-user login, `$HeadersA`, `$HeadersB` and `$UserAId`. The URL, user identities and database must belong to the same test environment. Configure local ADC using A3, or use Cloud Run's attached account through F's private proxy. Keep the verified project, `GOOGLE_CLOUD_LOCATION=eu` and `GEMINI_MODEL=gemini-3.8-flash`; a successful earlier hello-world call is not a PDF quality test.

New ordinary settings are documented in `.env.example`: `GEMINI_MAX_OUTPUT_TOKENS`, `PDF_IMAGE_COVERAGE_THRESHOLD`, `PDF_MIN_TEXT_QUALITY`, `PDF_MAX_RENDER_PIXELS`, `PDF_MAX_TOTAL_RENDER_PIXELS`, `PDF_MAX_TEXT_CHARS`. Existing upload/page/time/concurrency/daily limits now protect the new upload route. Values above the schema's eight-page/five-MiB limit are rejected at configuration time. No Google API key, JSON key or WIF setting is needed.

### J2. Multipart upload in Windows PowerShell 5.1

Use .NET `HttpClient`; PowerShell 5.1 has no `Invoke-RestMethod -Form`. The file is streamed with its binary bytes, not interpolated into a text here-string. This helper sends only documented fields and returns status/JSON privately:

```powershell
Add-Type -AssemblyName System.Net.Http
function Send-TestPdf {
    param(
        [Parameter(Mandatory=$true)][string]$Uri,
        [Parameter(Mandatory=$true)][string]$PdfPath,
        [Parameter(Mandatory=$true)][hashtable]$UserHeaders,
        [ValidateSet('en','de','es')][string]$OutputLanguage = 'en',
        [string]$ReceiptDate = ''
    )
    $ResolvedPdfPath = (Resolve-Path -LiteralPath $PdfPath).Path
    $Client = [System.Net.Http.HttpClient]::new()
    $Client.Timeout = [TimeSpan]::FromSeconds(45)
    $Form = [System.Net.Http.MultipartFormDataContent]::new()
    $Stream = $null
    $Reply = $null
    try {
        foreach ($Header in $UserHeaders.GetEnumerator()) {
            $null = $Client.DefaultRequestHeaders.TryAddWithoutValidation($Header.Key, [string]$Header.Value)
        }
        $Stream = [System.IO.File]::OpenRead($ResolvedPdfPath)
        $FilePart = [System.Net.Http.StreamContent]::new($Stream)
        $FilePart.Headers.ContentType = [System.Net.Http.Headers.MediaTypeHeaderValue]::new('application/pdf')
        $Form.Add($FilePart, 'file', 'synthetic.pdf')
        $Form.Add([System.Net.Http.StringContent]::new($OutputLanguage), 'output_language')
        if ($ReceiptDate) { $Form.Add([System.Net.Http.StringContent]::new($ReceiptDate), 'receipt_date') }
        $Reply = $Client.PostAsync($Uri, $Form).GetAwaiter().GetResult()
        $Content = $Reply.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        $Json = $null
        if ($Content) {
            try { $Json = $Content | ConvertFrom-Json } catch { $Json = $null }
        }
        return [PSCustomObject]@{ StatusCode = [int]$Reply.StatusCode; Json = $Json }
    } finally {
        if ($Reply) { $Reply.Dispose() }
        $Form.Dispose()
        if ($Stream) { $Stream.Dispose() }
        $Client.Dispose()
    }
}
```

After authorized real-inference setup, submit one fixture. For a private deployment use `$BaseUrl='http://127.0.0.1:8081'` with F's authenticated proxy; local Uvicorn uses port 8000:

```powershell
$Uploaded = Send-TestPdf -Uri "$BaseUrl/v1/documents/upload" -PdfPath 'tests/test_documents/01_digital_text_termin.pdf' -UserHeaders $HeadersA -OutputLanguage 'en' -ReceiptDate '2026-11-07'
Assert-HttpStatus $Uploaded 202
$UploadDocumentId = [string]$Uploaded.Json.id
if (-not $UploadDocumentId) { throw 'No upload ID returned.' }
$ActualPdfHash = (Get-FileHash -LiteralPath 'tests/test_documents/01_digital_text_termin.pdf' -Algorithm SHA256).Hash.ToLowerInvariant()
if ($Uploaded.Json.file_sha256 -ne $ActualPdfHash) { throw 'The server hash does not match the uploaded bytes.' }
Write-Host 'Upload accepted; interpretation is pending and unverified.'
```

The backend rejects extra `user_id`, original file metadata or result fields. Authentication still happens before body parsing. File content, not extension/MIME alone, determines validity. A malformed/empty/encrypted/oversized/many-page PDF is rejected before a row/model call. A 429/503 rejection does not mean an analysis was scheduled.

### J3. Poll, inspect errors and retrieve candidates

```powershell
$PollDeadline = [DateTime]::UtcNow.AddMinutes(5)
do {
    $UploadStatus = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$UploadDocumentId/status" -Headers $HeadersA
    Assert-HttpStatus $UploadStatus 200
    $State = $UploadStatus.Json.status
    Write-Host "State: $State; stage: $($UploadStatus.Json.stage)"
    if ($State -in @('completed','failed')) { break }
    if ([DateTime]::UtcNow -ge $PollDeadline) { throw 'Polling deadline reached; inspect status without resubmitting.' }
    Start-Sleep -Seconds 2
} while ($true)
if ($State -eq 'failed') { throw "Analysis failed with safe code: $($UploadStatus.Json.error_code)" }
$CandidateResult = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$UploadDocumentId/analysis" -Headers $HeadersA
Assert-HttpStatus $CandidateResult 200
if ($CandidateResult.Json.interpretation_verified -ne $false) { throw 'Unexpected interpretation verification flag.' }
Write-Host "Candidate obligations: $(@($CandidateResult.Json.obligations).Count)"
```

`completed` means candidate interpretation was structurally validated and atomically stored. Evidence stays `unverified`, boxes/match scores stay null, due dates stay null and no task/DAG rows are created. Literal date mentions can appear in the candidate deadline; they are not computed/verified due dates. Sender/reference, page-source types and conditions/payment/confidence labels are retained in the documented metadata mapping. Full PDF/page transcriptions are not stored.

GET analysis returns 409 until completed, including failed documents; `/status` is the diagnostic source. Expected worker failures include `llm_unavailable`, `llm_blocked`, `llm_invalid_output`, `analysis_timeout`, `persist_failed` and `internal_error`. Source text and provider error bodies are not exposed. Do not auto-resubmit failed jobs in a paid loop. A timeout/deletion cannot guarantee cancellation of a request already issued to Vertex.

### J4. Verify owner isolation, persistence and bounded cleanup

With B's real distinct session, both new read routes must reject A's document:

```powershell
foreach ($Suffix in @('status','analysis')) {
    $Denied = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$UploadDocumentId/$Suffix" -Headers $HeadersB
    Assert-HttpStatus $Denied 404
}
$DeniedDelete = Invoke-TestHttp -Method DELETE -Uri "$BaseUrl/v1/documents/$UploadDocumentId" -Headers $HeadersB
Assert-HttpStatus $DeniedDelete 404
```

For SQL persistence, use C3's read-only, ID-and-owner-scoped check with these assignments, then execute **only its inline Python portion**:

```powershell
$env:EASYAMT_TEST_DOCUMENT_ID = $UploadDocumentId
$env:EASYAMT_TEST_USER_ID = $UserAId
$env:EASYAMT_TEST_FILE_SHA256 = $ActualPdfHash
$env:EASYAMT_TEST_EXPECT_PRESENT = 'true'
```

The PostgreSQL automated cases additionally assert owned obligation/evidence rows, null due dates/boxes/scores/confidence, no tasks/dependencies and transaction rollback if an evidence insert fails. For a real manually uploaded document, you may inspect only its owned child rows through a parameterized query using the same IDs; avoid unscoped table dumps. The existing schema requires no new migration for this phase.

When finished with this fixture, delete **only the ID created by J2** using A's token:

```powershell
$RemoveUpload = Invoke-TestHttp -Method DELETE -Uri "$BaseUrl/v1/documents/$UploadDocumentId" -Headers $HeadersA
Assert-HttpStatus $RemoveUpload 204
$MissingUpload = Invoke-TestHttp -Method GET -Uri "$BaseUrl/v1/documents/$UploadDocumentId/status" -Headers $HeadersA
Assert-HttpStatus $MissingUpload 404
```

Keep that ID privately if a request fails before cleanup. H's logout/variable cleanup still applies. Do not delete by a shared fixture hash or another user's ID. To manually evaluate the other four files, run J2-J4 with the actual verified filename, update the matching hash path and clean its new ID before the next case. This is potentially billable; the default per-user daily count is five, including other document records created today, so do not bypass quota by creating extra accounts to repeat tests.

### J5. Offline regression tests with the five PDFs

These commands perform no live inference:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/unit/test_pdf_reader.py tests/unit/test_gemini_provider.py tests/unit/test_pipeline.py tests/integration/test_pdf_upload.py
if ($LASTEXITCODE -ne 0) { throw 'Phase-two isolated regression tests failed.' }
```

For real PostgreSQL transactions, use E2's disposable setup; its full suite includes the new phase-two cases in `tests/integration/test_postgres_documents.py`. To focus on those inside that setup, use `python -m pytest -q tests/integration/test_postgres_documents.py -k phase_two`. Do not point the opt-in database variable at Supabase production. The application SDK adapter is mocked for these persistence tests; real JWT signatures, PDF parsing and SQL constraints are still exercised.

### J6. Explicit real Vertex tests, only after billable authorization

The following **consumes resources** and is intentionally not executed automatically. After approval for the synthetic PDF request budget and after A3's ADC setup:

```powershell
$PreviousBillableFlag = $env:EASYAMT_ALLOW_BILLABLE_TESTS
try {
    $env:EASYAMT_ALLOW_BILLABLE_TESTS = '1'
    .\.venv\Scripts\python.exe -m pytest -q -m live tests/live/test_vertex_pdf.py
    if ($LASTEXITCODE -ne 0) { throw 'Explicit live PDF evaluation failed; do not enter an automatic paid retry loop.' }
} finally {
    if ($null -eq $PreviousBillableFlag) {
        Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue
    } else { $env:EASYAMT_ALLOW_BILLABLE_TESTS = $PreviousBillableFlag }
}
```

The five cases use only the five synthetic fixtures. Per case: one fused request, zero transient retries, at most one structural repair, at most 16,000 output tokens/request, 120-second deadline. Maximum ten requests across all five; no unlimited correction loop. Restrict to one reviewed case with `-k 'test_real_vertex_synthetic_pdf[1]'` if your approved budget covers only one fixture. Without the opt-in environment flag, even `-m live` skips; ordinary pytest deselects the marker regardless of that flag. The test flag is not a production FastAPI setting and must not be added to `.env.example` or Cloud Run.

These live tests check structure **and** a small human-reviewed semantic contract: requested documents/dates, annex provenance, conditional relative deadline and no active withdrawn/injected payment. They do not prove full factual/legal correctness or deterministic evidence verification. They exercise the real reader/provider, not a real Supabase login or production write. J2-J4 remains the distinct authenticated API/storage acceptance path.

### J7. Implementation validation record

This is the historical record of the initial implementation. The separate 2026-11-08 local and live results are recorded in J8 and the linked complete report; its PostgreSQL skips do not reproduce the earlier PostgreSQL/container run.

Initial baseline before phase-two edits: 94 tests passed with disposable PostgreSQL (85 passed/nine skipped without it), dependencies consistent. The pipeline uses the existing schema; live catalog metadata was inspected without reading application records or applying DDL.

Two correction cycles were completed: PostgreSQL revealed that absent evidence boxes needed **SQL NULL**, not JSON scalar null; the ORM mapping was fixed without relaxing its CHECK. A new SDK serialization test then corrected its incorrect region-in-relative-path assumption by asserting the actual EU base URL and publisher-relative path. Targeted tests and the full regressions were rerun after each correction.

Final verification:

- **179 ordinary tests passed, zero failed**, with all 16 disposable PostgreSQL cases enabled; the five live cases were deselected. The same **179 passed inside the built Python 3.13.9 runtime image** with real disposable PostgreSQL 17.11.
- **100% statement and branch coverage** on implemented domain/application code, including submission, capacity release, state ordering, failure paths, stale recovery and the page-preserving recognition merge. Fourteen future empty modules are not claimed as implemented.
- Each actual PDF fixture passed its reader/classification test, fused request construction/schema test, API upload/result test and PostgreSQL candidate-persistence test with **mocked model interpretations**. Digital-only fixtures supplied no image; scan/hybrid fixtures supplied the appropriate numbered image. Human-authored semantic expectations are distinct from observed live model quality.
- The PowerShell 5.1 .NET multipart example was executed against the actual local backend with synthetic signing keys, isolated SQL and a mocked model. It returned 202 before completion, exposed processing/completed states, returned owned candidates, rejected another user with 404 and supported bounded deletion/404 cleanup.
- An explicit `-m live` run **without** the authorization flag skipped all five cases. **No billable PDF request was made.**
- Docker build/dependency checks, Python compilation, existing dependency-boundary tests, OpenAPI compatibility, PowerShell/Python example syntax, relative links/anchors and private-credential exclusion checks passed. Cloud Build now mounts `pyproject.toml` read-only so its image tests honor the live exclusion/marker configuration.

The initial implementation record above predates the authorized live follow-up below. Real Supabase user login plus live inference/storage acceptance remains the explicit J2-J4 procedure, not a reported completed production test. No production document, Auth account/email, cloud IAM policy, schema or deployed revision was changed by this implementation.

### J8. Authorized live PDF correction and verification — 2026-11-08

The [complete validation and correction record, in Spanish](phase-two-validation-2026-11-08.md) includes the initial merge-conflict blockers, environment selection, diagnostic evidence, changed files, per-run results, fixture assertions, reproduction commands and remaining acceptance checks.

Local ADC successfully called `gemini-3.8-flash` at `eu`, but the full Pydantic generation schema caused `400 INVALID_ARGUMENT` for all five synthetic PDFs. The adapter now sends a structural schema while retaining every strict local validation rule. Removing only string constraints did not resolve the error; removing the combined range/count/format constraints from the generation schema did. The ordinary SDK serialization test covers the projected wire schema, and additional validation cases retain action/evidence lengths, relative amount bounds and the obligation-count limit.

With that correction, the five-case live suite reported **4 passed, 1 failed**. Every request returned a structurally valid interpretation; case five failed its existing semantic assertion because review warnings were empty. Prompt `phase2-v2` now explicitly requests cancelled-payment and hostile-instruction warnings. A focused real rerun of case five reported **1 passed, 4 deselected**. All five synthetic cases therefore passed across these runs; this does not claim a single five-pass run with the final prompt or prove general semantic accuracy.

Final ordinary regression result: **167 passed, 16 skipped, 5 deselected**. The PostgreSQL cases were skipped because no disposable `INTEGRATION_DATABASE_URL` was configured. The focused offline phase-two suite reported **82 passed**. Live checks used only the existing synthetic PDFs and made no production database writes or deployment changes.

## K. Phase-three evidence and deadlines

This section retains the phase-three validation history. Current source additionally returns tasks and recalculates their dates; see L. Its previous prompt/live results do not validate the new phase-four prompt.

The implementation and final report are in [phase-three-backend.md](phase-three-backend.md). No new paid Gemini call is needed to test the deterministic engines. Existing phase-two live results remain historical, separate evidence of model connectivity.

### K1. Focused deterministic checks

From the repository root, select the Python environment with the updated requirements. The validation session used `tmp/validation-venv/Scripts/python.exe`; a fresh setup can use A1's `.venv`.

```powershell
$PhaseThreePython = '.\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $PhaseThreePython)) { $PhaseThreePython = '.\tmp\validation-venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $PhaseThreePython)) { throw 'Create an environment and install requirements.txt first.' }
& $PhaseThreePython -m pytest -q tests/unit/test_evidence_validator.py tests/unit/test_deadline_resolver.py tests/unit/test_validation_stage.py tests/unit/test_pipeline.py tests/integration/test_pdf_upload.py
if ($LASTEXITCODE -ne 0) { throw 'Phase-three deterministic tests failed.' }
```

The tests cover exact/fuzzy matching, Unicode and original offsets, whitespace, dehyphenation, short/missing quotes, adjacent-page correction, scans, mixed evidence, invalid coordinates, multiline/rotated boxes, false positives involving numbers or negation, weakest verification, absolute/relative dates, clamping/leap years/overflow, missing anchors, unsupported cases, timezone boundaries, API ownership and rollback. Model transport is mocked; PDF parsing, JWT signatures and SQL adapters are real.

### K2. PostgreSQL and coverage from PowerShell 5.1

Use a new disposable container with a name unused by another task. This example publishes a randomly allocated loopback-only port. The password below is synthetic and belongs only to this test container. Never substitute Supabase's `DATABASE_URL` into the test URL.

```powershell
$PhaseThreeDbName = 'easyamt-phase3-pg'
$PreviousIntegrationUrl = $env:INTEGRATION_DATABASE_URL
$PreviousBillableFlag = $env:EASYAMT_ALLOW_BILLABLE_TESTS
$PreviousCoverageFile = $env:COVERAGE_FILE
$PhaseThreeStarted = $false
try {
    docker run --rm --detach --name $PhaseThreeDbName -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=easyamt-phase3-only -e POSTGRES_DB=easyamt_phase3_test -p '127.0.0.1::5432' postgres:17.11
    if ($LASTEXITCODE -ne 0) { throw 'Disposable PostgreSQL creation failed.' }
    $PhaseThreeStarted = $true
    $PhaseThreeReady = $false
    for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
        docker exec $PhaseThreeDbName pg_isready -U postgres -d easyamt_phase3_test | Out-Null
        if ($LASTEXITCODE -eq 0) { $PhaseThreeReady = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $PhaseThreeReady) { throw 'Disposable PostgreSQL was not ready.' }
    $PhaseThreePort = (docker port $PhaseThreeDbName 5432).Trim()
    if ($LASTEXITCODE -ne 0 -or $PhaseThreePort -notmatch '^127\.0\.0\.1:\d+$') { throw 'Invalid disposable database port.' }
    $env:INTEGRATION_DATABASE_URL = 'postgresql+psycopg://postgres:easyamt-phase3-only@' + $PhaseThreePort + '/easyamt_phase3_test'
    Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Path 'tmp/phase3-validation' -Force | Out-Null
    $env:COVERAGE_FILE = (Join-Path (Get-Location) 'tmp/phase3-validation/.coverage')
    & $PhaseThreePython -m coverage run -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL regression suite failed.' }
    & $PhaseThreePython -m coverage report
    if ($LASTEXITCODE -ne 0) { throw 'Domain/application coverage is below 100 percent.' }
    & $PhaseThreePython -m coverage html -d tmp/phase3-validation/htmlcov
    if ($LASTEXITCODE -ne 0) { throw 'Coverage HTML generation failed.' }
} finally {
    if ($PhaseThreeStarted) { docker stop $PhaseThreeDbName | Out-Null }
    if ($null -eq $PreviousIntegrationUrl) { Remove-Item Env:INTEGRATION_DATABASE_URL -ErrorAction SilentlyContinue }
    else { $env:INTEGRATION_DATABASE_URL = $PreviousIntegrationUrl }
    if ($null -eq $PreviousBillableFlag) { Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue }
    else { $env:EASYAMT_ALLOW_BILLABLE_TESTS = $PreviousBillableFlag }
    if ($null -eq $PreviousCoverageFile) { Remove-Item Env:COVERAGE_FILE -ErrorAction SilentlyContinue }
    else { $env:COVERAGE_FILE = $PreviousCoverageFile }
}
```

The PostgreSQL fixture creates test-only Auth scaffolding and applies the existing three baseline SQL files. It checks real CHECKs, composite owner FKs and RLS, atomic persistence, anchor rollback and the conversion between SQL score 0–1 and API score 0–100. The database has a `_test` suffix and no production fallback.

### K3. Running the built image with PostgreSQL

This independent example creates its own disposable database, so K2's cleanup can finish first. Tests/migrations/config are mounted read-only; the output directory is writable. No `.env`, Google ADC or production secret is mounted. This exercises the application copied into the image, rather than mounting host application code. Select an unused container name if the example name is already occupied.

```powershell
$PhaseThreeRepo = (Get-Location).Path
New-Item -ItemType Directory -Path 'tmp/phase3-validation' -Force | Out-Null
$PhaseThreeImageDb = 'easyamt-phase3-container-pg'
$PhaseThreeImageDbStarted = $false
try {
docker run --rm --detach --name $PhaseThreeImageDb -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=easyamt-phase3-only -e POSTGRES_DB=easyamt_phase3_test postgres:17.11
if ($LASTEXITCODE -ne 0) { throw 'Container database creation failed.' }
$PhaseThreeImageDbStarted = $true
$PhaseThreeImageDbReady = $false
for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
    docker exec $PhaseThreeImageDb pg_isready -U postgres -d easyamt_phase3_test | Out-Null
    if ($LASTEXITCODE -eq 0) { $PhaseThreeImageDbReady = $true; break }
    Start-Sleep -Seconds 1
}
if (-not $PhaseThreeImageDbReady) { throw 'Container database was not ready.' }
docker build -t easyamt-backend:phase3 .
if ($LASTEXITCODE -ne 0) { throw 'Phase-three image build failed.' }
$PhaseThreeDockerArgs = @(
    'run', '--rm', ('--network=container:' + $PhaseThreeImageDb), '--entrypoint=python',
    '--env', 'INTEGRATION_DATABASE_URL=postgresql+psycopg://postgres:easyamt-phase3-only@127.0.0.1:5432/easyamt_phase3_test',
    '--env', 'COVERAGE_FILE=/validation/.coverage.container',
    '--volume', ($PhaseThreeRepo + '/tests:/app/tests:ro'),
    '--volume', ($PhaseThreeRepo + '/migrations:/app/migrations:ro'),
    '--volume', ($PhaseThreeRepo + '/pyproject.toml:/app/pyproject.toml:ro'),
    '--volume', ($PhaseThreeRepo + '/test_vertex.py:/app/test_vertex.py:ro'),
    '--volume', ($PhaseThreeRepo + '/tmp/phase3-validation:/validation'),
    'easyamt-backend:phase3'
)
docker @PhaseThreeDockerArgs -m coverage run -m pytest -q -p no:cacheprovider
if ($LASTEXITCODE -ne 0) { throw 'Container regression suite failed.' }
docker @PhaseThreeDockerArgs -m coverage report
if ($LASTEXITCODE -ne 0) { throw 'Container coverage gate failed.' }
docker @PhaseThreeDockerArgs -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Container dependency consistency failed.' }
} finally {
    if ($PhaseThreeImageDbStarted) { docker stop $PhaseThreeImageDb | Out-Null }
}
```

The image database exposes no host port; the test container shares its network namespace. Its own `finally` cleanup stops only the database it created. The runtime base is pinned to Python 3.13.9; host validation also passed on the existing Python 3.14 environment.

### K4. Reading evidence and updating receipt_date through HTTP

Reuse A5's `Invoke-TestHttp` helper, now accepting `PATCH`, and B's private `$HeadersA`/`$HeadersB` for two distinct synthetic users. Use one completed synthetic upload belonging to A, such as `$UploadDocumentId` from J2. A new real upload still calls Vertex and consumes resources; updating an existing document's anchors does not. Keep the usual private Cloud Run proxy if required by the target deployment.

```powershell
$PhaseThreeDocumentId = $UploadDocumentId
$PhaseThreePath = $BaseUrl + '/v1/documents/' + $PhaseThreeDocumentId
$Before = Invoke-TestHttp -Method GET -Uri ($PhaseThreePath + '/analysis') -Headers $HeadersA
Assert-HttpStatus $Before 200
$BeforeEvidenceIds = @($Before.Json.obligations | ForEach-Object { $_.evidence | ForEach-Object { $_.id } })
$Updated = Invoke-TestHttp -Method PATCH -Uri ($PhaseThreePath + '/anchors') -Headers $HeadersA -Body @{ receipt_date = '2026-11-08' }
Assert-HttpStatus $Updated 200
if ($Updated.Json.id -ne $PhaseThreeDocumentId) { throw 'Unexpected document returned.' }
$After = Invoke-TestHttp -Method GET -Uri ($PhaseThreePath + '/analysis') -Headers $HeadersA
Assert-HttpStatus $After 200
$AfterEvidenceIds = @($After.Json.obligations | ForEach-Object { $_.evidence | ForEach-Object { $_.id } })
if (($BeforeEvidenceIds -join ',') -ne ($AfterEvidenceIds -join ',')) { throw 'Evidence identities changed.' }
$Denied = Invoke-TestHttp -Method PATCH -Uri ($PhaseThreePath + '/anchors') -Headers $HeadersB -Body @{ receipt_date = '2026-11-09' }
Assert-HttpStatus $Denied 404
$After.Json.obligations | Select-Object local_id, verification,
    @{Name='deadline_status';Expression={$_.deadline.status}},
    @{Name='due_date';Expression={$_.deadline.due_date}},
    @{Name='overdue';Expression={$_.deadline.overdue}}
```

The PATCH response contains flat document metadata plus obligations; GET analysis keeps its existing nested `document` field. Receipt-relative deadlines recompute. Absolute dates stay fixed. Letter-relative deadlines use `letter_date`; supply it through PATCH only if it is missing. Sending `{receipt_date=$null}` clears receipt and restores `needs_anchor` for affected relative deadlines. Unknown `other` anchors and business days remain `unresolvable` with explicit warnings. Requests to non-completed documents return 409; invalid/extra fields or overwriting a known letter date return 422. Keep response variables private; do not dump tokens, full analysis/quotes or HTTP bodies into shared logs.

`verified` means a digital quote was located with valid boxes, `page_only` means only the visual page is independently known, and `unverified` means insufficient evidence. `resolved` means arithmetic/date parsing succeeded, `needs_anchor` means a required receipt/letter date is missing and `none` means no deadline. `interpretation_verified=false` continues to distinguish textual matching from semantic/legal verification.

### K5. Phase-three validation record

The baseline was **167 ordinary passes, 16 PostgreSQL skips and 5 live deselections**. The final local PostgreSQL run and final Python 3.13.9 image each passed **286 tests, zero failed, 5 live deselected**, with **100% line and branch coverage** for implemented domain/application code. All 19 PostgreSQL cases were enabled. No implemented branch was excluded. PostgreSQL-only cases passed against the real disposable SQL constraints and owner-scoped API under a bypass-capable test login. Dependency consistency passed locally and in the image.

Correction cycles included the `receipt_date`/`receipt` mismatch caught by recalc and rollback tests, empty usable digital text and full Unicode normalization, an indentation error while appending a PostgreSQL test, and deliberate updates to the old phase-two assertions that always expected unverified evidence/null due dates. Those assertions now check concrete SAD phase-three behavior for the same PDFs; authentication, quotas, rollback, data minimisation and no-task assertions were retained.

The initial offline verification made no real Vertex request, production write, cloud configuration change or deployment. Its tests use human-authored candidate fixtures. The separately authorized real-model follow-up is recorded in K6. Existing completed records cannot be automatically reverified without their discarded PDF; anchor changes recalculate affected stored relative mentions but do not reprocess evidence. Planning and task-date propagation remain phase four.

### K6. Authorized Vertex follow-up with phase-three validation

On 2026-11-08, the user explicitly authorized real Vertex tests. The existing five-case live suite now feeds each real interpretation through `validate_interpretation`, in addition to retaining its original semantic checks. One real response per case is reused for all downstream checks; the verification/date engines do not call Gemini.

The complete suite passed **5 tests, zero failures, in 78.12 seconds**, using local ADC, `gemini-3.8-flash`, `eu` and prompt `phase2-v2`. PDF 1 yielded one verified evidence; PDF 2 three page-only items; PDF 3 one verified and one page-only item; PDF 4 one verified and two unverified items; PDF 5 one verified item. All absolute deadline checks passed; PDF 4 retained its unsupported `other` deadline as unresolvable. Its two rejected citations remained unverified with `evidence_meaning_mismatch` and no boxes. Passing the suite does not assert that every quote is verified or that the model's interpretation is legally correct.

To reproduce with the environment selected in K1, this example is billable and uses the same explicit gate and limits as J6:

```powershell
New-Item -ItemType Directory -Path 'tmp/phase3-validation' -Force | Out-Null
$PreviousBillableFlag = $env:EASYAMT_ALLOW_BILLABLE_TESTS
try {
    $env:EASYAMT_ALLOW_BILLABLE_TESTS = '1'
    & $PhaseThreePython -m pytest -q -m live tests/live/test_vertex_pdf.py --tb=short -o junit_family=xunit1 --junitxml=tmp/phase3-validation/vertex-live.xml
    if ($LASTEXITCODE -ne 0) { throw 'Live phase-three checks failed; inspect before another paid run.' }
} finally {
    if ($null -eq $PreviousBillableFlag) { Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue }
    else { $env:EASYAMT_ALLOW_BILLABLE_TESTS = $PreviousBillableFlag }
}
```

Each test records a `phase_three_summary` JUnit property with fixture name, model/location, counts of obligation/evidence/deadline states and deterministic warning codes. The metadata does not include document text, raw model responses or credentials. The live run exercises the reader/provider and pure engines; it does not write those responses to Supabase production or replace the real-user HTTP/storage acceptance procedure. No additional paid rerun followed the successful five-case run.

## L. Phase-four task planning and checklist

The [phase-four report](phase-four-backend.md) documents graph direction, canonical task instructions, duplicate/reference rules, cycle removal, due-date propagation, SQL mappings and limits. Tests below use mocked inference and incur no Vertex usage. The separately authorized [phase-four live follow-up](phase-four-vertex-live.md) recorded four passes and one structural-output failure on the scanned PDF with `phase4-v1`, followed by diagnosis of `relative_deadline_shape` and a passing scan-only check with `phase4-v2`.

### L1. Focused tests

Run from the repository root after installing the updated requirements. Activation is optional.

```powershell
$PhaseFourPython = '.\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $PhaseFourPython)) { $PhaseFourPython = '.\tmp\validation-venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $PhaseFourPython)) { throw 'Create an environment using section A1 first.' }
& $PhaseFourPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $PhaseFourPython -m pytest -q tests/unit/test_task_planner.py tests/unit/test_task_schema.py tests/unit/test_pipeline.py tests/integration/test_task_api.py
if ($LASTEXITCODE -ne 0) { throw 'Phase-four focused checks failed.' }
```

Tests exercise empty/single/independent/linear/diamond/shared graphs, duplicate renaming, ambiguous/missing/self references, multiple cycles, stable ordering and ties, missing dates and reverse propagation. Model schema checks reject bad IDs/titles/priorities/extra fields and more than 30 tasks. API checks cover auth, ownership, blocking, reopen conflicts, idempotent timestamps, stage progress, rollback and no new inference on anchors.

### L2. PostgreSQL, coverage and Docker

Use an unused disposable container name. This script publishes a random loopback port, runs the full host suite, builds the application image and runs the same tests inside it against PostgreSQL 17.11. It never falls back to the application's DATABASE_URL. Only synthetic test credentials appear below. The image mounts no `.env`, Google ADC or production secrets and uses its own copied application code.

```powershell
$PhaseFourDbName = 'easyamt-phase4-pg'
$PhaseFourRepo = (Get-Location).Path
$PreviousIntegrationUrl = $env:INTEGRATION_DATABASE_URL
$PreviousCoverageFile = $env:COVERAGE_FILE
$PreviousBillableFlag = $env:EASYAMT_ALLOW_BILLABLE_TESTS
$PhaseFourStarted = $false
try {
    docker run --rm --detach --name $PhaseFourDbName -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=easyamt-phase4-only -e POSTGRES_DB=easyamt_phase4_test -p '127.0.0.1::5432' postgres:17.11
    if ($LASTEXITCODE -ne 0) { throw 'Disposable PostgreSQL creation failed.' }
    $PhaseFourStarted = $true
    $PhaseFourReady = $false
    for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
        docker exec $PhaseFourDbName pg_isready -U postgres -d easyamt_phase4_test | Out-Null
        if ($LASTEXITCODE -eq 0) { $PhaseFourReady = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $PhaseFourReady) { throw 'Disposable PostgreSQL was not ready.' }
    $PhaseFourPort = (docker port $PhaseFourDbName 5432).Trim()
    if ($LASTEXITCODE -ne 0 -or $PhaseFourPort -notmatch '^127\.0\.0\.1:\d+$') { throw 'Unexpected database port.' }
    $env:INTEGRATION_DATABASE_URL = 'postgresql+psycopg://postgres:easyamt-phase4-only@' + $PhaseFourPort + '/easyamt_phase4_test'
    Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Path 'tmp/phase4-validation' -Force | Out-Null
    $env:COVERAGE_FILE = Join-Path $PhaseFourRepo 'tmp/phase4-validation/.coverage'
    & $PhaseFourPython -m coverage run -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Full PostgreSQL suite failed.' }
    & $PhaseFourPython -m coverage report
    if ($LASTEXITCODE -ne 0) { throw 'Host coverage gate failed.' }
    & $PhaseFourPython -m coverage html -d tmp/phase4-validation/htmlcov
    if ($LASTEXITCODE -ne 0) { throw 'Coverage HTML generation failed.' }
    docker build -t easyamt-backend:phase4 .
    if ($LASTEXITCODE -ne 0) { throw 'Image build failed.' }
    $PhaseFourDockerArgs = @(
        'run', '--rm', ('--network=container:' + $PhaseFourDbName), '--entrypoint=python',
        '--env', 'INTEGRATION_DATABASE_URL=postgresql+psycopg://postgres:easyamt-phase4-only@127.0.0.1:5432/easyamt_phase4_test',
        '--env', 'COVERAGE_FILE=/validation/.coverage.container',
        '--volume', ($PhaseFourRepo + '/tests:/app/tests:ro'),
        '--volume', ($PhaseFourRepo + '/migrations:/app/migrations:ro'),
        '--volume', ($PhaseFourRepo + '/pyproject.toml:/app/pyproject.toml:ro'),
        '--volume', ($PhaseFourRepo + '/test_vertex.py:/app/test_vertex.py:ro'),
        '--volume', ($PhaseFourRepo + '/tmp/phase4-validation:/validation'),
        'easyamt-backend:phase4'
    )
    docker @PhaseFourDockerArgs -m coverage run -m pytest -q -p no:cacheprovider
    if ($LASTEXITCODE -ne 0) { throw 'Container PostgreSQL suite failed.' }
    docker @PhaseFourDockerArgs -m coverage report
    if ($LASTEXITCODE -ne 0) { throw 'Container coverage gate failed.' }
    docker @PhaseFourDockerArgs -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Container dependency consistency failed.' }
} finally {
    if ($PhaseFourStarted) { docker stop $PhaseFourDbName | Out-Null }
    if ($null -eq $PreviousIntegrationUrl) { Remove-Item Env:INTEGRATION_DATABASE_URL -ErrorAction SilentlyContinue }
    else { $env:INTEGRATION_DATABASE_URL = $PreviousIntegrationUrl }
    if ($null -eq $PreviousCoverageFile) { Remove-Item Env:COVERAGE_FILE -ErrorAction SilentlyContinue }
    else { $env:COVERAGE_FILE = $PreviousCoverageFile }
    if ($null -eq $PreviousBillableFlag) { Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue }
    else { $env:EASYAMT_ALLOW_BILLABLE_TESTS = $PreviousBillableFlag }
}
```

The PostgreSQL cases exercise existing CHECKs/FKs/RLS and transaction savepoints, synthetic bypass-role ownership, task/edge insertion rollback, status/anchor rollback, no duplicate completion and cascade cleanup. Fixtures apply only the existing three baseline SQL files to the disposable `_test` database. No migration is required for tasks.

### L3. Checklist operations from Windows PowerShell 5.1

Reuse A5's `Invoke-TestHttp` helper (which accepts PATCH), `Assert-HttpStatus`, the target `$BaseUrl` and B's private headers for two synthetic users. Select a completed document owned by A whose checklist is safe to modify. A new real upload is billable; reading or updating an existing checklist and its anchors is not. No PowerShell 7-only HTTP switches are used.

```powershell
$PhaseFourDocumentId = $UploadDocumentId
$PhaseFourPath = $BaseUrl + '/v1/documents/' + $PhaseFourDocumentId
$Checklist = Invoke-TestHttp -Method GET -Uri ($PhaseFourPath + '/analysis') -Headers $HeadersA
Assert-HttpStatus $Checklist 200
$Checklist.Json.tasks | Select-Object id, position, status, priority, due_date, blocked
$AvailableTask = @($Checklist.Json.tasks | Where-Object { $_.status -eq 'todo' -and -not $_.blocked }) | Select-Object -First 1
if ($AvailableTask) {
    $TaskPath = $BaseUrl + '/v1/tasks/' + $AvailableTask.id
    $Done = Invoke-TestHttp -Method PATCH -Uri $TaskPath -Headers $HeadersA -Body @{ status = 'done' }
    Assert-HttpStatus $Done 200
    $Repeated = Invoke-TestHttp -Method PATCH -Uri $TaskPath -Headers $HeadersA -Body @{ status = 'done' }
    Assert-HttpStatus $Repeated 200
    if ($Done.Json.completed_at -ne $Repeated.Json.completed_at) { throw 'Completion was not idempotent.' }
    $Foreign = Invoke-TestHttp -Method PATCH -Uri $TaskPath -Headers $HeadersB -Body @{ status = 'done' }
    Assert-HttpStatus $Foreign 404
}
$Refreshed = Invoke-TestHttp -Method GET -Uri $PhaseFourPath -Headers $HeadersA
Assert-HttpStatus $Refreshed 200
$Refreshed.Json.tasks | Select-Object id, position, status, blocked, blocked_by
```

`depends_on` contains predecessor UUIDs; `blocked_by` contains only the unfinished predecessors and `blocked` is their nonempty check. Completing a blocked task returns 409 `task_blocked`. Reopening a prerequisite with any completed descendant returns 409 `task_has_completed_dependents`; reopen the descendants first. Unknown/foreign task IDs return 404, invalid status/extra fields 422, a non-completed document 409 and SQL failure 503. No task owner, title, date or dependency is writable through this route.

The following controlled update recalculates obligation/task dates without inference. Use a synthetic document containing a receipt-relative obligation to see a change; absolute dates stay fixed. Keep response variables private and avoid logging quotes, tokens or full model outputs.

```powershell
$BeforeAnchors = Invoke-TestHttp -Method GET -Uri ($PhaseFourPath + '/analysis') -Headers $HeadersA
Assert-HttpStatus $BeforeAnchors 200
$TaskIds = @($BeforeAnchors.Json.tasks | ForEach-Object { $_.id })
$EvidenceIds = @($BeforeAnchors.Json.obligations | ForEach-Object { $_.evidence | ForEach-Object { $_.id } })
$Recalculated = Invoke-TestHttp -Method PATCH -Uri ($PhaseFourPath + '/anchors') -Headers $HeadersA -Body @{ receipt_date = '2026-11-08' }
Assert-HttpStatus $Recalculated 200
$AfterTaskIds = @($Recalculated.Json.tasks | ForEach-Object { $_.id })
if ((($TaskIds | Sort-Object) -join ',') -ne (($AfterTaskIds | Sort-Object) -join ',')) { throw 'Task identities changed.' }
$AfterEvidenceIds = @($Recalculated.Json.obligations | ForEach-Object { $_.evidence | ForEach-Object { $_.id } })
if ((($EvidenceIds | Sort-Object) -join ',') -ne (($AfterEvidenceIds | Sort-Object) -join ',')) { throw 'Evidence identities changed.' }
$Recalculated.Json.tasks | Select-Object id, position, due_date, status, depends_on, blocked
```

Positions may change when dates change; task IDs, edges, completion states/timestamps and evidence must remain. Clearing receipt_date recomputes from fresh obligation dates, removing obsolete inherited bounds rather than retaining old propagated dates. An invalid historical stored graph returns 409 `task_graph_invalid` without silently modifying its edges. Such records need explicit repair; the planner sanitizes new candidates before their first persistence.

### L4. Validation record and release boundary

The baseline was **267 ordinary passes, 19 PostgreSQL skips, 5 live deselections**. With the disposable database enabled, final host and Python 3.13.9 image validation each passed **370 tests, zero failures, 5 live deselections**, including all **26 PostgreSQL cases**, the five existing PDFs with human-authored task proposals and old fixtures exercising fallback. Domain/application statement and branch coverage is **100%** in both environments, with no implemented branch excluded. Image execution took 15.28 seconds. Dependency consistency, compilation, OpenAPI and documentation syntax/link checks also passed.

The final dependency is NetworkX 3.6.1 to retain the declared Python 3.11 minimum; Python 3.13.9 remains the container target. All NetworkX imports stay in the planner module. No schema DDL, production write, deployment, new service or original-PDF persistence was performed. Initial implementation checks excluded live calls; the later authorized [Vertex follow-up](phase-four-vertex-live.md) initially passed four cases and failed the fully scanned PDF after the one allowed repair. Its subsequent diagnosis identified an inconsistent relative deadline. With prompt/repair v2, the scan passed in one request without repair (30.86 seconds), and ordinary regression passed 345 tests with 26 PostgreSQL skips and 5 live deselections. The other PDFs and Docker image have not been revalidated with v2; the original full-suite counts above remain historical.
