"""Embed audio LSBs from libsndfile-readable inputs; keep the output as WAV."""
import io
import numpy as np
import soundfile as sf
from .crypto_utils import make_packet, HEADER_SIZE, packet_length_from_header, unpack_packet

def _to_pcm16(data: np.ndarray) -> np.ndarray:
    if np.issubdtype(data.dtype, np.integer):
        return np.clip(data, -32768, 32767).astype(np.int16)
    return np.clip(data, -1.0, 1.0 - 1/32768) .__mul__(32768).astype(np.int16)

def audio_capacity_bytes(audio_bytes: bytes) -> int:
    data, _ = sf.read(io.BytesIO(audio_bytes), dtype="int16", always_2d=True)
    return max(0, data.size // 8 - HEADER_SIZE - 44)

def encode_audio(audio_bytes: bytes, secret: bytes, password: str) -> bytes:
    data, rate = sf.read(io.BytesIO(audio_bytes), dtype="int16", always_2d=True)
    packet = make_packet(secret, password)
    flat = data.reshape(-1)
    needed = len(packet) * 8
    if needed > flat.size:
        raise ValueError(f"Audio capacity exceeded. Need {needed//8} bytes; available about {flat.size//8 - HEADER_SIZE - 44} bytes.")
    bits = np.unpackbits(np.frombuffer(packet, dtype=np.uint8))
    flat[:needed] = (flat[:needed] & np.int16(-2)) | bits.astype(np.int16)
    out = io.BytesIO()
    sf.write(out, data, rate, format="WAV", subtype="PCM_16")
    return out.getvalue()

def decode_audio(audio_bytes: bytes, password: str) -> bytes:
    data, _ = sf.read(io.BytesIO(audio_bytes), dtype="int16", always_2d=True)
    flat = data.reshape(-1)
    header = np.packbits((flat[:HEADER_SIZE * 8] & 1).astype(np.uint8)).tobytes()
    encrypted_len = packet_length_from_header(header)
    total = HEADER_SIZE + encrypted_len
    if total * 8 > flat.size:
        raise ValueError("Audio does not contain a complete payload.")
    packet = np.packbits((flat[:total * 8] & 1).astype(np.uint8)).tobytes()
    return unpack_packet(packet, password)

def audio_snr_db(original_bytes: bytes, stego_bytes: bytes) -> float:
    a, _ = sf.read(io.BytesIO(original_bytes), dtype="float64", always_2d=True)
    b, _ = sf.read(io.BytesIO(stego_bytes), dtype="float64", always_2d=True)
    n = min(a.size, b.size)
    noise = a.reshape(-1)[:n] - b.reshape(-1)[:n]
    signal = a.reshape(-1)[:n]
    p_noise = np.mean(noise ** 2)
    p_signal = np.mean(signal ** 2)
    return float("inf") if p_noise == 0 else float(10 * np.log10(p_signal / p_noise))
