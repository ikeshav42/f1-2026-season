"""One function for every API call: throttle, retry on errors, cache responses on disk."""
import hashlib
import json
import time
from pathlib import Path

import requests

CACHE = Path(__file__).resolve().parent.parent / "data" / "raw_cache"
CACHE.mkdir(parents=True, exist_ok=True)

# minimum seconds between two real (uncached) requests to each host
MIN_GAP = {"api.openf1.org": 2.2, "api.jolpi.ca": 1.5}
_last_call = {}


def get_json(url, params=None):
    params = params or {}
    # cache file name = hash of url + params
    key = hashlib.md5((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    path = CACHE / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text())

    host = url.split("/")[2]
    for attempt in range(6):
        # wait out the minimum gap for this host
        wait = MIN_GAP.get(host, 1) - (time.time() - _last_call.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _last_call[host] = time.time()

        r = requests.get(url, params=params, timeout=60)
        if r.status_code == 404:
            # OpenF1 returns 404 for a query with no rows
            path.write_text("[]")
            return []
        if r.status_code == 200:
            data = r.json()
            path.write_text(json.dumps(data))
            return data
        # rate limit or server error: back off and retry
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(5 * 2 ** attempt)
            continue
        r.raise_for_status()
    raise RuntimeError(f"gave up on {url} {params}")
