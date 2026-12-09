# Eye Alignment Check — FastAPI Backend

Production-oriented backend for authentication, user profiles, private profile pictures,
optional ephemeral screening uploads, and eye-alignment result history.

## Architecture

```text
Flutter app
  ├── on-device eye analysis (recommended privacy mode)
  └── HTTPS JSON API
        ├── Authentication
        ├── User profile
        ├── Private profile picture
        ├── Screening result history
        └── Optional ephemeral screening upload (disabled by default)

FastAPI → SQLAlchemy → PostgreSQL
        ↘ Redis (distributed rate limits/session revocation extension)
        ↘ private object storage adapter
```

The API never returns password hashes or storage paths. Every profile, image, and result query is
scoped to the authenticated user.

## API contract

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/auth/register` | Register a user |
| `POST` | `/api/v1/auth/login` | Issue access and refresh tokens |
| `POST` | `/api/v1/auth/refresh` | Rotate credentials |
| `POST` | `/api/v1/auth/forgot-password` | Request a reset without account enumeration |
| `POST` | `/api/v1/auth/reset-password` | Consume a single-use reset token |
| `GET` | `/api/v1/users/me` | Read current profile |
| `PATCH` | `/api/v1/users/me` | Edit current profile |
| `PUT` | `/api/v1/users/me/profile-picture` | Upload/replace profile picture |
| `GET` | `/api/v1/users/me/profile-picture` | Read private profile picture |
| `DELETE` | `/api/v1/users/me/profile-picture` | Remove profile picture |
| `POST` | `/api/v1/images/screening` | Optional ephemeral upload; disabled by default |
| `POST` | `/api/v1/results` | Store an on-device screening result |
| `GET` | `/api/v1/results/latest` | Get latest result |
| `GET` | `/api/v1/results/{id}` | Get one owned result |
| `GET` | `/api/v1/results` | Paginated result history |
| `GET` | `/health` | Liveness |
| `GET` | `/ready` | Readiness endpoint |

OpenAPI is available at `/openapi.json`; interactive docs are enabled at `/docs` outside production.

## Local development

```bash
cp .env.example .env
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
alembic upgrade head
uvicorn app.main:app --reload
```

Run checks:

```bash
make lint
make test-cov
```

<<<<<<< HEAD
The automated suite covers the complete API contract, authentication and token misuse,
cross-user/IDOR isolation, password reset replay, upload validation, private file lifecycle,
CORS and security headers, pagination, OpenAPI, configuration, migrations, and bounded latency
smoke tests. Pull requests also run Bandit and dependency vulnerability auditing.

Run the security checks locally with:

```bash
python -m pip install -e '.[quality]'
make security
```

For repeatable authenticated load testing, start the API and run:

```bash
python -m pip install -e '.[load]'
make load-test
```

The `API performance` GitHub Actions workflow provides a manually configurable disposable load
test and uploads the Locust CSV results as an artifact.
=======
The API automation suite uses pytest and HTTPX against the FastAPI ASGI app, with an isolated
in-memory SQLite database and temporary image storage for each test. It exercises authentication,
profile and image access, result ownership and validation, and operational endpoints. Browser
Playwright tests are not included because this repository contains no web frontend; use Playwright
in the frontend repository for browser workflows.

GitHub Actions runs lint and tests on every push and pull request. Install the project and test
dependencies locally with `python -m pip install -e '.[dev]'`.
>>>>>>> 5bba50d (Add API automation tests and CI)

## Docker

Set strong values in `.env`, including a random `SECRET_KEY` and `POSTGRES_PASSWORD`, then:

```bash
docker compose up -d --build
curl http://127.0.0.1:8000/health
```

The API binds to loopback by default. Put it behind an HTTPS reverse proxy and keep PostgreSQL,
Redis, and private object storage off the public network. Set `FORWARDED_ALLOW_IPS` to only the
actual reverse-proxy IP or network; never use `*` in production.

## Privacy decision

The mobile app currently promises that screening images remain on the device. Therefore:

- `SCREENING_UPLOAD_ENABLED=false` is the default.
- Flutter should run eye analysis locally and send only the structured result to `POST /results`.
- Profile pictures use a distinct, authenticated endpoint.
- If screening upload is enabled, the product privacy policy and in-app wording must be updated,
  explicit consent must be collected, and an automated deletion worker must remove expired images.

## Production completion checklist

Before launch, complete the environment-specific integrations:

1. Replace the local private storage adapter with S3-compatible private object storage.
2. Connect `send_password_reset()` to SES, Postmark, or another transactional provider.
3. Move rate-limit state to Redis for multi-worker/multi-instance deployment.
4. Add refresh-token rotation/revocation records if users need remote logout.
5. Add email verification and account deletion/export flows required by product policy.
6. Add observability without logging tokens, images, or medical/screening details.
7. Run security, load, backup-restore, and clinical data-governance reviews.

## Result wording

This service stores screening observations, not diagnoses. Client applications should use wording
such as “possible eye misalignment observed” and recommend professional assessment when appropriate.

