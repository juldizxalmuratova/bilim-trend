"""Minimal Open Library client that preserves evidence for EVERY request attempt.

For each attempt we save, in a per-run directory (never overwritten):
  NNN_<label>.body       original response body bytes (also for HTTP errors)
  NNN_<label>.meta.json  request URL, UTC timestamp, HTTP status, elapsed, errors
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_URL = "https://openlibrary.org"
SEARCH_URL = f"{BASE_URL}/search.json"
MIN_DELAY_SECONDS = 1.0  # polite spacing between requests


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def build_user_agent() -> str:
    contact = os.environ.get("OPENLIBRARY_CONTACT_EMAIL", "").strip()
    if not contact:
        raise RuntimeError("Set OPENLIBRARY_CONTACT_EMAIL (see .env.example): "
                           "Open Library asks clients to identify themselves.")
    return f"BilimTrend/0.1 (UDEA UDE5014CM student project; contact: {contact})"


class RunRecorder:
    def __init__(self, base_dir: Path):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.run_dir = Path(base_dir) / stamp
        self.run_dir.mkdir(parents=True, exist_ok=False)  # unique; never overwrite
        self.session = requests.Session()
        self.session.headers["User-Agent"] = build_user_agent()
        self.counter = 0
        self._last = 0.0

    def get(self, label: str, params: dict, url: str = SEARCH_URL) -> dict:
        """One GET. Never raises for network/HTTP/JSON problems; records them."""
        self.counter += 1
        stem = f"{self.counter:03d}_{label}"
        wait = MIN_DELAY_SECONDS - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)

        prepared = requests.Request("GET", url, params=params).prepare()
        meta = {"label": label, "request_url": prepared.url,
                "utc_timestamp": utc_now_iso(), "http_status": None,
                "elapsed_s": None, "error": None, "json_ok": False}
        parsed, body = None, b""
        start = time.monotonic()
        try:
            resp = self.session.send(prepared, timeout=30)
            body = resp.content
            meta["http_status"] = resp.status_code
        except requests.RequestException as exc:
            meta["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            self._last = time.monotonic()
            meta["elapsed_s"] = round(self._last - start, 3)

        if body:
            try:
                parsed = json.loads(body)
                meta["json_ok"] = True
            except ValueError as exc:
                meta["error"] = (meta["error"] or "") + f" JSONDecodeError: {exc}"
        (self.run_dir / f"{stem}.body").write_bytes(body)
        (self.run_dir / f"{stem}.meta.json").write_text(json.dumps(meta, indent=2))
        return {"meta": meta, "parsed": parsed,
                "ok": meta["http_status"] == 200 and meta["json_ok"]}
