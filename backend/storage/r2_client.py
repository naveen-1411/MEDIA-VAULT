"""Cloudflare R2 S3-compatible client."""

from __future__ import annotations

import os
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from backend.storage.local_storage import LocalStorage


class R2ConfigurationError(RuntimeError):
    pass


class R2Client:
    def __init__(self, client: Any | None = None) -> None:
        self.endpoint = os.getenv("R2_ENDPOINT_URL")
        self.access_key = os.getenv("R2_ACCESS_KEY_ID")
        self.secret_key = os.getenv("R2_SECRET_ACCESS_KEY")
        self.bucket = os.getenv("R2_BUCKET_NAME")
        self.client = client
        self.local = LocalStorage()

    def _r2_enabled(self) -> bool:
        return os.getenv("R2_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}

    def _local_mode(self) -> bool:
        raw = os.getenv("R2_ENABLED")
        if raw is None:
            return True
        return raw.strip().lower() not in {"1", "true", "yes", "on"}

    def configure(self) -> Any:
        if self._local_mode():
            return None
        if self.client is not None:
            return self.client
        if not all((self.endpoint, self.access_key, self.secret_key, self.bucket)):
            raise R2ConfigurationError("R2 is not configured")
        self.client = boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            region_name=os.getenv("R2_REGION", "auto"),
        )
        return self.client

    def upload(self, key: str, data: bytes, metadata: dict[str, str] | None = None) -> None:
        if self._local_mode():
            self.local.upload(key, data)
            return
        self.configure().put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            Metadata=metadata or {},
        )

    def download(self, key: str) -> bytes:
        if self._local_mode():
            return self.local.download(key)
        response = self.configure().get_object(Bucket=self.bucket, Key=key)
        body = response["Body"]
        return body.read()

    def delete(self, key: str) -> None:
        if self._local_mode():
            self.local.delete(key)
            return
        self.configure().delete_object(Bucket=self.bucket, Key=key)

    def presigned_url(self, key: str, expires_seconds: int | None = None) -> str:
        if self._local_mode():
            raise R2ConfigurationError(
                "Local storage downloads use the authenticated Streamlit download flow"
            )
        configured = int(os.getenv("R2_PRESIGN_EXPIRY_SECONDS", "900"))
        maximum = int(os.getenv("R2_PRESIGN_MAX_EXPIRY_SECONDS", "900"))
        expiry = expires_seconds if expires_seconds is not None else configured
        expiry = max(1, min(expiry, maximum))
        return self.configure().generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expiry,
        )

    def connectivity_check(self) -> bool:
        if self._local_mode():
            return True
        try:
            self.configure().head_bucket(Bucket=self.bucket)
            return True
        except (BotoCoreError, ClientError):
            return False
