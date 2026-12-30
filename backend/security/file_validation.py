"""Upload signature, MIME, extension and size validation."""

from __future__ import annotations

import io
import os
from pathlib import PurePath

import cv2
import soundfile as sf
from PIL import Image


class FileValidationError(ValueError):
    pass


SIGNATURES = {
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg"),
    "image/bmp": (b"BM", ".bmp"),
}


def upload_limit() -> int:
    return int(os.getenv("UPLOAD_LIMIT_BYTES", str(25 * 1024 * 1024)))


def validate_upload_size(data: bytes) -> None:
    if len(data) > upload_limit():
        raise FileValidationError("Upload exceeds configured size limit")


def reject_tiff_upload(filename: str, data: bytes) -> None:
    extension = PurePath(filename).suffix.lower()
    is_tiff = (
        data.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"))
        or extension in {".tif", ".tiff"}
    )
    if is_tiff:
        raise FileValidationError("TIFF uploads are not supported")


def validate_upload(filename: str, data: bytes, declared_mime: str | None = None) -> tuple[str, str]:
    validate_upload_size(data)
    extension = PurePath(filename).suffix.lower()
    if not extension or ".." in filename or "/" in filename or "\\" in filename:
        raise FileValidationError("Invalid filename")
    reject_tiff_upload(filename, data)

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        category, mime = "image", "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        category, mime = "image", "image/jpeg"
    elif data.startswith(b"BM"):
        category, mime = "image", "image/bmp"
    elif data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WAVE":
        category, mime = "audio", "audio/wav"
    elif data.startswith(b"OggS"):
        category, mime = "audio", "audio/ogg"
    elif data.startswith(b"fLaC"):
        category, mime = "audio", "audio/flac"
    elif (
        data.startswith(b"ID3")
        or (len(data) >= 2 and data[0] == 0xff and data[1] & 0xe0 == 0xe0)
    ):
        category, mime = "audio", "audio/mpeg"
    elif data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"AVI ":
        category, mime = "video", "video/x-msvideo"
    elif data.startswith(b"\x1a\x45\xdf\xa3"):
        category, mime = "video", "video/x-matroska"
    elif len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        category, mime = "video", "video/quicktime" if brand == b"qt  " else "video/mp4"
    elif len(data) >= 12 and data[4:8] in (b"moov", b"mdat"):
        category, mime = "video", "video/quicktime"
    else:
        raise FileValidationError("Unsupported or malformed file")

    if declared_mime and declared_mime not in (mime, "application/octet-stream"):
        raise FileValidationError("MIME type is inconsistent")

    if category == "image":
        try:
            Image.open(io.BytesIO(data)).verify()
        except Exception as exc:
            raise FileValidationError("Malformed image") from exc
        expected = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp"}
        if extension not in expected or expected[extension] != mime:
            raise FileValidationError("Image extension does not match signature")
    elif category == "audio":
        try:
            sf.read(io.BytesIO(data), dtype="float32")
        except Exception as exc:
            raise FileValidationError("Malformed audio") from exc
        expected = {
            ".wav": "audio/wav",
            ".flac": "audio/flac",
            ".ogg": "audio/ogg",
            ".mp3": "audio/mpeg",
        }
        if extension not in expected or expected[extension] != mime:
            raise FileValidationError("Unsupported audio extension")
    elif category == "video":
        if len(data) < 12:
            raise FileValidationError("Malformed video")
        expected = {
            ".avi": "video/x-msvideo",
            ".mp4": "video/mp4",
            ".mov": "video/quicktime",
            ".mkv": "video/x-matroska",
        }
        if extension not in expected or expected[extension] != mime:
            raise FileValidationError("Unsupported video extension")

    return category, mime
