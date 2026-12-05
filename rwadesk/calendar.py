"""Regular US stock/ETF session; gold has no US-equity session label."""

from datetime import time
from zoneinfo import ZoneInfo

from .common import timestamp

# Coordinator-supplied calendar covers 2026-11 through 2027-01 ONLY.
SESSION_CALENDAR = {
    "start": "2026-11-01", "end": "2027-01-31",
    "holidays": {"2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18"},
    "early_closes": {"2026-11-27", "2026-12-24"},
}


def session_at(fetched_at, asset_type="stock"):
    if asset_type in ("commodity", "gold"):
        return {"state": "n/a", "reason": "gold", "label": "n/a"}
    local = timestamp(fetched_at).astimezone(ZoneInfo("America/New_York"))
    day, clock = local.date().isoformat(), local.time()
    if not SESSION_CALENDAR["start"] <= day <= SESSION_CALENDAR["end"]:
        return {"state": "unknown", "reason": "outside calendar coverage",
                "label": "US regular session unknown (outside calendar coverage)"}
    reason = ""
    if local.weekday() >= 5:
        reason = "weekend"
    elif day in SESSION_CALENDAR["holidays"]:
        reason = "holiday"
    elif day in SESSION_CALENDAR["early_closes"] and clock >= time(13):
        reason = "early close"
    elif clock < time(9, 30) or clock >= time(16):
        reason = "overnight"
    state = "closed" if reason else "open"
    return {"state": state, "reason": reason,
            "label": f"US regular session {state}" + (f" ({reason})" if reason else "")}


def market_session(fetched_at, asset_type='stock'):
    """Gold trading hours, or the supplied equity calendar; no holiday claim for gold."""
    if asset_type not in ('commodity', 'gold'):
        return session_at(fetched_at, asset_type)
    local = timestamp(fetched_at).astimezone(ZoneInfo('America/New_York'))
    weekday, clock = local.weekday(), local.time()
    closed = (weekday == 5 or weekday == 4 and clock >= time(17)
              or weekday == 6 and clock < time(18) or time(17) <= clock < time(18))
    return {'state': 'closed' if closed else 'open', 'reason': 'gold trading hours',
            'label': 'Gold market ' + ('closed' if closed else 'open')}
