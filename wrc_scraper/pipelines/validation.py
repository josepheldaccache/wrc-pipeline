"""
wrc_scraper/pipelines/validation.py
─────────────────────────────────────
First pipeline stage – drops items that are structurally invalid and logs them.
Running validation before storage prevents poisoned records from reaching the DB.
"""
from __future__ import annotations

from scrapy.exceptions import DropItem

from config import get_logger
from wrc_scraper.items import WRCRecordItem

logger = get_logger(__name__)

REQUIRED_FIELDS = ("identifier", "body", "partition_date")


class ValidationPipeline:
    def process_item(self, item: WRCRecordItem, spider) -> WRCRecordItem:  # noqa: ANN001
        missing = [f for f in REQUIRED_FIELDS if not item.get(f)]
        if missing:
            logger.warning(
                "Dropping item – missing required fields",
                extra={
                    "run_id": item.get("run_id"),
                    "identifier": item.get("identifier"),
                    "missing_fields": missing,
                },
            )
            raise DropItem(f"Missing required fields: {missing}")
        return item
