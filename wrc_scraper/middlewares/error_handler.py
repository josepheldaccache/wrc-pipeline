"""
wrc_scraper/middlewares/error_handler.py
────────────────────────────────────────
Spider middleware that logs every failed request in structured JSON so
operators can triage missed documents after a run.
"""
from __future__ import annotations

from scrapy.http import Response
from scrapy.spiders import Spider

from config import get_logger

logger = get_logger(__name__)


class ErrorHandlerMiddleware:
    def process_spider_exception(
        self, response: Response, exception: Exception, spider: Spider
    ):
        logger.error(
            "Spider exception",
            extra={
                "url": response.url,
                "status": getattr(response, "status", None),
                "exception": str(exception),
                "exception_type": type(exception).__name__,
                "spider": spider.name,
            },
        )
        # Return None to let Scrapy's default handling take over
        return None
