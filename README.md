# MultiMedia Steganography System

## Project structure

- `frontend/` — Streamlit entry point, UI pages and frontend assets.
- `backend/` — authentication, media integration, security, services, storage,
  research and utilities.
- `sql/` — Alembic migrations and database SQL organization.
- `tests/` — automated tests.

Run the application from the repository root:

```bash
streamlit run frontend/app.py
```

For Streamlit Community Cloud, set the main file path to `frontend/app.py`.

An advanced course project demonstrating encrypted payload hiding in image, audio and video carriers using Python and Streamlit.

## Features
- Image LSB embedding in RGB channels; output is lossless PNG.
- Audio LSB embedding in 16-bit PCM samples from WAV, MP3, FLAC or OGG input; output is PCM WAV.
- Video frame LSB embedding from AVI, MP4 or MOV input; output is lossless FFV1 AVI (requires FFmpeg/OpenCV FFV1 support).
- Hide either UTF-8 text or arbitrary files.
- AES-256-GCM authenticated encryption; password-based key derivation using scrypt.
- Capacity estimates, image PSNR and audio SNR comparisons.
- Extracted bytes can be downloaded and renamed to their original file extension.

## Requirements
- Python 3.11 recommended for Community Cloud
- FFmpeg-enabled OpenCV build with FFV1 encoder/decoder for video
- Recommended: 8 GB RAM for larger video files

## Setup (Windows PowerShell)
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run frontend/app.py
```

## Setup (macOS/Linux)
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run frontend/app.py
```

Open the local URL printed by Streamlit (usually http://localhost:8501).

The Dashboard, image, audio, video and capacity tools are available without
sign-in. Login and registration are available from Dashboard; History,
stored-file and Admin features require the appropriate authenticated account.

## Configuration and deployment

Copy `.env.example` to `.env` and configure the application. SQLite is for
local development/tests; production requires PostgreSQL. Optional R2 and
Resend integrations are enabled only when their corresponding `_ENABLED`
variables are `true`.

For local demonstration, keep `R2_ENABLED=false` and optionally set
`LOCAL_STORAGE_DIR` (default `./local_storage`). Local uploads, downloads
and deletion use the filesystem fallback and do not require R2 credentials.

Pillow 13.0.0 is retained only because the advisory-patched 13.1.0 release
was unavailable from official PyPI at final review. CVE-2026-137940 remains
unresolved; this dependency state is a documented temporary exception, not
a security fix.

Database migrations:

```bash
alembic upgrade head
```

For a Streamlit/Supabase/Cloudflare R2 deployment, set `DATABASE_URL`,
`APP_SECRET_KEY`, R2 credentials, and email settings in the hosting
environment rather than source files. Supabase PostgreSQL, Cloudflare R2,
Resend delivery, and public deployment require live credentials and were not
assumed to have been validated in this workspace.

Rate-limit identifiers are normalized and HMAC digested. `RATE_LIMIT_HASH_KEY`
must be identical across application instances sharing a database. Processing
timeouts and in-process concurrency are configured with
`PROCESSING_TIMEOUT_SECONDS` and `PROCESSING_CONCURRENT_LIMIT`; the concurrency
semaphore is process-local unless the application runtime provides shared
process/OS semaphore infrastructure.

## How to use
1. Select the Image, Audio or Video tab.
2. Upload a carrier file.
3. Choose Text message or Upload a file.
4. Enter a strong Encryption Key and click Embed.
5. Download the stego output.
6. In the extraction section, upload that output and enter the same Decryption Key.
7. Download the recovered bytes. Rename the `.bin` file to its original extension if you hid a file.

## Supported carrier formats
| Module | Recommended input | Output |
|---|---|---|
| Image | PNG, BMP, JPG/JPEG | PNG |
| Audio | WAV, MP3, FLAC or OGG readable by libsndfile | PCM WAV |
| Video | AVI/MP4/MOV readable by OpenCV | FFV1 AVI |

MP3, FLAC and OGG audio inputs are decoded to samples before embedding; MP3 support depends on an MP3-enabled libsndfile build. The result is always PCM WAV. MP4 and MOV video inputs are decoded and written as FFV1 AVI. Do not convert the stego outputs to JPEG, MP3/AAC, MP4/H.264/H.265, or upload them to a platform that recompresses them; lossy transformations alter least significant bits.

## AES-GCM encryption workflow

The protected implementation is
`backend/modules/crypto_utils.py`. Relevant functions are `_derive_key`,
`encrypt_payload`, `decrypt_payload`, `make_packet`, `unpack_packet`, and
`packet_length_from_header`.

```text
User Encryption Key
        |
        v
Random 16-byte salt + random 12-byte nonce
        |
        v
scrypt(password, salt, N=16384, r=8, p=1) -> 32-byte AES key
        |
        v
AES-256-GCM encrypt(plaintext, nonce, AAD=MAGIC) -> ciphertext + tag
        |
        v
salt || nonce || ciphertext/tag -> MSTGv1 packet
        |
        v
Media LSB embedding module
```

Extraction reverses packet parsing and embedding, derives the key from the
stored salt, and authenticates/decrypts with AES-GCM. An incorrect Key or
modified ciphertext/tag is rejected before plaintext is returned. The payload
Encryption Key is separate from account Login/Registration/Reset passwords.

## Free-tier service comparison

| Service | Purpose | Free-tier availability (verify before deployment) | Key limitations |
|---|---|---|---|
| Streamlit Community Cloud | Public app hosting | Official site describes a free Community Cloud offering | Public-app/resource limits, ephemeral filesystem, external secrets and data needed |
| Supabase | PostgreSQL | Official pricing shown at the checked documentation: Free, 500 MB database, 2 active projects, project pause after inactivity | Capacity/inactivity/compute limits; live account behavior must be tested |
| Cloudflare R2 | Private object storage | Official pricing documentation: 10 GB-month storage, 1M Class A and 10M Class B operations per month in Standard free tier | Quotas and account conditions may change; credentials and live behavior must be tested |
| Resend | Verification/reset email | Official pricing at the checked documentation: Free 3,000 transactional emails/month and 100/day | Domain/sender verification and quota limits; live delivery must be tested |

Provider plans and quotas change; confirm current official pricing in the
deployment account before relying on them. No service is mandatory for local
SQLite/file-storage development.

## Algorithms

### Shared encrypted packet
The application creates:
`MAGIC(8 bytes) || encrypted_length(4 bytes, big-endian) || salt(16) || nonce(12) || AES-GCM ciphertext+tag`

The password is processed with scrypt (N=16384, r=8, p=1) to derive a 256-bit key. AES-256-GCM encrypts and authenticates the secret. A random salt and nonce are generated for every payload.

### Image LSB
Convert the carrier to RGB. Flatten the channel values. For each payload bit, replace the least significant bit:
`new_value = (old_value & 254) | payload_bit`
Rebuild and save as PNG.

### Audio LSB
Decode supported input formats to a two-dimensional array of signed 16-bit PCM samples. Replace each sample's least significant bit with one payload bit. Save as PCM_16 WAV.

### Video LSB
Decode video into frames. Embed bits sequentially into BGR channel values across frames. Encode the output using FFV1 lossless AVI. The encoder verifies the written video by reading it back and comparing embedded bits.

## Capacity calculations
The packet has a 12-byte header. The encrypted body includes 16-byte salt, 12-byte nonce and 16-byte GCM tag in addition to the original secret.
- Image/audio capacity estimate: `number_of_channels_or_samples // 8 - 12` bytes.
- Video capacity estimate: `total_frame_channel_values // 8 - 12` bytes.
Actual maximum secret size is lower by 44 bytes (salt + nonce + tag) than the displayed carrier payload capacity, plus the 12-byte packet header is reserved.

## Quality metrics
- Image PSNR compares original and stego RGB pixels. Higher PSNR means less measurable pixel distortion.
- Audio SNR compares the original and stego sample arrays. Higher SNR means less added noise.
- Video output is losslessly encoded and verified for the embedded bit sequence. This starter version does not calculate a video perceptual metric.

## Testing checklist
- Embed and extract a short text in each media type.
- Embed and extract a small `.txt`, `.pdf` or `.png` file.
- Confirm a wrong password produces an authentication/decryption error.
- Try a payload close to the capacity limit and confirm oversize payloads are rejected.
- Confirm image PSNR and audio SNR are displayed.
- For video, confirm FFV1 is available and the encoded file passes the built-in LSB verification.

## Project report outline
1. Title page
2. Abstract
3. Introduction and problem statement
4. Objectives and scope
5. Literature review: steganography vs cryptography
6. System requirements and architecture
7. Algorithms: image/audio/video LSB and AES-GCM
8. Implementation and user-interface screenshots
9. Testing, results and quality metrics
10. Limitations and future enhancements
11. Conclusion
12. References

## Security and academic notes
- This is an educational prototype. LSB steganography is detectable by statistical analysis and fragile under transformations.
- AES-GCM provides confidentiality and integrity for the hidden payload, but does not conceal the existence of the carrier or prevent steganalysis.
- Use a long unique password. Never share the password with the carrier file.
- For production use, add file-size limits, authentication, rate limiting, secure temporary-file handling, audit controls and more robust embedding methods.
