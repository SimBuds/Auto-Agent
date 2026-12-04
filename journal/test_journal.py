#!/usr/bin/env python3
"""Tests for the local journal. No network, and never the real journal file.

    python3 -B journal/test_journal.py

Written from the Phase 12 scenarios in IMPLEMENT.md before journal.py. The
report figures are worked by hand in the comments, not copied from output.
"""
import contextlib
import importlib.util
import io
import os
import sqlite3
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    spec = importlib.util.spec_from_file_location("journal", os.path.join(HERE, "journal.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class JournalCase(unittest.TestCase):
    def setUp(self):
        self.j = load()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "sub", "journal.db")
        self.conn = self.j.open_db(self.path)
        self.addCleanup(self.conn.close)

    def bet(self, stake="10.00", odds="2.50", date="2026-12-01", **kw):
        return self.j.add_bet(self.conn, date=date, book="Bet365", event="A v B",
                              selection="A", odds=odds, stake=stake, **kw)

    def trade(self, **kw):
        base = dict(date="2026-12-01", account="Questrade", lane="stock", symbol="XYZ",
                    side="long", quantity="10", price="50")
        base.update(kw)
        return self.j.add_trade(self.conn, **base)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.j.main(["--db", self.path, *argv])
        return code, out.getvalue(), err.getvalue()


class TestSchema(JournalCase):
    def test_first_open_creates_the_file_and_schema(self):
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual(self.conn.execute("PRAGMA user_version").fetchone()[0], 1)
        names = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master")}
        self.assertLessEqual({"bets", "trades", "settled"}, names)

    def test_the_file_is_private_to_the_owner(self):
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_second_open_migrates_nothing_and_keeps_rows(self):
        self.bet()
        self.assertEqual(self.j.migrate(self.conn), 0)
        again = self.j.open_db(self.path)
        self.addCleanup(again.close)
        self.assertEqual(again.execute("SELECT COUNT(*) FROM bets").fetchone()[0], 1)

    def test_a_newer_file_is_refused(self):
        self.conn.execute("PRAGMA user_version = 99")
        with self.assertRaises(self.j.JournalError):
            self.j.migrate(self.conn)


class TestBets(JournalCase):
    def test_add_stores_cents_and_returns_ids_in_order(self):
        self.assertEqual(self.bet(stake="10.05"), 1)
        self.assertEqual(self.bet(), 2)
        row = self.conn.execute("SELECT stake_cents, odds, result FROM bets WHERE id=1").fetchone()
        self.assertEqual(tuple(row), (1005, 2.5, None))

    def test_bad_values_are_refused(self):
        for kw in ({"stake": "-5"}, {"stake": "0"}, {"stake": "abc"}, {"stake": "1.005"},
                   {"odds": "1"}, {"odds": "0.5"}, {"date": "12/01/2026"}, {"date": "2026-02-30"}):
            with self.subTest(kw), self.assertRaises(self.j.JournalError):
                self.bet(**kw)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM bets").fetchone()[0], 0)

    def test_the_table_itself_refuses_a_negative_stake(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO bets (placed_on, book, event, selection, odds, stake_cents)"
                              " VALUES ('2026-12-01','b','e','s',2.0,-100)")

    def test_settle_each_result(self):
        # stake 10.00 at 2.50: win pays 25.00, loss 0, push and void return 10.00
        for result, payout in (("win", 2500), ("loss", 0), ("push", 1000), ("void", 1000)):
            with self.subTest(result):
                bet_id = self.bet()
                self.j.settle_bet(self.conn, bet_id, result, date="2026-12-02")
                row = self.conn.execute("SELECT result, payout_cents, settled_on FROM bets WHERE id=?",
                                        (bet_id,)).fetchone()
                self.assertEqual(tuple(row), (result, payout, "2026-12-02"))

    def test_win_payout_rounds_to_the_cent(self):
        bet_id = self.bet(stake="3.33", odds="1.91")  # 333 * 1.91 = 636.03
        self.j.settle_bet(self.conn, bet_id, "win", date="2026-12-02")
        self.assertEqual(self.conn.execute("SELECT payout_cents FROM bets").fetchone()[0], 636)

    def test_settle_refusals(self):
        bet_id = self.bet()
        with self.assertRaises(self.j.JournalError):
            self.j.settle_bet(self.conn, 99, "win", date="2026-12-02")
        with self.assertRaises(self.j.JournalError):
            self.j.settle_bet(self.conn, bet_id, "maybe", date="2026-12-02")
        with self.assertRaises(self.j.JournalError):
            self.j.settle_bet(self.conn, bet_id, "win", date="2026-11-30")  # before it was placed
        self.j.settle_bet(self.conn, bet_id, "win", date="2026-12-02")
        with self.assertRaises(self.j.JournalError):
            self.j.settle_bet(self.conn, bet_id, "loss", date="2026-12-03")  # already settled
        self.assertEqual(self.conn.execute("SELECT result FROM bets").fetchone()[0], "win")


class TestTrades(JournalCase):
    def profit(self):
        return [r[0] for r in self.conn.execute("SELECT profit_cents FROM settled WHERE kind='trade' ORDER BY id")]

    def test_long_stock_with_fees_on_both_sides(self):
        t = self.trade(fees="4.95")
        self.j.close_trade(self.conn, t, price="55", date="2026-12-03", fees="4.95")
        self.assertEqual(self.profit(), [4010])  # (55-50)*10 = 50.00, less 9.90

    def test_option_uses_the_multiplier(self):
        t = self.trade(lane="option", symbol="XYZ 60C", quantity="1", price="2.00", multiplier="100")
        self.j.close_trade(self.conn, t, price="1.50", date="2026-12-03", fees="1.99")
        self.assertEqual(self.profit(), [-5199])  # (1.50-2.00)*1*100 = -50.00, less 1.99

    def test_short_profits_when_the_price_falls(self):
        t = self.trade(account="Kraken", lane="crypto", symbol="BTC", side="short",
                       quantity="0.5", price="100000")
        self.j.close_trade(self.conn, t, price="90000", date="2026-12-03")
        self.assertEqual(self.profit(), [500000])  # (100000-90000)*0.5

    def test_bad_values_are_refused(self):
        for kw in ({"lane": "bond"}, {"side": "sideways"}, {"quantity": "0"}, {"quantity": "-1"},
                   {"price": "0"}, {"multiplier": "0"}, {"multiplier": "1.5"}, {"fees": "-1"},
                   {"currency": "cad"}, {"currency": "DOLLARS"}):
            with self.subTest(kw), self.assertRaises(self.j.JournalError):
                self.trade(**kw)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 0)

    def test_close_refusals(self):
        t = self.trade()
        with self.assertRaises(self.j.JournalError):
            self.j.close_trade(self.conn, 99, price="55", date="2026-12-03")
        with self.assertRaises(self.j.JournalError):
            self.j.close_trade(self.conn, t, price="-1", date="2026-12-03")
        self.j.close_trade(self.conn, t, price="55", date="2026-12-03")
        with self.assertRaises(self.j.JournalError):
            self.j.close_trade(self.conn, t, price="60", date="2026-12-04")
        self.assertEqual(self.conn.execute("SELECT close_price FROM trades").fetchone()[0], 55)


class TestReport(JournalCase):
    def fill(self):
        a = self.bet(stake="10.00", odds="2.50")                     # win   +15.00
        b = self.bet(stake="20.00", odds="1.91")                     # loss  -20.00
        c = self.bet(stake="5.00", odds="3.00")                      # push    0.00
        self.bet(stake="10.00", odds="2.00")                         # open
        self.j.settle_bet(self.conn, a, "win", date="2026-12-02")
        self.j.settle_bet(self.conn, b, "loss", date="2026-12-03")
        self.j.settle_bet(self.conn, c, "push", date="2026-12-03")
        s = self.trade(fees="4.95")                                  # +40.10 CAD
        self.j.close_trade(self.conn, s, price="55", date="2026-12-03", fees="4.95")
        o = self.trade(lane="option", symbol="XYZ 60C", quantity="1", price="2.00",
                       multiplier="100", currency="USD")             # -51.99 USD
        self.j.close_trade(self.conn, o, price="1.50", date="2026-12-04", fees="1.99")
        self.trade(lane="crypto", account="Kraken", symbol="ETH", quantity="2", price="4000")  # open

    def test_empty_journal_reports_no_rows(self):
        rep = self.j.report(self.conn)
        self.assertEqual(rep, {"summary": [], "running": [], "open": {"bets": 0, "trades": 0}})

    def test_summary_matches_the_hand_worked_figures(self):
        self.fill()
        got = {(r["lane"], r["currency"]): r for r in self.j.report(self.conn)["summary"]}
        self.assertEqual(set(got), {("bet", "CAD"), ("stock", "CAD"), ("option", "USD")})
        bet = got[("bet", "CAD")]
        self.assertEqual((bet["settled"], bet["wins"], bet["staked_cents"], bet["profit_cents"]),
                         (3, 1, 3500, -500))
        # Weighted: -5.00 / 35.00 = -14.3%. The plain average of +150%, -100%
        # and 0% is +16.7%, which is the wrong answer for money.
        self.assertAlmostEqual(bet["roi_pct"], -14.2857, places=3)
        self.assertEqual(got[("stock", "CAD")]["profit_cents"], 4010)
        self.assertIsNone(got[("stock", "CAD")]["roi_pct"])
        self.assertEqual(got[("option", "USD")]["profit_cents"], -5199)

    def test_running_total_is_per_currency_in_date_order(self):
        self.fill()
        rows = [(r["settled_on"], r["currency"], r["day_cents"], r["running_cents"])
                for r in self.j.report(self.conn)["running"]]
        # CAD: 12-02 +15.00, then 12-03 -20.00 + 0.00 + 40.10 = +20.10, running 35.10
        self.assertEqual(rows, [("2026-12-02", "CAD", 1500, 1500),
                                ("2026-12-03", "CAD", 2010, 3510),
                                ("2026-12-04", "USD", -5199, -5199)])

    def test_open_counts(self):
        self.fill()
        self.assertEqual(self.j.report(self.conn)["open"], {"bets": 1, "trades": 1})


class TestCli(JournalCase):
    def test_bet_settle_report_round_trip(self):
        code, out, err = self.run_main("bet", "--date", "2026-12-01", "--book", "theScore", "--event",
                                       "A v B", "--selection", "A", "--odds", "2.5", "--stake", "10")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("bet 1", out)
        code, out, _ = self.run_main("settle", "bet", "1", "--result", "win", "--date", "2026-12-02")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main("report")
        self.assertEqual(code, 0)
        self.assertIn("15.00", out)
        self.assertIn("150.0%", out)

    def test_trade_close_round_trip(self):
        code, out, _ = self.run_main("trade", "--date", "2026-12-01", "--account", "Questrade", "--lane",
                                     "stock", "--symbol", "XYZ", "--side", "long", "--qty", "10",
                                     "--price", "50")
        self.assertEqual(code, 0)
        self.assertIn("trade 1", out)
        code, _, _ = self.run_main("settle", "trade", "1", "--price", "55", "--date", "2026-12-03")
        self.assertEqual(code, 0)
        self.assertIn("50.00", self.run_main("report")[1])

    def test_a_refusal_exits_2_with_one_line_and_no_traceback(self):
        code, out, err = self.run_main("settle", "bet", "7", "--result", "win")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no bet 7", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(err.count("\n"), 1)

    def test_empty_report_says_so(self):
        code, out, _ = self.run_main("report")
        self.assertEqual(code, 0)
        self.assertIn("Nothing settled yet", out)

    def test_db_path_comes_from_the_setting(self):
        other = os.path.join(self.tmp.name, "env.db")
        os.environ["AA_JOURNAL_DB"] = other
        self.addCleanup(os.environ.pop, "AA_JOURNAL_DB", None)
        self.assertEqual(self.j.db_path(None), other)
        self.assertEqual(self.j.db_path("/x/y.db"), "/x/y.db")
        del os.environ["AA_JOURNAL_DB"]
        self.assertEqual(self.j.db_path(None),
                         os.path.expanduser("~/.local/share/auto-agent/journal.db"))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    failed = len(result.failures) + len(result.errors)
    print(f"passed={result.testsRun - failed} failed={failed}")
    raise SystemExit(1 if failed else 0)
