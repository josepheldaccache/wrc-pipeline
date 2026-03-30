"""
wrc_scraper/scrapy_settings.py
───────────────────────────────
Scrapy project settings. All tunable values come from the central AppConfig
so they can be overridden via environment variables without touching code.
"""
import sys
import os

# Make the project root importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import config

BOT_NAME = "wrc_scraper"
SPIDER_MODULES = ["wrc_scraper.spiders"]
NEWSPIDER_MODULE = "wrc_scraper.spiders"

# ── Politeness / speed ────────────────────────────────────────────────────────
CONCURRENT_REQUESTS = config.scraping.concurrent_requests
CONCURRENT_REQUESTS_PER_DOMAIN = config.scraping.concurrent_per_domain
DOWNLOAD_DELAY = config.scraping.download_delay
RANDOMIZE_DOWNLOAD_DELAY = True

# AutoThrottle dynamically adjusts delay to avoid overloading the server
AUTOTHROTTLE_ENABLED = config.scraping.autothrottle
AUTOTHROTTLE_START_DELAY = 1
AUTOTHROTTLE_MAX_DELAY = 10
AUTOTHROTTLE_TARGET_CONCURRENCY = config.scraping.autothrottle_target
AUTOTHROTTLE_DEBUG = False

# ── Retry ─────────────────────────────────────────────────────────────────────
RETRY_ENABLED = True
RETRY_TIMES = config.scraping.retry_times
RETRY_HTTP_CODES = [429, 500, 502, 503, 504, 522, 524, 408, 403]
RETRY_BACKOFF_BASE = 2  # exponential back-off

# ── Caching (disabled in production; enable during dev to save bandwidth) ─────
HTTPCACHE_ENABLED = False

# ── Headers / Identity ────────────────────────────────────────────────────────
DEFAULT_REQUEST_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IE,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
}

USER_AGENT = (
    "Mozilla/5.0 (compatible; WRC-LegalScraper/1.0; "
    "+https://github.com/your-org/wrc-pipeline)"
)

# ── Robots.txt ────────────────────────────────────────────────────────────────
# Disabled: workplacerelations.ie is a public government repository of legal
# decisions. If robots.txt were obeyed and it disallowed bots, the spider
# would silently produce 0 records with no error — a very confusing failure
# mode. Set to True in development if you want to be conservative.
ROBOTSTXT_OBEY = False

# ── Middlewares ───────────────────────────────────────────────────────────────
DOWNLOADER_MIDDLEWARES = {
    "scrapy.downloadermiddlewares.retry.RetryMiddleware": 90,
    "wrc_scraper.middlewares.rotating_ua.RotatingUserAgentMiddleware": 400,
    "scrapy.downloadermiddlewares.httpcompression.HttpCompressionMiddleware": 810,
}


SPIDER_MIDDLEWARES = {
    "wrc_scraper.middlewares.error_handler.ErrorHandlerMiddleware": 543,
}

# ── Item pipelines ────────────────────────────────────────────────────────────
ITEM_PIPELINES = {
    "wrc_scraper.pipelines.validation.ValidationPipeline": 100,
    "wrc_scraper.pipelines.storage_pipeline.StoragePipeline": 200,
}

# ── Telnet console (disable in prod) ─────────────────────────────────────────
TELNETCONSOLE_ENABLED = False

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_LEVEL = config.logging.level
LOG_FORMAT = "%(message)s"  # Our JSON formatter handles the rest

# ── Feed exports (optional CSV/JSONL for debugging) ───────────────────────────
FEEDS = {}

# ── DNS caching ───────────────────────────────────────────────────────────────
DNSCACHE_ENABLED = True
DNSCACHE_SIZE = 10000
DNS_TIMEOUT = 60

# ── Max item size guard ───────────────────────────────────────────────────────
DOWNLOAD_MAXSIZE = 50 * 1024 * 1024  # 50 MB per file
