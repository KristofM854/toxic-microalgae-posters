"""Small HTTP helper for the check scripts: retries, rate limiting, file cache.

Responses are cached as JSON under .cache/<namespace>/ (git-ignored) so that
re-running a check is fast and does not hammer Crossref or WoRMS. Pass
refresh=True (scripts: --refresh) to ignore the cache.

No contact details are sent: the User-Agent names only this tool.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

import requests

from common import ROOT

CACHE = ROOT / ".cache"
USER_AGENT = "toxic-microalgae-posters/0.1 (scientific reference check; python-requests)"
RETRY_STATUS = {429, 500, 502, 503, 504}
MISSING = object()  # cached "not found"

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT
_last_call: dict[str, float] = {}


def get_json(url: str, *, namespace: str, params: dict | None = None,
             headers: dict | None = None, ttl_days: float = 30, refresh: bool = False,
             min_interval: float = 1.0, retries: int = 5, timeout: float = 30) -> Any:
    """GET a JSON document. Returns MISSING for 404/204; raises on other failures."""
    key = hashlib.sha256(json.dumps([url, params, headers], sort_keys=True).encode()).hexdigest()[:24]
    path = CACHE / namespace / f"{key}.json"
    if not refresh and path.exists() and (time.time() - path.stat().st_mtime) < ttl_days * 86400:
        cached = json.loads(path.read_text(encoding="utf-8"))
        return MISSING if cached.get("missing") else cached["data"]

    for attempt in range(retries):
        wait = min_interval - (time.time() - _last_call.get(namespace, 0))
        if wait > 0:
            time.sleep(wait)
        _last_call[namespace] = time.time()
        try:
            r = _session.get(url, params=params, headers=headers, timeout=timeout)
        except requests.RequestException as exc:
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (204, 404):
            _store(path, {"missing": True})
            return MISSING
        if r.status_code in RETRY_STATUS and attempt < retries - 1:
            delay = float(r.headers.get("Retry-After") or 2 ** (attempt + 1))
            time.sleep(min(delay, 60))
            continue
        r.raise_for_status()
        data = r.json()
        _store(path, {"data": data})
        return data
    raise RuntimeError(f"giving up on {url}")


def _store(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
