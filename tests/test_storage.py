"""Mocked R2 and local storage lifecycle tests."""

import io
import os
import wave
from datetime import datetime, timedelta

import pytest
import numpy as np
import soundfile as sf
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database.file_repository import StoredFileRepository
from backend.database.models import Base, User
from backend.security.file_validation import (
    FileValidationError,
    reject_tiff_upload,
    validate_upload,
    validate_upload_size,
)
from backend.storage.cleanup import cleanup_expired_objects, cleanup_path, temporary_media
from backend.storage.file_manager import FileManager, StorageAccessDenied
from backend.storage.r2_client import R2Client, R2ConfigurationError
from backend.time_utils import utc_now


class MockR2:
    def __init__(self):
        self.objects = {}
        self.deleted = []

    def put_object(self, Bucket, Key, Body, Metadata=None):
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)
        self.deleted.append(Key)

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        return f"https://signed.example/{Params['Key']}?expires={ExpiresIn}"


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        session.add(User(id="u1", name="User", email="u1@example.com", password_hash="x", role="user", account_status="active"))
        session.commit()
        yield session


@pytest.fixture
def environment(monkeypatch):
    monkeypatch.setenv("R2_ENABLED", "true")
    monkeypatch.setenv("R2_ENDPOINT_URL", "https://r2.example")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "key")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("R2_BUCKET_NAME", "bucket")


def png_bytes():
    output = io.BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(output, "PNG")
    return output.getvalue()


def test_missing_r2_configuration(monkeypatch):
    monkeypatch.setenv("R2_ENABLED", "true")
    for name in ("R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(R2ConfigurationError):
        R2Client().configure()


def test_r2_upload_download_delete_presign(environment):
    mock = MockR2()
    client = R2Client(mock)
    client.upload("owners/u/key", b"data")
    assert client.download("owners/u/key") == b"data"
    url = client.presigned_url("owners/u/key", 60)
    assert "expires=60" in url
    client.delete("owners/u/key")
    assert "owners/u/key" not in mock.objects


def test_local_storage_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("R2_ENABLED", "false")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path))
    client = R2Client()
    client.upload("owner/image/test.png", b"local-data")
    assert client.download("owner/image/test.png") == b"local-data"
    with pytest.raises(R2ConfigurationError):
        client.presigned_url("owner/image/test.png")
    client.delete("owner/image/test.png")
    with pytest.raises(FileNotFoundError):
        client.download("owner/image/test.png")


@pytest.mark.parametrize(
    "key",
    [
        "",
        "/owner/image/test.png",
        "../owner/image/test.png",
        "owner/./image/test.png",
        "owner//image/test.png",
        "owner/image/../test.png",
        "owner/image/test.png\\x00",
        "owner/other/test.png",
    ],
)
def test_local_storage_rejects_invalid_keys(monkeypatch, tmp_path, key):
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path))
    client = R2Client()
    with pytest.raises(ValueError):
        client.local.upload(key, b"x")


def test_local_storage_rejects_symlink_escape(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path))
    outside = tmp_path.parent / "outside-local-storage"
    outside.mkdir(exist_ok=True)
    (tmp_path / "owner").mkdir()
    try:
        (tmp_path / "owner" / "image").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlink creation unavailable: {exc}")
    client = R2Client()
    with pytest.raises(ValueError):
        client.local.upload("owner/image/test.png", b"x")


def test_file_manager_ownership(db_session, environment):
    mock = MockR2()
    manager = FileManager(R2Client(mock), StoredFileRepository(db_session))
    row = manager.upload("u1", "image.png", png_bytes())
    assert manager.download("u1", row.id) == png_bytes()
    assert "expires=900" in manager.presigned_url("u1", row.id)
    with pytest.raises(StorageAccessDenied):
        manager.download("u2", row.id)
    manager.delete("u1", row.id)
    assert row.deleted


def test_random_object_key(db_session, environment):
    manager = FileManager(R2Client(MockR2()), StoredFileRepository(db_session))
    key1 = manager.object_key("u1", "image", "png")
    key2 = manager.object_key("u1", "image", "png")
    assert key1 != key2
    assert key1.startswith("u1/image/")


def test_signature_validation():
    assert validate_upload("image.png", png_bytes()) == ("image", "image/png")
    with pytest.raises(FileValidationError):
        validate_upload("image.png", b"not png")
    with pytest.raises(FileValidationError):
        validate_upload("image.jpg", png_bytes())


def wav_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\0\0" * 16)
    return output.getvalue()


def test_audio_signature_and_mime_validation():
    assert validate_upload("audio.wav", wav_bytes(), "audio/wav") == ("audio", "audio/wav")
    with pytest.raises(FileValidationError):
        validate_upload("audio.mp3", wav_bytes(), "audio/wav")
    with pytest.raises(FileValidationError):
        validate_upload("audio.wav", wav_bytes(), "audio/mpeg")


def encoded_audio(format_name):
    output = io.BytesIO()
    sf.write(output, np.zeros(800, dtype="float32"), 8000, format=format_name)
    return output.getvalue()


@pytest.mark.parametrize(
    "filename,mime,format_name",
    [
        ("audio.wav", "audio/wav", "WAV"),
        ("audio.mp3", "audio/mpeg", "MP3"),
        ("audio.flac", "audio/flac", "FLAC"),
        ("audio.ogg", "audio/ogg", "OGG"),
    ],
)
def test_supported_audio_formats(filename, mime, format_name):
    data = wav_bytes() if format_name == "WAV" else encoded_audio(format_name)
    assert validate_upload(filename, data, mime) == ("audio", mime)


@pytest.mark.parametrize(
    "filename,wrong_mime",
    [
        ("audio.wav", "audio/mpeg"),
        ("audio.mp3", "audio/wav"),
        ("audio.flac", "audio/ogg"),
        ("audio.ogg", "audio/flac"),
    ],
)
def test_audio_mime_mismatches(filename, wrong_mime):
    format_name = {"wav": "WAV", "mp3": "MP3", "flac": "FLAC", "ogg": "OGG"}[
        filename.rsplit(".", 1)[1]
    ]
    data = wav_bytes() if format_name == "WAV" else encoded_audio(format_name)
    with pytest.raises(FileValidationError):
        validate_upload(filename, data, wrong_mime)


@pytest.mark.parametrize(
    "filename,format_name",
    [
        ("audio.wav", "MP3"),
        ("audio.mp3", "WAV"),
        ("audio.flac", "OGG"),
        ("audio.ogg", "FLAC"),
    ],
)
def test_audio_signature_extension_mismatches(filename, format_name):
    data = wav_bytes() if format_name == "WAV" else encoded_audio(format_name)
    with pytest.raises(FileValidationError):
        validate_upload(filename, data)


def encoded_image(image_format):
    output = io.BytesIO()
    Image.new("RGB", (2, 2), "white").save(output, format=image_format)
    return output.getvalue()


@pytest.mark.parametrize(
    "filename,image_format,mime",
    [
        ("image.png", "PNG", "image/png"),
        ("image.bmp", "BMP", "image/bmp"),
        ("image.jpg", "JPEG", "image/jpeg"),
        ("image.jpeg", "JPEG", "image/jpeg"),
    ],
)
def test_supported_image_formats(filename, image_format, mime):
    assert validate_upload(filename, encoded_image(image_format), mime) == ("image", mime)


@pytest.mark.parametrize(
    "filename,image_format",
    [
        ("image.jpg", "PNG"),
        ("image.png", "JPEG"),
        ("image.bmp", "PNG"),
        ("image.jpeg", "BMP"),
    ],
)
def test_image_signature_extension_mismatches(filename, image_format):
    with pytest.raises(FileValidationError):
        validate_upload(filename, encoded_image(image_format))


@pytest.mark.parametrize(
    "filename,wrong_mime",
    [
        ("image.png", "image/jpeg"),
        ("image.bmp", "image/png"),
        ("image.jpg", "image/png"),
        ("image.jpeg", "image/bmp"),
    ],
)
def test_image_mime_mismatches(filename, wrong_mime):
    image_format = {"png": "PNG", "bmp": "BMP", "jpg": "JPEG", "jpeg": "JPEG"}[
        filename.rsplit(".", 1)[1]
    ]
    with pytest.raises(FileValidationError):
        validate_upload(filename, encoded_image(image_format), wrong_mime)


def test_video_signature_and_mime_validation():
    avi = b"RIFF" + b"\0" * 4 + b"AVI " + b"\0" * 20
    mp4 = b"\0\0\0\x18ftypisom" + b"\0" * 20
    assert validate_upload("video.avi", avi, "video/x-msvideo") == ("video", "video/x-msvideo")
    assert validate_upload("video.mp4", mp4, "video/mp4") == ("video", "video/mp4")
    with pytest.raises(FileValidationError):
        validate_upload("video.mp4", avi, "video/x-msvideo")
    with pytest.raises(FileValidationError):
        validate_upload("video.avi", mp4, "video/mp4")


@pytest.mark.parametrize(
    "filename,data,mime",
    [
        ("video.avi", b"RIFF\0\0\0\0AVI " + b"\0" * 20, "video/x-msvideo"),
        ("video.mp4", b"\0\0\0\x18ftypisom" + b"\0" * 20, "video/mp4"),
        ("video.mov", b"\0\0\0\x18ftypqt  " + b"\0" * 20, "video/quicktime"),
    ],
)
def test_supported_video_formats(filename, data, mime):
    assert validate_upload(filename, data, mime) == ("video", mime)


@pytest.mark.parametrize(
    "filename,data,wrong_mime",
    [
        ("video.avi", b"RIFF\0\0\0\0AVI " + b"\0" * 20, "video/mp4"),
        ("video.mp4", b"\0\0\0\x18ftypisom" + b"\0" * 20, "video/quicktime"),
        ("video.mov", b"\0\0\0\x18ftypqt  " + b"\0" * 20, "video/x-msvideo"),
    ],
)
def test_video_mime_mismatches(filename, data, wrong_mime):
    with pytest.raises(FileValidationError):
        validate_upload(filename, data, wrong_mime)


@pytest.mark.parametrize(
    "filename,data",
    [
        ("video.mp4", b"RIFF\0\0\0\0AVI " + b"\0" * 20),
        ("video.avi", b"\0\0\0\x18ftypisom" + b"\0" * 20),
        ("video.mov", b"\0\0\0\x18ftypisom" + b"\0" * 20),
    ],
)
def test_video_signature_extension_mismatches(filename, data):
    with pytest.raises(FileValidationError):
        validate_upload(filename, data)


def test_size_restriction(monkeypatch):
    monkeypatch.setenv("UPLOAD_LIMIT_BYTES", "10")
    with pytest.raises(FileValidationError):
        validate_upload("image.png", png_bytes())


def test_upload_size_boundary(monkeypatch):
    monkeypatch.setenv("UPLOAD_LIMIT_BYTES", "10")
    validate_upload_size(b"x" * 10)
    with pytest.raises(FileValidationError):
        validate_upload_size(b"x" * 11)


@pytest.mark.parametrize("payload", [b"", b"not a supported file", b"\x89PNG\r\n\x1a\ntruncated"])
def test_malformed_upload_payloads(payload):
    with pytest.raises(FileValidationError):
        validate_upload("image.png", payload)


@pytest.mark.parametrize(
    "filename,data",
    [
        ("image.tif", b"II*\0" + b"\0" * 8),
        ("image.tiff", b"MM\0*" + b"\0" * 8),
        ("payload.bin", b"II*\0" + b"\0" * 8),
        ("payload.bin", b"II+\0" + b"\0" * 8),
    ],
)
def test_tiff_upload_rejected(filename, data):
    with pytest.raises(FileValidationError, match="TIFF uploads are not supported"):
        validate_upload(filename, data)
    with pytest.raises(FileValidationError, match="TIFF uploads are not supported"):
        reject_tiff_upload(filename, data)


def test_presigned_url_is_capped(monkeypatch, environment):
    monkeypatch.setenv("R2_PRESIGN_MAX_EXPIRY_SECONDS", "60")
    mock = MockR2()
    client = R2Client(mock)
    client.configure = lambda: mock
    client.bucket = "bucket"
    url = client.presigned_url("u1/image/key.png", 600)
    assert "expires=60" in url


def test_download_rejects_checksum_mismatch(db_session, environment):
    mock = MockR2()
    manager = FileManager(R2Client(mock), StoredFileRepository(db_session))
    row = manager.upload("u1", "image.png", png_bytes())
    mock.objects[row.object_key] = b"tampered"
    from backend.storage.file_manager import StorageAccessDenied
    with pytest.raises(StorageAccessDenied):
        manager.download("u1", row.id)


def test_temporary_cleanup_success_and_exception():
    with temporary_media() as directory:
        path = directory / "media.bin"
        path.write_bytes(b"x")
        assert path.exists()
    assert not directory.exists()

    try:
        with temporary_media() as directory:
            (directory / "media.bin").write_bytes(b"x")
            raise RuntimeError("processing failed")
    except RuntimeError:
        pass
    assert not directory.exists()


def test_cleanup_path_idempotent(tmp_path):
    path = tmp_path / "nested"
    path.mkdir()
    (path / "file").write_bytes(b"x")
    cleanup_path(path)
    cleanup_path(path)


def test_expired_cleanup(db_session):
    repository = StoredFileRepository(db_session)
    row = repository.create(
        id="f1", owner_user_id="u1", object_key="u1/image/expired.png",
        original_filename="expired.png", media_category="image", mime_type="image/png",
        file_size=1, checksum_sha256="0" * 64,
        expires_at=utc_now() - timedelta(minutes=1),
    )
    mock = MockR2()
    mock.objects[row.object_key] = b"x"
    cleaned = cleanup_expired_objects(R2Client(mock), repository)
    assert cleaned == 1
    assert row.deleted
