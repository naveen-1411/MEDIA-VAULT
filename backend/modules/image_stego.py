"""RGB image LSB steganography. Save the resulting image as PNG."""
import io
import numpy as np
from PIL import Image
from .crypto_utils import make_packet, MAGIC, HEADER_SIZE, packet_length_from_header, unpack_packet

def _bits(data: bytes) -> np.ndarray:
    return np.unpackbits(np.frombuffer(data, dtype=np.uint8))

def _bytes(bits: np.ndarray) -> bytes:
    return np.packbits(bits).tobytes()

def image_capacity_bytes(image: Image.Image) -> int:
    arr = np.asarray(image.convert("RGB"))
    return max(0, arr.size // 8 - HEADER_SIZE - 44)

def encode_image(image_bytes: bytes, secret: bytes, password: str) -> bytes:
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    arr = np.array(image, dtype=np.uint8)
    packet = make_packet(secret, password)
    flat = arr.reshape(-1)
    needed = len(packet) * 8
    if needed > flat.size:
        raise ValueError(f"Image capacity exceeded. Need {needed//8} bytes; available about {flat.size//8 - HEADER_SIZE - 44} bytes.")
    bitstream = _bits(packet)
    flat[:needed] = (flat[:needed] & 0xFE) | bitstream
    out = io.BytesIO()
    Image.fromarray(arr, "RGB").save(out, format="PNG")
    return out.getvalue()

def decode_image(image_bytes: bytes, password: str) -> bytes:
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    flat = np.asarray(image, dtype=np.uint8).reshape(-1)
    header = _bytes(flat[:HEADER_SIZE * 8] & 1)
    encrypted_len = packet_length_from_header(header)
    total = HEADER_SIZE + encrypted_len
    if total * 8 > flat.size:
        raise ValueError("Image does not contain a complete payload.")
    packet = _bytes(flat[:total * 8] & 1)
    return unpack_packet(packet, password)

def image_psnr(original_bytes: bytes, stego_bytes: bytes) -> float:
    a = np.asarray(Image.open(io.BytesIO(original_bytes)).convert("RGB"), dtype=np.float64)
    b = np.asarray(Image.open(io.BytesIO(stego_bytes)).convert("RGB"), dtype=np.float64)
    mse = np.mean((a - b) ** 2)
    return float("inf") if mse == 0 else float(10 * np.log10((255.0 ** 2) / mse))
