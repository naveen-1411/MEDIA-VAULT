"""Frame-based video LSB steganography. FFV1 lossless AVI is recommended."""
import os
import tempfile
import cv2
import numpy as np
from .crypto_utils import make_packet, HEADER_SIZE, packet_length_from_header, unpack_packet

def _open_video(data: bytes):
    tmp = tempfile.NamedTemporaryFile(suffix=".avi", delete=False)
    tmp.write(data); tmp.close()
    cap = cv2.VideoCapture(tmp.name)
    return tmp.name, cap

def video_capacity_bytes(video_bytes: bytes) -> int:
    path, cap = _open_video(video_bytes)
    try:
        total = 0
        while True:
            ok, frame = cap.read()
            if not ok: break
            total += frame.size
        return max(0, total // 8 - HEADER_SIZE - 44)
    finally:
        cap.release()
        os.unlink(path)

def encode_video(video_bytes: bytes, secret: bytes, password: str) -> bytes:
    src_path, cap = _open_video(video_bytes)
    out_path = tempfile.NamedTemporaryFile(suffix=".avi", delete=False).name
    writer = None
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width <= 0 or height <= 0:
            raise ValueError("Could not read the uploaded video.")
        # FFV1 preserves pixel values; lossy codecs will destroy LSB payloads.
        writer = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*"FFV1"), fps, (width, height))
        if not writer.isOpened():
            raise ValueError("This OpenCV/FFmpeg build cannot write FFV1. Install a build with FFV1 support.")
        packet = make_packet(secret, password)
        bits = np.unpackbits(np.frombuffer(packet, dtype=np.uint8))
        bit_index = 0
        while True:
            ok, frame = cap.read()
            if not ok: break
            flat = frame.reshape(-1)
            count = max(0, min(flat.size, len(bits) - bit_index))
            if count > 0:
                flat[:count] = (flat[:count] & 0xFE) | bits[bit_index:bit_index + count]
                bit_index += count
            writer.write(frame)
        if bit_index < len(bits):
            raise ValueError(f"Video capacity exceeded. Need {len(bits)//8} bytes; only about {bit_index//8} bytes of carrier data available.")
        writer.release(); writer = None
        with open(out_path, "rb") as f:
            result = f.read()
        # Verify lossless round-trip before returning a file that may be unusable.
        check_path, check_cap = _open_video(result)
        try:
            extracted = []
            remaining = len(bits)
            while remaining > 0:
                ok, frame = check_cap.read()
                if not ok: break
                take = min(frame.size, remaining)
                extracted.append((frame.reshape(-1)[:take] & 1).astype(np.uint8))
                remaining -= take
            check_bits = np.concatenate(extracted) if extracted else np.array([], dtype=np.uint8)
            if remaining or not np.array_equal(check_bits, bits):
                raise ValueError("Video codec changed embedded LSBs. FFV1 lossless encoding is required.")
        finally:
            check_cap.release(); os.unlink(check_path)
        return result
    finally:
        cap.release()
        if writer is not None: writer.release()
        if os.path.exists(src_path): os.unlink(src_path)
        if os.path.exists(out_path): os.unlink(out_path)

def decode_video(video_bytes: bytes, password: str) -> bytes:
    path, cap = _open_video(video_bytes)
    try:
        needed = HEADER_SIZE * 8
        collected = []
        current_frame = None
        frame_offset = 0
        while needed > 0:
            ok, frame = cap.read()
            if not ok: raise ValueError("Video ended before the payload header was found.")
            take = min(frame.size, needed)
            collected.append((frame.reshape(-1)[:take] & 1).astype(np.uint8))
            needed -= take
            if needed == 0:
                current_frame = frame
                frame_offset = take
        header = np.packbits(np.concatenate(collected)).tobytes()
        encrypted_len = packet_length_from_header(header)
        total_bits = (HEADER_SIZE + encrypted_len) * 8
        remaining = total_bits - HEADER_SIZE * 8
        if current_frame is not None and frame_offset < current_frame.size:
            take = min(current_frame.size - frame_offset, remaining)
            collected.append((current_frame.reshape(-1)[frame_offset:frame_offset + take] & 1).astype(np.uint8))
            remaining -= take
        while remaining > 0:
            ok, frame = cap.read()
            if not ok: raise ValueError("Video ended before the complete payload was extracted.")
            take = min(frame.size, remaining)
            collected.append((frame.reshape(-1)[:take] & 1).astype(np.uint8))
            remaining -= take
        packet = np.packbits(np.concatenate(collected)).tobytes()
        return unpack_packet(packet, password)
    finally:
        cap.release()
        os.unlink(path)
