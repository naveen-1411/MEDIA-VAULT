"""Authenticated encryption helpers for the multimedia steganography project."""
import os
import struct
import hashlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"MSTGv1!!"       # 8-byte format marker
HEADER_SIZE = 12          # marker + unsigned 32-bit packet length
SALT_SIZE = 16
NONCE_SIZE = 12
KEY_SIZE = 32
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1

def _derive_key(password: str, salt: bytes) -> bytes:
    if not password:
        raise ValueError("A non-empty password is required.")
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N,
        r=SCRYPT_R, p=SCRYPT_P, dklen=KEY_SIZE
    )

def encrypt_payload(data: bytes, password: str) -> bytes:
    """Return salt || nonce || AES-256-GCM ciphertext+tag."""
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    key = _derive_key(password, salt)
    ciphertext = AESGCM(key).encrypt(nonce, data, MAGIC)
    return salt + nonce + ciphertext

def decrypt_payload(blob: bytes, password: str) -> bytes:
    if len(blob) < SALT_SIZE + NONCE_SIZE + 16:
        raise ValueError("Encrypted payload is incomplete or corrupted.")
    salt = blob[:SALT_SIZE]
    nonce = blob[SALT_SIZE:SALT_SIZE + NONCE_SIZE]
    ciphertext = blob[SALT_SIZE + NONCE_SIZE:]
    key = _derive_key(password, salt)
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, MAGIC)
    except Exception as exc:
        raise ValueError("Decryption failed: wrong password or modified/corrupted data.") from exc

def make_packet(data: bytes, password: str) -> bytes:
    encrypted = encrypt_payload(data, password)
    if len(encrypted) > 0xFFFFFFFF:
        raise ValueError("Payload is too large.")
    return MAGIC + struct.pack(">I", len(encrypted)) + encrypted

def unpack_packet(packet: bytes, password: str) -> bytes:
    if len(packet) < HEADER_SIZE or packet[:8] != MAGIC:
        raise ValueError("No supported steganography payload was found.")
    length = struct.unpack(">I", packet[8:12])[0]
    if length < SALT_SIZE + NONCE_SIZE + 16 or len(packet) < HEADER_SIZE + length:
        raise ValueError("Payload header is invalid or truncated.")
    return decrypt_payload(packet[HEADER_SIZE:HEADER_SIZE + length], password)

def packet_length_from_header(header: bytes) -> int:
    if len(header) != HEADER_SIZE or header[:8] != MAGIC:
        raise ValueError("No supported steganography payload was found.")
    return struct.unpack(">I", header[8:12])[0]
