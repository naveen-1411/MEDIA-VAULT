# Deployment guide

The Streamlit entry point is `frontend/app.py`. Configure the Streamlit
Community Cloud repository main file as `frontend/app.py`; the application
adds the repository root to Python's import path for `backend.*` imports.

Application code is organized under `frontend/` and `backend/`, while Alembic
migrations are under `sql/migrations/`.

## Local

1. Create a Python 3.11 or compatible virtual environment.
2. Install `requirements.txt`.
3. Copy `.env.example` to `.env` and set development values.
4. Run `alembic upgrade head`.
5. Run `streamlit run frontend/app.py`.

## Supabase PostgreSQL

Set `DATABASE_URL` to the Supabase PostgreSQL connection URL and use a
PostgreSQL-compatible Python driver. SQLite is rejected for production
configuration. Run migrations before starting the application.

## Cloudflare R2

Set `R2_ENABLED=true`, endpoint, access key, secret key, and bucket name.
Presigned URL lifetime is bounded by `R2_PRESIGN_MAX_EXPIRY_SECONDS`.
Live R2 credentials and permissions were not assumed; validate upload,
download, delete, and presigned URL behavior separately.

With `R2_ENABLED=false` (the local fallback), objects are stored under
`LOCAL_STORAGE_DIR` (default `./local_storage`) and are not sent to R2.
Local downloads are delivered through the authenticated Streamlit download
flow; `local://` is not a secure or expiring presigned URL.

## Resend email

Set `RESEND_ENABLED=true`, `RESEND_API_KEY`, and `RESEND_FROM_EMAIL`.
Live Resend delivery requires externally valid credentials and domain
configuration.

Production must not enable local OTP fallback: set `APP_ENV=production`
and configure Resend. OTP values must never be written to console/application
logs in production.

## Pillow CVE-2026-137940 temporary dependency exception

CVE-2026-137940 affects Pillow versions below 13.1.0, including
Pillow 13.0.0. The maintainer advisory identifies 13.1.0 as the patched
version. Final index verification found that 13.1.0 or later is not
currently available from the configured index or official PyPI, so
`requirements.txt` temporarily permits the currently available compatible
Pillow 13.0.0 release. This is a temporary dependency exception, NOT a
security fix and NOT resolution of CVE-2026-137940.

Repository exposure assessment: no `PIL.ImageMath`,
`ImageMath.lambda_eval`, `ImageMath.eval`, or ImageMath integer
division/modulo execution was found. TIFF/TIF uploads are unsupported and
media/research/capacity routes reject them. Therefore the vulnerable
application execution path is assessed as not reachable through supported
user-uploaded files, although the dependency itself remains vulnerable.

Temporary mitigation: retain TIFF/TIF rejection and avoid enabling
ImageMath in application processing. Upgrade to Pillow 13.1.0 or later as
soon as a patched release is published and available. Before release,
verify the installed Pillow version and run pip-audit against both the
environment and `requirements.txt`; do not remove this exception until the
CVE is absent.

## Streamlit hosting

Configure environment variables/secrets in the hosting platform, expose
the application port used by Streamlit, and initialize/migrate the database
before serving traffic. Startup smoke tests verify imports and server
startup only, not live browser flows or external services.

Set the Streamlit Community Cloud main file to `frontend/app.py`. Add
`packages.txt` containing `ffmpeg` for Linux environments that require
FFmpeg/OpenCV video support. Set Python to 3.11 using `.python-version`
when supported by the selected hosting configuration.

Streamlit secrets are bridged into the application environment by
`frontend/app.py`. Configure secrets in the Community Cloud dashboard using
the variable names in `.env.example`, for example:

```toml
APP_ENV = "production"
DATABASE_URL = "postgresql+psycopg://..."
APP_SECRET_KEY = "..."
RATE_LIMIT_HASH_KEY = "..."
R2_ENABLED = "false"
RESEND_ENABLED = "false"
ADMIN_EMAILS = "admin@example.com"
```

Do not commit `.streamlit/secrets.toml` or real credentials.

## Operational checks

- Verify database connectivity and Alembic revision.
- Verify R2 and Resend only if enabled.
- Review application and audit logs.
- Exercise authentication and storage flows with non-sensitive test accounts.
- Keep `APP_SECRET_KEY`, database credentials, R2 credentials, Resend keys,
  and `RATE_LIMIT_HASH_KEY` out of source control.
