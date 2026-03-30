"""
wrc_scraper/pipelines/storage_pipeline.py
──────────────────────────────────────────
Second pipeline stage – handles:
  1. Extracting stable content from raw HTML (strips dynamic elements).
  2. Computing a stable file hash from that content.
  3. Checking whether an identical file already exists (idempotency).
  4. Uploading new / changed files to MinIO.
  5. Upserting metadata into MongoDB.

Idempotency guarantee:
  - We upsert on `identifier` in MongoDB — no duplicate records ever.
  - We hash only the STABLE content (main case div, stripped of dynamic
    elements like CSRF tokens, session IDs, timestamps) so the hash does
    not change between runs for the same document.
  - If the stable hash matches what is stored in MongoDB, MinIO upload
    is skipped entirely — the LastModified timestamp in MinIO will not change.
  - Running the same date range twice produces exactly the same DB + MinIO state.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import PurePosixPath

from bs4 import BeautifulSoup

from config import get_logger
from wrc_scraper.items import WRCRecordItem
from wrc_scraper.storage import (
    MinioStorage,
    MongoStorage,
    compute_file_hash,
    content_type_for,
)

logger = get_logger(__name__)

# Dynamic HTML patterns that change between requests and must be stripped
# before hashing so the hash stays stable across runs.
_DYNAMIC_PATTERNS = [
    # ASP.NET ViewState / hidden form fields
    re.compile(r'<input[^>]+name="__VIEWSTATE[^"]*"[^>]*/>', re.IGNORECASE),
    re.compile(r'<input[^>]+name="__EVENT[^"]*"[^>]*/>', re.IGNORECASE),
    re.compile(r'<input[^>]+name="__REQUEST[^"]*"[^>]*/>', re.IGNORECASE),
    # Session / CSRF tokens in meta tags
    re.compile(r'<meta[^>]+name="csrf[^"]*"[^>]*/>', re.IGNORECASE),
    # Cloudflare / CDN challenge scripts
    re.compile(r'<script[^>]+data-cfasync[^>]*>.*?</script>', re.IGNORECASE | re.DOTALL),
]


def stable_hash(raw: bytes, file_type: str) -> str:
    """
    Compute a stable SHA-256 hash of the document content.

    For HTML files: strips dynamic elements (ViewState, CSRF tokens, etc.)
    before hashing so the same legal decision always produces the same hash
    regardless of when it was scraped.

    For PDF/DOC files: hash the raw bytes directly (binary files are stable).
    """
    if file_type != "html":
        return compute_file_hash(raw)

    try:
        text = raw.decode("utf-8", errors="replace")
    except Exception:
        return compute_file_hash(raw)

    # Strip dynamic patterns
    for pattern in _DYNAMIC_PATTERNS:
        text = pattern.sub("", text)

    # Extract only the main content area — the legal decision text
    # This is the most stable part of the page
    try:
        soup = BeautifulSoup(text, "lxml")
        main = (
            soup.find("div", class_="container")
            or soup.find("main")
            or soup.find("article")
            or soup.find("div", id="main-content")
            or soup.body
        )
        stable_content = str(main) if main else text
    except Exception:
        stable_content = text

    return hashlib.sha256(stable_content.encode("utf-8")).hexdigest()


class StoragePipeline:
    def __init__(self) -> None:
        self._mongo = MongoStorage()
        self._minio = MinioStorage()

        self._new: int = 0
        self._updated: int = 0
        self._unchanged: int = 0

    def open_spider(self, spider) -> None:  # noqa: ANN001
        logger.debug("StoragePipeline opened", extra={"spider": spider.name})

    def close_spider(self, spider) -> None:  # noqa: ANN001
        self._mongo.close()
        logger.debug(
            "StoragePipeline summary",
            extra={
                "spider": spider.name,
                "new_records": self._new,
                "updated_records": self._updated,
                "unchanged_records": self._unchanged,
                "total_processed": self._new + self._updated + self._unchanged,
            },
        )

    def process_item(self, item: WRCRecordItem, spider) -> WRCRecordItem:  # noqa: ANN001
        raw: bytes | None = item.get("_raw_content")
        if "_raw_content" in item:
            del item["_raw_content"]

        if raw is None:
            logger.debug(
                "No raw content for item – skipping file upload",
                extra={"identifier": item.get("identifier")},
            )
            self._mongo.upsert(dict(item))
            return item

        ext = item.get("file_type", "html")
        identifier = item["identifier"]
        object_name = self._object_name(identifier, item["partition_date"], ext)

        # ── Stable hash — strips dynamic HTML elements before hashing ─────────
        # This ensures the hash doesn't change between runs for the same document,
        # fixing the MinIO LastModified timestamp changing on every run.
        file_hash = stable_hash(raw, ext)

        # ── Idempotency check ─────────────────────────────────────────────────
        existing = self._mongo.find_by_identifier(identifier)

        if existing and existing.get("file_hash") == file_hash:
            self._unchanged += 1
            logger.debug(
                "Unchanged — skipping upload",
                extra={"identifier": identifier, "status": "unchanged"},
            )
            return item

        # ── Upload to MinIO ───────────────────────────────────────────────────
        file_path = self._minio.upload_bytes(
            object_name=object_name,
            data=raw,
            content_type=content_type_for(f"file.{ext}"),
        )

        if existing:
            self._updated += 1
            logger.debug(
                "Content changed — updating record",
                extra={
                    "identifier": identifier,
                    "status": "updated",
                    "old_hash": existing.get("file_hash"),
                    "new_hash": file_hash,
                },
            )
        else:
            self._new += 1
            logger.debug(
                "New record — uploading",
                extra={
                    "identifier": identifier,
                    "status": "new",
                    "file_path": file_path,
                    "size_bytes": len(raw),
                },
            )

        # ── Update spider counters (actual uploads only) ──────────────────────
        # total_scraped in the run_summary reflects files actually stored,
        # not pages visited. On a re-run with unchanged files this will be 0.
        spider._total_scraped += 1
        partition_date = item.get("partition_date", "unknown")
        body = item.get("body", "unknown")
        key = (partition_date, body)
        if key in spider._partition_stats:
            spider._partition_stats[key]["scraped"] += 1

        item["file_path"] = file_path
        item["file_hash"] = file_hash
        self._mongo.upsert(dict(item))

        return item

    @staticmethod
    def _object_name(identifier: str, partition_date: str, ext: str) -> str:
        safe_id = identifier.replace("/", "_").replace(" ", "_")
        return str(PurePosixPath(partition_date) / f"{safe_id}.{ext}")
