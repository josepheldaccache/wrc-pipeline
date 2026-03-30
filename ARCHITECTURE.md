# Architecture Write-up

## Date Partition Size
Monthly windows (30 days) were chosen because the WRC listing returns up to 20 results per page and a month of data across all four bodies stays well below 500 results per partition — keeping each HTTP session short, reducing memory pressure, and making retries cheap. Smaller windows (e.g. weekly) would increase request overhead; larger ones risk timeouts on dense date ranges.

## Retries and Rate Limiting
Scrapy's built-in `RetryMiddleware` handles transient HTTP errors (429, 5xx, 408) with exponential back-off (`RETRY_BACKOFF_BASE=2`, up to 3 attempts). AutoThrottle dynamically adjusts the delay between requests to keep latency below a target concurrency of 3 simultaneous connections, preventing the server from returning 429s in the first place. A `RotatingUserAgentMiddleware` cycles through realistic browser UA strings to avoid fingerprint-based blocking.

## Deduplication Strategy
Two layers:
1. **MongoDB** — upsert on the `identifier` field (unique index). Re-running the same date range updates existing records rather than inserting duplicates.
2. **MinIO** — before uploading, we compare the incoming `file_hash` (SHA-256) against the hash stored in MongoDB. If they match, the upload is skipped entirely. This means unchanged files are never re-downloaded, saving bandwidth and storage costs.

## Scaling to 50+ Sources
- **Spider factory pattern**: Extract a `BaseWRCSpider` with shared pagination and storage logic. Each new source becomes a thin subclass that overrides `_search_url`, CSS selectors, and body names — no pipeline changes needed.
- **Orchestration**: Move from single-job Dagster to a `DynamicPartitionsDefinition` so each (source × date partition) becomes an independent asset, enabling true parallel execution across sources.
- **Storage**: Switch MinIO buckets to a cloud provider (S3, GCS) partitioned by `source/year/month/identifier.ext` for cost-effective querying. Add a columnar metadata store (e.g. DuckDB over Parquet) for analytical queries across 50+ sources without full MongoDB scans.
- **Rate limiting**: Add per-domain concurrency caps and a shared Redis-backed rate-limiter so spiders running in parallel don't collectively exceed any single site's threshold.
