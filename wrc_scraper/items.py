"""
wrc_scraper/items.py
────────────────────
Scrapy Item definitions.
Using dataclass-style Items (scrapy.Item) keeps field names explicit and
makes validation in pipelines straightforward.
"""
import scrapy


class WRCRecordItem(scrapy.Item):
    # ── Core metadata ─────────────────────────────────────────────────────────
    identifier = scrapy.Field()        # e.g. "ADJ-00054658"
    title = scrapy.Field()             # full case title
    description = scrapy.Field()       # short description / parties
    body = scrapy.Field()              # tribunal body name
    published_date = scrapy.Field()    # ISO date string
    partition_date = scrapy.Field()    # YYYY-MM-DD of the partition start

    # ── Links ─────────────────────────────────────────────────────────────────
    source_url = scrapy.Field()        # URL of the detail/view page
    doc_url = scrapy.Field()           # direct link to PDF/DOC (if any)

    # ── Storage ───────────────────────────────────────────────────────────────
    file_path = scrapy.Field()         # MinIO object path after upload
    file_hash = scrapy.Field()         # SHA-256 of the stored file
    file_type = scrapy.Field()         # "pdf" | "docx" | "html"

    # ── Audit ─────────────────────────────────────────────────────────────────
    scraped_at = scrapy.Field()        # UTC ISO timestamp of scrape
    run_id = scrapy.Field()            # UUID of the pipeline run

    # ── Internal transport (stripped by StoragePipeline before DB write) ──────
    # Must be declared here or Scrapy raises KeyError when the spider sets it.
    _raw_content = scrapy.Field()      # raw bytes of the downloaded file
