import json
import unittest
from pathlib import Path

from rwadesk import feed
from rwadesk.feed import MARKER, PAGE, SEEDS, SOL, TOKEN_2022, parse_swap, respond

ROOT = Path(__file__).resolve().parents[1]
W = "Wa11et1111111111111111111111111111111111111"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
XTOK = "XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W"
TOKENKEG = "TokenkegQfeZyiNwAJbNbGKPFXCWuBjqzzFQK1BD7Fc"
SCALED = {"status": "ok", "scaled_ui_amount": {"multiplier": "1.0075", "new_multiplier": "1.5",
                                               "new_multiplier_effective_timestamp": 2_000_000_000}}


def bal(idx, mint, raw, decimals, program, owner=W):
    return {"accountIndex": idx, "mint": mint, "owner": owner, "programId": program,
            "uiTokenAmount": {"amount": str(raw), "decimals": decimals}}


def tx(pre_tok, post_tok, pre_l, post_l, fee=5000, err=None, t=1_765_830_734):
    return {"blockTime": t, "transaction": {"message": {"accountKeys": [{"pubkey": W}] + [{"pubkey": f"k{i}"} for i in range(1, len(pre_l))]}},
            "meta": {"err": err, "fee": fee, "preBalances": pre_l, "postBalances": post_l,
                     "preTokenBalances": pre_tok, "postTokenBalances": post_tok}}


# USDC -> xStock buy that opens a new Token-2022 account (rent 2,074,080 lamports paid by the wallet)
BUY = tx([bal(1, USDC, 76_000_679, 6, TOKENKEG)],
         [bal(1, USDC, 69_997_673, 6, TOKENKEG), bal(2, XTOK, 8_602_310, 9, TOKEN_2022)],
         [90_000_000, 2_039_280, 0], [90_000_000 - 5000 - 2_074_080, 2_039_280, 2_074_080])


class ParseSwap(unittest.TestCase):
    def test_buy_amounts_as_the_wallet_shows_them(self):
        r = parse_swap("s", BUY, {XTOK: SCALED}, True)
        self.assertEqual(r["paid"], {"mint": USDC, "amount": 6.003006})
        self.assertEqual(r["received"]["mint"], XTOK)
        self.assertAlmostEqual(r["received"]["amount"], 0.00860231 * 1.0075, places=9)
        self.assertTrue(r["multiplier_known"] and r["tagged"])
        self.assertEqual((r["wallet"], r["block_time"]), (W, "2025-12-15T20:32:14Z"))

    def test_scheduled_multiplier_applies_after_its_time(self):
        later = dict(BUY, blockTime=2_000_000_001)
        self.assertAlmostEqual(parse_swap("s", later, {XTOK: SCALED}, True)["received"]["amount"], 0.00860231 * 1.5, places=9)

    def test_unknown_mint_controls_are_flagged_not_guessed(self):
        r = parse_swap("s", BUY, {}, True)
        self.assertFalse(r["multiplier_known"])
        self.assertAlmostEqual(r["received"]["amount"], 0.00860231, places=9)

    def test_native_sol_paid_excludes_fee_and_new_account_rent(self):
        t = tx([], [bal(1, XTOK, 1_000_000, 9, TOKEN_2022)], [1_000_000_000, 0], [1_000_000_000 - 5000 - 2_074_080 - 25_000_000, 2_074_080])
        r = parse_swap("s", t, {XTOK: {"status": "ok", "scaled_ui_amount": None}}, False)
        self.assertEqual(r["paid"], {"mint": SOL, "amount": 0.025})
        self.assertEqual(r["received"], {"mint": XTOK, "amount": 0.001})

    def test_sell_into_sol_counts_returned_rent_out(self):
        t = tx([bal(1, XTOK, 1_000_000, 9, TOKEN_2022)], [], [1_000_000_000, 2_074_080], [1_000_000_000 - 5000 + 2_074_080 + 30_000_000, 0])
        r = parse_swap("s", t, {XTOK: {"status": "ok"}}, True)
        self.assertEqual((r["paid"]["mint"], r["received"]), (XTOK, {"mint": SOL, "amount": 0.03}))

    def test_failed_or_not_a_simple_swap_is_skipped(self):
        self.assertIsNone(parse_swap("s", dict(BUY, meta=dict(BUY["meta"], err={"x": 1})), {}, True))
        self.assertIsNone(parse_swap("s", None, {}, True))
        fee_only = tx([], [], [1_000_000, 0], [995_000, 0])
        self.assertIsNone(parse_swap("s", fee_only, {}, True))
        other = "Other111111111111111111111111111111111111111"
        two_out = tx([bal(1, USDC, 10, 6, TOKENKEG), bal(2, other, 10, 6, TOKENKEG)],
                     [bal(1, USDC, 5, 6, TOKENKEG), bal(2, other, 5, 6, TOKENKEG), bal(3, XTOK, 9, 9, TOKEN_2022)],
                     [1, 1, 1, 0], [1, 1, 1, 0])
        self.assertIsNone(parse_swap("s", two_out, {}, True))

    def test_other_owners_balances_are_ignored(self):
        t = json.loads(json.dumps(BUY))
        t["meta"]["postTokenBalances"].append(bal(3, USDC, 999, 6, TOKENKEG, owner="Pool"))
        t["meta"]["preBalances"].append(5)
        t["meta"]["postBalances"].append(5)
        self.assertEqual(parse_swap("s", t, {XTOK: SCALED}, True)["paid"]["amount"], 6.003006)


def sig(i):
    return ("T" * 60 + f"{i:04d}").replace("0", "o")


class FakeRpc:
    def __init__(self, tagged, fail=False):
        self.tagged, self.fail, self.calls = tagged, fail, []

    def __call__(self, method, params):
        self.calls.append(method)
        if self.fail:
            raise OSError("down")
        if method == "getSignaturesForAddress":
            assert params[0] == MARKER
            opts = params[1]
            names = self.tagged
            if "before" in opts:
                names = names[names.index(opts["before"]) + 1:]
            return [{"signature": s, "err": None} for s in names[:opts["limit"]]]
        if method == "getTransaction":
            return BUY
        if method == "getMultipleAccounts":
            return {"value": [None for _ in params[0]]}
        raise AssertionError(method)


class Respond(unittest.TestCase):
    def test_bad_cursor_is_refused(self):
        for q in ("before=abc", "x=1", "before=" + "T" * 64 + "&a=b", "before=" + "0" * 64):
            self.assertEqual(respond(q, 0, FakeRpc([]), {})[0], 400, q)

    def test_short_tagged_list_is_followed_by_the_seeds(self):
        status, headers, body = respond("", 100, FakeRpc([sig(1), sig(2)]), {})
        self.assertEqual(status, 200)
        self.assertIn("s-maxage=30", headers["Cache-Control"])
        self.assertEqual([r["signature"] for r in body["swaps"]], [sig(1), sig(2), *SEEDS])
        self.assertEqual([r["tagged"] for r in body["swaps"]], [True, True] + [False] * len(SEEDS))
        self.assertIsNone(body["next"])
        self.assertEqual(body["marker"], MARKER)

    def test_pages_of_25_with_a_cursor(self):
        names = [sig(i) for i in range(PAGE + 3)]
        rpc = FakeRpc(names)
        _, _, first = respond("", 0, rpc, {})
        self.assertEqual(len(first["swaps"]), PAGE)
        self.assertEqual(first["next"], names[PAGE - 1])
        _, _, second = respond("before=" + first["next"], 0, rpc, {})
        self.assertEqual([r["signature"] for r in second["swaps"]], names[PAGE:] + list(SEEDS))
        self.assertIsNone(second["next"])

    def test_seed_overflow_continues_on_the_next_page(self):
        names = [sig(i) for i in range(PAGE - 2)]
        _, _, first = respond("", 0, FakeRpc(names), {})
        self.assertEqual(len(first["swaps"]), PAGE)
        self.assertEqual(first["next"], SEEDS[1])
        _, _, second = respond("before=" + SEEDS[1], 0, FakeRpc(names), {})
        self.assertEqual([r["signature"] for r in second["swaps"]], list(SEEDS[2:]))
        self.assertIsNone(second["next"])

    def test_rpc_down_on_page_one_still_lists_the_shipped_seeds(self):
        rows = {s: {"signature": s, "seed": True} for s in SEEDS}
        status, headers, body = respond("", 0, FakeRpc([], fail=True), {}, rows)
        self.assertEqual((status, body["degraded"]), (200, True))
        self.assertEqual([r["signature"] for r in body["swaps"]], list(SEEDS))
        self.assertIn("s-maxage=15", headers["Cache-Control"])

    def test_rpc_down_past_page_one_is_a_502_without_upstream_text(self):
        status, headers, body = respond("before=" + sig(7), 0, FakeRpc([], fail=True), {})
        self.assertEqual((status, body, headers["Cache-Control"]), (502, {"error": "Solana RPC unavailable"}, "no-store"))

    def test_shipped_seed_rows_need_no_rpc(self):
        rpc = FakeRpc([sig(1)])
        _, _, body = respond("", 0, rpc, {}, {s: {"signature": s, "seed": True} for s in SEEDS})
        self.assertEqual(rpc.calls.count("getTransaction"), 1)
        self.assertEqual([r.get("seed", False) for r in body["swaps"]], [False] + [True] * len(SEEDS))
        self.assertFalse(body["degraded"])

    def test_page_and_transactions_are_cached(self):
        state, rpc = {}, FakeRpc([sig(1)])
        respond("", 0, rpc, state)
        n = len(rpc.calls)
        respond("", 5, rpc, state)
        self.assertEqual(len(rpc.calls), n)
        respond("", feed.PAGE_TTL + 1, rpc, state)
        self.assertEqual(rpc.calls[n:].count("getTransaction"), 0)


class Seeds(unittest.TestCase):
    def test_seeds_are_exactly_the_graded_site_swaps_newest_first(self):
        doc = json.loads((ROOT / "docs/fills/fills.json").read_text())
        rows = doc["fills"] if isinstance(doc, dict) else doc
        self.assertEqual(list(SEEDS), [r["signature"] for r in sorted(rows, key=lambda r: r["block_time"], reverse=True)])

    def test_shipped_seed_file_is_the_seeds_parsed_cleanly(self):
        rows = json.loads((ROOT / "web/public/data/feed_seed.json").read_text())
        self.assertEqual([r["signature"] for r in rows], list(SEEDS))
        self.assertTrue(all(r["multiplier_known"] and not r["tagged"] for r in rows))

    def test_swap_card_and_api_use_the_same_marker(self):
        self.assertIn(f"'{MARKER}'", (ROOT / "web/src/lib/jupiter.ts").read_text())


if __name__ == "__main__":
    unittest.main()
