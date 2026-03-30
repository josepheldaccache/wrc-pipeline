"""
wrc_scraper/spiders/wrc_spider.py
──────────────────────────────────────
Main Scrapy spider for the Workplace Relations Commission (WRC) website.

Logging strategy:
─────────────────
Structured JSON logs that include, per partition+body:
  - the current partition being processed
  - the body being scraped
  - number of records found vs successfully scraped
  - any failed downloads with URLs and error codes
  - a summary at the end of each run

This is implemented as follows:
  1. One "partition_started" log when each partition+body begins
  2. One "partition_complete" log when all pages of a partition+body finish,
     containing found/scraped/failed counts and all failed URLs
  3. One "run_summary" log when the spider closes, aggregating all partitions
"""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Generator, Iterator
from urllib.parse import urlencode, urljoin

import scrapy

from config import config, get_logger
from wrc_scraper.items import WRCRecordItem
from wrc_scraper.utils.date_utils import date_partitions, parse_date

logger = get_logger(__name__)

WRC_BODIES: dict[str, str] = {
    "Workplace Relations Commission": config.scraping.body_id_wrc,
    "Labour Court": config.scraping.body_id_labour_court,
    "Employment Appeals Tribunal": config.scraping.body_id_eat,
    "Equality Tribunal": config.scraping.body_id_equality,
}

_DOC_EXTENSIONS = re.compile(r"\.(pdf|doc|docx)(\?.*)?$", re.IGNORECASE)


class WRCSpider(scrapy.Spider):
    name = "wrc"
    allowed_domains = ["workplacerelations.ie"]

    def __init__(
        self,
        start_date: str = "2024-01-01",
        end_date: str = "2024-12-31",
        bodies: str | None = None,
        run_id: str | None = None,
        *args,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.start_dt = parse_date(start_date)
        self.end_dt = parse_date(end_date)
        self.run_id = run_id or str(uuid.uuid4())

        if bodies:
            requested = [b.strip() for b in bodies.split(",")]
            self.bodies = {
                name: body_id
                for name, body_id in WRC_BODIES.items()
                if name in requested
            }
            if not self.bodies:
                raise ValueError(
                    f"None of {requested} matched known bodies: {list(WRC_BODIES)}"
                )
        else:
            self.bodies = dict(WRC_BODIES)

        # ── Run-level counters ────────────────────────────────────────────────
        self._total_found: int = 0
        self._total_scraped: int = 0
        self._failed: list[dict] = []

        # ── Per-partition tracking ────────────────────────────────────────────
        # Key: (partition_date, body_name)
        # Value: {"found": int, "scraped": int, "failed": list}
        self._partition_stats: dict = defaultdict(
            lambda: {"found": 0, "scraped": 0, "failed": []}
        )
        # Track how many pages are pending per partition so we know when it's done
        self._partition_pages_total: dict = {}
        self._partition_pages_done: dict = {}

        logger.debug(
            "Spider initialised",
            extra={
                "run_id": self.run_id,
                "start_date": start_date,
                "end_date": end_date,
                "bodies": list(self.bodies.keys()),
            },
        )

    # ── Entry point ───────────────────────────────────────────────────────────

    def start_requests(self) -> Iterator[scrapy.Request]:
        partitions = list(
            date_partitions(
                self.start_dt,
                self.end_dt,
                days=config.scraping.partition_size_days,
            )
        )
        for partition_start, partition_end in partitions:
            for body_name, body_id in self.bodies.items():
                partition_date = partition_start.strftime("%Y-%m-%d")
                key = (partition_date, body_name)

                # Log partition start — requirement: "current partition being processed"
                logger.debug(
                    "partition_started",
                    extra={
                        "run_id": self.run_id,
                        "partition_date": partition_date,
                        "partition_start": partition_start.strftime("%d-%m-%Y"),
                        "partition_end": partition_end.strftime("%d-%m-%Y"),
                        "body": body_name,
                        "body_id": body_id,
                    },
                )

                url = self._search_url(
                    body_id=body_id,
                    start=partition_start.strftime("%d-%m-%Y"),
                    end=partition_end.strftime("%d-%m-%Y"),
                    page=1,
                )
                yield scrapy.Request(
                    url=url,
                    callback=self.parse_listing,
                    errback=self.handle_error,
                    cb_kwargs={
                        "body_name": body_name,
                        "body_id": body_id,
                        "partition_date": partition_date,
                        "partition_start": partition_start.strftime("%d-%m-%Y"),
                        "partition_end": partition_end.strftime("%d-%m-%Y"),
                        "is_first_page": True,
                    },
                )

    # ── Listing page ──────────────────────────────────────────────────────────

    def parse_listing(
        self,
        response: scrapy.http.Response,
        body_name: str,
        body_id: str,
        partition_date: str,
        partition_start: str,
        partition_end: str,
        is_first_page: bool = False,
    ) -> Generator:
        key = (partition_date, body_name)

        count_parts = response.css("div.searchhead ::text").getall()
        count_text = " ".join(p.strip() for p in count_parts if p.strip())
        total = self._parse_count(count_text)

        items_on_page = len(response.css("li.each-item"))
        if total == 0:
            total = items_on_page

        if is_first_page:
            self._total_found += total
            self._partition_stats[key]["found"] = total

            # Calculate how many pages we expect
            per_page = items_on_page if items_on_page > 0 else 10
            total_pages = max(1, -(-total // per_page))
            self._partition_pages_total[key] = total_pages
            self._partition_pages_done[key] = 0

        yield from self._parse_records(
            response, body_name=body_name, partition_date=partition_date
        )

        if is_first_page and total > items_on_page:
            per_page = items_on_page if items_on_page > 0 else 10
            total_pages = max(1, -(-total // per_page))
            for page in range(2, total_pages + 1):
                url = self._search_url(
                    body_id=body_id,
                    start=partition_start,
                    end=partition_end,
                    page=page,
                )
                yield scrapy.Request(
                    url=url,
                    callback=self.parse_listing,
                    errback=self.handle_error,
                    cb_kwargs={
                        "body_name": body_name,
                        "body_id": body_id,
                        "partition_date": partition_date,
                        "partition_start": partition_start,
                        "partition_end": partition_end,
                        "is_first_page": False,
                    },
                )

        # Track page completion and log partition summary when all pages done
        self._partition_pages_done[key] = self._partition_pages_done.get(key, 0) + 1
        if self._partition_pages_done.get(key) == self._partition_pages_total.get(key):
            self._log_partition_complete(key, body_name, partition_date)

    def _log_partition_complete(
        self, key: tuple, body_name: str, partition_date: str
    ) -> None:
        """
        Log one consolidated entry per partition+body when all its pages finish.
        This satisfies the requirement:
          - partition being processed
          - body being scraped
          - records found vs successfully scraped
          - failed downloads with URLs and error codes
        """
        stats = self._partition_stats[key]
        partition_failed = stats["failed"]

        logger.debug(
            "partition_complete",
            extra={
                "run_id": self.run_id,
                "partition_date": partition_date,
                "body": body_name,
                "records_found": stats["found"],
                "records_scraped": stats["scraped"],
                "records_failed": len(partition_failed),
                "failed_downloads": partition_failed,  # URLs + error codes
            },
        )

    # ── Record parsing ────────────────────────────────────────────────────────

    def _parse_records(
        self,
        response: scrapy.http.Response,
        body_name: str,
        partition_date: str,
    ) -> Generator:
        records = response.css("li.each-item")

        if not records:
            logger.warning(
                "No records found on listing page",
                extra={
                    "run_id": self.run_id,
                    "body": body_name,
                    "partition_date": partition_date,
                    "url": response.url,
                    "note": "Check body IDs in .env (run find_body_ids.py to verify)",
                },
            )
            return

        for record in records:
            identifier = (
                record.css("h2.title::attr(title)").get("").strip()
                or record.css("h2.title a::text").get("").strip()
            )
            description = (
                record.css("p.description::attr(title)").get("").strip()
                or record.css("p.description::text").get("").strip()
            )
            published_date = record.css("span.date::text").get("").strip()
            view_link = (
                record.css("a.btn.btn-primary::attr(href)").get("")
                or record.css("h2.title a::attr(href)").get("")
            )
            if view_link:
                view_link = urljoin(config.scraping.detail_base, view_link)

            doc_link = record.css(
                "a[href$='.pdf']::attr(href),"
                "a[href$='.docx']::attr(href),"
                "a[href$='.doc']::attr(href)"
            ).get("")
            if doc_link:
                doc_link = urljoin(config.scraping.detail_base, doc_link)

            if not identifier and not view_link:
                logger.warning(
                    "Skipping record — no identifier or link found",
                    extra={"body": body_name, "partition_date": partition_date},
                )
                continue

            item = WRCRecordItem(
                identifier=identifier or view_link,
                title=identifier,
                description=description,
                body=body_name,
                published_date=published_date,
                partition_date=partition_date,
                source_url=view_link,
                doc_url=doc_link or view_link,
                scraped_at=datetime.now(tz=timezone.utc).isoformat(),
                run_id=self.run_id,
            )

            if doc_link and _DOC_EXTENSIONS.search(doc_link):
                yield scrapy.Request(
                    url=doc_link,
                    callback=self.download_document,
                    errback=self.handle_error,
                    cb_kwargs={"item": item},
                )
            elif view_link:
                yield scrapy.Request(
                    url=view_link,
                    callback=self.parse_detail,
                    errback=self.handle_error,
                    cb_kwargs={"item": item},
                )
            else:
                yield item

    # ── Detail page ───────────────────────────────────────────────────────────

    def parse_detail(
        self, response: scrapy.http.Response, item: WRCRecordItem
    ) -> Generator:
        _EXCLUDE_PDF_PATTERNS = ("cookie", "privacy", "policy", "terms", "sitemap")

        def is_case_doc(href: str) -> bool:
            href_lower = href.lower()
            if any(pat in href_lower for pat in _EXCLUDE_PDF_PATTERNS):
                return False
            return True

        content_area = (
            response.css("div.content")
            or response.css("main")
            or response.css("article")
            or response
        )
        candidates = content_area.css(
            "a[href$='.pdf']::attr(href), "
            "a[href$='.docx']::attr(href), "
            "a[href$='.doc']::attr(href)"
        ).getall()

        doc_link = next((h for h in candidates if is_case_doc(h)), "")

        if doc_link:
            item["doc_url"] = urljoin(config.scraping.detail_base, doc_link)
            yield scrapy.Request(
                url=item["doc_url"],
                callback=self.download_document,
                errback=self.handle_error,
                cb_kwargs={"item": item},
            )
        else:
            item["doc_url"] = response.url
            item["file_type"] = "html"
            item["_raw_content"] = response.body
            yield item

    def download_document(
        self, response: scrapy.http.Response, item: WRCRecordItem
    ) -> Generator:
        content_type = response.headers.get("Content-Type", b"").decode()
        ext = self._ext_from_content_type(content_type, response.url)
        item["file_type"] = ext
        item["_raw_content"] = response.body
        yield item

    # ── Error handling ────────────────────────────────────────────────────────

    def handle_error(self, failure) -> None:
        url = failure.request.url
        error = str(failure.value)
        status = (
            getattr(failure.value.response, "status", None)
            if hasattr(failure.value, "response")
            else None
        )
        failed_entry = {"url": url, "error": error, "status_code": status}
        self._failed.append(failed_entry)

        # Try to attribute the failure to a partition for per-partition logging
        cb_kwargs = getattr(failure.request, "cb_kwargs", {}) or {}
        item = cb_kwargs.get("item")
        if item:
            key = (item.get("partition_date", "unknown"), item.get("body", "unknown"))
            self._partition_stats[key]["failed"].append(failed_entry)

        logger.error(
            "download_failed",
            extra={
                "run_id": self.run_id,
                "url": url,
                "error": error,
                "status_code": status,
            },
        )

    # ── Spider closed — run summary ───────────────────────────────────────────

    def closed(self, reason: str) -> None:
        """
        Log the final run summary — requirement:
        'a summary at the end of each run' containing:
          - total records found across all partitions and bodies
          - total records successfully scraped
          - total failed with full details (URL + error code)
        """
        logger.info(
            "run_summary",
            extra={
                "run_id": self.run_id,
                "reason": reason,
                "start_date": self.start_dt.isoformat(),
                "end_date": self.end_dt.isoformat(),
                "bodies_scraped": list(self.bodies.keys()),
                "total_found": self._total_found,
                "total_scraped": self._total_scraped,
                "total_failed": len(self._failed),
                "failed_downloads": self._failed,  # full list: URL + error code
                "partition_breakdown": [
                    {
                        "partition_date": k[0],
                        "body": k[1],
                        "found": v["found"],
                        "scraped": v["scraped"],
                        "failed": len(v["failed"]),
                    }
                    for k, v in self._partition_stats.items()
                ],
            },
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _search_url(body_id: str, start: str, end: str, page: int) -> str:
        params = {
            "decisions": 1,
            "from": start,
            "to": end,
            "legislationsub": "",
            "body": body_id,
            "page": 1,
            "pageNumber": page,
        }
        return "https://www.workplacerelations.ie/en/search/?" + urlencode(params)

    @staticmethod
    def _parse_count(text: str) -> int:
        m = re.search(r"of\s+([\d,]+)\s+results?", text, re.IGNORECASE)
        if m:
            return int(m.group(1).replace(",", ""))
        m = re.search(r"([\d,]+)\s+results?", text, re.IGNORECASE)
        if m:
            return int(m.group(1).replace(",", ""))
        return 0

    @staticmethod
    def _ext_from_content_type(content_type: str, url: str) -> str:
        if "pdf" in content_type:
            return "pdf"
        if "msword" in content_type or "wordprocessingml" in content_type:
            return "docx"
        if "html" in content_type:
            return "html"
        m = _DOC_EXTENSIONS.search(url)
        return m.group(1).lower() if m else "html"
