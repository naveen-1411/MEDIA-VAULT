# Multimedia Steganography System — Completion Report

## Abstract
This project implements an authenticated multimedia steganography application using Streamlit, AES-GCM encryption, media-specific LSB embedding/extraction workflows, SQLAlchemy persistence, private object storage, and research/evaluation tooling.

## Problem statement
The project addresses secure hiding of confidential payloads in image, audio, and video carriers while preserving a practical authenticated application workflow.

## Existing system and proposed system
The existing system is the active Streamlit development application. The proposed/hardened system adds database-backed authentication controls, isolated processing, storage ownership and integrity checks, audit logging, and deployment configuration.

## Architecture
Streamlit UI modules call authentication, workflow, repository, storage, and research services. SQLAlchemy/Alembic manage persistent metadata and PostgreSQL/SQLite support. Optional R2 and email integrations are external services.

The academic release is organized into `frontend/`, `backend/`, `sql/`,
`tests/`, and root-level configuration/documentation. The Streamlit entry
point is `frontend/app.py`.

## Module descriptions
- `modules/`: protected production encryption/media algorithms.
- `authentication/`: users, OTPs, sessions, password/reset flows.
- `database/`: SQLAlchemy models/repositories/migrations.
- `storage/`: R2 integration, ownership, validation and cleanup.
- `security/`: configuration, validation, audit, password and rate-limit controls.
- `services/`: media workflows and history/report services.
- `research/`: experimental analysis and DCT research.

## Authentication and security
Passwords are hashed, OTPs are persisted in hashed/salted forms by the existing OTP implementation, sessions are server-side, and authentication rate-limit state is stored in the database. Identifier buckets store HMAC digests rather than plaintext identifiers.

## Encryption and media processes
The protected modules remain the authoritative implementations. Text/files are processed through the existing AES-GCM packet format and media algorithms. No protected algorithm or packet-format description should replace its source implementation.

## Experimental DCT
Experimental DCT functionality is research code and must not be treated as production LSB behavior.

## Capacity and quality
Research modules provide capacity analysis and PSNR/SSIM/SNR-style evaluation. Reported values depend on carriers and test data and should not be generalized without experiments.

## Database and cloud storage
SQLAlchemy/Alembic provide persistence. R2 metadata and object operations are ownership-aware. Live Supabase, R2, Resend, and public deployment behavior require external credentials and were not claimed here.

## Testing
Automated tests cover the application, authentication, database, media modules, storage, configuration, research, audit redaction, and Group 2 controls. Latest local run: 194 passed, 1 skipped (Windows symlink privilege unavailable), with no pytest warning output.

Account status is enforced during login and session restoration: inactive/suspended/unverified accounts cannot create or restore protected sessions. R2-disabled deployments use the local filesystem object-storage fallback under `LOCAL_STORAGE_DIR` (default `./local_storage`) for upload, download and deletion.

The AES-GCM implementation is in `backend/modules/crypto_utils.py`
(`_derive_key`, `encrypt_payload`, `decrypt_payload`, `make_packet`,
`unpack_packet`). Its AES-256 key is derived with scrypt from the user
payload Key and a random salt; random nonce and AES-GCM authentication tag
are used as in the existing packet format.

## Limitations
- Live Supabase/R2/Resend/public hosting was not validated.
- PostgreSQL concurrency should be tested against a live PostgreSQL instance.
- Concurrency semaphore scope is process-local; a shared infrastructure semaphore is not introduced.
- **Temporary dependency exception — unresolved vulnerability:** CVE-2026-137940 affects Pillow versions below 13.1.0, including the currently installed 13.0.0. The maintainer advisory identifies 13.1.0 as patched. 13.1.0 or later was not available from the configured index or from official PyPI at final verification, so the dependency remains installable at 13.0.0 only and this is NOT a security fix.
- Repository search found no `PIL.ImageMath`, `ImageMath.lambda_eval`, `ImageMath.eval`, or application ImageMath integer division/modulo execution. TIFF/TIF is not supported; media upload/signature validation rejects TIFF/TIF, and all media/research/capacity upload routes use that validation or a TIFF-specific rejection. The application-specific execution path for this CVE is therefore assessed as not reachable through supported uploads, but the installed dependency remains vulnerable and must be upgraded when a patched release is available.
- Temporary mitigation: keep TIFF/TIF and ImageMath out of application upload and processing paths, restrict supported media formats, and monitor/upgrade the package once Pillow 13.1.0 or a later patched release is published and installable.
- Remaining upgrade requirement: replace the temporary compatible release exception with Pillow 13.1.0 or later, verify the installed version and both dependency/environment pip-audit runs, and remove the exception only after the CVE is absent.
- Streamlit startup is not browser/live-service validation.

## Future enhancements
Live external-service validation, shared cross-instance processing capacity, a lock file, audit database persistence/retention policy, and a PostgreSQL integration environment are appropriate future work.

## Conclusion
The local implementation and tests are complete to the extent possible without external credentials. Protected modules were not changed.

## Technology references
Python, Streamlit, SQLAlchemy, Alembic, PostgreSQL/SQLite, Cloudflare R2 S3-compatible API, Resend, AES-GCM, scrypt/Argon2 password tooling, OpenCV, Pillow, soundfile, NumPy/SciPy and pytest.
