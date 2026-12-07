#!/usr/bin/env python3
"""Tests for the aa_records plugin's bets_summary and bet_add tools. No Hermes, no network.

    python3 hermes-plugin/test_aa_records.py

Written from the Phase 18 scenarios in IMPLEMENT.md before the plugin. The
rules (Casey, 2026-12-07): odds are American, money is exact to the cent,
rounded half up, a filled profit cell is what the book paid and wins over the
odds, and a row the code cannot read is listed and never guessed. Tool
handlers are called as handler(args, **kwargs) and return a string
(tools/registry.py at v0.23.6). The bet_add tests are written from the
Phase 20 scenarios: every field is checked, one row is added, and nothing
else in the file changes.
"""
import datetime
import importlib.util
import json
import os
import tempfile
import unittest
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
HEADER = "date,book,sport,event,market,pick,odds,stake,result,profit,notes"


def load_plugin():
    spec = importlib.util.spec_from_file_location("aa_records", os.path.join(HERE, "aa_records", "__init__.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeCtx:
    def __init__(self):
        self.tools = {}
        self.hooks = {}

    def register_tool(self, name, toolset, schema, handler, **kw):
        self.tools[name] = {"toolset": toolset, "schema": schema, "handler": handler, **kw}

    def register_hook(self, name, callback, **kw):
        self.hooks.setdefault(name, []).append(callback)


def bet(date="2026-12-01", book="Bet365", sport="NHL", event="MTL at TOR", market="moneyline",
        pick="TOR", odds="+150", stake="20", result="win", profit="", notes=""):
    return ",".join((date, book, sport, event, market, pick, odds, stake, result, profit, notes))


def new(**changes):
    """bet_add arguments for one open bet."""
    args = {"date": "2026-12-05", "book": "Bet365", "sport": "NHL", "event": "MTL at TOR", "market": "moneyline",
            "pick": "TOR", "odds": "+150", "stake": "20"}
    args.update(changes)
    return {k: v for k, v in args.items() if v is not None}


TODAY = datetime.date(2026, 11, 30)  # never the day the tests run


class Base(unittest.TestCase):
    def setUp(self):
        self.p = load_plugin()
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("AA_RECORDS_DIR")
        os.environ["AA_RECORDS_DIR"] = self.tmp.name
        self.path = os.path.join(self.tmp.name, "sports-betting", "bets.csv")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("AA_RECORDS_DIR", None)
        else:
            os.environ["AA_RECORDS_DIR"] = self.old
        self.tmp.cleanup()

    def write(self, *rows, header=HEADER, newline_at_end=True):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        text = "\n".join((header,) + rows) + ("\n" if newline_at_end else "")
        with open(self.path, "w", newline="") as f:
            f.write(text)

    def call(self, **args):
        out = self.p.run(args)
        self.assertIsInstance(out, str)
        return json.loads(out)

    def reply(self, **args):
        data = self.call(**args)
        self.assertTrue(data["success"], data)
        return data["reply"]

    def summary(self, group_by=None):
        rows, skipped = self.p.read_bets(self.path)
        return self.p.summarize(rows, skipped, group_by)

    def add(self, **changes):
        out = self.p.add(new(**changes), today=TODAY)
        self.assertIsInstance(out, str)
        return json.loads(out)

    def added(self, **changes):
        data = self.add(**changes)
        self.assertTrue(data["success"], data)
        return data["reply"]

    def refused(self, **changes):
        """The reason, after checking that nothing was written."""
        before = self.raw()
        data = self.add(**changes)
        self.assertFalse(data["success"], data)
        self.assertNotIn("reply", data)
        self.assertEqual(self.raw(), before)
        return data["error"]

    def raw(self):
        try:
            with open(self.path, "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def lines(self):
        return self.raw().decode().split("\n")


class TestRegister(Base):
    def test_two_tools_in_their_own_toolset_on_telegram(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.assertEqual(list(ctx.tools), ["bets_summary", "bet_add"])
        for name, tool in ctx.tools.items():
            self.assertEqual(tool["toolset"], "aa_records")
            self.assertEqual(tool["schema"]["name"], name)
            self.assertEqual(list(tool["default_platforms"]), ["telegram"])
        self.assertEqual(ctx.tools["bets_summary"]["schema"]["parameters"]["properties"]["group_by"]["enum"],
                         ["sport", "book", "market", "month"])
        add = ctx.tools["bet_add"]["schema"]["parameters"]
        self.assertEqual(sorted(add["required"]), ["book", "event", "market", "odds", "pick", "sport", "stake"])
        self.assertEqual(sorted(add["properties"]),
                         ["book", "date", "event", "market", "notes", "odds", "pick", "profit", "result", "sport",
                          "stake"])
        self.assertEqual(ctx.hooks, {})

    def test_add_handler_takes_args_and_any_context_and_returns_a_string(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        out = ctx.tools["bet_add"]["handler"](new(), task_id="t", session_id="s")
        self.assertTrue(json.loads(out)["success"], out)

    def test_handler_takes_args_and_any_context_and_returns_a_string(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.write(bet())
        out = ctx.tools["bets_summary"]["handler"]({}, task_id="t", session_id="s")
        self.assertTrue(json.loads(out)["success"])


class TestProfit(Base):
    def test_plus_odds_win(self):
        self.assertEqual(self.p.odds_profit(150, Decimal("20")), Decimal("30.00"))

    def test_minus_odds_win(self):
        self.assertEqual(self.p.odds_profit(-110, Decimal("20")), Decimal("18.18"))

    def test_even_money(self):
        self.assertEqual(self.p.odds_profit(100, Decimal("12.50")), Decimal("12.50"))
        self.assertEqual(self.p.odds_profit(-100, Decimal("12.50")), Decimal("12.50"))

    def test_half_cent_rounds_up(self):
        # 0.01 at +250 is 0.025: half up gives 0.03, banker's rounding would give 0.02.
        self.assertEqual(self.p.odds_profit(250, Decimal("0.01")), Decimal("0.03"))

    def test_settle_each_result(self):
        cases = {"win": Decimal("30.00"), "loss": Decimal("-20.00"), "push": Decimal("0.00"),
                 "void": Decimal("0.00")}
        for result, want in cases.items():
            s = self.p.settle(dict(zip(HEADER.split(","), bet(result=result).split(","))))
            self.assertEqual((s["result"], s["profit"], s["calculated"]), (result, want, True), result)

    def test_result_is_read_without_case_or_spaces(self):
        s = self.p.settle(dict(zip(HEADER.split(","), bet(result=" Win ").split(","))))
        self.assertEqual(s["result"], "win")


class TestTotals(Base):
    def test_mixed_file(self):
        self.write(bet(odds="+150", stake="20", result="win"),            # line 2: +30.00
                   bet(odds="-110", stake="22", result="win"),            # line 3: +20.00
                   bet(odds="-120", stake="10", result="loss"),           # line 4: -10.00
                   bet(odds="+100", stake="15", result="push"),           # line 5: 0
                   bet(odds="+200", stake="5", result="void"),            # line 6: 0, not risked
                   bet(odds="+130", stake="25", result=""))               # line 7: open
        s = self.summary()
        t = s["total"]
        self.assertEqual((t["wins"], t["losses"], t["pushes"], t["voids"]), (2, 1, 1, 1))
        self.assertEqual(t["stake"], Decimal("67.00"))      # win, loss and push stakes, not the void
        self.assertEqual(t["profit"], Decimal("40.00"))
        self.assertEqual(t["open"], 1)
        self.assertEqual(t["open_stake"], Decimal("25.00"))
        self.assertEqual(s["used"], [2, 3, 4, 5, 6, 7])
        self.assertEqual(s["skipped"], [])
        r = self.reply()
        self.assertIn("2-1-1", r)
        self.assertIn("1 void", r)
        self.assertIn("67.00", r)
        self.assertIn("+40.00", r)
        self.assertIn("+59.70%", r)                          # 40 / 67 = 59.701...
        self.assertIn("1 open bet, 25.00 staked", r)

    def test_return_is_rounded_half_up_to_hundredths(self):
        self.write(bet(odds="+100", stake="8", result="win"), bet(odds="+100", stake="8", result="loss"),
                   bet(odds="+100", stake="8", result="win"), bet(odds="+150", stake="0.01", result="win"))
        # profit 8 - 8 + 8 + 0.02 (0.015 half up) = 8.02 on 24.01 staked = 33.4027...%
        self.assertIn("+33.40%", self.reply())

    def test_stored_profit_equal_is_used_and_not_flagged(self):
        self.write(bet(odds="+150", stake="20", result="win", profit="30.00"))
        s = self.summary()
        self.assertEqual(s["total"]["profit"], Decimal("30.00"))
        self.assertEqual(s["differs"], [])
        self.assertEqual(s["calculated"], [])

    def test_stored_profit_different_wins_and_is_listed(self):
        self.write(bet(odds="+150", stake="20", result="win", profit="34.50"))   # a boost
        s = self.summary()
        self.assertEqual(s["total"]["profit"], Decimal("34.50"))
        self.assertEqual(s["differs"], [(2, Decimal("34.50"), Decimal("30.00"))])
        r = self.reply()
        self.assertIn("line 2", r)
        self.assertIn("+34.50", r)
        self.assertIn("+30.00", r)

    def test_empty_profit_uses_the_calculation_and_says_so(self):
        self.write(bet(result="win", profit=""), bet(result="loss", profit="-20"))
        s = self.summary()
        self.assertEqual(s["calculated"], [2])
        self.assertIn("calculated from the odds: line 2", self.reply())

    def test_open_bet_with_a_profit_is_left_out(self):
        self.write(bet(result="", profit="30"))
        s = self.summary()
        self.assertEqual(s["used"], [])
        self.assertEqual(s["skipped"][0][0], 2)
        self.assertIn("no result", s["skipped"][0][1])

    def test_no_trailing_newline(self):
        self.write(bet(), bet(result="loss"), newline_at_end=False)
        self.assertEqual(self.summary()["used"], [2, 3])

    def test_blank_lines_are_ignored_and_line_numbers_stay_true(self):
        self.write(bet(), "", bet(result="loss"))
        self.assertEqual(self.summary()["used"], [2, 4])

    def test_a_row_of_only_commas_is_ignored_not_left_out(self):
        self.write(bet(), ",,,,,,,,,,", bet(result="loss"))
        s = self.summary()
        self.assertEqual((s["used"], s["skipped"], s["rows"]), ([2, 4], [], 2))

    def test_quoted_comma_in_a_note(self):
        self.write(bet(notes='"boosted, max 25"'))
        self.assertEqual(self.summary()["used"], [2])


class TestLeftOut(Base):
    BAD = {
        "decimal odds": (dict(odds="1.91"), "odds"),
        "odds under 100": (dict(odds="50"), "odds"),
        "odds of -99": (dict(odds="-99"), "odds"),
        "empty odds": (dict(odds=""), "odds"),
        "text stake": (dict(stake="twenty"), "stake"),
        "currency sign": (dict(stake="$20"), "stake"),
        "zero stake": (dict(stake="0"), "stake"),
        "negative stake": (dict(stake="-5"), "stake"),
        "infinite stake": (dict(stake="Infinity"), "stake"),
        "unknown result": (dict(result="won"), "result"),
        "text profit": (dict(profit="lots"), "profit"),
    }

    def test_each_bad_row_is_left_out_with_its_line_and_reason(self):
        for name, (fields, word) in self.BAD.items():
            with self.subTest(name):
                self.write(bet(), bet(**fields))
                s = self.summary()
                self.assertEqual(s["used"], [2])
                self.assertEqual(len(s["skipped"]), 1)
                line, reason = s["skipped"][0]
                self.assertEqual(line, 3)
                self.assertIn(word, reason)
                self.assertEqual(s["total"]["profit"], Decimal("30.00"))

    def test_short_and_long_rows(self):
        self.write(bet(), "2026-12-01,Bet365,NHL", bet() + ",extra")
        s = self.summary()
        self.assertEqual(s["used"], [2])
        self.assertEqual([line for line, _ in s["skipped"]], [3, 4])
        self.assertTrue(all("columns" in why for _, why in s["skipped"]))

    def test_reply_counts_and_lists_them(self):
        self.write(bet(), bet(odds="1.91"))
        r = self.reply()
        self.assertIn("1 left out", r)
        self.assertIn("line 3", r)
        self.assertIn("1.91", r)


class TestGroups(Base):
    def setUp(self):
        super().setUp()
        self.write(bet(date="2026-11-30", book="Bet365", sport="NHL", market="moneyline", result="win"),
                   bet(date="2026-12-01", book="theScore", sport="NBA", market="spread", odds="-110",
                       stake="11", result="loss"),
                   bet(date="2026-12-02", book="Bet365", sport="NBA", market="moneyline", result=""),
                   bet(date="Dec 3", book="theScore", sport="NHL", market="total", result="push"))

    def test_by_sport(self):
        g = self.summary("sport")["groups"]
        self.assertEqual(sorted(g), ["NBA", "NHL"])
        self.assertEqual((g["NHL"]["wins"], g["NHL"]["pushes"], g["NHL"]["profit"]), (1, 1, Decimal("30.00")))
        self.assertEqual((g["NBA"]["losses"], g["NBA"]["open"], g["NBA"]["profit"]), (1, 1, Decimal("-11.00")))

    def test_by_book_and_market(self):
        self.assertEqual(sorted(self.summary("book")["groups"]), ["Bet365", "theScore"])
        self.assertEqual(sorted(self.summary("market")["groups"]), ["moneyline", "spread", "total"])

    def test_by_month_puts_an_unreadable_date_in_its_own_group(self):
        g = self.summary("month")["groups"]
        self.assertEqual(sorted(g), ["(no valid date)", "2026-11", "2026-12"])
        self.assertEqual(g["(no valid date)"]["pushes"], 1)

    def test_groups_add_up_to_the_total(self):
        s = self.summary("sport")
        self.assertEqual(sum(g["profit"] for g in s["groups"].values()), s["total"]["profit"])

    def test_group_reply_names_each_group(self):
        r = self.reply(group_by="sport")
        self.assertIn("By sport:", r)
        self.assertIn("NBA:", r)
        self.assertIn("NHL:", r)

    def test_bad_group_by_is_an_error(self):
        data = self.call(group_by="team")
        self.assertFalse(data["success"])
        self.assertIn("group_by", data["error"])


class TestFile(Base):
    def test_no_file(self):
        data = self.call()
        self.assertFalse(data["success"])
        self.assertIn("No bets file", data["error"])

    def test_header_only(self):
        self.write()
        r = self.reply()
        self.assertIn("No bets recorded", r)

    def test_wrong_header_is_an_error_and_counts_nothing(self):
        self.write(bet(), header="date,book,odds,stake,result")
        data = self.call()
        self.assertFalse(data["success"])
        self.assertIn("header", data["error"])

    def test_header_with_a_byte_order_mark_or_spaces_is_read(self):
        self.write(bet(), header="﻿" + HEADER.replace(",", ", "))
        self.assertEqual(self.summary()["used"], [2])

    def test_reply_and_error_name_no_path_outside_the_records_folder(self):
        for setup in (lambda: None, lambda: self.write(bet())):
            setup()
            out = self.p.run({})
            self.assertNotIn(self.tmp.name, out)
            self.assertIn("records/sports-betting/bets.csv", json.loads(out).get("reply") or json.loads(out)["error"])

    def test_default_folder_is_home_records(self):
        os.environ.pop("AA_RECORDS_DIR")
        self.assertEqual(self.p.bets_path(), os.path.expanduser("~/records/sports-betting/bets.csv"))

    def test_bets_summary_never_writes(self):
        self.write(bet(), bet(odds="1.91"), newline_at_end=False)
        with open(self.path, "rb") as f:
            before = f.read()
        mtime = os.path.getmtime(self.path)
        self.p.run({"group_by": "month"})
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(os.path.getmtime(self.path), mtime)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.path))), ["bets.csv"])

    def test_success_carries_the_quote_instruction(self):
        self.write(bet())
        data = self.call()
        self.assertIn("exactly", data["instructions"])

    def test_error_says_not_to_work_out_a_total(self):
        data = self.call()
        self.assertIn("Do not work out", data["instructions"])


class TestAdd(Base):
    """Phase 20 (Casey, 2026-12-07): bet_add records one checked bet and changes nothing else."""

    def test_an_open_bet_at_plus_odds(self):
        self.write()
        r = self.added()
        self.assertEqual(self.lines(), [HEADER, "2026-12-05,Bet365,NHL,MTL at TOR,moneyline,TOR,+150,20.00,,,", ""])
        self.assertTrue(r.startswith("Recorded on line 2 of records/sports-betting/bets.csv:"), r)
        for part in ("date: 2026-12-05", "book: Bet365", "sport: NHL", "event: MTL at TOR", "market: moneyline",
                     "pick: TOR", "odds: +150", "stake: 20.00", "result: open", "A win pays +30.00."):
            self.assertIn(part, r)

    def test_minus_odds(self):
        self.write()
        r = self.added(odds="-110")
        self.assertIn(",-110,20.00,", self.lines()[1])
        self.assertIn("A win pays +18.18.", r)

    def test_odds_as_a_number_or_without_a_sign_are_stored_with_the_sign(self):
        self.write()
        self.added(odds=150)
        self.added(odds="175", pick="MTL")
        self.added(odds=-120, pick="draw")
        self.assertEqual([line.split(",")[6] for line in self.lines()[1:4]], ["+150", "+175", "-120"])

    def test_stake_as_a_number_is_stored_to_the_cent(self):
        self.write()
        self.added(stake=18.5)
        self.added(stake=7, pick="MTL")
        self.assertEqual([line.split(",")[7] for line in self.lines()[1:3]], ["18.50", "7.00"])

    def test_no_date_is_today(self):
        self.write()
        for missing in (None, "", "  "):
            self.added(date=missing, notes=repr(missing))
        self.assertEqual([line.split(",")[0] for line in self.lines()[1:4]], ["2026-11-30"] * 3)

    def test_today_comes_from_the_clock(self):
        self.write()
        out = json.loads(self.p.add(new(date=None)))
        self.assertTrue(out["success"], out)
        self.assertEqual(self.lines()[1].split(",")[0], datetime.date.today().isoformat())

    def test_a_bad_date_is_refused(self):
        self.write()
        for bad in ("Dec 5", "2026-13-01", "2026-02-30", "20261205", "05/12/2026", "2026-12-05T10:00"):
            self.assertIn("date", self.refused(date=bad), bad)

    def test_each_required_field_missing_or_blank_is_refused_by_name(self):
        self.write()
        for name in ("book", "sport", "event", "market", "pick", "odds", "stake"):
            for value in (None, "", "   "):
                self.assertIn(name, self.refused(**{name: value}), (name, value))

    def test_odds_that_are_not_american_are_refused_never_converted(self):
        self.write()
        for bad in ("1.91", 1.91, "50", 99, "-99", "0", "even", "+150.5", "3/2", "150 "+"x"):
            self.assertIn("American odds", self.refused(odds=bad), bad)

    def test_a_bad_stake_is_refused(self):
        self.write()
        for bad, why in (("0", "more than zero"), ("-5", "more than zero"), ("twenty", "not a number"),
                         ("20.005", "two decimals"), ("nan", "not a number"), ("inf", "not a number"),
                         ("$20", "not a number")):
            self.assertIn(why, self.refused(stake=bad), bad)

    def test_a_value_that_is_not_text_or_a_number_is_refused(self):
        self.write()
        for bad in (True, ["TOR"], {"a": 1}):
            self.assertIn("pick", self.refused(pick=bad), bad)

    def test_an_unknown_result_is_refused(self):
        self.write()
        self.assertIn("result", self.refused(result="won"))

    def test_a_profit_with_no_result_is_refused(self):
        self.write()
        self.assertIn("profit", self.refused(profit="30"))
        self.assertIn("profit", self.refused(result="open", profit="30"))

    def test_a_bad_profit_is_refused(self):
        self.write()
        self.assertIn("not a number", self.refused(result="win", profit="lots"))
        self.assertIn("two decimals", self.refused(result="win", profit="30.001"))

    def test_a_settled_bet_without_a_profit(self):
        self.write()
        r = self.added(result=" Win ")
        self.assertTrue(self.lines()[1].endswith(",+150,20.00,win,,"), self.lines()[1])
        self.assertIn("result: win", r)
        self.assertIn("+30.00", r)
        self.assertIn("calculated from the odds", r)

    def test_a_settled_bet_with_a_profit(self):
        self.write()
        r = self.added(result="win", profit="45")
        self.assertTrue(self.lines()[1].endswith(",+150,20.00,win,45.00,"), self.lines()[1])
        self.assertIn("profit: +45.00", r)
        self.assertIn("The odds give +30.00.", r)
        r = self.added(result="loss", profit=-20, pick="MTL")
        self.assertTrue(self.lines()[2].endswith(",loss,-20.00,"), self.lines()[2])
        self.assertNotIn("The odds give", r)

    def test_open_as_a_result_is_an_open_bet(self):
        self.write()
        self.added(result="open")
        self.assertTrue(self.lines()[1].endswith(",20.00,,,"), self.lines()[1])

    def test_a_comma_and_a_quote_in_a_cell_come_back_as_typed(self):
        self.write()
        self.added(event='MTL at TOR, game "7"', notes="boost, 20%")
        rows, skipped = self.p.read_bets(self.path)
        self.assertEqual(skipped, [])
        self.assertEqual(rows[0][1]["event"], 'MTL at TOR, game "7"')
        self.assertEqual(rows[0][1]["notes"], "boost, 20%")

    def test_a_line_break_in_a_cell_is_refused(self):
        self.write()
        self.assertIn("line break", self.refused(notes="one\ntwo"))
        self.assertIn("line break", self.refused(event="one\rtwo"))

    def test_cells_are_trimmed(self):
        self.write()
        self.added(book="  Bet365 ", notes=" late ")
        self.assertEqual(self.lines()[1], "2026-12-05,Bet365,NHL,MTL at TOR,moneyline,TOR,+150,20.00,,,late")

    def test_old_rows_are_kept_byte_for_byte_with_no_trailing_newline(self):
        self.write(bet(odds="1.91"), bet(stake="20", notes='"a, b"'), newline_at_end=False)
        before = self.raw()
        r = self.added()
        self.assertEqual(self.raw(), before + b"\n2026-12-05,Bet365,NHL,MTL at TOR,moneyline,TOR,+150,20.00,,,\n")
        self.assertIn("Recorded on line 4 ", r)

    def test_the_line_in_the_reply_is_the_real_line_and_the_summary_counts_it(self):
        self.write(bet(), "", bet(result="loss"))
        r = self.added()
        self.assertIn("Recorded on line 5 ", r)
        s = self.summary()
        self.assertEqual(s["used"], [2, 4, 5])
        self.assertEqual(s["total"]["open"], 1)
        self.assertEqual(s["total"]["open_stake"], Decimal("20.00"))

    def test_a_missing_file_is_created_with_the_header(self):
        r = self.added()
        self.assertEqual(self.lines(), [HEADER, "2026-12-05,Bet365,NHL,MTL at TOR,moneyline,TOR,+150,20.00,,,", ""])
        self.assertIn("Recorded on line 2 ", r)

    def test_a_wrong_header_is_refused(self):
        self.write(bet(), header="date,book,odds,stake,result")
        self.assertIn("header", self.refused())

    def test_an_identical_bet_is_refused_and_names_its_line(self):
        self.write(bet(result="loss"))
        self.added()
        why = self.refused()
        self.assertIn("line 3", why)
        self.assertIn("already", why)
        self.assertIn("line 3", self.refused(odds=150, stake="20.0", book=" Bet365"))

    def test_an_identical_bet_typed_by_hand_another_way_is_still_found(self):
        self.write("2026-12-05,Bet365,NHL,MTL at TOR,moneyline,TOR,150,20,,,")
        self.assertIn("line 2", self.refused())

    def test_the_same_bet_with_another_note_is_recorded(self):
        self.write()
        self.added()
        self.added(notes="second ticket")
        self.assertEqual(len(self.summary()["used"]), 2)

    def test_a_failed_write_leaves_the_old_file_and_no_temp_file(self):
        self.write(bet())
        before = self.raw()
        real = os.replace

        def broken(*a, **k):
            raise OSError(28, "No space left on device")
        os.replace = broken
        try:
            data = self.add()
        finally:
            os.replace = real
        self.assertFalse(data["success"], data)
        self.assertIn("No space left", data["error"])
        self.assertEqual(self.raw(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["bets.csv"])

    def test_only_the_bets_file_is_written(self):
        self.write()
        self.added()
        found = [os.path.join(d, f) for d, _, fs in os.walk(self.tmp.name) for f in fs]
        self.assertEqual(found, [self.path])

    def test_the_file_keeps_its_permissions(self):
        self.write()
        os.chmod(self.path, 0o640)
        self.added()
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o640)

    def test_reply_and_error_name_no_path_outside_the_records_folder(self):
        self.write()
        self.assertNotIn(self.tmp.name, self.p.add(new(), today=TODAY))
        self.assertNotIn(self.tmp.name, self.p.add(new(), today=TODAY))
        os.chmod(os.path.dirname(self.path), 0o500)
        try:
            out = self.p.add(new(pick="MTL"), today=TODAY)
        finally:
            os.chmod(os.path.dirname(self.path), 0o700)
        self.assertFalse(json.loads(out)["success"])
        self.assertNotIn(self.tmp.name, out)

    def test_every_reason_ends_with_one_period(self):
        self.write(bet())
        self.added()
        for why in (self.refused(), self.refused(odds="1.91"), self.refused(stake=None)):
            self.assertTrue(why.endswith(".") and not why.endswith(".."), why)

    def test_instructions(self):
        self.write()
        self.assertIn("exactly", self.add()["instructions"])
        self.assertIn("not recorded", self.add()["instructions"])

    def test_no_arguments_is_refused_not_an_exception(self):
        for bad in (None, {}):
            out = json.loads(self.p.add(bad, today=TODAY))
            self.assertFalse(out["success"])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    failed = len(result.failures) + len(result.errors)
    print(f"passed={result.testsRun - failed} failed={failed}")
    raise SystemExit(1 if failed else 0)
