# NOFRET security

This is the Phase 8 threat model for accounts, sessions, discovery, authorized uploads,
speech analysis, audio analysis, vision observations, and reconciliation. Production hardening continues in later phases.

## Assets

- user emails and password hashes
- session cookies
- private library items
- audit logs of auth and deletion events

## Controls in this phase

### Passwords

Passwords are hashed with Argon2id through `argon2-cffi`. The raw password is never stored or
written to logs. Login failures return the same `invalid email or password` message whether the
email is unknown or the password is wrong.

### Sessions

NOFRET uses server-side sessions, not JWTs.

- the browser receives a random token in an httpOnly, SameSite=Lax cookie
- Postgres stores only the SHA-256 hash of that token
- logout sets `revoked_at`
- account deletion removes the user and cascades to sessions and library items

A stolen database dump does not contain usable session cookies. A logged-out cookie cannot be
replayed.

### CSRF

The web app calls `/api/*` on its own origin. Next.js forwards those requests to FastAPI, so
cookies stay first-party.

Mutating requests also use a double-submit CSRF token:

- `GET /auth/csrf` sets a readable `nofret_csrf` cookie
- the browser sends the same value in `X-CSRF-Token`
- FastAPI rejects a missing or mismatched token with 403

### Access control

Library routes require a valid session. Every library query is filtered by `owner_id`. A user
who asks for another user's item gets 404, which avoids confirming that the item exists.

### Rate limits

Register and login are limited per client IP in Redis (`RATE_LIMIT_AUTH_PER_MINUTE`, default 10).
If Redis is down, those endpoints fail closed with 503.

### Audit logs

Register, login, failed login, logout, and account deletion write `audit_logs` rows. Details
never include passwords or session tokens.

### Cookies and CORS

- session cookie: httpOnly, path `/`, SameSite=Lax
- CSRF cookie: readable by the web app, path `/`, SameSite=Lax
- `SESSION_COOKIE_SECURE=true` in production HTTPS
- CORS allows only configured origins and credentialed requests

### Uploads

Uploads require a signed-in user and an explicit rights attestation. The browser uploads to
object storage with a short-lived presigned POST. The API then downloads the object to a temp
file and validates magic bytes, size, duration, and an audio track with ffprobe. YouTube URLs
are rejected as analysis sources.

### Speech and audio analysis

Analyses run only on a signed-in user's own ready upload with rights attestation. Another user
asking for an analysis, transcript, instruction list, audio results, vision observations, or
reconciliation gets 404. YouTube URLs are rejected as analysis sources. Transcription, note detection, and
vision use the configured providers; a missing local model or API key fails that pipeline
instead of switching to a paid API. Hosted Roboflow inference runs only when
`VISION_PROVIDER=roboflow`. Analysis starts are rate-limited per user and capped by a daily quota.

## Out of scope until later phases

- production secret rotation, WAF, and Sentry
- a full review of worker isolation

## Local defaults

`.env.example` uses placeholder secrets. Replace `SECRET_KEY`, database passwords, and cookie
security before any shared deployment. Never commit `.env`.
