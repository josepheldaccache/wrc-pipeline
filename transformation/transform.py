"""
transformation/transform.py
────────────────────────────
Transformation script for the WRC pipeline Landing Zone data.

What it does:
1. Reads metadata from MongoDB for a given date range.
2. Fetches the corresponding files from MinIO (landing bucket).
3. For HTML files: strips nav/header/footer with BeautifulSoup, re-hashes.
   For PDF/DOC files: copies as-is.
4. Renames every file to <identifier>.<ext>.
5. Stores results in the transformed MinIO bucket and MongoDB collection.

Idempotency: uses the new file_hash to skip re-processing unchanged files.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import os
from datetime import datetime, timezone
from pathlib import PurePosixPath

from bs4 import BeautifulSoup

# Make project root importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config, get_logger
from wrc_scraper.storage import (
    MinioStorage,
    MongoStorage,
    compute_file_hash,
    content_type_for,
)

logger = get_logger("transformation")

# HTML tags that typically contain navigation / chrome (not content)
_NOISE_SELECTORS = [
    "nav", "header", "footer", "aside",
    "[class*='nav']", "[class*='menu']", "[class*='header']",
    "[class*='footer']", "[class*='sidebar']", "[class*='breadcrumb']",
    "[id*='nav']", "[id*='menu']", "[id*='header']", "[id*='footer']",
    "script", "style", "noscript", "iframe",
]


def clean_html(raw: bytes) -> bytes:
    """
    Parse HTML with BeautifulSoup, remove navigation/chrome elements,
    and return cleaned UTF-8 bytes of the remaining content.
    """
    soup = BeautifulSoup(raw, "lxml")

    # Remove noise elements
    for selector in _NOISE_SELECTORS:
        for tag in soup.select(selector):
            tag.decompose()

    # Try to isolate the main content area
    main = (
        soup.find("main")
        or soup.find(id="main-content")
        or soup.find(class_="main-content")
        or soup.find(role="main")
        or soup.find("article")
        or soup.body
        or soup
    )

    cleaned = str(main)
    return cleaned.encode("utf-8")


def transform(start_date: str, end_date: str) -> None:
    landing_mongo = MongoStorage(config.mongo.landing_collection)
    transformed_mongo = MongoStorage(config.mongo.transformed_collection)
    landing_minio = MinioStorage(config.minio.landing_bucket)
    transformed_minio = MinioStorage(config.minio.transformed_bucket)

    records = landing_mongo.find_by_date_range(start_date, end_date)
    logger.info(
        "Transformation started",
        extra={"start_date": start_date, "end_date": end_date, "total_records": len(records)},
    )

    processed = skipped = failed = 0

    for record in records:
        identifier = record.get("identifier", "")
        file_path = record.get("file_path", "")
        file_type = record.get("file_type", "html")

        if not file_path:
            logger.warning("No file_path in record", extra={"identifier": identifier})
            skipped += 1
            continue

        # Strip bucket prefix from stored path to get object name
        # file_path is stored as "<bucket>/<object_name>"
        object_name = "/".join(file_path.split("/")[1:])

        try:
            raw = landing_minio.download_bytes(object_name)
        except Exception as exc:
            logger.error(
                "Failed to download from landing zone",
                extra={"identifier": identifier, "object_name": object_name, "error": str(exc)},
            )
            failed += 1
            continue

        try:
            # ── Transform ─────────────────────────────────────────────────────
            if file_type == "html":
                content = clean_html(raw)
            else:
                # PDF / DOC: copy as-is per requirements
                content = raw

            new_hash = compute_file_hash(content)

            # ── Idempotency check ─────────────────────────────────────────────
            existing = transformed_mongo.find_by_identifier(identifier)
            if existing and existing.get("file_hash") == new_hash:
                logger.debug("Unchanged – skipping", extra={"identifier": identifier})
                skipped += 1
                continue

            # ── Rename to <identifier>.<ext> ──────────────────────────────────
            safe_id = identifier.replace("/", "_").replace(" ", "_")
            new_object_name = str(
                PurePosixPath(record.get("partition_date", "unknown")) / f"{safe_id}.{file_type}"
            )

            # ── Upload to transformed bucket ──────────────────────────────────
            new_file_path = transformed_minio.upload_bytes(
                object_name=new_object_name,
                data=content,
                content_type=content_type_for(f"file.{file_type}"),
                bucket=config.minio.transformed_bucket,
            )

            # ── Store metadata ────────────────────────────────────────────────
            transformed_record = {
                **record,
                "file_path": new_file_path,
                "file_hash": new_hash,
                "transformed_at": datetime.now(tz=timezone.utc).isoformat(),
            }
            transformed_mongo.upsert(transformed_record)

            logger.info(
                "Transformed record",
                extra={"identifier": identifier, "new_path": new_file_path},
            )
            processed += 1

        except Exception as exc:
            logger.error(
                "Transformation failed",
                extra={"identifier": identifier, "error": str(exc)},
            )
            failed += 1

    logger.info(
        "Transformation complete",
        extra={
            "start_date": start_date,
            "end_date": end_date,
            "processed": processed,
            "skipped": skipped,
            "failed": failed,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="WRC Transformation Script")
    parser.add_argument("--start-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="YYYY-MM-DD")
    args = parser.parse_args()
    transform(args.start_date, args.end_date)


if __name__ == "__main__":
    main()
