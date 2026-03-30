"""
orchestration/dagster_pipeline.py
──────────────────────────────────
Dagster 1.7.x compatible pipeline for WRC scrape → transform.

Dependency between ops is expressed by scrape_op returning a bool
that transform_op receives — simpler than In(Nothing) which has
breaking behaviour changes across minor Dagster versions.
"""
from __future__ import annotations

import subprocess
import sys
import datetime

from dagster import (
    job,
    op,
    schedule,
    RunRequest,
    Field,
    String,
    Bool,
    Definitions,
)

# ── Shared config schema ──────────────────────────────────────────────────────

_SCRAPE_CONFIG_SCHEMA = {
    "start_date": Field(String, default_value="2024-01-01", description="YYYY-MM-DD"),
    "end_date":   Field(String, default_value="2024-12-31", description="YYYY-MM-DD"),
    "bodies":     Field(String, default_value="",           description="Comma-separated body names, empty = all"),
}

_TRANSFORM_CONFIG_SCHEMA = {
    "start_date": Field(String, default_value="2024-01-01", description="YYYY-MM-DD"),
    "end_date":   Field(String, default_value="2024-12-31", description="YYYY-MM-DD"),
}


# ── Ops ───────────────────────────────────────────────────────────────────────

@op(config_schema=_SCRAPE_CONFIG_SCHEMA)
def scrape_op(context) -> bool:
    """Launch the Scrapy spider as a subprocess and return True on success."""
    start_date = context.op_config["start_date"]
    end_date   = context.op_config["end_date"]
    bodies     = context.op_config["bodies"]

    cmd = [
        sys.executable, "-m", "scrapy", "crawl", "wrc",
        "-a", f"start_date={start_date}",
        "-a", f"end_date={end_date}",
    ]
    if bodies:
        cmd += ["-a", f"bodies={bodies}"]

    context.log.info(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=False, text=True)

    if result.returncode != 0:
        raise RuntimeError(f"Scrapy exited with code {result.returncode}")

    return True


@op(config_schema=_TRANSFORM_CONFIG_SCHEMA)
def transform_op(context, scrape_done: bool) -> None:
    """Run the transformation script after scraping completes."""
    start_date = context.op_config["start_date"]
    end_date   = context.op_config["end_date"]

    cmd = [
        sys.executable,
        "transformation/transform.py",
        "--start-date", start_date,
        "--end-date",   end_date,
    ]
    context.log.info(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=False, text=True)

    if result.returncode != 0:
        raise RuntimeError(f"Transform exited with code {result.returncode}")


# ── Job ───────────────────────────────────────────────────────────────────────

@job
def wrc_pipeline():
    """Full WRC pipeline: scrape → transform."""
    transform_op(scrape_op())


# ── Schedule (monthly, 1st of month at 02:00 UTC) ────────────────────────────

@schedule(
    cron_schedule="0 2 1 * *",
    job=wrc_pipeline,
    execution_timezone="UTC",
)
def monthly_wrc_schedule(context):
    """Scrape the previous month automatically on the 1st of each month."""
    execution_date = context.scheduled_execution_time.date()
    first_of_month = execution_date.replace(day=1)

    if first_of_month.month == 1:
        start = first_of_month.replace(year=first_of_month.year - 1, month=12)
    else:
        start = first_of_month.replace(month=first_of_month.month - 1)

    end = first_of_month - datetime.timedelta(days=1)

    start_str = start.strftime("%Y-%m-%d")
    end_str   = end.strftime("%Y-%m-%d")

    return RunRequest(
        run_config={
            "ops": {
                "scrape_op":    {"config": {"start_date": start_str, "end_date": end_str, "bodies": ""}},
                "transform_op": {"config": {"start_date": start_str, "end_date": end_str}},
            }
        }
    )


# ── Entry point ───────────────────────────────────────────────────────────────

defs = Definitions(
    jobs=[wrc_pipeline],
    schedules=[monthly_wrc_schedule],
)
