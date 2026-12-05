"""Small JSON and numeric helpers. Importing the package never fetches data."""

import gzip
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

PERP_FIELDS = ("market", "symbol", "price", "index", "basis", "spread", "funding_rate", "open_interest",
               "volume_24h", "contract_type", "last_traded_at", "expired_at")


def number(value, default=None):
    try:
        value = float(value)
        return value if math.isfinite(value) else default
    except (ValueError, TypeError, OverflowError):
        return default


def timestamp(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(timezone.utc)


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path):
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value, *, compact=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", encoding="utf-8") as handle:
        json.dump(value, handle, indent=None if compact else 2,
                  separators=(",", ":") if compact else None, allow_nan=False)
        handle.write("\n")


def med(values):
    values = [v for v in values if v is not None]
    return median(values) if values else None


def percentile(values, fraction):
    """Linear interpolation at (n - 1) * fraction, including singleton samples."""
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    position = (len(values) - 1) * fraction
    lo = int(position)
    hi = min(lo + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (position - lo)
