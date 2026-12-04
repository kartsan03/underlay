"""Perp index reference and hedge facts; ratios and spreads are fractions."""

import re

from .common import med, number, percentile, timestamp


def normalized(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def token_perp_symbols(rwa):
    own = normalized(rwa.get("symbol"))
    symbols = {re.sub(r"\d+$", "", normalized(t.get("symbol")))
               for t in rwa.get("solana_tokens", [])}
    return {s for s in symbols if len(s) >= 4 and s != own}


def build_reference(rwa, rows, fetched_at):
    """One eligible contract per named venue (freshest, then highest OI).

    Duplicates are disclosed, rather than counting contracts as independent venues.
    Apply the 5% filter once against the first median, then recompute the median.
    Quality uses the interquartile spread of the kept indexes, so one odd venue among
    dozens cannot mark a well-covered asset weak; max-min is still reported.
    """
    now = timestamp(fetched_at).timestamp()
    token_symbols = token_perp_symbols(rwa)
    eligible, dropped = [], []
    for row in rows:
        traded = number(row.get("last_traded_at"))
        age = now - traded if traded is not None else None
        venue = {"market": row.get("market") or "Unknown venue",
                 "symbol": row.get("symbol") or "—",
                 "index": number(row.get("index")), "price": number(row.get("price")),
                 "basis": number(row.get("basis")),
                 "funding_rate": row.get("funding_rate"),
                 "open_interest": number(row.get("open_interest")), "age_seconds": age}
        reason = None
        if row.get("contract_type") != "perpetual":
            reason = "not perpetual"
        elif row.get("expired_at"):
            reason = "expired"
        elif venue["index"] is None or venue["index"] <= 0:
            reason = "no positive index"
        elif age is None or not 0 <= age <= 7200:
            reason = "stale or invalid trade time"
        elif any(s in normalized(row.get("symbol")) for s in token_symbols):
            reason = "perp on tokenized asset"
        if reason:
            dropped.append(dict(venue, reason=reason))
        else:
            eligible.append(venue)
    chosen = {}
    for venue in sorted(eligible, key=lambda v: (v["age_seconds"], -(v["open_interest"] or 0))):
        if venue["market"] in chosen:
            dropped.append(dict(venue, reason="duplicate venue contract"))
        else:
            chosen[venue["market"]] = venue
    center = med([v["index"] for v in chosen.values()])
    kept = []
    for venue in chosen.values():
        if center and abs(venue["index"] / center - 1) > .05 + 1e-12:
            dropped.append(dict(venue, reason="index more than 5% from first median"))
        else:
            kept.append(dict(venue, reason="kept"))
    reference = med([v["index"] for v in kept])
    spread = ((max(v["index"] for v in kept) - min(v["index"] for v in kept)) / reference
              if reference else None)
    indexes = [v["index"] for v in kept]
    iqr = ((percentile(indexes, .75) - percentile(indexes, .25)) / reference if reference else None)
    quality = ("ok" if len(kept) >= 2 and iqr <= .01 + 1e-12 else
               "single venue" if len(kept) == 1 and (kept[0]["open_interest"] or 0) >= 1_000_000
               else "weak")
    return {"price": reference, "first_median": center, "venue_count": len(kept),
            "age_minutes": med([v["age_seconds"] / 60 for v in kept]),
            "venue_spread": spread, "venue_iqr": iqr, "quality": quality, "kept": kept, "dropped": dropped,
            "hedge": {"total_open_interest_usd": sum(v["open_interest"] or 0 for v in kept),
                      "open_interest_complete": all(v["open_interest"] is not None for v in kept),
                      "median_basis": med([v["basis"] for v in kept]),
                      "funding": [{"market": v["market"], "symbol": v["symbol"],
                                   "funding_rate": v["funding_rate"]} for v in kept]}}
