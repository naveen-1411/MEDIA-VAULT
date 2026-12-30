"""Phase 7 media workflow, storage and history integration tests."""

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database.file_repository import StoredFileRepository
from backend.database.history_repository import HistoryRepository
from backend.database.models import Base, StoredFile, User
from backend.services.media_workflow_service import MediaWorkflowService
from backend.storage.file_manager import FileManager, StorageAccessDenied
from backend.storage.r2_client import R2Client


class MockR2:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, Metadata=None):
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        import io
        return {"Body": io.BytesIO(self.objects[Key])}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        return f"https://signed.example/{Params['Key']}?expires={ExpiresIn}"


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        session.add_all([
            User(id="u1", name="One", email="u1@example.com", password_hash="x", role="user"),
            User(id="u2", name="Two", email="u2@example.com", password_hash="x", role="user"),
        ])
        session.commit()
        yield session


@pytest.fixture
def r2_environment(monkeypatch):
    monkeypatch.setenv("R2_ENDPOINT_URL", "https://r2.example")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "key")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("R2_BUCKET_NAME", "bucket")


def test_authenticated_r2_upload_and_list(db_session, r2_environment):
    # A generated PNG exercises the real file manager and signature validator.
    import io
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(out, "PNG")
    repository = StoredFileRepository(db_session)
    manager = FileManager(R2Client(MockR2()), repository)
    row = manager.upload("u1", "stego.png", out.getvalue())
    assert repository.for_owner("u1") == [row]


def test_storage_ownership_download_delete(db_session, r2_environment):
    repository = StoredFileRepository(db_session)
    row = repository.create(
        id="f1", owner_user_id="u1", object_key="u1/image/key.png",
        original_filename="key.png", media_category="image", mime_type="image/png",
        file_size=1, checksum_sha256="0" * 64,
    )
    mock = MockR2()
    mock.objects[row.object_key] = b"png"
    manager = FileManager(R2Client(mock), repository)
    with pytest.raises(StorageAccessDenied):
        manager.download("u2", row.id)
    with pytest.raises(StorageAccessDenied):
        manager.delete("u2", row.id)
    with pytest.raises(StorageAccessDenied):
        manager.presigned_url("u2", row.id)


def test_operation_history_success(db_session):
    service = MediaWorkflowService(HistoryRepository(db_session))
    result = service.run(
        user_id="u1", media_type="image", operation_type="encode",
        carrier_format="PNG", carrier_size=100, payload_size=10,
        processor=lambda: b"stego",
        postprocessor=lambda _: {"psnr_db": 42.0},
    )
    assert result == b"stego"
    rows = HistoryRepository(db_session).for_user("u1", "u1")
    assert len(rows) == 1 and rows[0].success
    assert rows[0].input_metadata["quality_metric"]["psnr_db"] == 42.0


def test_failed_operation_history(db_session):
    service = MediaWorkflowService(HistoryRepository(db_session))
    with pytest.raises(ValueError):
        service.run(
            user_id="u1", media_type="audio", operation_type="decode",
            carrier_format="WAV", carrier_size=100, payload_size=None,
            processor=lambda: (_ for _ in ()).throw(ValueError("bad")),
        )
    rows = HistoryRepository(db_session).for_user("u1", "u1")
    assert len(rows) == 1 and not rows[0].success


def test_history_user_and_admin_separation(db_session):
    history = HistoryRepository(db_session)
    history.add(user_id="u1", media_type="image", operation_type="encode", algorithm="LSB",
                input_metadata={}, output_metadata={}, processing_duration_ms=1, success=True)
    assert len(history.for_user("u1", "u1")) == 1
    with pytest.raises(PermissionError):
        history.for_user("u2", "u1")
    assert len(history.for_admin("admin")) == 1
    with pytest.raises(PermissionError):
        history.for_admin("user")
