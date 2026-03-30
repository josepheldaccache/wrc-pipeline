"""
config/settings.py
──────────────────
Loads all configuration from environment variables (with sensible defaults).
No hardcoded connection strings or secrets anywhere else in the codebase.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _env_int(key: str, default: int) -> int:
    return int(os.environ.get(key, default))


def _env_bool(key: str, default: bool = False) -> bool:
    val = os.environ.get(key, str(default)).lower()
    return val in ("1", "true", "yes")


# ── MongoDB ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MongoConfig:
    host: str = field(default_factory=lambda: _env("MONGO_HOST", "localhost"))
    port: int = field(default_factory=lambda: _env_int("MONGO_PORT", 27017))
    user: str = field(default_factory=lambda: _env("MONGO_USER", "admin"))
    password: str = field(default_factory=lambda: _env("MONGO_PASSWORD", "adminpass"))
    db: str = field(default_factory=lambda: _env("MONGO_DB", "wrc_db"))
    landing_collection: str = field(
        default_factory=lambda: _env("MONGO_LANDING_COLLECTION", "landing_zone")
    )
    transformed_collection: str = field(
        default_factory=lambda: _env("MONGO_TRANSFORMED_COLLECTION", "transformed_zone")
    )

    @property
    def uri(self) -> str:
        return f"mongodb://{self.user}:{self.password}@{self.host}:{self.port}/{self.db}?authSource=admin"


# ── MinIO ─────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MinioConfig:
    endpoint: str = field(default_factory=lambda: _env("MINIO_ENDPOINT", "localhost:9000"))
    access_key: str = field(default_factory=lambda: _env("MINIO_ROOT_USER", "minioadmin"))
    secret_key: str = field(default_factory=lambda: _env("MINIO_ROOT_PASSWORD", "minioadmin"))
    secure: bool = field(default_factory=lambda: _env_bool("MINIO_SECURE", False))
    landing_bucket: str = field(
        default_factory=lambda: _env("MINIO_LANDING_BUCKET", "wrc-landing-zone")
    )
    transformed_bucket: str = field(
        default_factory=lambda: _env("MINIO_TRANSFORMED_BUCKET", "wrc-transformed-zone")
    )


# ── Scraping ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ScrapingConfig:
    base_url: str = field(
        default_factory=lambda: _env(
            "WRC_BASE_URL",
            "https://www.workplacerelations.ie/en/search/?decisions=1&from={start}&to={end}&body={body}&page={page}",
        )
    )
    detail_base: str = field(
        default_factory=lambda: _env("WRC_DETAIL_BASE", "https://www.workplacerelations.ie")
    )
    concurrent_requests: int = field(
        default_factory=lambda: _env_int("SCRAPY_CONCURRENT_REQUESTS", 8)
    )
    concurrent_per_domain: int = field(
        default_factory=lambda: _env_int("SCRAPY_CONCURRENT_REQUESTS_PER_DOMAIN", 4)
    )
    download_delay: float = field(
        default_factory=lambda: float(_env("SCRAPY_DOWNLOAD_DELAY", "0.5"))
    )
    autothrottle: bool = field(
        default_factory=lambda: _env_bool("SCRAPY_AUTOTHROTTLE_ENABLED", True)
    )
    autothrottle_target: float = field(
        default_factory=lambda: float(_env("SCRAPY_AUTOTHROTTLE_TARGET_CONCURRENCY", "3.0"))
    )
    retry_times: int = field(default_factory=lambda: _env_int("SCRAPY_RETRY_TIMES", 3))
    partition_size_days: int = field(
        default_factory=lambda: _env_int("PARTITION_SIZE_DAYS", 30)
    )

    # ── WRC body → numeric ID mapping ────────────────────────────────────────
    # These IDs are Drupal taxonomy term IDs from the WRC website.
    # To find them: open the WRC search page in your browser, inspect the
    # filter sidebar checkboxes and read the `value` attribute on each input.
    # Override any of these via environment variables.
    body_id_wrc: str = field(
        default_factory=lambda: _env("BODY_ID_WRC", "15376")
    )
    body_id_labour_court: str = field(
        default_factory=lambda: _env("BODY_ID_LABOUR_COURT", "15377")
    )
    body_id_eat: str = field(
        default_factory=lambda: _env("BODY_ID_EAT", "15378")   # Employment Appeals Tribunal
    )
    body_id_equality: str = field(
        default_factory=lambda: _env("BODY_ID_EQUALITY", "15379")  # Equality Tribunal
    )


# ── Logging ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class LogConfig:
    level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))
    log_dir: str = field(default_factory=lambda: _env("LOG_DIR", "logs"))


# ── Aggregate ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class AppConfig:
    mongo: MongoConfig = field(default_factory=MongoConfig)
    minio: MinioConfig = field(default_factory=MinioConfig)
    scraping: ScrapingConfig = field(default_factory=ScrapingConfig)
    logging: LogConfig = field(default_factory=LogConfig)


# Singleton – import this anywhere
config = AppConfig()
