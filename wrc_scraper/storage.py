"""
wrc_scraper/storage.py
──────────────────────
Thin wrappers around MongoDB (PyMongo) and MinIO (minio-py).

Design decisions:
- MongoDB: upsert on `identifier` field guarantees idempotency.
- MinIO: we check the stored file_hash before uploading; unchanged files are
  skipped without a round-trip download.
- Both clients are lazy-connected singletons inside each process to avoid
  connection storms when Scrapy spawns many concurrent requests.
"""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Any, Optional

from minio import Minio
from minio.error import S3Error
from pymongo import MongoClient, UpdateOne
from pymongo.collection import Collection

from config import config, get_logger

logger = get_logger(__name__)


# ── MongoDB ───────────────────────────────────────────────────────────────────

class MongoStorage:
    """Thread-safe MongoDB client (PyMongo is thread-safe by design)."""

    def __init__(self, collection_name: str | None = None) -> None:
        self._client: MongoClient | None = None
        self._collection_name = collection_name or config.mongo.landing_collection

    @property
    def collection(self) -> Collection:
        if self._client is None:
            self._client = MongoClient(config.mongo.uri)
            # Create unique index on `identifier` for fast upserts / dedup
            col = self._client[config.mongo.db][self._collection_name]
            col.create_index("identifier", unique=True, background=True)
            col.create_index("partition_date", background=True)
            col.create_index("body", background=True)
        return self._client[config.mongo.db][self._collection_name]

    def upsert(self, document: dict[str, Any]) -> bool:
        """
        Upsert by `identifier`. Returns True if a new document was inserted,
        False if an existing one was updated.
        """
        identifier = document.get("identifier")
        if not identifier:
            raise ValueError("Document must have an 'identifier' field")

        result = self.collection.update_one(
            {"identifier": identifier},
            {"$set": document},
            upsert=True,
        )
        inserted = result.upserted_id is not None
        logger.debug(
            "MongoDB upsert",
            extra={"identifier": identifier, "inserted": inserted},
        )
        return inserted

    def bulk_upsert(self, documents: list[dict[str, Any]]) -> dict[str, int]:
        """Batch upsert for efficiency."""
        if not documents:
            return {"inserted": 0, "updated": 0}

        ops = [
            UpdateOne(
                {"identifier": doc["identifier"]},
                {"$set": doc},
                upsert=True,
            )
            for doc in documents
        ]
        result = self.collection.bulk_write(ops, ordered=False)
        return {
            "inserted": result.upserted_count,
            "updated": result.modified_count,
        }

    def find_by_identifier(self, identifier: str) -> Optional[dict[str, Any]]:
        return self.collection.find_one({"identifier": identifier}, {"_id": 0})

    def find_by_date_range(
        self, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        """Return all records whose partition_date falls in [start_date, end_date]."""
        cursor = self.collection.find(
            {"partition_date": {"$gte": start_date, "$lte": end_date}},
            {"_id": 0},
        )
        return list(cursor)

    def close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None


# ── MinIO ─────────────────────────────────────────────────────────────────────

class MinioStorage:
    """Wrapper around MinIO for object storage operations."""

    def __init__(self, bucket: str | None = None) -> None:
        self._client: Minio | None = None
        self._bucket = bucket or config.minio.landing_bucket

    @property
    def client(self) -> Minio:
        if self._client is None:
            self._client = Minio(
                endpoint=config.minio.endpoint,
                access_key=config.minio.access_key,
                secret_key=config.minio.secret_key,
                secure=config.minio.secure,
            )
            self._ensure_bucket(self._bucket)
        return self._client

    def _ensure_bucket(self, bucket: str) -> None:
        if not self.client.bucket_exists(bucket):
            self.client.make_bucket(bucket)
            logger.info("Created MinIO bucket", extra={"bucket": bucket})

    def upload_bytes(
        self,
        object_name: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        bucket: str | None = None,
    ) -> str:
        """
        Upload raw bytes and return the object path.
        Idempotent: caller should compare hashes before calling this.
        """
        target_bucket = bucket or self._bucket
        self._ensure_bucket(target_bucket)

        self.client.put_object(
            bucket_name=target_bucket,
            object_name=object_name,
            data=io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        path = f"{target_bucket}/{object_name}"
        logger.debug("Uploaded to MinIO", extra={"path": path, "size_bytes": len(data)})
        return path

    def object_exists(self, object_name: str, bucket: str | None = None) -> bool:
        target_bucket = bucket or self._bucket
        try:
            self.client.stat_object(target_bucket, object_name)
            return True
        except S3Error:
            return False

    def download_bytes(self, object_name: str, bucket: str | None = None) -> bytes:
        target_bucket = bucket or self._bucket
        response = self.client.get_object(target_bucket, object_name)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def list_objects(self, prefix: str = "", bucket: str | None = None) -> list[str]:
        target_bucket = bucket or self._bucket
        objects = self.client.list_objects(target_bucket, prefix=prefix, recursive=True)
        return [obj.object_name for obj in objects]


# ── Helpers ───────────────────────────────────────────────────────────────────

def compute_file_hash(data: bytes) -> str:
    """Return SHA-256 hex digest of *data*."""
    return hashlib.sha256(data).hexdigest()


def content_type_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return {
        ".pdf": "application/pdf",
        ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".html": "text/html",
        ".htm": "text/html",
    }.get(ext, "application/octet-stream")
