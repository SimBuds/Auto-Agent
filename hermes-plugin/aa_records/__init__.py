"""aa_records: Casey's betting totals, worked out by code from the bets file.

A model's sum cannot be made exact, so the bot calls bets_summary for any
betting record or total, and this code does the arithmetic. It only reads.
Rules (Casey, 2026-12-07, Auto-Agent IMPLEMENT.md Phase 18):
- Odds are American: a whole number, +100 or more, or -100 or less.
- Money is exact decimal. Calculated profit and shown figures are rounded to
  the cent, half up.
- A filled profit cell is what the book paid (a boost or a cash-out can
  differ from the odds), so it is used, and listed when it differs.
- A row the code cannot read is listed with its line and reason and left out
  of the totals. Nothing is guessed.
Tool handlers are called as handler(args, **kwargs) and return a string
(tools/registry.py at v0.23.6).
"""
import csv
import json
import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

TOOLSET = "aa_records"
HEADER = ("date", "book", "sport", "event", "market", "pick", "odds", "stake", "result", "profit", "notes")
RESULTS = ("win", "loss", "push", "void")
GROUPS = ("sport", "book", "market", "month")
SHOWN_PATH = "records/sports-betting/bets.csv"  # the only path a reply names
CENT = Decimal("0.01")
ODDS = re.compile(r"^[+-]?\d+$")
NO_DATE = "(no valid date)"
QUOTE = ("Reply with the `reply` text exactly as given. Do not change, round, add up or add any number. "
         "You may add one short sentence before it.")
FAILED = "Tell the user this plainly. Do not work out any total yourself."


class RecordsError(Exception):
    """The bets file is missing or unreadable, or the request is not one the tool takes."""


class RowError(ValueError):
    """One row cannot be read. The message is the reason shown to Casey."""


def bets_path():
    root = os.environ.get("AA_RECORDS_DIR") or os.path.expanduser("~/records")
    return os.path.join(root, "sports-betting", "bets.csv")


def cents(d):
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def odds_profit(odds, stake):
    """Profit on a win at American odds, to the cent, half up."""
    if odds > 0:
        return cents(stake * odds / 100)
    return cents(stake * 100 / -odds)


def _odds(raw):
    raw = raw.strip()
    if not ODDS.match(raw) or abs(int(raw)) < 100:
        raise RowError(f'odds "{raw}" are not American odds (a whole number, +100 or more, or -100 or less)')
    return int(raw)


def _money(raw, name):
    raw = raw.strip()
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise RowError(f'{name} "{raw}" is not a number') from None
    if not value.is_finite():
        raise RowError(f'{name} "{raw}" is not a number')
    return value


def settle(row):
    """One row to {"result", "stake", "profit", "calculated", "odds_profit"}. Raises RowError."""
    odds = _odds(row["odds"])
    stake = _money(row["stake"], "stake")
    if stake <= 0:
        raise RowError(f'stake "{row["stake"].strip()}" is not more than zero')
    result = row["result"].strip().lower()
    if result and result not in RESULTS:
        raise RowError(f'result "{row["result"].strip()}" is not win, loss, push, void or empty (open)')
    stored = _money(row["profit"], "profit") if row["profit"].strip() else None
    if not result:
        if stored is not None:
            raise RowError("it has a profit but no result")
        return {"result": "open", "stake": stake, "profit": None, "calculated": False, "odds_profit": None}
    calc = {"win": odds_profit(odds, stake), "loss": cents(-stake)}.get(result, Decimal("0.00"))
    if stored is None:
        return {"result": result, "stake": stake, "profit": calc, "calculated": True, "odds_profit": calc}
    return {"result": result, "stake": stake, "profit": stored, "calculated": False, "odds_profit": calc}


def read_bets(path):
    """([(line, row dict)], [(line, reason)]) for every data row. Raises RecordsError."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header is None or tuple(h.strip() for h in header) != HEADER:
                raise RecordsError(f"{SHOWN_PATH} does not start with the expected header: {','.join(HEADER)}")
            rows, skipped = [], []
            for cells in reader:
                if not cells or all(not c.strip() for c in cells):
                    continue
                if len(cells) != len(HEADER):
                    skipped.append((reader.line_num, f"it has {len(cells)} columns, not {len(HEADER)}"))
                    continue
                rows.append((reader.line_num, dict(zip(HEADER, cells))))
    except FileNotFoundError:
        raise RecordsError(f"No bets file yet ({SHOWN_PATH}).") from None
    except UnicodeDecodeError:
        raise RecordsError(f"{SHOWN_PATH} is not UTF-8 text.") from None
    except OSError as e:
        raise RecordsError(f"Could not read {SHOWN_PATH}: {e.strerror}.") from None
    return rows, skipped


def _empty():
    return {"wins": 0, "losses": 0, "pushes": 0, "voids": 0, "stake": Decimal("0"), "profit": Decimal("0"),
            "open": 0, "open_stake": Decimal("0")}


def _add(t, s):
    if s["result"] == "open":
        t["open"] += 1
        t["open_stake"] += s["stake"]
        return
    t[{"win": "wins", "loss": "losses", "push": "pushes", "void": "voids"}[s["result"]]] += 1
    if s["result"] != "void":  # a void's stake was never at risk
        t["stake"] += s["stake"]
    t["profit"] += s["profit"]


def _group_key(row, group_by):
    if group_by == "month":
        try:
            return date.fromisoformat(row["date"].strip()).strftime("%Y-%m")
        except ValueError:
            return NO_DATE
    return row[group_by].strip() or "(blank)"


def summarize(rows, skipped, group_by=None):
    """Totals over the readable rows, and the rows used, calculated, differing and left out."""
    if group_by not in (None,) + GROUPS:
        raise RecordsError(f"group_by must be one of {', '.join(GROUPS)}, got {group_by!r}")
    out = {"total": _empty(), "groups": {}, "used": [], "skipped": list(skipped), "differs": [],
           "calculated": [], "rows": len(rows) + len(skipped)}
    for line, row in rows:
        try:
            s = settle(row)
        except RowError as e:
            out["skipped"].append((line, str(e)))
            continue
        out["used"].append(line)
        if s["calculated"]:
            out["calculated"].append(line)
        elif s["profit"] is not None and s["profit"] != s["odds_profit"]:
            out["differs"].append((line, s["profit"], s["odds_profit"]))
        _add(out["total"], s)
        if group_by:
            _add(out["groups"].setdefault(_group_key(row, group_by), _empty()), s)
    out["skipped"].sort()
    return out


def _signed(d):
    return f"{cents(d):+.2f}"


def _lines(nums):
    return ("line " if len(nums) == 1 else "lines ") + ", ".join(str(n) for n in nums)


def _totals(t):
    ret = f"{_signed(t['profit'] / t['stake'] * 100)}%" if t["stake"] else "n/a"
    voids = f", {t['voids']} void{'' if t['voids'] == 1 else 's'}" if t["voids"] else ""
    if t["open"]:
        open_ = f"{t['open']} open bet{'' if t['open'] == 1 else 's'}, {cents(t['open_stake']):.2f} staked."
    else:
        open_ = "No open bets."
    return (f"{t['wins']}-{t['losses']}-{t['pushes']} (W-L-P){voids}. Settled stake {cents(t['stake']):.2f}, "
            f"profit {_signed(t['profit'])}, return {ret}. {open_}")


def format_summary(s, group_by=None):
    if not s["rows"]:
        return f"No bets recorded yet in {SHOWN_PATH}."
    out = [f"Betting record from {SHOWN_PATH}, worked out by code: {s['rows']} rows, "
           f"{len(s['used'])} counted, {len(s['skipped'])} left out.",
           "Record: " + _totals(s["total"])]
    if group_by:
        out.append(f"By {group_by}:")
        out += [f"  {k}: {_totals(t)}" for k, t in sorted(s["groups"].items(), key=lambda kv: kv[0].lower())]
    if s["used"]:
        out.append(f"Rows used: {_lines(s['used'])}.")
    if s["calculated"]:
        out.append(f"Profit calculated from the odds: {_lines(s['calculated'])} (profit cell empty).")
    for line, stored, calc in s["differs"]:
        out.append(f"Profit cell differs from the odds on line {line}: cell {_signed(stored)}, "
                   f"odds give {_signed(calc)}. The cell is used.")
    if s["skipped"]:
        out.append(f"{len(s['skipped'])} left out, not in any total:")
        out += [f"  line {line}: {why}." for line, why in s["skipped"]]
    return "\n".join(out)


def run(params):
    """One bets_summary call to a JSON string. Never raises for a bad file or request."""
    group_by = (params or {}).get("group_by") or None
    try:
        rows, skipped = read_bets(bets_path())
        reply = format_summary(summarize(rows, skipped, group_by), group_by)
    except RecordsError as e:
        return json.dumps({"success": False, "error": str(e), "instructions": FAILED})
    return json.dumps({"success": True, "reply": reply, "instructions": QUOTE})


SCHEMA = {
    "name": "bets_summary",
    "description": ("Casey's betting record and totals from " + SHOWN_PATH + ", worked out by code: wins, losses, "
                    "pushes, settled stake, profit, return on stake, open bets, and any row left out with the "
                    "reason. Read-only. Use it for every betting record or total. " + QUOTE),
    "parameters": {"type": "object", "properties": {
        "group_by": {"type": "string", "enum": list(GROUPS),
                     "description": "Split the totals by this column (month is from the date). "
                                    "Leave out for the overall totals only."},
    }},
}


def register(ctx):
    def handler(args, **kwargs):
        del kwargs
        return run(args)
    ctx.register_tool(name="bets_summary", toolset=TOOLSET, schema=SCHEMA, handler=handler,
                      default_platforms=("telegram",))
