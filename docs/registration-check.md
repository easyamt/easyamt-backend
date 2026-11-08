# Registration email precheck

`POST /v1/auth/registration-check` accepts only `{"email":"person@example.org"}`
and returns `{"exists":true}` or `{"exists":false}`. It is intentionally public:
the requested product behavior reveals whether an email is registered. It never
receives a password or returns user IDs, hashes, or account details. The database
adapter uses a parameterized, read-only `EXISTS` query against `auth.users`.
The backend database identity must have SELECT permission on that table; no
additional grants are created automatically.

The frontend performs this check only during registration and stops before
calling Supabase signup if the email exists or the check is unavailable. Login
continues to use Supabase password authentication directly. Supabase still
enforces uniqueness if an account is created between the check and signup.

Responses are not cached. Limits are 10 checks per direct client address and
60 total checks per minute, per process. These are bounded in-memory safeguards
for the current single-instance deployment, reset on restart, and are not a
distributed anti-abuse system. No forwarded IP header is trusted; a shared
reverse-proxy address may share the per-client limit.

Deploy the backend route before deploying the frontend that calls it. An older
backend returns 404 and the frontend deliberately blocks registration rather
than falling back to validating passwords before checking email membership.
