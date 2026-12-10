#!/usr/bin/env python3
"""Tests for the aa_records plugin's bets_summary, bet_add, bet_settle and holding_set tools. No Hermes, no network.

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
        self.commands = {}

    def register_tool(self, name, toolset, schema, handler, **kw):
        self.tools[name] = {"toolset": toolset, "schema": schema, "handler": handler, **kw}

    def register_hook(self, name, callback, **kw):
        self.hooks.setdefault(name, []).append(callback)

    def register_command(self, name, handler, description="", args_hint="", **kw):
        self.commands[name] = {"handler": handler, "description": description, "args_hint": args_hint, **kw}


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

    def settle(self, **args):
        out = self.p.settle_bet(args)
        self.assertIsInstance(out, str)
        return json.loads(out)

    def settled(self, **args):
        data = self.settle(**args)
        self.assertTrue(data["success"], data)
        return data["reply"]

    def unsettled(self, **args):
        """The reason, after checking that nothing was written."""
        before = self.raw()
        data = self.settle(**args)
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
    def test_four_tools_in_their_own_toolset_on_telegram(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.assertEqual(list(ctx.tools), ["bets_summary", "bet_add", "bet_settle", "holding_set", "holdings_show",
                                           "position_add", "position_close", "positions_show"])
        hold = ctx.tools["holding_set"]["schema"]["parameters"]
        self.assertEqual(sorted(hold["required"]), ["amount", "asset", "held_at"])
        self.assertEqual(sorted(hold["properties"]), ["amount", "asset", "avg_cost", "held_at", "notes", "updated"])
        self.assertEqual(ctx.tools["holdings_show"]["schema"]["parameters"], {"type": "object", "properties": {}})
        self.assertEqual(ctx.tools["positions_show"]["schema"]["parameters"], {"type": "object", "properties": {}})
        st = ctx.tools["bet_settle"]["schema"]["parameters"]
        self.assertEqual(sorted(st["properties"]), ["line", "profit", "result"])
        self.assertEqual(st["properties"]["result"]["enum"], ["win", "loss", "push", "void", "open"])
        self.assertEqual(st["properties"]["line"]["type"], "integer")
        self.assertNotIn("required", st)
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

    def test_settle_handler_takes_args_and_any_context_and_returns_a_string(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.write(bet(result=""))
        out = ctx.tools["bet_settle"]["handler"]({"line": 2, "result": "win"}, task_id="t", session_id="s")
        self.assertTrue(json.loads(out)["success"], out)
        self.assertIn(",win,,", self.lines()[1])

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

    def test_one_row_is_singular(self):
        self.write(bet())
        self.assertTrue(self.reply().startswith(
            "Betting record from records/sports-betting/bets.csv, worked out by code: 1 row, 1 counted, 0 left out."))
        self.write(bet(), bet(odds="1.91"))
        self.assertIn("worked out by code: 2 rows, 1 counted, 1 left out.", self.reply())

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


OPEN = bet(result="")


class TestSettle(Base):
    """Phase 22 (Casey, 2026-12-07): bet_settle changes the result and profit of one open bet."""

    def test_a_win_at_plus_odds(self):
        self.write(bet(result="loss"), OPEN)
        r = self.settled(line=3, result="win")
        self.assertEqual(self.lines(), [HEADER, bet(result="loss"), bet(result="win"), ""])
        self.assertTrue(r.startswith("Settled line 3 of records/sports-betting/bets.csv:"), r)
        for part in ("event: MTL at TOR", "pick: TOR", "odds: +150", "stake: 20", "result: win",
                     "Profit +30.00, calculated from the odds"):
            self.assertIn(part, r)

    def test_each_result(self):
        for result, odds, says in (("win", "-110", "+18.18"), ("loss", "+150", "-20.00"), ("push", "+150", "+0.00"),
                                   ("void", "-110", "+0.00")):
            self.write(bet(result="", odds=odds))
            r = self.settled(line=2, result=result)
            self.assertEqual(self.lines()[1], bet(result=result, odds=odds))
            self.assertIn(f"Profit {says}, calculated from the odds", r)

    def test_result_is_read_without_case_or_spaces(self):
        self.write(OPEN)
        self.settled(line=2, result=" Win ")
        self.assertEqual(self.lines()[1], bet(result="win"))

    def test_a_given_profit_is_stored_to_the_cent(self):
        self.write(OPEN)
        r = self.settled(line=2, result="win", profit="45")
        self.assertEqual(self.lines()[1], bet(result="win", profit="45.00"))
        self.assertIn("profit: +45.00", r)
        self.assertIn("The odds give +30.00. The profit given is used.", r)

    def test_a_given_profit_equal_to_the_odds_is_not_flagged(self):
        self.write(OPEN)
        r = self.settled(line=2, result="win", profit=30)
        self.assertEqual(self.lines()[1], bet(result="win", profit="30.00"))
        self.assertNotIn("The odds give", r)
        self.assertNotIn("calculated", r)

    def test_a_cash_out_loss(self):
        self.write(OPEN)
        self.settled(line=2, result="loss", profit="-7.5")
        self.assertEqual(self.lines()[1], bet(result="loss", profit="-7.50"))

    def test_no_line_lists_the_open_bets_and_changes_nothing(self):
        self.write(bet(), OPEN, bet(odds="1.91", result=""), bet(result="", pick="MTL", odds="-110", stake="12.5",
                                                                  date="2026-12-03", book="theScore"))
        before = self.raw()
        for args in ({}, {"line": None}, {"line": ""}, {"result": "win"}):
            r = self.settled(**args)
            self.assertEqual(self.raw(), before)
            self.assertEqual(r.split("\n"), [
                "Open bets in records/sports-betting/bets.csv:",
                "  line 3: 2026-12-01, Bet365, NHL, MTL at TOR, moneyline, TOR, +150, stake 20.00",
                "  line 5: 2026-12-03, theScore, NHL, MTL at TOR, moneyline, MTL, -110, stake 12.50",
                "2 open bets, 32.50 staked."])

    def test_one_open_bet_is_singular(self):
        self.write(OPEN)
        self.assertTrue(self.settled().endswith("1 open bet, 20.00 staked."))

    def test_no_open_bets(self):
        self.write(bet())
        self.assertEqual(self.settled(), "No open bets in records/sports-betting/bets.csv.")
        self.write()
        self.assertEqual(self.settled(), "No open bets in records/sports-betting/bets.csv.")

    def test_no_file(self):
        self.assertIn("No bets file", self.unsettled())
        self.assertIn("No bets file", self.unsettled(line=2, result="win"))
        self.assertIsNone(self.raw())

    def test_a_wrong_header_is_refused(self):
        self.write(OPEN, header="date,book,odds,stake,result")
        self.assertIn("header", self.unsettled(line=2, result="win"))

    def test_a_line_with_no_bet_is_refused(self):
        self.write(OPEN, "", OPEN)
        self.assertIn("header", self.unsettled(line=1, result="win"))
        for line in (3, 5, 99, 0, -2):
            self.assertIn(f"no bet on line {line}", self.unsettled(line=line, result="win"), line)

    def test_a_line_given_as_text_is_taken_and_anything_else_refused(self):
        self.write(OPEN, OPEN)
        self.settled(line="3", result="win")
        self.assertEqual(self.lines()[1:3], [OPEN, bet(result="win")])
        for bad in ("two", "2.5", 2.5, True, [2], "2 or 3"):
            self.assertIn("line", self.unsettled(line=bad, result="win"), bad)

    def test_a_settled_bet_is_refused_and_its_result_named(self):
        self.write(bet(result="win", profit="45"))
        for result in ("win", "loss", "void"):
            why = self.unsettled(line=2, result=result)
            self.assertIn("already settled as win", why)
            self.assertIn("open", why)

    def test_open_clears_a_settled_bet_and_says_what_it_was(self):
        self.write(bet(result="win", profit="45"), bet(result="loss"))
        r = self.settled(line=2, result="open")
        self.assertEqual(self.lines()[1:3], [OPEN, bet(result="loss")])
        self.assertTrue(r.startswith("Reopened line 2 of records/sports-betting/bets.csv:"), r)
        self.assertIn("It was win, profit +45.00.", r)
        self.assertIn("result: open", r)
        self.assertIn("A win pays +30.00.", r)
        r = self.settled(line=3, result="open")
        self.assertIn("It was loss, profit -20.00.", r)

    def test_open_on_an_open_bet_is_refused(self):
        self.write(OPEN)
        self.assertIn("already open", self.unsettled(line=2, result="open"))

    def test_a_missing_or_unknown_result_is_refused(self):
        self.write(OPEN)
        for bad in (None, "", "  "):
            self.assertIn("result is missing", self.unsettled(line=2, result=bad), bad)
        for bad in ("won", "cashed out", 1, True):
            self.assertIn("result", self.unsettled(line=2, result=bad), bad)

    def test_a_profit_with_open_is_refused(self):
        self.write(bet())
        self.assertIn("profit", self.unsettled(line=2, result="open", profit="5"))

    def test_a_bad_profit_is_refused(self):
        self.write(OPEN)
        self.assertIn("not a number", self.unsettled(line=2, result="win", profit="lots"))
        self.assertIn("two decimals", self.unsettled(line=2, result="win", profit="30.001"))
        self.assertIn("profit", self.unsettled(line=2, result="win", profit=["30"]))

    def test_a_row_that_cannot_be_read_is_refused_with_the_reason(self):
        self.write(bet(result="", odds="1.91"), "a,b,c", bet(result="", stake="-5"))
        self.assertIn("American odds", self.unsettled(line=2, result="win"))
        self.assertIn("3 columns", self.unsettled(line=3, result="win"))
        self.assertIn("more than zero", self.unsettled(line=4, result="win"))

    def test_other_rows_are_kept_byte_for_byte(self):
        odd = '2026-12-02, Bet365 ,NHL,"MTL at TOR, game ""7""",moneyline,TOR,150,20,WIN,,"a, b"'
        self.write(odd, OPEN, bet(odds="1.91"), "", "junk", newline_at_end=False)
        self.settled(line=3, result="loss")
        self.assertEqual(self.lines(), [HEADER, odd, bet(result="loss"), bet(odds="1.91"), "", "junk"])

    def test_the_last_line_with_no_newline_gets_none(self):
        self.write(bet(), OPEN, newline_at_end=False)
        self.settled(line=3, result="push")
        self.assertEqual(self.raw().decode(), "\n".join((HEADER, bet(), bet(result="push"))))

    def test_windows_line_endings_are_kept(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "wb") as f:
            f.write("\r\n".join((HEADER, OPEN, bet(), "")).encode())
        self.settled(line=2, result="win")
        self.assertEqual(self.raw().decode(), "\r\n".join((HEADER, bet(result="win"), bet(), "")))

    def test_a_byte_order_mark_is_kept(self):
        self.write(OPEN, header="\ufeff" + HEADER)
        self.settled(line=2, result="win")
        self.assertEqual(self.raw().decode(), "\ufeff" + HEADER + "\n" + bet(result="win") + "\n")

    def test_a_comma_and_a_quote_in_the_settled_row_survive(self):
        self.write('2026-12-02,Bet365,NHL,"MTL at TOR, game ""7""",moneyline,TOR,+150,20,,,"boost, 20%"')
        self.settled(line=2, result="win")
        rows, skipped = self.p.read_bets(self.path)
        self.assertEqual(skipped, [])
        self.assertEqual(rows[0][1]["event"], 'MTL at TOR, game "7"')
        self.assertEqual(rows[0][1]["notes"], "boost, 20%")
        self.assertEqual(rows[0][1]["result"], "win")

    def test_a_row_with_a_line_break_in_a_cell_is_refused(self):
        self.write('2026-12-02,Bet365,NHL,MTL at TOR,moneyline,TOR,+150,20,,,"one\ntwo"', OPEN)
        self.assertIn("line break", self.unsettled(line=3, result="win"))
        self.settled(line=4, result="win")
        self.assertEqual(self.lines()[3], bet(result="win"))

    def test_a_line_that_is_not_the_row_that_was_checked_is_never_written(self):
        self.write(bet(), OPEN)
        real = self.p.read_bets
        self.p.read_bets = lambda path: ([(2, rows[1][1])] if (rows := real(path)[0]) else [], [])
        try:
            why = self.unsettled(line=2, result="win")
        finally:
            self.p.read_bets = real
        self.assertIn("did not match", why)

    def test_the_summary_counts_the_settled_bet(self):
        self.write(OPEN, OPEN.replace("TOR,+150", "MTL,-110"))
        self.settled(line=2, result="win")
        self.settled(line=3, result="loss", profit="-20")
        t = self.summary()["total"]
        self.assertEqual((t["wins"], t["losses"], t["open"], t["profit"]), (1, 1, 0, Decimal("10.00")))

    def test_a_bet_recorded_by_bet_add_is_listed_and_settled_by_its_line(self):
        self.write(bet())
        self.assertIn("Recorded on line 3 ", self.added())
        self.assertIn("  line 3: 2026-12-05, Bet365,", self.settled())
        self.assertIn("Settled line 3 ", self.settled(line=3, result="win"))
        self.assertEqual(self.settled(), "No open bets in records/sports-betting/bets.csv.")

    def test_a_failed_write_leaves_the_old_file_and_no_temp_file(self):
        self.write(OPEN)
        before = self.raw()
        real = os.replace

        def broken(*a, **k):
            raise OSError(28, "No space left on device")
        os.replace = broken
        try:
            data = self.settle(line=2, result="win")
        finally:
            os.replace = real
        self.assertFalse(data["success"], data)
        self.assertIn("No space left", data["error"])
        self.assertEqual(self.raw(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["bets.csv"])

    def test_the_file_keeps_its_permissions_and_no_other_file_appears(self):
        self.write(OPEN)
        os.chmod(self.path, 0o640)
        self.settled(line=2, result="win")
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o640)
        self.assertEqual([os.path.join(d, f) for d, _, fs in os.walk(self.tmp.name) for f in fs], [self.path])

    def test_reasons_end_with_one_period_and_name_no_outside_path(self):
        self.write(bet(), OPEN)
        for args in ({"line": 2, "result": "win"}, {"line": 9, "result": "win"}, {"line": 3}, {"line": "x", "result": "win"}):
            out = self.p.settle_bet(args)
            why = json.loads(out)["error"]
            self.assertTrue(why.endswith(".") and not why.endswith(".."), why)
            self.assertNotIn(self.tmp.name, out)
        self.assertNotIn(self.tmp.name, self.p.settle_bet({"line": 3, "result": "win"}))

    def test_instructions(self):
        self.write(OPEN)
        self.assertIn("exactly", self.settle()["instructions"])
        self.assertIn("not settled", self.settle(line=9, result="win")["instructions"])

    def test_no_arguments_object_is_the_list(self):
        self.write(OPEN)
        self.assertTrue(json.loads(self.p.settle_bet(None))["success"])


class TestCommands(Base):
    """Phase 23 (Casey, 2026-12-07): /bets and /open reply with the code's text, with no model."""

    def setUp(self):
        super().setUp()
        self.ctx = FakeCtx()
        self.p.register(self.ctx)

    def run_command(self, name, raw_args="", **context):
        # The v0.23.6 context keywords (hermes_cli/plugin_command_dispatch.py).
        context = {"source": object(), "session_id": "s", "session_key": "k", "platform": "telegram", **context}
        out = self.ctx.commands[name]["handler"](raw_args, **context)
        self.assertIsInstance(out, str)
        self.assertNotIn(self.tmp.name, out)
        return out

    def test_two_commands_that_can_show_in_the_menu(self):
        self.assertEqual(sorted(self.ctx.commands), ["bets", "holdings", "open", "positions"])
        self.assertEqual(self.ctx.commands["holdings"]["args_hint"], "")
        self.assertEqual(self.ctx.commands["positions"]["args_hint"], "")
        for name, cmd in self.ctx.commands.items():
            self.assertTrue(cmd["description"].strip(), name)
            self.assertLessEqual(len(cmd["description"]), 60)
            self.assertNotRegex(cmd["description"], "[\u2013\u2014]")  # BotFather refuses dashes
            self.assertFalse(cmd["args_hint"].strip().startswith("<"), name)
        self.assertEqual(self.ctx.commands["open"]["args_hint"], "")
        self.assertEqual(list(self.ctx.tools), ["bets_summary", "bet_add", "bet_settle", "holding_set", "holdings_show",
                                           "position_add", "position_close", "positions_show"])

    def test_bets_is_the_summary_text(self):
        self.write(bet(), bet(result="loss", sport="NFL"), OPEN)
        self.assertEqual(self.run_command("bets"), self.reply())
        self.assertIn("Record: 1-1-0 (W-L-P)", self.run_command("bets"))

    def test_bets_with_each_split(self):
        self.write(bet(), bet(result="loss", sport="NFL", book="theScore", date="2026-11-03"))
        for word in ("sport", "book", "market", "month"):
            self.assertEqual(self.run_command("bets", word), self.reply(group_by=word))
            self.assertIn(f"By {word}:", self.run_command("bets", word))

    def test_bets_takes_capitals_and_spaces(self):
        self.write(bet())
        self.assertEqual(self.run_command("bets", "  Sport "), self.reply(group_by="sport"))
        self.assertEqual(self.run_command("bets", "   "), self.reply())

    def test_bets_takes_the_plural_of_each_split(self):
        self.write(bet(), bet(result="loss", sport="NFL"))
        for word in ("sport", "book", "market", "month"):
            self.assertEqual(self.run_command("bets", word + "s"), self.reply(group_by=word))
            self.assertEqual(self.run_command("bets", " " + word.upper() + "S"), self.reply(group_by=word))

    def test_bets_with_an_unknown_word_gives_usage_and_no_totals(self):
        self.write(bet())
        for bad in ("team", "sport book", "by sport", "2026", "sportss", "s"):
            out = self.run_command("bets", bad)
            self.assertEqual(out, "Usage: /bets, or /bets sport, /bets book, /bets market, /bets month.", bad)

    def test_open_lists_the_open_bets(self):
        self.write(bet(), OPEN)
        self.assertEqual(self.run_command("open"), self.settled())
        self.assertIn("  line 3: 2026-12-01, Bet365,", self.run_command("open"))
        self.assertEqual(self.run_command("open", "bets please"), self.settled())

    def test_open_with_none(self):
        self.write(bet())
        self.assertEqual(self.run_command("open"), "No open bets in records/sports-betting/bets.csv.")

    def test_no_file_and_a_wrong_header_are_one_plain_sentence(self):
        for name in ("bets", "open"):
            self.assertEqual(self.run_command(name), "No bets file yet (records/sports-betting/bets.csv).")
        self.write(bet(), header="date,book,odds")
        for name in ("bets", "open"):
            out = self.run_command(name)
            self.assertIn("header", out)
            self.assertNotIn("{", out)
            self.assertNotIn("\n", out)

    def test_handlers_work_with_no_arguments_or_context(self):
        self.write(OPEN)
        self.assertIn("Betting record", self.ctx.commands["bets"]["handler"]())
        self.assertIn("Open bets", self.ctx.commands["open"]["handler"]())
        self.assertIn("Betting record", self.ctx.commands["bets"]["handler"](None))

    def test_neither_command_writes(self):
        self.write(bet(), OPEN, newline_at_end=False)
        before, mtime = self.raw(), os.path.getmtime(self.path)
        for name, args in (("bets", ""), ("bets", "month"), ("bets", "junk"), ("open", "")):
            self.run_command(name, args)
        self.assertEqual(self.raw(), before)
        self.assertEqual(os.path.getmtime(self.path), mtime)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["bets.csv"])


HOLD_HEADER = "updated,asset,amount,held_at,avg_cost,notes"


def hold(**changes):
    """holding_set arguments for one holding."""
    args = {"updated": "2026-12-05", "asset": "BTC", "amount": "0.5", "held_at": "Kraken"}
    args.update(changes)
    return {k: v for k, v in args.items() if v is not None}


class HoldBase(Base):
    def setUp(self):
        super().setUp()
        self.hpath = os.path.join(self.tmp.name, "finance", "holdings.csv")

    def put(self, text, newline="\n"):
        os.makedirs(os.path.dirname(self.hpath), exist_ok=True)
        with open(self.hpath, "w", newline="") as f:
            f.write(text.replace("\n", newline))

    def got(self):
        with open(self.hpath, "rb") as f:
            return f.read().decode()


class TestHolding(HoldBase):
    """Phase 24 (Casey, 2026-12-08): holding_set records one holding. The same asset at the same place
    replaces its row, amount 0 removes it, and every other byte of the file is kept."""

    def set(self, **changes):
        return json.loads(self.p.holding_set(hold(**changes), today=TODAY))

    def ok(self, **changes):
        out = self.set(**changes)
        self.assertTrue(out["success"], out)
        self.assertEqual(out["instructions"], self.p.QUOTE)
        return out["reply"]

    def refused(self, *words, **changes):
        before = self.got() if os.path.exists(self.hpath) else None
        out = self.set(**changes)
        self.assertFalse(out["success"], out)
        self.assertNotIn("reply", out)
        self.assertIn("not", out["instructions"])
        for word in words:
            self.assertIn(word, out["error"])
        self.assertEqual(self.got() if os.path.exists(self.hpath) else None, before)
        return out["error"]

    def test_first_holding_creates_the_file_with_the_header_at_mode_600(self):
        reply = self.ok()
        self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-05,BTC,0.5,Kraken,,\n")
        self.assertEqual(os.stat(self.hpath).st_mode & 0o777, 0o600)
        self.assertEqual(reply, "Recorded on line 2 of records/finance/holdings.csv:\n"
                                "BTC 0.5 at Kraken, updated 2026-12-05.")
        self.assertEqual(os.listdir(os.path.dirname(self.hpath)), ["holdings.csv"])

    def test_every_cell_is_stored_and_shown(self):
        reply = self.ok(avg_cost="91250.75", notes="cold, wallet")
        self.assertEqual(self.got().splitlines()[1], '2026-12-05,BTC,0.5,Kraken,91250.75,"cold, wallet"')
        self.assertIn("BTC 0.5 at Kraken, updated 2026-12-05, average cost 91250.75, note: cold, wallet.", reply)

    def test_date_left_out_is_today(self):
        self.ok(updated=None)
        self.assertTrue(self.got().splitlines()[1].startswith("2026-11-30,BTC,"))

    def test_amounts_are_stored_as_typed_with_no_rounding(self):
        self.ok(amount="0.12345678901234567890", avg_cost="0.000001")
        self.assertIn(",0.12345678901234567890,Kraken,0.000001,", self.got())

    def test_a_number_argument_is_taken_as_its_text(self):
        self.ok(amount=3)
        self.assertIn(",BTC,3,Kraken,", self.got())

    def test_a_second_asset_is_added_at_the_end(self):
        self.put(HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n")
        reply = self.ok()
        self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-05,BTC,0.5,Kraken,,\n")
        self.assertIn("Recorded on line 3 of", reply)

    def test_the_same_asset_at_another_place_is_a_new_row(self):
        self.put(HOLD_HEADER + "\n2026-12-01,BTC,1,Ledger,,\n")
        self.assertIn("Recorded on line 3 of", self.ok())
        self.assertEqual(len(self.got().splitlines()), 3)

    def test_the_same_asset_and_place_replaces_its_line_and_shows_the_old_row(self):
        self.put(HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-01,BTC,1,Kraken,90000,old note\n"
                 "2026-12-02,SOL,10,Ledger,,\n")
        reply = self.ok(amount="0.75")
        self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-05,BTC,0.75,Kraken,,\n"
                                     "2026-12-02,SOL,10,Ledger,,\n")
        self.assertEqual(reply, "Updated line 3 of records/finance/holdings.csv:\n"
                                "BTC 0.75 at Kraken, updated 2026-12-05.\n"
                                "It was: BTC 1 at Kraken, updated 2026-12-01, average cost 90000, note: old note.")

    def test_case_and_spaces_do_not_stop_a_match(self):
        self.put(HOLD_HEADER + "\n2026-12-01, btc ,1, KRAKEN ,,\n")
        self.assertIn("Updated line 2 of", self.ok(asset="BTC", held_at="kraken"))
        self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-05,BTC,0.5,kraken,,\n")

    def test_amount_zero_removes_the_line(self):
        self.put(HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-01,BTC,1,Kraken,90000,\n"
                 "2026-12-02,SOL,10,Ledger,,\n")
        for zero in ("0", "0.00"):
            with self.subTest(zero=zero):
                self.put(HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-01,BTC,1,Kraken,90000,\n"
                         "2026-12-02,SOL,10,Ledger,,\n")
                reply = self.ok(amount=zero)
                self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-02,SOL,10,Ledger,,\n")
                self.assertEqual(reply, "Removed line 3 of records/finance/holdings.csv:\n"
                                        "BTC 1 at Kraken, updated 2026-12-01, average cost 90000.")

    def test_amount_zero_with_no_such_row_or_no_file_is_refused(self):
        self.refused("no BTC at Kraken", amount="0")
        self.assertFalse(os.path.exists(self.hpath))
        self.put(HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n")
        self.refused("no BTC at Kraken", amount="0")

    def test_a_missing_required_value_is_refused(self):
        for name in ("asset", "amount", "held_at"):
            with self.subTest(name=name):
                self.refused(f"{name} is missing", **{name: None})
                self.refused(f"{name} is missing", **{name: "  "})
        self.assertFalse(os.path.exists(self.hpath))

    def test_a_bad_amount_or_average_cost_is_refused(self):
        for bad in ("-1", "1e3", "abc", "1,000", "1.", ".5", "+1", "1 2", "NaN", "Infinity", "0x10"):
            with self.subTest(bad=bad):
                self.refused("amount", amount=bad)
                self.refused("avg_cost", avg_cost=bad)
        self.refused("amount", amount=True)

    def test_a_bad_date_is_refused(self):
        for bad in ("2026-13-01", "12/05/2026", "2026-2-3", "today"):
            with self.subTest(bad=bad):
                self.refused("YYYY-MM-DD", updated=bad)

    def test_a_line_break_in_an_argument_is_refused(self):
        self.refused("line break", notes="a\nb")
        self.refused("line break", asset="BT\rC")

    def test_a_wrong_header_is_refused(self):
        self.put("date,asset,amount\n2026-12-01,BTC,1\n")
        self.refused("expected header", HOLD_HEADER)

    def test_an_empty_file_is_refused(self):
        self.put("")
        self.refused("expected header")

    def test_two_rows_for_the_same_asset_and_place_are_refused_and_both_lines_named(self):
        self.put(HOLD_HEADER + "\n2026-12-01,BTC,1,Kraken,,\n2026-12-01,ETH,2,Kraken,,\n2026-12-02,btc,3,kraken,,\n")
        error = self.refused("lines 2 and 4")
        self.refused("lines 2 and 4", amount="0")
        self.assertIn("by hand", error)

    def test_a_line_break_inside_a_cell_of_the_file_is_refused(self):
        self.put(HOLD_HEADER + '\n2026-12-01,ETH,2,Kraken,,"two\nlines"\n')
        self.refused("line break")

    def test_a_row_with_the_wrong_column_count_is_kept_as_it_is(self):
        self.put(HOLD_HEADER + "\n2026-12-01,ETH,2\n2026-12-01,BTC,1,Kraken,,\n")
        self.ok(amount="2")
        self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-01,ETH,2\n2026-12-05,BTC,2,Kraken,,\n")

    def test_no_trailing_newline_is_handled_and_other_bytes_kept(self):
        self.put(HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,")
        self.ok()
        self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-05,BTC,0.5,Kraken,,\n")
        self.put(HOLD_HEADER + "\n2026-12-01,BTC,2,Kraken,,")
        self.ok()
        self.assertEqual(self.got(), HOLD_HEADER + "\n2026-12-05,BTC,0.5,Kraken,,")

    def test_crlf_endings_are_kept(self):
        self.put(HOLD_HEADER + "\n2026-12-01,ETH,2,Kraken,,\n2026-12-01,BTC,1,Kraken,,\n", newline="\r\n")
        self.ok()
        self.assertEqual(self.got(), HOLD_HEADER + "\r\n2026-12-01,ETH,2,Kraken,,\r\n2026-12-05,BTC,0.5,Kraken,,\r\n")
        self.ok(asset="ETH", amount="0")
        self.assertEqual(self.got(), HOLD_HEADER + "\r\n2026-12-05,BTC,0.5,Kraken,,\r\n")

    def test_the_file_mode_is_kept(self):
        self.put(HOLD_HEADER + "\n")
        os.chmod(self.hpath, 0o640)
        self.ok()
        self.assertEqual(os.stat(self.hpath).st_mode & 0o777, 0o640)

    def test_a_failed_write_leaves_the_old_file_and_no_temp_file(self):
        self.put(HOLD_HEADER + "\n2026-12-01,BTC,1,Kraken,,\n")
        real = os.replace

        def broken(*a, **k):
            raise OSError(28, "No space left on device")
        os.replace = broken
        try:
            error = self.refused("records/finance/holdings.csv", "No space left")
        finally:
            os.replace = real
        self.assertNotIn(self.tmp.name, error)
        self.assertEqual(os.listdir(os.path.dirname(self.hpath)), ["holdings.csv"])

    def test_the_bets_file_is_never_touched(self):
        self.write(bet())
        before = self.raw()
        self.ok()
        self.ok(amount="2")
        self.ok(amount="0")
        self.assertEqual(self.raw(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["bets.csv"])

    def test_the_handler_takes_args_and_any_context_and_returns_a_string(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        out = ctx.tools["holding_set"]["handler"](hold(), task_id="t", session_id="s")
        self.assertTrue(json.loads(out)["success"], out)
        self.assertIn(",BTC,0.5,Kraken,", self.got())

    def test_no_arguments_is_refused_and_does_not_raise(self):
        self.assertFalse(json.loads(self.p.holding_set(None))["success"])
        self.assertFalse(json.loads(self.p.holding_set({}))["success"])


HSHOWN = "records/finance/holdings.csv"


class TestHoldingsShow(HoldBase):
    """Phase 27 (Casey, 2026-12-08): holdings_show lists the holdings by code and only reads."""

    def show(self):
        out = json.loads(self.p.holdings_show({}))
        self.assertTrue(out["success"], out)
        self.assertEqual(out["instructions"], self.p.QUOTE)
        return out["reply"]

    def fails(self, *words):
        out = json.loads(self.p.holdings_show({}))
        self.assertFalse(out["success"], out)
        self.assertNotIn("reply", out)
        for word in words:
            self.assertIn(word, out["error"])
        return out["error"]

    def test_one_row(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,\n")
        self.assertEqual(self.show(), f"Holdings from {HSHOWN}, listed by code: 1 row.\n"
                                      "  line 2: BTC 0.5 at Kraken, updated 2026-12-06.")

    def test_rows_in_file_order_with_cost_and_note(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,91000.50,\n\n2026-12-01,ETH,2,Ledger,,cold wallet\n")
        self.assertEqual(self.show(), f"Holdings from {HSHOWN}, listed by code: 2 rows.\n"
                                      "  line 2: BTC 0.5 at Kraken, updated 2026-12-06, average cost 91000.50.\n"
                                      "  line 4: ETH 2 at Ledger, updated 2026-12-01, note: cold wallet.")

    def test_an_asset_on_two_lines_gets_an_exact_total_and_one_line_assets_do_not(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.1,Kraken,,\n2026-12-06,ETH,2,Kraken,,\n"
                 "2026-12-06, btc ,0.20,Ledger,,\n2026-12-06,BTC,0.0000000000000000001,Phone,,\n")
        reply = self.show()
        self.assertTrue(reply.endswith("Totals for assets on more than one line:\n"
                                       "  BTC 0.3000000000000000001 on lines 2, 4, 5."), reply)
        self.assertNotIn("ETH 2 on", reply)
        self.assertIn("4 rows.", reply)

    def test_no_totals_section_when_every_asset_is_on_one_line(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,\n2026-12-06,ETH,2,Kraken,,\n")
        self.assertNotIn("Totals", self.show())

    def test_no_file(self):
        self.assertEqual(self.fails(), f"No holdings file yet ({HSHOWN}).")
        self.assertFalse(os.path.exists(os.path.dirname(self.hpath)))

    def test_header_only(self):
        for text in (HOLD_HEADER, HOLD_HEADER + "\n", HOLD_HEADER + "\n\n ,,\n"):
            self.put(text)
            self.assertEqual(self.show(), f"No holdings in {HSHOWN}.")

    def test_a_wrong_header_a_cell_line_break_and_bad_bytes_fail(self):
        self.put("date,asset,amount\n2026-12-01,BTC,1\n")
        self.fails("expected header")
        self.put(HOLD_HEADER + '\n2026-12-01,ETH,2,Kraken,,"two\nlines"\n')
        self.fails("line break")
        with open(self.hpath, "wb") as f:
            f.write(HOLD_HEADER.encode() + b"\n2026-12-01,\xff\xfe,2,Kraken,,\n")
        self.fails("UTF-8")

    def test_rows_the_code_cannot_read_are_left_out_with_their_reason(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,\n2026-12-06,ETH,2\n2026-12-06,,3,Kraken,,\n"
                 "2026-12-06,SOL,about 10,Ledger,,\n2026-12-06,BTC,-1,Ledger,,\n2026-12-06,ADA,5,,,\n")
        self.assertEqual(self.show(), f"Holdings from {HSHOWN}, listed by code: 1 row.\n"
                                      "  line 2: BTC 0.5 at Kraken, updated 2026-12-06.\n"
                                      "Left out:\n"
                                      "  line 3: it has 3 columns, not 6.\n"
                                      "  line 4: it has no asset.\n"
                                      '  line 5: the amount "about 10" is not a plain number.\n'
                                      '  line 6: the amount "-1" is not a plain number.\n'
                                      "  line 7: it does not say where it is held.")

    def test_only_unreadable_rows(self):
        self.put(HOLD_HEADER + "\n2026-12-06,ETH,2\n")
        self.assertEqual(self.show(), f"No holdings in {HSHOWN} could be read.\nLeft out:\n"
                                      "  line 2: it has 3 columns, not 6.")

    def test_the_same_asset_and_place_twice_is_flagged(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,\n2026-12-06,ETH,2,Kraken,,\n2026-12-07,btc,1,KRAKEN,,\n")
        reply = self.show()
        self.assertIn("  BTC 1.5 on lines 2, 4.", reply)
        self.assertTrue(reply.endswith("On more than one line, so fix the file by hand:\n"
                                       "  BTC at Kraken on lines 2, 4."), reply)

    def test_a_read_changes_nothing(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,")
        before, mtime = self.got(), os.path.getmtime(self.hpath)
        self.show()
        self.p.command_holdings("")
        self.assertEqual(self.got(), before)
        self.assertEqual(os.path.getmtime(self.hpath), mtime)
        self.assertEqual(os.listdir(os.path.dirname(self.hpath)), ["holdings.csv"])

    def test_arguments_are_ignored_and_none_is_fine(self):
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,\n")
        for args in (None, {}, {"asset": "ETH"}):
            self.assertIn("line 2: BTC 0.5", json.loads(self.p.holdings_show(args))["reply"])

    def test_the_command_is_the_tool_text_and_ignores_extra_words(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        run = ctx.commands["holdings"]["handler"]
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,\n2026-12-06,BTC,1,Ledger,,\n")
        self.assertEqual(run("", platform="telegram", session_id="s"), self.show())
        self.assertEqual(run("btc please"), self.show())
        self.assertEqual(run(), self.show())
        self.assertEqual(run(None), self.show())

    def test_the_command_gives_one_plain_sentence_on_a_failure(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.assertEqual(ctx.commands["holdings"]["handler"](""), f"No holdings file yet ({HSHOWN}).")
        self.put("a,b\n")
        out = ctx.commands["holdings"]["handler"]("")
        self.assertIn("header", out)
        self.assertNotIn("{", out)
        self.assertNotIn("\n", out)

    def test_the_tool_handler_takes_any_context(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.put(HOLD_HEADER + "\n2026-12-06,BTC,0.5,Kraken,,\n")
        out = ctx.tools["holdings_show"]["handler"]({}, task_id="t", session_id="s")
        self.assertIn("line 2: BTC 0.5", json.loads(out)["reply"])


POS_HEADER = "opened,account,underlying,type,strike,expiry,size,entry_price,status,closed,close_price,profit,notes"
PSHOWN = "records/finance/positions.csv"
STOCK = "2026-12-05,Questrade,AAPL,stock,,,100,187.50,open,,,,\n"


def pos(**changes):
    args = {"account": "Questrade", "underlying": "AAPL", "type": "stock", "size": "100",
            "entry_price": "187.50", "opened": "2026-12-05"}
    args.update(changes)
    return {k: v for k, v in args.items() if v is not None}


def call_option(**changes):
    return pos(**{"type": "call", "size": "2", "entry_price": "2.35", "strike": "200", "expiry": "2027-01-15",
                  **changes})


class TestPositionAdd(Base):
    """Phase 28 (Casey, 2026-12-08): position_add records one opened position. Types are stock, call,
    put and crypto, a negative size is short or written, and every earlier byte of the file is kept."""

    def setUp(self):
        super().setUp()
        self.ppath = os.path.join(self.tmp.name, "finance", "positions.csv")

    def put(self, text, newline="\n"):
        os.makedirs(os.path.dirname(self.ppath), exist_ok=True)
        with open(self.ppath, "w", newline="") as f:
            f.write(text.replace("\n", newline))

    def got(self):
        with open(self.ppath, "rb") as f:
            return f.read().decode("utf-8", "backslashreplace")

    def add(self, args):
        return json.loads(self.p.position_add(args, today=TODAY))

    def ok(self, args=None):
        out = self.add(pos() if args is None else args)
        self.assertTrue(out["success"], out)
        self.assertEqual(out["instructions"], self.p.QUOTE)
        return out["reply"]

    def refused(self, args, *words):
        before = self.got() if os.path.exists(self.ppath) else None
        out = self.add(args)
        self.assertFalse(out["success"], out)
        self.assertNotIn("reply", out)
        self.assertIn("not", out["instructions"])
        for word in words:
            self.assertIn(word, out["error"])
        self.assertEqual(self.got() if os.path.exists(self.ppath) else None, before)
        return out["error"]

    def test_first_position_creates_the_file_with_the_header_at_mode_600(self):
        reply = self.ok()
        self.assertEqual(self.got(), POS_HEADER + "\n" + STOCK)
        self.assertEqual(os.stat(self.ppath).st_mode & 0o777, 0o600)
        self.assertEqual(reply, f"Recorded on line 2 of {PSHOWN}:\n"
                                "long 100 AAPL stock at Questrade, entry 187.50, opened 2026-12-05.")
        self.assertEqual(os.listdir(os.path.dirname(self.ppath)), ["positions.csv"])

    def test_a_negative_size_is_a_short(self):
        reply = self.ok(pos(size="-50"))
        self.assertIn(",stock,,,-50,187.50,open,,,,\n", self.got())
        self.assertIn("short 50 AAPL stock", reply)

    def test_crypto_takes_a_decimal_size(self):
        reply = self.ok(pos(account="Kraken", underlying="BTC", type="crypto", size="0.25", entry_price="46000"))
        self.assertIn("2026-12-05,Kraken,BTC,crypto,,,0.25,46000,open,,,,\n", self.got())
        self.assertIn("long 0.25 BTC crypto at Kraken", reply)

    def test_a_call_and_a_put_carry_strike_and_expiry(self):
        reply = self.ok(call_option())
        self.assertEqual(reply, f"Recorded on line 2 of {PSHOWN}:\nlong 2 AAPL call 200 expiring 2027-01-15 at "
                                "Questrade, entry 2.35 per share, opened 2026-12-05.")
        reply = self.ok(call_option(type="put", strike="180.5"))
        self.assertIn("Recorded on line 3", reply)
        self.assertEqual(self.got(), POS_HEADER + "\n2026-12-05,Questrade,AAPL,call,200,2027-01-15,2,2.35,open,,,,\n"
                                     "2026-12-05,Questrade,AAPL,put,180.5,2027-01-15,2,2.35,open,,,,\n")

    def test_a_written_option_has_negative_contracts(self):
        reply = self.ok(call_option(size="-1"))
        self.assertIn(",-1,2.35,open", self.got())
        self.assertIn("short 1 AAPL call 200", reply)

    def test_type_is_stored_in_lower_case_and_values_are_trimmed(self):
        self.ok(pos(type=" Stock ", account=" Questrade ", underlying=" AAPL "))
        self.assertEqual(self.got(), POS_HEADER + "\n" + STOCK)

    def test_numbers_may_arrive_as_numbers(self):
        self.ok(pos(size=100, entry_price=187.5))
        self.assertIn(",100,187.5,open", self.got())

    def test_opened_defaults_to_today_and_a_note_is_kept(self):
        reply = self.ok(pos(opened=None, notes="margin, 2x"))
        self.assertIn(TODAY.isoformat() + ",Questrade,AAPL,stock,,,100,187.50,open,,,,\"margin, 2x\"\n", self.got())
        self.assertTrue(reply.endswith(", note: margin, 2x."))

    def test_each_required_value_missing_is_refused(self):
        for name in ("account", "underlying", "type", "size", "entry_price"):
            self.refused(pos(**{name: None}), name, "missing")
            self.refused(pos(**{name: "  "}), name, "missing")
        self.assertFalse(os.path.exists(self.ppath))

    def test_a_type_off_the_list_is_refused(self):
        for bad in ("option", "calls", "etf", "long"):
            self.refused(pos(type=bad), "type", "stock, call, put, crypto")

    def test_a_bad_size_is_refused(self):
        for bad in ("0", "0.0", "-0", "1,000", "+5", "ten", "1e3", "5-"):
            self.refused(pos(size=bad), "size")
        self.refused(call_option(size="1.5"), "whole number", "contracts")

    def test_a_bad_entry_price_is_refused(self):
        for bad in ("-2", "$5", "1,200", "abc"):
            self.refused(pos(entry_price=bad), "entry_price")

    def test_an_option_needs_a_strike_and_a_real_expiry(self):
        self.refused(call_option(strike=None), "strike", "missing")
        self.refused(call_option(expiry=None), "expiry", "missing")
        self.refused(call_option(strike="-200"), "strike")
        for bad in ("Jan 15", "2027-02-30", "2027-1-5"):
            self.refused(call_option(expiry=bad), "expiry", "YYYY-MM-DD")
        self.refused(call_option(expiry="2026-12-04"), "expiry", "before")
        self.ok(call_option(expiry="2026-12-05"))

    def test_a_stock_or_crypto_refuses_a_strike_or_an_expiry(self):
        for kind in ("stock", "crypto"):
            self.refused(pos(type=kind, strike="200"), "strike", kind)
            self.refused(pos(type=kind, expiry="2027-01-15"), "expiry", kind)

    def test_a_bad_opened_date_or_a_line_break_is_refused(self):
        self.refused(pos(opened="yesterday"), "opened", "YYYY-MM-DD")
        self.refused(pos(opened="2026-13-01"), "opened")
        self.refused(pos(notes="a\nb"), "notes", "line break")
        self.refused(pos(account=["Questrade"]), "account")

    def test_the_same_position_twice_is_refused_unless_a_note_tells_them_apart(self):
        self.ok()
        self.refused(pos(account="questrade", underlying="aapl"), "line 2", "note")
        self.ok(pos(notes="second lot"))
        self.ok(pos(size="-100"))
        self.assertEqual(self.got().count("\n"), 4)

    def test_a_closed_twin_does_not_block_a_new_position(self):
        self.put(POS_HEADER + "\n2026-12-05,Questrade,AAPL,stock,,,100,187.50,closed,2026-12-06,190,250.00,\n")
        self.assertIn("line 3", self.ok())

    def test_header_only_and_no_final_newline(self):
        self.put(POS_HEADER + "\n")
        self.assertIn("line 2", self.ok())
        self.put(POS_HEADER + "\n" + STOCK.rstrip("\n"))
        self.assertIn("line 3", self.ok(pos(underlying="MSFT")))
        self.assertEqual(self.got(), POS_HEADER + "\n" + STOCK + STOCK.replace("AAPL", "MSFT"))

    def test_every_earlier_byte_is_kept(self):
        odd = POS_HEADER + "\n 2026-01-01 , Old ,X,stock,,,1,1,open,,,,\"a, b\"\nshort,row\n"
        self.put(odd, newline="\r\n")
        self.ok()
        want = odd.replace("\n", "\r\n") + STOCK.replace("\n", "\r\n")
        self.assertEqual(self.got(), want)

    def test_the_file_mode_is_kept(self):
        self.put(POS_HEADER + "\n")
        os.chmod(self.ppath, 0o640)
        self.ok()
        self.assertEqual(os.stat(self.ppath).st_mode & 0o777, 0o640)

    def test_a_file_that_cannot_be_trusted_is_refused(self):
        self.put("a,b,c\n")
        self.refused(pos(), "header", PSHOWN)
        self.put(POS_HEADER + "\n2026-12-05,Q,AAPL,stock,,,1,1,open,,,,\"a\nb\"\n")
        self.refused(pos(), "line break inside a cell")
        with open(self.ppath, "wb") as f:
            f.write(b"\xff\xfe\n")
        self.refused(pos(), "UTF-8")

    def test_a_write_failure_leaves_the_old_file_and_no_temp_file(self):
        self.put(POS_HEADER + "\n")
        real = os.replace

        def broken(*a, **k):
            raise OSError(28, "No space left on device")
        self.p.os.replace = broken
        try:
            self.refused(pos(), "Could not write", PSHOWN)
        finally:
            self.p.os.replace = real
        self.assertEqual(os.listdir(os.path.dirname(self.ppath)), ["positions.csv"])

    def test_the_bets_and_holdings_files_are_untouched(self):
        self.write(bet())
        self.ok()
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["finance", "sports-betting"])
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "finance")), ["positions.csv"])

    def test_the_tool_is_registered_on_telegram_only_and_takes_any_context(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        tool = ctx.tools["position_add"]
        self.assertEqual(tool["default_platforms"], ("telegram",))
        self.assertEqual(tool["toolset"], "aa_records")
        self.assertEqual(tool["schema"]["parameters"]["required"],
                         ["account", "underlying", "type", "size", "entry_price"])
        self.assertEqual(tool["schema"]["parameters"]["properties"]["type"]["enum"],
                         ["stock", "call", "put", "crypto"])
        out = json.loads(tool["handler"](pos(), task_id="t", session_id="s"))
        self.assertTrue(out["success"], out)


P_SHORT = "2026-12-05,Questrade,TSLA,stock,,,-10,400,open,,,,\n"
P_CALL = "2026-12-05,Questrade,AAPL,call,200,2027-01-15,2,2.35,open,,,,\n"
P_WRITTEN = "2026-12-05,Questrade,AAPL,call,200,2027-01-15,-2,0.40,open,,,,\n"
P_PUT = "2026-12-05,Questrade,AAPL,put,150,2027-01-15,1,1.20,open,,,,\n"
P_CRYPTO = "2026-12-05,Kraken,BTC,crypto,,,0.123,60000.10,open,,,,\n"
P_CLOSED = "2026-12-05,Questrade,AAPL,stock,,,100,187.50,closed,2026-12-06,190,250.00,\n"
P_OLD = "2026-12-01,Questrade,XYZ,long call,60,2027-01-15,1,2.00,open,,,,\n"


class TestPositionClose(Base):
    """Phase 29 (Casey, 2026-12-08): position_close closes the whole position on one line. The profit
    is always worked out by code: (close - entry) x size, times 100 for a call or put. It can reopen a
    closed position, and with no line it lists the open ones. Only the one line changes."""

    put, got = TestPositionAdd.put, TestPositionAdd.got

    def setUp(self):
        super().setUp()
        self.ppath = os.path.join(self.tmp.name, "finance", "positions.csv")

    def close(self, **args):
        return json.loads(self.p.position_close(args, today=TODAY))

    def ok(self, **args):
        out = self.close(**args)
        self.assertTrue(out["success"], out)
        self.assertEqual(out["instructions"], self.p.QUOTE)
        return out["reply"]

    def refused(self, *words, **args):
        before = self.got() if os.path.exists(self.ppath) else None
        out = self.close(**args)
        self.assertFalse(out["success"], out)
        self.assertNotIn("reply", out)
        self.assertIn("not", out["instructions"])
        for word in words:
            self.assertIn(word, out["error"])
        self.assertEqual(self.got() if os.path.exists(self.ppath) else None, before)
        return out["error"]

    def closed_row(self, row, close_price, profit, closed="2026-12-06"):
        """The stored line after a close of one of the open rows above."""
        self.put(POS_HEADER + "\n" + row)
        reply = self.ok(line=2, close_price=close_price, closed=closed)
        want = row.replace(",open,,,,", f",closed,{closed},{close_price},{profit},")
        self.assertEqual(self.got(), POS_HEADER + "\n" + want)
        return reply

    def test_a_long_stock_closed_at_a_gain(self):
        reply = self.closed_row(STOCK, "190", "250.00")
        self.assertEqual(reply, f"Closed line 2 of {PSHOWN}:\n"
                                "long 100 AAPL stock at Questrade, entry 187.50, opened 2026-12-05.\n"
                                "Closed at 190 on 2026-12-06, profit +250.00.\n"
                                "Worked out by code: (190 - 187.50) x 100.")

    def test_a_long_stock_closed_at_a_loss(self):
        self.assertIn("profit -750.00.", self.closed_row(STOCK, "180", "-750.00"))

    def test_a_short_stock_loses_when_the_price_rises_and_gains_when_it_falls(self):
        reply = self.closed_row(P_SHORT, "420", "-200.00")
        self.assertIn("profit -200.00.", reply)
        self.assertIn("(420 - 400) x -10.", reply)
        self.assertIn("profit +155.00.", self.closed_row(P_SHORT, "384.50", "155.00"))

    def test_a_long_call_is_times_100(self):
        reply = self.closed_row(P_CALL, "3.10", "150.00")
        self.assertEqual(reply.splitlines()[2:], ["Closed at 3.10 per share on 2026-12-06, profit +150.00.",
                                                  "Worked out by code: (3.10 - 2.35) x 2 x 100."])

    def test_a_written_call_gains_when_the_premium_falls(self):
        self.assertIn("profit -30.00.", self.closed_row(P_WRITTEN, "0.55", "-30.00"))
        reply = self.closed_row(P_WRITTEN, "0", "80.00")  # expired worthless
        self.assertIn("profit +80.00.", reply)
        self.assertIn("(0 - 0.40) x -2 x 100.", reply)

    def test_a_put_is_times_100(self):
        self.assertIn("profit -100.00.", self.closed_row(P_PUT, "0.20", "-100.00"))

    def test_crypto_with_a_decimal_size_is_exact_and_never_rounded(self):
        self.assertIn("profit +151.85088.", self.closed_row(P_CRYPTO, "61234.66", "151.85088"))

    def test_closing_at_the_entry_price_is_zero_with_no_sign(self):
        self.assertIn("profit 0.00.", self.closed_row(STOCK, "187.50", "0.00"))
        self.assertIn("profit 0.00.", self.closed_row(P_SHORT, "400.0", "0.00"))

    def test_a_whole_profit_keeps_two_decimals(self):
        self.closed_row(P_SHORT.replace("-10", "-100"), "300", "10000.00")

    def test_closed_left_out_is_today(self):
        self.put(POS_HEADER + "\n" + STOCK.replace("2026-12-05", "2026-11-01"))
        self.assertIn("on 2026-11-30,", self.ok(line=2, close_price="190"))
        self.assertIn(",closed,2026-11-30,190,250.00,", self.got())

    def test_a_closed_date_is_checked(self):
        self.put(POS_HEADER + "\n" + STOCK)
        self.refused("closed", "YYYY-MM-DD", line=2, close_price="190", closed="Dec 6")
        self.refused("closed", "YYYY-MM-DD", line=2, close_price="190", closed="2026-02-30")
        self.refused("2026-12-04", "before", "2026-12-05", line=2, close_price="190", closed="2026-12-04")
        self.refused("before", line=2, close_price="190")  # today is before the opened date
        self.ok(line=2, close_price="190", closed="2026-12-05")  # the same day is fine

    def test_the_close_price_is_checked(self):
        self.put(POS_HEADER + "\n" + STOCK)
        self.refused("close_price is missing", line=2)
        self.refused("close_price is missing", line=2, close_price=" ")
        for bad in ("-1", "+190", "1,900", "1e3", "190 USD", "$190"):
            self.refused("close_price", "plain number", line=2, close_price=bad, closed="2026-12-06")

    def test_a_number_given_as_a_number_is_taken(self):
        self.put(POS_HEADER + "\n" + STOCK)
        self.assertIn("profit +250.00.", self.ok(line=2, close_price=190, closed="2026-12-06"))

    def test_the_line_is_checked(self):
        self.put(POS_HEADER + "\n" + STOCK + "\n" + P_CALL)
        self.refused("line 1 is the header", line=1, close_price="1", closed="2026-12-06")
        for n in (0, -2, 5, 99):
            self.refused(f"no position on line {n}", line=n, close_price="1", closed="2026-12-06")
        self.refused("no position on line 3", line=3, close_price="1", closed="2026-12-06")  # blank line
        self.refused("not a whole number", line="2.5", close_price="1", closed="2026-12-06")
        self.refused("not a whole number", line="two", close_price="1", closed="2026-12-06")

    def test_an_already_closed_position_must_be_reopened_first(self):
        self.put(POS_HEADER + "\n" + P_CLOSED)
        self.refused("line 2", "already closed", "Reopen it first", line=2, close_price="195", closed="2026-12-07")

    def test_a_reopen_clears_the_three_cells_and_says_what_it_was(self):
        self.put(POS_HEADER + "\n" + P_CLOSED)
        reply = self.ok(line=2, action="reopen")
        self.assertEqual(self.got(), POS_HEADER + "\n" + STOCK)
        self.assertEqual(reply, f"Reopened line 2 of {PSHOWN}:\n"
                                "long 100 AAPL stock at Questrade, entry 187.50, opened 2026-12-05.\n"
                                "It was closed at 190 on 2026-12-06, profit 250.00.")

    def test_close_reopen_close_again(self):
        self.put(POS_HEADER + "\n" + STOCK)
        self.ok(line=2, close_price="190", closed="2026-12-06")
        self.ok(line=2, action="Reopen")
        self.ok(line=2, action="close", close_price="180", closed="2026-12-07")
        self.assertEqual(self.got(), POS_HEADER + "\n" + STOCK.replace(",open,,,,", ",closed,2026-12-07,180,-750.00,"))

    def test_a_reopen_that_makes_no_sense_is_refused(self):
        self.put(POS_HEADER + "\n" + STOCK + P_CLOSED)
        self.refused("line 2", "already open", line=2, action="reopen")
        self.refused("reopen", "close_price", line=3, action="reopen", close_price="190")
        self.refused("reopen", "closed", line=3, action="reopen", closed="2026-12-06")
        self.refused("line is missing", action="reopen")

    def test_an_unknown_action_is_refused(self):
        self.put(POS_HEADER + "\n" + STOCK)
        self.refused('action "delete"', "close", "reopen", line=2, action="delete", close_price="190")

    def test_there_is_no_way_to_pass_a_profit_or_a_size(self):
        self.put(POS_HEADER + "\n" + STOCK)
        self.ok(line=2, close_price="190", closed="2026-12-06", profit="999", size="50")
        self.assertIn(",100,187.50,closed,2026-12-06,190,250.00,", self.got())
        ctx = FakeCtx()
        self.p.register(ctx)
        self.assertEqual(sorted(ctx.tools["position_close"]["schema"]["parameters"]["properties"]),
                         ["action", "close_price", "closed", "line"])

    def test_a_row_the_code_cannot_read_is_never_changed(self):
        bad = {
            P_OLD: 'type "long call"',
            STOCK.replace(",100,", ",lots,"): 'size "lots"',
            STOCK.replace(",100,", ",0,"): 'size "0"',
            P_CALL.replace(",2,2.35", ",1.5,2.35"): "whole number of contracts",
            STOCK.replace("187.50", "$187.50"): 'entry_price "$187.50"',
            STOCK.replace(",open,", ",pending,"): 'status "pending"',
            STOCK.replace(",open,", ",,"): 'status ""',
            STOCK.replace("2026-12-05", "Dec 5"): 'opened "Dec 5"',
            STOCK.replace("AAPL", ""): "no underlying",
            STOCK.replace("Questrade", ""): "no account",
            "2026-12-05,Questrade,AAPL,stock,100,187.50,open\n": "7 columns, not 13",
        }
        for row, why in bad.items():
            self.put(POS_HEADER + "\n" + row)
            self.refused("line 2 cannot be read", why, line=2, close_price="190", closed="2026-12-06")
            self.refused("line 2 cannot be read", why, line=2, action="reopen")

    def test_a_stored_type_or_status_in_capitals_is_read_and_kept_as_stored(self):
        self.put(POS_HEADER + "\n" + P_CALL.replace(",call,", ", Call ,").replace(",open,", ",Open,"))
        self.assertIn("profit +150.00.", self.ok(line=2, close_price="3.10", closed="2026-12-06"))
        self.assertIn(", Call ,200,2027-01-15,2,2.35,closed,2026-12-06,3.10,150.00,", self.got())

    def test_only_the_one_line_changes(self):
        odd = (POS_HEADER + "\n" + P_OLD + " 2026-01-01 , Old ,X,stock,,,1,1,open,,,,\"a, b\"\n" + STOCK
               + "short,row\n" + P_CLOSED.rstrip("\n"))
        for newline in ("\n", "\r\n"):
            self.put(odd, newline=newline)
            self.ok(line=4, close_price="190", closed="2026-12-06")
            self.assertEqual(self.got(), odd.replace(STOCK, P_CLOSED).replace("\n", newline))
            self.put(odd, newline=newline)
            self.ok(line=6, action="reopen")  # the last line, with no final newline
            self.assertEqual(self.got(), (odd[:-len(P_CLOSED) + 1] + STOCK.rstrip("\n")).replace("\n", newline))

    def test_a_note_with_a_comma_survives_a_close(self):
        self.put(POS_HEADER + "\n" + STOCK.rstrip("\n") + '"swing, tax lot 2"\n')
        self.ok(line=2, close_price="190", closed="2026-12-06")
        self.assertEqual(self.got(), POS_HEADER + "\n" + P_CLOSED.rstrip("\n") + '"swing, tax lot 2"\n')

    def test_the_file_mode_is_kept(self):
        self.put(POS_HEADER + "\n" + STOCK)
        os.chmod(self.ppath, 0o640)
        self.ok(line=2, close_price="190", closed="2026-12-06")
        self.assertEqual(os.stat(self.ppath).st_mode & 0o777, 0o640)

    def test_a_file_that_cannot_be_trusted_is_refused(self):
        self.refused("No positions file yet", PSHOWN, line=2, close_price="190")
        self.refused("No positions file yet")
        self.assertFalse(os.path.exists(os.path.dirname(self.ppath)))
        self.put(POS_HEADER + "\n")
        self.refused("no position on line 2", line=2, close_price="190")
        self.put("a,b,c\n")
        self.refused("header", PSHOWN, line=2, close_price="190")
        self.put(POS_HEADER + "\n2026-12-05,Q,AAPL,stock,,,1,1,open,,,,\"a\nb\"\n")
        self.refused("line break inside a cell", line=2, close_price="190")
        with open(self.ppath, "wb") as f:
            f.write(b"\xff\xfe\n")
        self.refused("UTF-8", line=2, close_price="190")

    def test_a_write_failure_leaves_the_old_file_and_no_temp_file(self):
        self.put(POS_HEADER + "\n" + STOCK)
        real = os.replace

        def broken(*a, **k):
            raise OSError(28, "No space left on device")
        self.p.os.replace = broken
        try:
            self.refused("Could not write", PSHOWN, line=2, close_price="190", closed="2026-12-06")
        finally:
            self.p.os.replace = real
        self.assertEqual(os.listdir(os.path.dirname(self.ppath)), ["positions.csv"])

    def test_no_line_lists_the_open_positions_and_changes_nothing(self):
        text = POS_HEADER + "\n" + STOCK + P_CLOSED + P_WRITTEN + "\n" + P_CRYPTO
        self.put(text)
        self.assertEqual(self.ok(), f"Open positions in {PSHOWN}:\n"
                         "  line 2: long 100 AAPL stock at Questrade, entry 187.50, opened 2026-12-05.\n"
                         "  line 4: short 2 AAPL call 200 expiring 2027-01-15 at Questrade, entry 0.40 per share, "
                         "opened 2026-12-05.\n"
                         "  line 6: long 0.123 BTC crypto at Kraken, entry 60000.10, opened 2026-12-05.\n"
                         "3 open positions.")
        self.assertEqual(self.got(), text)
        self.assertEqual(self.ok(line=""), self.ok())
        self.put(POS_HEADER + "\n" + STOCK)
        self.assertTrue(self.ok().endswith("\n1 open position."))

    def test_the_list_with_none_open(self):
        for text in (POS_HEADER + "\n", POS_HEADER + "\n" + P_CLOSED):
            self.put(text)
            self.assertEqual(self.ok(), f"No open positions in {PSHOWN}.")

    def test_the_list_names_rows_it_cannot_read(self):
        self.put(POS_HEADER + "\n" + P_OLD + STOCK + "short,row\n")
        self.assertEqual(self.ok(), f"Open positions in {PSHOWN}:\n"
                         "  line 3: long 100 AAPL stock at Questrade, entry 187.50, opened 2026-12-05.\n"
                         "1 open position.\n"
                         "Left out, because the code cannot read them:\n"
                         '  line 2: the type "long call" is not one of stock, call, put, crypto.\n'
                         "  line 4: it has 2 columns, not 13.")
        self.put(POS_HEADER + "\n" + P_OLD)
        self.assertEqual(self.ok(), f"No open positions in {PSHOWN} could be read.\n"
                         "Left out, because the code cannot read them:\n"
                         '  line 2: the type "long call" is not one of stock, call, put, crypto.')

    def test_numbers_too_long_to_multiply_exactly_are_refused(self):
        self.put(POS_HEADER + "\n" + P_CRYPTO.replace("0.123", "0." + "1" * 40))
        self.refused("too long", "exactly", line=2, close_price="61234." + "6" * 40, closed="2026-12-06")

    def test_the_bets_and_holdings_files_are_untouched(self):
        self.write(bet())
        self.put(POS_HEADER + "\n" + STOCK)
        self.ok(line=2, close_price="190", closed="2026-12-06")
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["finance", "sports-betting"])
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "finance")), ["positions.csv"])

    def test_the_tool_is_registered_on_telegram_only_and_takes_any_context(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        tool = ctx.tools["position_close"]
        self.assertEqual(tool["default_platforms"], ("telegram",))
        self.assertEqual(tool["toolset"], "aa_records")
        self.assertNotIn("required", tool["schema"]["parameters"])
        self.assertEqual(tool["schema"]["parameters"]["properties"]["action"]["enum"], ["close", "reopen"])
        self.put(POS_HEADER + "\n" + STOCK)
        out = json.loads(tool["handler"]({}, task_id="t", session_id="s"))
        self.assertTrue(out["success"], out)


def closed(row, close_price, profit, day="2026-12-06"):
    """One of the open rows above as a closed row."""
    return row.replace(",open,,,,", f",closed,{day},{close_price},{profit},")


L_STOCK = "long 100 AAPL stock at Questrade, entry 187.50, opened 2026-12-05."
BY_ACCOUNT = "Closed profit by account, added by code. Accounts are not added together:"
LEFT_OUT = "Left out, because the code cannot read or check them:"


class TestPositionsShow(Base):
    """Phase 30 (Casey, 2026-12-10): positions_show lists open and closed positions by code and only
    reads. Closed profit is totalled per account and never across accounts. A closed row counts only
    when its stored profit is the code's own (close - entry) x size, times 100 for a call or put."""

    put, got = TestPositionAdd.put, TestPositionAdd.got

    def setUp(self):
        super().setUp()
        self.ppath = os.path.join(self.tmp.name, "finance", "positions.csv")

    def show(self, *rows):
        if rows:
            self.put(POS_HEADER + "\n" + "".join(rows))
        out = json.loads(self.p.positions_show({}))
        self.assertTrue(out["success"], out)
        self.assertEqual(out["instructions"], self.p.QUOTE)
        return out["reply"]

    def fails(self, *words):
        out = json.loads(self.p.positions_show({}))
        self.assertFalse(out["success"], out)
        self.assertNotIn("reply", out)
        self.assertIn("Do not list any position yourself", out["instructions"])
        for word in words:
            self.assertIn(word, out["error"])
        return out["error"]

    def left_out(self, row, reason):
        """A closed row that cannot be counted is listed with its reason and is in no total."""
        self.assertEqual(self.show(row), f"No positions in {PSHOWN} could be read or checked.\n"
                                         f"{LEFT_OUT}\n  line 2: {reason}.")

    def test_one_open_row(self):
        self.assertEqual(self.show(STOCK), f"Positions from {PSHOWN}, listed by code.\n"
                                           f"Open:\n  line 2: {L_STOCK}\n1 open position.")

    def test_open_rows_in_file_order_with_sign_and_per_share(self):
        self.assertEqual(self.show(STOCK, "\n", P_SHORT, P_WRITTEN, P_PUT, P_CRYPTO),
                         f"Positions from {PSHOWN}, listed by code.\nOpen:\n"
                         f"  line 2: {L_STOCK}\n"
                         "  line 4: short 10 TSLA stock at Questrade, entry 400, opened 2026-12-05.\n"
                         "  line 5: short 2 AAPL call 200 expiring 2027-01-15 at Questrade, entry 0.40 per share, "
                         "opened 2026-12-05.\n"
                         "  line 6: long 1 AAPL put 150 expiring 2027-01-15 at Questrade, entry 1.20 per share, "
                         "opened 2026-12-05.\n"
                         "  line 7: long 0.123 BTC crypto at Kraken, entry 60000.10, opened 2026-12-05.\n"
                         "5 open positions.")

    def test_one_closed_row_gets_its_accounts_total(self):
        self.assertEqual(self.show(P_CLOSED), f"Positions from {PSHOWN}, listed by code.\n"
                         "Open: none.\n"
                         f"Closed:\n  line 2: {L_STOCK} Closed at 190 on 2026-12-06, profit +250.00.\n"
                         "1 closed position.\n"
                         f"{BY_ACCOUNT}\n  Questrade +250.00 on line 2.")

    def test_open_and_closed_mixed(self):
        self.assertEqual(self.show(P_CLOSED, STOCK), f"Positions from {PSHOWN}, listed by code.\n"
                         f"Open:\n  line 3: {L_STOCK}\n1 open position.\n"
                         f"Closed:\n  line 2: {L_STOCK} Closed at 190 on 2026-12-06, profit +250.00.\n"
                         "1 closed position.\n"
                         f"{BY_ACCOUNT}\n  Questrade +250.00 on line 2.")

    def test_only_open_rows_have_no_closed_section_and_no_totals(self):
        reply = self.show(STOCK, P_CRYPTO)
        self.assertNotIn("Closed", reply)
        self.assertNotIn("profit", reply)

    def test_a_gain_and_a_loss_in_one_account_are_summed(self):
        reply = self.show(P_CLOSED, closed(P_SHORT, "410", "-100.00"), closed(P_WRITTEN, "0", "80.00"))
        self.assertIn("  line 3: short 10 TSLA stock at Questrade, entry 400, opened 2026-12-05. "
                      "Closed at 410 on 2026-12-06, profit -100.00.\n", reply)
        self.assertIn("entry 0.40 per share, opened 2026-12-05. Closed at 0 per share on 2026-12-06, "
                      "profit +80.00.\n", reply)
        self.assertTrue(reply.endswith(f"3 closed positions.\n{BY_ACCOUNT}\n  Questrade +230.00 on lines 2, 3, 4."),
                        reply)

    def test_options_count_100_shares_a_contract(self):
        reply = self.show(closed(P_CALL, "3.35", "200.00"), closed(P_PUT, "0.20", "-100.00"))
        self.assertTrue(reply.endswith("  Questrade +100.00 on lines 2, 3."), reply)

    def test_two_accounts_get_two_totals_and_no_grand_total(self):
        reply = self.show(P_CLOSED, closed(P_CRYPTO, "61234.56", "151.83858"))
        self.assertTrue(reply.endswith(f"{BY_ACCOUNT}\n  Questrade +250.00 on line 2.\n"
                                       "  Kraken +151.83858 on line 3."), reply)
        self.assertNotIn("401.83858", reply)

    def test_totals_are_exact_decimals_never_floats(self):
        tiny = "2026-12-05,Kraken,BTC,crypto,,,1,1,open,,,,\n"
        reply = self.show(closed(tiny, "1.1", "0.10"), closed(tiny, "1.2", "0.20"),
                          closed(tiny, "1.0000000000000000001", "0.0000000000000000001"))
        self.assertTrue(reply.endswith("  Kraken +0.3000000000000000001 on lines 2, 3, 4."), reply)

    def test_account_case_is_ignored_and_shown_as_first_written(self):
        reply = self.show(P_CLOSED.replace("Questrade", "questrade TFSA"),
                          closed(P_SHORT, "410", "-100.00").replace("Questrade", " Questrade tfsa "))
        self.assertTrue(reply.endswith(f"{BY_ACCOUNT}\n  questrade TFSA +150.00 on lines 2, 3."), reply)

    def test_a_net_zero_total_and_a_zero_profit_have_no_sign(self):
        reply = self.show(P_CLOSED, closed(P_SHORT, "425", "-250.00"), closed(P_CRYPTO, "60000.10", "0.00"))
        self.assertIn("Closed at 60000.10 on 2026-12-06, profit 0.00.\n", reply)
        self.assertTrue(reply.endswith("  Questrade 0.00 on lines 2, 3.\n  Kraken 0.00 on line 4."), reply)

    def test_a_stored_profit_written_another_way_is_the_same_number(self):
        for stored in ("250", "250.0", "250.000"):
            reply = self.show(closed(STOCK, "190", stored))
            self.assertIn("profit +250.00.\n", reply)
            self.assertTrue(reply.endswith("  Questrade +250.00 on line 2."), reply)

    def test_a_closed_row_the_code_cannot_check_is_left_out(self):
        self.left_out(closed(STOCK, "", "250.00"), 'it is closed but the close_price "" is not a plain number')
        self.left_out(closed(STOCK, "about 190", "250.00"),
                      'it is closed but the close_price "about 190" is not a plain number')
        self.left_out(closed(STOCK, "-190", "250.00"), 'it is closed but the close_price "-190" is not a plain number')
        self.left_out(closed(STOCK, "190", "250.00", day=""),
                      'it is closed but the closed "" is not a date written as YYYY-MM-DD')
        self.left_out(closed(STOCK, "190", "250.00", day="2026-02-30"),
                      'it is closed but the closed "2026-02-30" is not a date written as YYYY-MM-DD')
        self.left_out(closed(STOCK, "190", "250.00", day="2026-12-04"),
                      "the closed date 2026-12-04 is before the opened date 2026-12-05")
        self.left_out(closed(STOCK, "190", ""), 'it is closed but the profit "" is not a plain number')
        self.left_out(closed(STOCK, "190", "+250"), 'it is closed but the profit "+250" is not a plain number')
        self.left_out(closed(STOCK, "190", "a lot"), 'it is closed but the profit "a lot" is not a plain number')

    def test_a_stored_profit_that_differs_from_the_codes_is_left_out_with_both(self):
        self.left_out(closed(STOCK, "190", "240.05"),
                      "the stored profit 240.05 is not the 250.00 the code works out: (190 - 187.50) x 100")
        self.left_out(closed(P_WRITTEN, "0", "-80.00"),
                      "the stored profit -80.00 is not the 80.00 the code works out: (0 - 0.40) x -2 x 100")

    def test_a_left_out_closed_row_is_in_no_total(self):
        reply = self.show(P_CLOSED, closed(P_SHORT, "410", "-90"), STOCK)
        self.assertTrue(reply.endswith(
            f"1 closed position.\n{BY_ACCOUNT}\n  Questrade +250.00 on line 2.\n{LEFT_OUT}\n"
            "  line 3: the stored profit -90 is not the -100.00 the code works out: (410 - 400) x -10."), reply)

    def test_rows_the_code_cannot_read_are_left_out_in_line_order(self):
        reply = self.show(P_OLD, STOCK, "short,row\n", closed(STOCK, "190", "1"),
                          STOCK.replace(",100,", ",lots,"), STOCK.replace("187.50", "cheap"),
                          STOCK.replace(",open,", ",held,"), STOCK.replace("2026-12-05", "Dec 5"))
        self.assertEqual(reply, f"Positions from {PSHOWN}, listed by code.\n"
                         f"Open:\n  line 3: {L_STOCK}\n1 open position.\n{LEFT_OUT}\n"
                         '  line 2: the type "long call" is not one of stock, call, put, crypto.\n'
                         "  line 4: it has 2 columns, not 13.\n"
                         "  line 5: the stored profit 1 is not the 250.00 the code works out: (190 - 187.50) x 100.\n"
                         '  line 6: the size "lots" is not a number other than 0.\n'
                         '  line 7: the entry_price "cheap" is not a plain number.\n'
                         '  line 8: the status "held" is not open or closed.\n'
                         '  line 9: the opened "Dec 5" is not a date written as YYYY-MM-DD.')

    def test_no_file(self):
        self.assertEqual(self.fails(), f"No positions file yet ({PSHOWN}).")
        self.assertFalse(os.path.exists(os.path.dirname(self.ppath)))

    def test_header_only(self):
        for text in (POS_HEADER, POS_HEADER + "\n", POS_HEADER + "\n\n ,,\n"):
            self.put(text)
            self.assertEqual(self.show(), f"No positions in {PSHOWN}.")

    def test_a_wrong_header_a_cell_line_break_and_bad_bytes_fail(self):
        self.put("opened,account\n2026-12-01,Questrade\n")
        self.fails("expected header")
        self.put(POS_HEADER + "\n" + STOCK.replace(",,,,\n", ',,,,"two\nlines"\n'))
        self.fails("line break")
        with open(self.ppath, "wb") as f:
            f.write(POS_HEADER.encode() + b"\n" + STOCK.encode().replace(b"AAPL", b"\xff\xfe"))
        self.fails("UTF-8")

    def test_a_read_changes_nothing(self):
        self.put(POS_HEADER + "\n" + STOCK + P_CLOSED.rstrip("\n"), newline="\r\n")
        before, mtime = self.got(), os.path.getmtime(self.ppath)
        self.assertIn("\r\n", before)
        self.show()
        self.p.command_positions("")
        self.assertEqual(self.got(), before)
        self.assertEqual(os.path.getmtime(self.ppath), mtime)
        self.assertEqual(os.listdir(os.path.dirname(self.ppath)), ["positions.csv"])

    def test_arguments_are_ignored_and_none_is_fine(self):
        self.put(POS_HEADER + "\n" + STOCK)
        for args in (None, {}, {"account": "Kraken"}):
            self.assertIn(f"line 2: {L_STOCK}", json.loads(self.p.positions_show(args))["reply"])

    def test_the_command_is_the_tool_text_and_ignores_extra_words(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        run = ctx.commands["positions"]["handler"]
        want = self.show(STOCK, P_CLOSED)
        self.assertEqual(run("", platform="telegram", session_id="s"), want)
        self.assertEqual(run("open only"), want)
        self.assertEqual(run(), want)
        self.assertEqual(run(None), want)

    def test_the_command_gives_one_plain_sentence_on_a_failure(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.assertEqual(ctx.commands["positions"]["handler"](""), f"No positions file yet ({PSHOWN}).")
        self.put("a,b\n")
        out = ctx.commands["positions"]["handler"]("")
        self.assertIn("header", out)
        self.assertNotIn("{", out)
        self.assertNotIn("\n", out)

    def test_the_tool_handler_takes_any_context(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.put(POS_HEADER + "\n" + STOCK)
        out = ctx.tools["positions_show"]["handler"]({}, task_id="t", session_id="s")
        self.assertIn(f"line 2: {L_STOCK}", json.loads(out)["reply"])

    def test_the_open_list_of_position_close_is_unchanged(self):
        self.put(POS_HEADER + "\n" + STOCK + closed(STOCK, "190", "1"))
        self.assertEqual(json.loads(self.p.position_close({}))["reply"],
                         f"Open positions in {PSHOWN}:\n  line 2: {L_STOCK}\n1 open position.")


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    failed = len(result.failures) + len(result.errors)
    print(f"passed={result.testsRun - failed} failed={failed}")
    raise SystemExit(1 if failed else 0)
