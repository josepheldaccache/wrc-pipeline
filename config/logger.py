"""
config/logger.py
────────────────
Structured JSON logging for the entire pipeline.

Two handlers:
  - stdout: ALL logs from all modules (spider + transformer + storage)
  - file:   ONLY spider logs (wrc_scraper.*) — one clean run_summary per run
            Transformation logs appear in Docker terminal but not in the file.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import config


class JsonFormatter(logging.Formatter):
    """Emit every log record as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        payload: dict[str, Any] = {
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, val in record.__dict__.items():
            if key not in (
                "args", "created", "exc_info", "exc_text", "filename",
                "funcName", "levelname", "levelno", "lineno", "message",
                "module", "msecs", "msg", "name", "pathname", "process",
                "processName", "relativeCreated", "stack_info", "taskName",
                "thread", "threadName",
            ):
                payload[key] = val

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str, ensure_ascii=False)


class RunSummaryOnlyFilter(logging.Filter):
    """
    Only allow the run_summary log record to be written to the log file.
    Everything else still appears in Docker terminal via stdout.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        return record.getMessage() == "run_summary"


def get_logger(name: str) -> logging.Logger:
    """
    Return a logger that:
      - writes ALL logs to stdout (Docker terminal)
      - writes ONLY spider logs to the .jsonl log file
    """
    log_dir = Path(config.logging.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)

    if logger.handlers:
        return logger

    level = getattr(logging, config.logging.level.upper(), logging.INFO)
    logger.setLevel(level)

    formatter = JsonFormatter()

    # ── stdout handler — everything ───────────────────────────────────────────
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(formatter)
    logger.addHandler(sh)

    # ── file handler — spider only ────────────────────────────────────────────
    date_str = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    fh = logging.FileHandler(log_dir / f"wrc_pipeline_{date_str}.jsonl")
    fh.setFormatter(formatter)
    fh.addFilter(RunSummaryOnlyFilter())   # ← only spider logs go to file
    logger.addHandler(fh)

    logger.propagate = False
    return logger
