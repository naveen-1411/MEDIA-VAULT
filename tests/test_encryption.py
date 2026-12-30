"""Regression tests for the existing AES-GCM packet format."""

import struct

import pytest

from backend.modules.crypto_utils import (
    HEADER_SIZE,
    MAGIC,
    NONCE_SIZE,
    SALT_SIZE,
    decrypt_payload,
    encrypt_payload,
    make_packet,
    packet_length_from_header,
    unpack_packet,
)


@pytest.mark.parametrize("payload", [b"", b"hello", b"\x00\xffbinary\x00payload"])
def test_encrypt_decrypt_round_trip(payload):
    blob = encrypt_payload(payload, "correct horse battery staple")

    assert len(blob) >= SALT_SIZE + NONCE_SIZE + 16
    assert decrypt_payload(blob, "correct horse battery staple") == payload


def test_make_packet_layout_and_header():
    packet = make_packet(b"payload", "password")

    assert packet[:8] == MAGIC
    assert len(packet) == HEADER_SIZE + struct.unpack(">I", packet[8:12])[0]
    assert packet_length_from_header(packet[:HEADER_SIZE]) == len(packet) - HEADER_SIZE
    assert unpack_packet(packet, "password") == b"payload"


def test_wrong_password_is_rejected():
    blob = encrypt_payload(b"secret", "right")

    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt_payload(blob, "wrong")


@pytest.mark.parametrize("position", ["ciphertext", "tag"])
def test_ciphertext_and_tag_corruption_are_rejected(position):
    blob = bytearray(encrypt_payload(b"secret", "password"))
    offset = SALT_SIZE + NONCE_SIZE if position == "ciphertext" else len(blob) - 1
    blob[offset] ^= 1

    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt_payload(bytes(blob), "password")


@pytest.mark.parametrize(
    "packet",
    [
        b"",
        b"MSTGv1!!",
        MAGIC + struct.pack(">I", 0),
        MAGIC + struct.pack(">I", 43) + b"x" * 42,
        b"BADMAGIC" + struct.pack(">I", 44),
    ],
)
def test_invalid_and_truncated_packets_are_rejected(packet):
    if packet.startswith(MAGIC) and len(packet) >= HEADER_SIZE:
        with pytest.raises(ValueError):
            unpack_packet(packet, "password")
    else:
        with pytest.raises(ValueError):
            unpack_packet(packet, "password")


def test_empty_password_is_rejected():
    with pytest.raises(ValueError, match="non-empty"):
        encrypt_payload(b"secret", "")
