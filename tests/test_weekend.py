import unittest

from rwadesk import weekend

FRI, MON = "2026-12-04", "2026-12-07"


def sample(at, refs, toks):
    """refs: {rwa_id: (price, quality, asset_type)}; toks: [(mint, rwa_id, exec_gap, last_price, multiplier)]."""
    return {"fetched_at": at,
            "rwas": [{"id": k, "name": k.title(), "asset_type": v[2], "reference": {"price": v[0], "quality": v[1]}}
                     for k, v in refs.items()],
            "tokens": [{"mint": m, "symbol": m.lower(), "issuer": "Issuer", "rwa_id": r, "asset_type": refs[r][2],
                        "comparable": True, "exec_mid_gap_pct": g, "reference_price": refs[r][0],
                        "per_share_price": last, "share_multiplier": mult} for m, r, g, last, mult in toks]}


def weekend_samples(open_price=100., pre_index=99., pre_token_gap=0., fri=98., n=3, extra_tokens=None,
                    pre_quality="ok", multiplier_monday=1.):
    out = []
    for i in range(n):
        out.append(sample(f"{FRI}T20:3{i}:30Z", {"acme": (fri, "ok", "stock"), "gold": (2000, "ok", "gold")},
                          [("ACM", "acme", 0., fri, 1.), ("GLD", "gold", 0., 2000, 1.)]))
        toks = [("ACM", "acme", pre_token_gap, pre_index * (1 + pre_token_gap), multiplier_monday)] + (extra_tokens or [])
        out.append(sample(f"{MON}T14:0{i}:30Z", {"acme": (pre_index, pre_quality, "stock"), "gold": (2000, "ok", "gold")},
                          toks + [("GLD", "gold", 0., 2000, 1.)]))
        out.append(sample(f"{MON}T14:5{i}:30Z", {"acme": (open_price, "ok", "stock"), "gold": (2000, "ok", "gold")},
                          [("ACM", "acme", .002, open_price, multiplier_monday), ("GLD", "gold", 0., 2000, 1.)]))
    out.append(sample(f"{MON}T13:00:00Z", {"acme": (50., "ok", "stock")}, []))  # outside every window: ignored
    return out


class WeekendTests(unittest.TestCase):
    def test_token_further_than_index_counts_and_dollars(self):
        # Pre-open index 99 (1% off the 100 open); token executable price 99 x 1.03 = 101.97 (1.97% off).
        r = weekend.compute(weekend_samples(pre_token_gap=.03), FRI, MON)
        h = r["headline"]
        self.assertEqual(r["samples"]["pre_open"], 3)
        self.assertEqual(h["M"], 1)  # gold excluded
        self.assertAlmostEqual(h["e_tok"]["median"], .0197, places=9)
        self.assertAlmostEqual(h["e_idx_tokens"]["median"], .01, places=9)
        self.assertEqual(h["N_over_1pct"], 1)
        self.assertEqual(h["K_token_closer"], 0)
        self.assertAlmostEqual(h["usd_off_on_10k_median"], 197., places=6)
        self.assertEqual(h["verdict"], "index closer")
        self.assertAlmostEqual(h["weekend_move_abs"]["median"], 100 / 98 - 1, places=9)
        self.assertAlmostEqual(r["rows"][0]["e_adj"], abs(101.97 / (100 * 1.002) - 1), places=9)

    def test_token_closer_and_no_difference_band(self):
        h = weekend.compute(weekend_samples(pre_index=97., pre_token_gap=.03), FRI, MON)["headline"]
        self.assertEqual(h["verdict"], "token closer")  # token 99.91 vs index 97
        self.assertEqual(h["K_token_closer"], 1)
        h = weekend.compute(weekend_samples(pre_index=99., pre_token_gap=98.95 / 99 - 1), FRI, MON)["headline"]
        self.assertEqual(h["verdict"], "no difference")  # 1.05% vs 1.00%: within 0.1 pp

    def test_reference_quality_and_sample_count_rules(self):
        r = weekend.compute(weekend_samples(pre_quality="weak"), FRI, MON)
        self.assertEqual(r["headline"]["M"], 0)
        self.assertIn("pre_open", r["excluded"][0]["reason"])
        r = weekend.compute(weekend_samples(n=2), FRI, MON)
        self.assertEqual(r["headline"]["M"], 0)

    def test_missing_quotes_and_multiplier_change_exclude_the_token(self):
        r = weekend.compute(weekend_samples(extra_tokens=[("ACB", "acme", None, 99., 1.)]), FRI, MON)
        self.assertEqual([e["reason"] for e in r["excluded"] if e.get("mint") == "ACB"],
                         ["both $1k quotes in fewer than 3 pre-open samples"])
        r = weekend.compute(weekend_samples(multiplier_monday=1.01), FRI, MON)
        self.assertEqual(r["excluded"][0]["reason"], "multiplier changed")

    def test_rows_carry_ratios_not_prices(self):
        row = weekend.compute(weekend_samples(pre_token_gap=.03), FRI, MON)["rows"][0]
        self.assertFalse({"p_tok", "p_open", "price", "reference_price", "price_usd"} & set(row))

    def test_windows_match_the_preregistration(self):
        self.assertEqual(weekend.windows(FRI, MON), {
            "fri_close": ("2026-12-04T20:30:00Z", "2026-12-04T20:55:59Z"),
            "pre_open": ("2026-12-07T14:00:00Z", "2026-12-07T14:25:59Z"),
            "open": ("2026-12-07T14:50:00Z", "2026-12-07T15:20:59Z"),
            "robust": ("2026-12-07T15:21:00Z", "2026-12-07T15:35:59Z")})


if __name__ == "__main__":
    unittest.main()
