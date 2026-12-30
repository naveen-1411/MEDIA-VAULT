# Cloudflare R2 storage

## Bucket setup

Create a private R2 bucket in Cloudflare. Do not enable public bucket access. Create S3 API credentials restricted where possible to the application bucket.

Configure the S3-compatible endpoint, commonly the account R2 endpoint, in `R2_ENDPOINT_URL`.

## Environment variables

```text
R2_ENDPOINT_URL=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_BUCKET_NAME=
R2_REGION=auto
R2_PRESIGN_EXPIRY_SECONDS=900
UPLOAD_LIMIT_BYTES=26214400
```

`UPLOAD_LIMIT_BYTES` defaults to 25 MiB. This is an initial application limit, not a Cloudflare R2 platform limit.

Credentials may be supplied through environment variables or Streamlit secrets by deployment-specific configuration. Never commit credentials.

## Lifecycle

Object keys are generated randomly and include the authenticated owner identifier and media category. The original filename is stored in database metadata, not as the key.

Uploads and generated outputs should use an explicit application processing workflow. The storage layer does not automatically upload files. Decrypted payload/secret contents should not be permanently stored.

Downloads and deletion require a stored-file ownership match. The bucket is expected to remain private and permanent public URLs are not used. Presigned URLs are short-lived.

Expired records can be cleaned through `cleanup_expired_objects`; cleanup requires both expiration eligibility and repository ownership metadata. Temporary media directories are cleaned on success and exception.

## Local setup

Install dependencies and set variables before using live R2:

```powershell
python -m pip install -r requirements.txt
$env:R2_ENDPOINT_URL="https://..."
$env:R2_ACCESS_KEY_ID="..."
$env:R2_SECRET_ACCESS_KEY="..."
$env:R2_BUCKET_NAME="..."
```

Run Alembic with the configured database:

```powershell
python -m alembic upgrade head
```

## Mocked tests

Automated tests inject a mock S3-compatible client and do not perform real uploads. Run:

```powershell
python -m pytest tests/test_storage.py -q
```
