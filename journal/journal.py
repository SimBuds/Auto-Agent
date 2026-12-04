#!/usr/bin/env python3
"""Casey's local journal of bets and trades, in one SQLite file on the PC.

    python3 journal/journal.py bet --book Bet365 --event "A v B" --selection A --odds 2.5 --stake 10
    python3 journal/journal.py settle bet 1 --result win
    python3 journal/journal.py trade --account Questrade --lane stock --symbol XYZ --side long --qty 10 --price 50
    python3 journal/journal.py settle trade 1 --price 55
    python3 journal/journal.py report

The file is private data. It lives outside the repo, is never uploaded, and
nothing here uses the network (AGENTS.md, "Only public data leaves the PC").
"""
import argparse
import datetime
import decimal
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_VERSION = 1
DEFAULT_DB = "~/.local/share/auto-agent/journal.db"
BET_RESULTS = ("win", "loss", "push", "void")
LANES = ("stock", "option", "crypto")
SIDES = ("long", "short")

SUMMARY_SQL = """
SELECT lane, currency,
       COUNT(*)          AS settled,
       SUM(won)          AS wins,
       SUM(stake_cents)  AS staked_cents,
       SUM(profit_cents) AS profit_cents,
       -- weighted: total profit over total stake, never the average of per-bet returns
       100.0 * SUM(profit_cents) / SUM(stake_cents) AS roi_pct
FROM settled
GROUP BY lane, currency
ORDER BY lane, currency
"""

RUNNING_SQL = """
WITH daily AS (
    SELECT currency, settled_on, SUM(profit_cents) AS day_cents
    FROM settled
    GROUP BY currency, settled_on
)
SELECT settled_on, currency, day_cents,
       SUM(day_cents) OVER (PARTITION BY currency ORDER BY settled_on) AS running_cents
FROM daily
ORDER BY currency, settled_on
"""


class JournalError(Exception):
    """A refused entry or a file this code cannot use. The message is shown as is."""


def db_path(flag):
    return flag or os.environ.get("AA_JOURNAL_DB") or os.path.expanduser(DEFAULT_DB)


def open_db(path):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    if not os.path.exists(path):
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    migrate(conn)
    return conn


def migrate(conn):
    """Bring the file to SCHEMA_VERSION. Returns how many versions were applied."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise JournalError(f"journal file is version {version}, this code knows {SCHEMA_VERSION}")
    if version == SCHEMA_VERSION:
        return 0
    with open(os.path.join(HERE, "schema.sql"), encoding="utf-8") as f:
        conn.executescript("BEGIN;\n" + f.read() + f"\nPRAGMA user_version = {SCHEMA_VERSION};\nCOMMIT;")
    return SCHEMA_VERSION - version


def _date(value):
    if value is None:
        return datetime.date.today().isoformat()
    try:
        return datetime.date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise JournalError(f"date must be YYYY-MM-DD, got {value!r}") from None


def _number(name, value, minimum, above=True):
    try:
        number = decimal.Decimal(str(value))
    except decimal.InvalidOperation:
        raise JournalError(f"{name} must be a number, got {value!r}") from None
    if not number.is_finite() or number < minimum or (above and number == minimum):
        raise JournalError(f"{name} must be {'above' if above else 'at least'} {minimum}, got {value!r}")
    return number


def _cents(name, value, above=True):
    cents = _number(name, value, 0, above) * 100
    if cents != cents.to_integral_value():
        raise JournalError(f"{name} has more than two decimals: {value!r}")
    return int(cents)


def _choice(name, value, allowed):
    if value not in allowed:
        raise JournalError(f"{name} must be one of {', '.join(allowed)}, got {value!r}")
    return value


def _currency(value):
    if not (isinstance(value, str) and len(value) == 3 and value.isalpha() and value.isupper()):
        raise JournalError(f"currency must be three capital letters such as CAD, got {value!r}")
    return value


def add_bet(conn, *, date, book, event, selection, odds, stake, sport=None, currency="CAD", note=None):
    row = (_date(date), book, sport, event, selection, float(_number("odds", odds, 1)),
           _cents("stake", stake), _currency(currency), note)
    with conn:
        return conn.execute(
            "INSERT INTO bets (placed_on, book, sport, event, selection, odds, stake_cents, currency, note)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row).lastrowid


def add_trade(conn, *, date, account, lane, symbol, side, quantity, price, multiplier="1", fees="0",
              currency="CAD", note=None):
    mult = _number("multiplier", multiplier, 0)
    if mult != mult.to_integral_value():
        raise JournalError(f"multiplier must be a whole number, got {multiplier!r}")
    row = (_date(date), account, _choice("lane", lane, LANES), symbol, _choice("side", side, SIDES),
           float(_number("quantity", quantity, 0)), int(mult), float(_number("price", price, 0)),
           _cents("fees", fees, above=False), _currency(currency), note)
    with conn:
        return conn.execute(
            "INSERT INTO trades (opened_on, account, lane, symbol, side, quantity, multiplier, open_price,"
            " fees_cents, currency, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row).lastrowid


def _open_row(conn, table, row_id, opened_col, done_col, date):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    kind = table[:-1]
    if row is None:
        raise JournalError(f"no {kind} {row_id}")
    if row[done_col] is not None:
        raise JournalError(f"{kind} {row_id} is already settled ({row[done_col]})")
    if date < row[opened_col]:
        raise JournalError(f"{kind} {row_id} was opened on {row[opened_col]}, after {date}")
    return row


def settle_bet(conn, bet_id, result, *, date=None):
    _choice("result", result, BET_RESULTS)
    date = _date(date)
    with conn:
        row = _open_row(conn, "bets", bet_id, "placed_on", "settled_on", date)
        stake = row["stake_cents"]
        payout = {"win": round(stake * row["odds"]), "loss": 0}.get(result, stake)
        conn.execute("UPDATE bets SET result = ?, payout_cents = ?, settled_on = ? WHERE id = ?",
                     (result, payout, date, bet_id))
    return payout - stake


def close_trade(conn, trade_id, *, price, date=None, fees="0"):
    close = float(_number("price", price, 0, above=False))
    extra = _cents("fees", fees, above=False)
    date = _date(date)
    with conn:
        _open_row(conn, "trades", trade_id, "opened_on", "closed_on", date)
        conn.execute("UPDATE trades SET close_price = ?, closed_on = ?, fees_cents = fees_cents + ?"
                     " WHERE id = ?", (close, date, extra, trade_id))
    return conn.execute("SELECT profit_cents FROM settled WHERE kind = 'trade' AND id = ?",
                        (trade_id,)).fetchone()[0]


def report(conn):
    return {
        "summary": [dict(r) for r in conn.execute(SUMMARY_SQL)],
        "running": [dict(r) for r in conn.execute(RUNNING_SQL)],
        "open": {
            "bets": conn.execute("SELECT COUNT(*) FROM bets WHERE result IS NULL").fetchone()[0],
            "trades": conn.execute("SELECT COUNT(*) FROM trades WHERE close_price IS NULL").fetchone()[0],
        },
    }


def _money(cents):
    return f"{cents / 100:,.2f}"


def _print_report(rep):
    if not rep["summary"]:
        print("Nothing settled yet.")
    else:
        print(f"{'lane':<8}{'cur':<5}{'settled':>8}{'wins':>6}{'staked':>12}{'profit':>12}{'ROI':>9}")
        for r in rep["summary"]:
            bet = r["staked_cents"] is not None
            print(f"{r['lane']:<8}{r['currency']:<5}{r['settled']:>8}"
                  f"{r['wins'] if bet else '':>6}{_money(r['staked_cents']) if bet else '':>12}"
                  f"{_money(r['profit_cents']):>12}{format(r['roi_pct'], '.1f') + '%' if bet else '':>9}")
        print(f"\n{'date':<12}{'cur':<5}{'day':>12}{'running':>12}")
        for r in rep["running"]:
            print(f"{r['settled_on']:<12}{r['currency']:<5}{_money(r['day_cents']):>12}"
                  f"{_money(r['running_cents']):>12}")
    print(f"\nOpen: {rep['open']['bets']} bets, {rep['open']['trades']} trades.")


def _parser():
    p = argparse.ArgumentParser(description="Local journal of bets and trades.")
    p.add_argument("--db", help=f"journal file (default: AA_JOURNAL_DB, then {DEFAULT_DB})")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("bet", help="record a bet")
    b.add_argument("--date", help="YYYY-MM-DD, default today")
    for name in ("book", "event", "selection", "odds", "stake"):
        b.add_argument(f"--{name}", required=True)
    b.add_argument("--sport")
    b.add_argument("--currency", default="CAD")
    b.add_argument("--note")

    t = sub.add_parser("trade", help="record an opened trade")
    t.add_argument("--date", help="YYYY-MM-DD, default today")
    for name in ("account", "lane", "symbol", "side", "qty", "price"):
        t.add_argument(f"--{name}", required=True)
    t.add_argument("--multiplier", default="1", help="100 for a standard option contract")
    t.add_argument("--fees", default="0")
    t.add_argument("--currency", default="CAD")
    t.add_argument("--note")

    s = sub.add_parser("settle", help="settle a bet or close a trade").add_subparsers(dest="kind", required=True)
    sb = s.add_parser("bet")
    sb.add_argument("id", type=int)
    sb.add_argument("--result", required=True, choices=BET_RESULTS)
    sb.add_argument("--date")
    st = s.add_parser("trade")
    st.add_argument("id", type=int)
    st.add_argument("--price", required=True)
    st.add_argument("--fees", default="0", help="closing fees, added to the opening fees")
    st.add_argument("--date")

    sub.add_parser("report", help="results by lane and a running total")
    return p


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        conn = open_db(db_path(args.db))
        try:
            if args.command == "bet":
                new = add_bet(conn, date=args.date, book=args.book, event=args.event, selection=args.selection,
                              odds=args.odds, stake=args.stake, sport=args.sport, currency=args.currency,
                              note=args.note)
                print(f"bet {new} recorded")
            elif args.command == "trade":
                new = add_trade(conn, date=args.date, account=args.account, lane=args.lane, symbol=args.symbol,
                                side=args.side, quantity=args.qty, price=args.price,
                                multiplier=args.multiplier, fees=args.fees, currency=args.currency,
                                note=args.note)
                print(f"trade {new} recorded")
            elif args.command == "settle" and args.kind == "bet":
                print(f"bet {args.id} settled: {_money(settle_bet(conn, args.id, args.result, date=args.date))}")
            elif args.command == "settle":
                profit = close_trade(conn, args.id, price=args.price, date=args.date, fees=args.fees)
                print(f"trade {args.id} closed: {_money(profit)}")
            else:
                _print_report(report(conn))
        finally:
            conn.close()
    except (JournalError, sqlite3.Error, OSError) as exc:
        print(f"journal: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
