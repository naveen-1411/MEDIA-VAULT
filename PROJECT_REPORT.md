# MultiMedia Steganography System — Course Project Report

## Abstract
This project implements a multimedia steganography application that conceals encrypted text or arbitrary file data inside image, audio and video carriers. Image and video modules use least significant bit (LSB) substitution in colour-channel values, while the audio module uses LSB substitution in 16-bit PCM samples. Before embedding, the payload is encrypted and authenticated using AES-256-GCM. A password-derived key is generated with scrypt. The Streamlit interface provides encoding, decoding, capacity estimates and quality measurements.

## 1. Introduction
Cryptography transforms information so it cannot be understood without a key. Steganography hides the presence of information inside an ordinary-looking carrier. Combining the two provides a layered demonstration: steganography conceals the payload's presence while encryption protects its contents if extraction occurs.

## 2. Problem Statement
A simple secret-message application may expose message contents if the carrier is inspected or extracted. The proposed system encrypts secret content before embedding it in multimedia carriers and supports recovery by an intended recipient with the correct password.

## 3. Objectives
- Build image, audio and video hiding/extraction modules.
- Support both text messages and arbitrary files.
- Protect payloads with password-derived AES-256-GCM encryption.
- Estimate carrier capacity and report image/audio quality metrics.
- Provide a usable Streamlit interface.

## 4. System Design
The user selects a media type and supplies a cover file, secret content and password. The application derives an encryption key, creates an authenticated encrypted packet and embeds its bits in the carrier. The receiver uploads the stego file and password; the application reads the packet, authenticates/decrypts it and offers the original bytes for download.

## 5. Algorithms
### 5.1 AES-GCM and key derivation
A random 16-byte salt is used by scrypt to derive a 32-byte key from the password. A random 12-byte nonce is used by AES-GCM. The GCM authentication tag detects tampering and incorrect passwords.

### 5.2 Image LSB
Each payload bit replaces the least significant bit of one RGB channel value. PNG output preserves exact channel values.

### 5.3 Audio LSB
Each payload bit replaces the least significant bit of one 16-bit PCM audio sample. WAV output preserves sample values.

### 5.4 Video frame LSB
Payload bits are written sequentially into BGR channel values across decoded frames. FFV1 lossless AVI is used so the embedded bits survive encoding.

## 6. Implementation
The project uses Python, Streamlit, Pillow, NumPy, SoundFile, OpenCV and the Python cryptography package. Source files are separated into encryption, image, audio and video modules.

## 7. Testing
Test each media type with a short text message and an arbitrary small file. Confirm exact recovered bytes, reject wrong passwords, reject payloads that exceed carrier capacity and inspect PSNR/SNR output. Video tests must confirm FFV1 availability and successful read-back verification.

## 8. Results
Record the following values from actual test runs; do not invent measurements:
| Test | Carrier dimensions/duration | Secret size | Result | Quality metric |
|---|---|---|---|---|
| Image | Fill after testing | Fill | Pass/Fail | PSNR in dB |
| Audio | Fill after testing | Fill | Pass/Fail | SNR in dB |
| Video | Fill after testing | Fill | Pass/Fail | FFV1 verification |

## 9. Limitations
LSB embedding is fragile: resizing, filtering, format conversion, lossy compression or editing can destroy payload bits. Basic LSB methods may be detectable by steganalysis. Video support depends on the local OpenCV/FFmpeg build having FFV1 support. This prototype is not a production secure communication system.

## 10. Future Enhancements
- Adaptive or transform-domain embedding (DCT/DWT).
- Error-correcting codes for limited robustness.
- Video quality metrics such as PSNR/SSIM.
- User accounts, access control and encrypted storage.
- Better payload compression and batch processing.
- Automated test suite and forensic/steganalysis evaluation.

## 11. Conclusion
The project demonstrates a complete educational workflow for hiding and recovering encrypted data in three multimedia formats. It combines the concealment property of steganography with the confidentiality and integrity properties of authenticated encryption.
