"""Bounded live perp reference; transport and mutable state are supplied by the caller."""

from datetime import timedelta
from threading import Lock
from urllib.parse import parse_qsl

from .common import PERP_FIELDS, timestamp
from .reference import build_reference

LIVE_CALLS_PER_MIN = 30
_LOCK = Lock()


def response(status, body):
    return status, {"Content-Type": "application/json", "Cache-Control": (
        "public, max-age=0, s-maxage=60, stale-while-revalidate=120" if status == 200 else "no-store")}, body


def _cached(state, rwa_id, now, lifetime, stale=False):
    payload = state.get("cache", {}).get(rwa_id)
    if payload and 0 <= now - timestamp(payload["fetched_at"]).timestamp() < lifetime:
        return response(200, dict(payload, stale=stale))
    return None


def respond(query_string, now, fetch, state, assets):
    """One allowlisted asset, a 60s cache and at most 30 attempts per rolling minute.

    Reserve attempts under the lock, then release it before the network call so
    other requests can serve cached data without waiting for an upstream timeout.
    Failed attempts also consume budget. No upstream text escapes this boundary.
    """
    try:
        params = parse_qsl(query_string, keep_blank_values=True, strict_parsing=True,
                           max_num_fields=1)
    except ValueError:
        params = []
    if len(params) != 1 or params[0][0] != "rwa" or params[0][1] not in assets:
        return response(400, {"error": "unknown asset"})
    rwa_id = params[0][1]
    fetched = timestamp(now)
    epoch = fetched.timestamp()
    with _LOCK:
        cached = _cached(state, rwa_id, epoch, 60)
        if cached:
            return cached
        calls = state["calls"] = [t for t in state.get("calls", []) if epoch - t < 60]
        if len(calls) >= LIVE_CALLS_PER_MIN:
            return _cached(state, rwa_id, epoch, 600, stale=True) or response(503, {"error": "busy"})
        calls.append(epoch)
    try:
        status, rows = fetch("/derivatives", rwa_ids=rwa_id, per_page=250, page=1)
        if status != 200 or not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise ValueError("invalid upstream data")
        rows = [{k: row.get(k) for k in PERP_FIELDS} for row in rows]
        fetched_at = fetched.isoformat().replace("+00:00", "Z")
        ref = build_reference(assets[rwa_id], rows, fetched_at)
        index_time = (fetched - timedelta(minutes=ref["age_minutes"])
                      if ref["age_minutes"] is not None else None)
        payload = {"rwa_id": rwa_id, "price": ref["price"], "venue_count": ref["venue_count"],
                   "quality": ref["quality"], "age_minutes": ref["age_minutes"],
                   "index_time": index_time.isoformat().replace("+00:00", "Z") if index_time else None,
                   "fetched_at": fetched_at, "stale": False}
    except Exception:
        with _LOCK:
            return _cached(state, rwa_id, epoch, 600, stale=True) or response(502, {"error": "upstream"})
    with _LOCK:
        existing = state.setdefault("cache", {}).get(rwa_id)
        if not existing or timestamp(existing["fetched_at"]) <= fetched:
            state["cache"][rwa_id] = payload
    return response(200, payload)
