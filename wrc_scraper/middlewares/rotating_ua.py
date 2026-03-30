"""
wrc_scraper/middlewares/rotating_ua.py
──────────────────────────────────────
Rotates through a pool of realistic user-agent strings on every request.
This is a simple, low-overhead anti-block measure.
"""
from __future__ import annotations

import random

AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]


class RotatingUserAgentMiddleware:
    def process_request(self, request, spider):  # noqa: ANN001
        request.headers["User-Agent"] = random.choice(AGENTS)
