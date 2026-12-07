"""aa_records: Casey's bets file, read and written by code.

A model's sum cannot be made exact, so the bot calls bets_summary for any
betting record or total, and this code does the arithmetic. It only reads.
bet_add records one bet: every field is checked, one row is added, and no
other byte of the file changes (Phase 20). bet_settle sets the result and
profit of one open bet by its line, or lists the open bets (Phase 22). Both
write that one file only. The slash commands /bets and /open reply with the
same code-written text and no model runs (Phase 23).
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
import io
import json
import os
import re
import tempfile
import threading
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
TEXT_CELLS = ("book", "sport", "event", "market", "pick")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NOT_ADDED = "Tell the user the bet was not recorded, and why. Do not say it was recorded."
NOT_SETTLED = "Tell the user the bet was not settled, and why. Do not say it was settled."

_write_lock = threading.Lock()  # one add at a time, so two calls cannot both read the same old file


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
    out = [f"Betting record from {SHOWN_PATH}, worked out by code: {s['rows']} row{'' if s['rows'] == 1 else 's'}, "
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


def _cell(params, name, required=True):
    """One argument as trimmed text. A number is taken as its text. Raises RowError."""
    raw = params.get(name)
    if raw is None:
        raw = ""
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        raise RowError(f"{name} is not text or a number")
    value = str(raw).strip()
    if required and not value:
        raise RowError(f"{name} is missing")
    if "\n" in value or "\r" in value:
        raise RowError(f"{name} has a line break")
    return value


def _cents_cell(raw, name):
    value = _money(raw, name)
    if value != cents(value):
        raise RowError(f'{name} "{raw}" has more than two decimals')
    return value


def new_row(params, today):
    """bet_add arguments to a row dict as it will be stored. Raises RowError."""
    row = {name: _cell(params, name) for name in TEXT_CELLS}
    row["date"] = _cell(params, "date", required=False) or today.isoformat()
    try:
        if not DATE.match(row["date"]):
            raise ValueError
        date.fromisoformat(row["date"])
    except ValueError:
        raise RowError(f'date "{row["date"]}" is not a date written as YYYY-MM-DD') from None
    row["odds"] = f"{_odds(_cell(params, 'odds')):+d}"
    row["stake"] = f"{_cents_cell(_cell(params, 'stake'), 'stake'):.2f}"
    result = _cell(params, "result", required=False).lower()
    row["result"] = "" if result == "open" else result
    profit = _cell(params, "profit", required=False)
    row["profit"] = f"{_cents_cell(profit, 'profit'):.2f}" if profit else ""
    row["notes"] = _cell(params, "notes", required=False)
    settle(row)  # the summary's own check, so a row recorded here is a row it can count
    return row


def _same_bet(row):
    """A row's cells with odds, stake and profit in one spelling, to spot a bet already recorded."""
    out = []
    for name in HEADER:
        cell = row[name].strip()
        try:
            if name == "odds":
                cell = int(cell)
            elif name in ("stake", "profit") and cell:
                cell = Decimal(cell)
            elif name == "result":
                cell = cell.lower()
        except (ValueError, InvalidOperation):
            pass
        out.append(cell)
    return out


def append_bet(path, row):
    """Add one row to the end of the bets file and return its line number. Every existing byte
    is kept. Raises RecordsError when the file cannot be trusted or written, RowError for a
    bet that is already there."""
    try:
        if os.path.exists(path):
            for line, old in read_bets(path)[0]:
                if _same_bet(old) == _same_bet(row):
                    raise RowError(f"the same bet is already on line {line}. If it is a second bet, "
                                   "add a note that tells them apart")
            with open(path, "rb") as f:
                data = f.read()
            mode = os.stat(path).st_mode & 0o777
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data, mode = ",".join(HEADER).encode(), 0o600
    except OSError as e:
        raise RecordsError(f"Could not read {SHOWN_PATH}: {e.strerror}.") from None
    if not data.endswith(b"\n"):
        data += b"\n"
    _write(path, data + _csv_line(row, b"\n"), mode)
    return data.count(b"\n") + 1


def _csv_line(row, ending):
    text = io.StringIO()
    csv.writer(text, lineterminator="").writerow([row[name] for name in HEADER])
    return text.getvalue().encode() + ending


def _write(path, data, mode):
    """Replace the bets file with data. The file is the old one or the new one, never half of
    each, and no temp file is left behind. Raises RecordsError."""
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".bets.", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError as e:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)
        raise RecordsError(f"Could not write {SHOWN_PATH}: {e.strerror}.") from None


def format_added(line, row):
    return f"Recorded on line {line} of {SHOWN_PATH}:\n" + _shown(row)


def _shown(row):
    """One row cell by cell as stored, then what its profit is or would be."""
    s = settle(row)
    out = [f"  {name}: {row[name].strip()}" for name in HEADER[:8]]
    out.append(f"  result: {s['result']}")
    if row["profit"].strip():
        out.append(f"  profit: {_signed(s['profit'])}")
    if row["notes"].strip():
        out.append(f"  notes: {row['notes'].strip()}")
    if s["result"] == "open":
        out.append(f"Open bet. A win pays {_signed(odds_profit(_odds(row['odds']), s['stake']))}.")
    elif s["calculated"]:
        out.append(f"Profit {_signed(s['profit'])}, calculated from the odds (no profit given).")
    elif s["profit"] != s["odds_profit"]:
        out.append(f"The odds give {_signed(s['odds_profit'])}. The profit given is used.")
    return "\n".join(out)


def add(params, today=None):
    """One bet_add call to a JSON string. Never raises for a bad bet or file."""
    try:
        row = new_row(params or {}, today or date.today())
        with _write_lock:
            line = append_bet(bets_path(), row)
    except (RowError, RecordsError) as e:
        return json.dumps({"success": False, "error": str(e).rstrip(".") + ".", "instructions": NOT_ADDED})
    return json.dumps({"success": True, "reply": format_added(line, row), "instructions": QUOTE})


def _open_bets(rows):
    """[(line, row, stake)] for every readable open bet, in file order."""
    out = []
    for line, row in rows:
        try:
            s = settle(row)
        except RowError:
            continue
        if s["result"] == "open":
            out.append((line, row, s["stake"]))
    return out


def format_open(found):
    if not found:
        return f"No open bets in {SHOWN_PATH}."
    out = [f"Open bets in {SHOWN_PATH}:"]
    for line, row, stake in found:
        cells = ", ".join(row[name].strip() for name in HEADER[:7])
        out.append(f"  line {line}: {cells}, stake {cents(stake):.2f}")
    total = cents(sum((stake for _, _, stake in found), Decimal("0")))
    out.append(f"{len(found)} open bet{'' if len(found) == 1 else 's'}, {total:.2f} staked.")
    return "\n".join(out)


def change_row(path, line, result, profit):
    """Set the result and profit cells of the bet on one line. Every other line is kept byte for
    byte. Returns (the row's old settle(), the new row). Raises RowError or RecordsError."""
    rows, skipped = read_bets(path)
    if line == 1:
        raise RowError("line 1 is the header, not a bet")
    for bad, why in skipped:
        if bad == line:
            raise RowError(f"line {line} cannot be read: {why}")
    row = dict(rows).get(line)
    if row is None:
        raise RowError(f"there is no bet on line {line}")
    if any("\n" in cell or "\r" in cell for cell in row.values()):
        raise RowError(f"the bet ending on line {line} has a line break inside a cell. Fix it by hand")
    try:
        before = settle(row)
    except RowError as e:
        raise RowError(f"line {line} cannot be read: {e}") from None
    if result == "open":
        if before["result"] == "open":
            raise RowError(f"the bet on line {line} is already open")
    elif before["result"] != "open":
        raise RowError(f"the bet on line {line} is already settled as {before['result']}. "
                       "Set it to open first to change it")
    new = dict(row, result="" if result == "open" else result,
               profit=f"{_cents_cell(profit, 'profit'):.2f}" if profit else "")
    settle(new)
    try:
        with open(path, "rb") as f:
            lines = f.read().splitlines(keepends=True)
        mode = os.stat(path).st_mode & 0o777
    except OSError as e:
        raise RecordsError(f"Could not read {SHOWN_PATH}: {e.strerror}.") from None
    old = lines[line - 1]
    if next(csv.reader([old.decode()]), None) != [row[name] for name in HEADER]:
        # The line about to be replaced is not the row that was checked. Never write on a guess.
        raise RecordsError(f"Line {line} of {SHOWN_PATH} did not match the bet read from it. Nothing was changed.")
    lines[line - 1] = _csv_line(new, old[len(old.rstrip(b"\r\n")):])
    _write(path, b"".join(lines), mode)
    return before, new


def format_settled(line, before, row):
    if row["result"]:
        return f"Settled line {line} of {SHOWN_PATH}:\n" + _shown(row)
    return (f"Reopened line {line} of {SHOWN_PATH}:\n" + _shown(row)
            + f"\nIt was {before['result']}, profit {_signed(before['profit'])}.")


def settle_bet(params):
    """One bet_settle call to a JSON string. Never raises for a bad request or file."""
    params = params or {}
    try:
        line = _cell(params, "line", required=False)
        if not line:
            reply = format_open(_open_bets(read_bets(bets_path())[0]))
        else:
            if not re.fullmatch(r"-?\d+", line):
                raise RowError(f'line "{line}" is not a whole number')
            line = int(line)
            result = _cell(params, "result").lower()
            profit = _cell(params, "profit", required=False)
            with _write_lock:
                before, row = change_row(bets_path(), line, result, profit)
            reply = format_settled(line, before, row)
    except (RowError, RecordsError) as e:
        return json.dumps({"success": False, "error": str(e).rstrip(".") + ".", "instructions": NOT_SETTLED})
    return json.dumps({"success": True, "reply": reply, "instructions": QUOTE})


BETS_USAGE = "Usage: /bets, or " + ", ".join(f"/bets {g}" for g in GROUPS) + "."


def _plain(result):
    """A tool's JSON result as the text a slash command replies with."""
    data = json.loads(result)
    return data["reply"] if data["success"] else data["error"]


def command_bets(raw_args=""):
    """/bets [sport|book|market|month]: the bets_summary text. Reads only."""
    word = (raw_args or "").strip().lower()
    if word.endswith("s") and word[:-1] in GROUPS:  # "/bets sports" means sport
        word = word[:-1]
    if word and word not in GROUPS:
        return BETS_USAGE
    return _plain(run({"group_by": word}))


def command_open():
    """/open: the open bets and their lines. Reads only."""
    return _plain(settle_bet({}))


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


def _text(what):
    return {"type": "string", "description": what}


ADD_SCHEMA = {
    "name": "bet_add",
    "description": ("Record one bet Casey has just told you about in " + SHOWN_PATH + ". The code checks every "
                    "field and adds one row. It is the only way to record a bet. Pass each value as Casey gave "
                    "it, and ask Casey for any required value that is missing instead of guessing it. " + QUOTE),
    "parameters": {"type": "object", "required": list(TEXT_CELLS) + ["odds", "stake"], "properties": {
        "date": _text("The day the bet was placed, YYYY-MM-DD. Leave out for today."),
        "book": _text("The sportsbook, for example Bet365 or theScore."),
        "sport": _text("The sport or league, for example NHL."),
        "event": _text("The game or event, for example MTL at TOR."),
        "market": _text("The kind of bet, for example moneyline, spread, total or parlay."),
        "pick": _text("What Casey bet on."),
        "odds": _text("American odds as Casey gave them, for example +150 or -110. Never decimal odds."),
        "stake": _text("The amount staked, for example 20 or 12.50."),
        "result": {"type": "string", "enum": list(RESULTS) + ["open"],
                   "description": "Only when the bet is already settled. Leave out for an open bet."},
        "profit": _text("Only with a result, and only when Casey states what the book paid: the profit or "
                        "loss, for example 45 or -20. Leave out to have it worked out from the odds."),
        "notes": _text("Any note Casey gave. Leave out if none."),
    }},
}


SETTLE_SCHEMA = {
    "name": "bet_settle",
    "description": ("Set the result of one open bet in " + SHOWN_PATH + ", by its line number. It is the only way "
                    "to settle a bet. Call it with no line to list the open bets and their line numbers, and do "
                    "that first unless the line is already known from this chat. Never guess a line. Settle a "
                    "bet only when Casey says how it ended. " + QUOTE),
    "parameters": {"type": "object", "properties": {
        "line": {"type": "integer", "description": "The bet's line in the file, as the list and bet_add show it. "
                                                   "Leave out to list the open bets."},
        "result": {"type": "string", "enum": list(RESULTS) + ["open"],
                   "description": "How the bet ended. open undoes a settled bet, clearing its result and profit."},
        "profit": _text("Only when Casey states what the book paid and it is not what the odds give (a boost or "
                        "a cash-out): the profit or loss, for example 45 or -7.50. Leave out otherwise."),
    }},
}


def register(ctx):
    def summary_handler(args, **kwargs):
        del kwargs
        return run(args)

    def add_handler(args, **kwargs):
        del kwargs
        return add(args)
    ctx.register_tool(name="bets_summary", toolset=TOOLSET, schema=SCHEMA, handler=summary_handler,
                      default_platforms=("telegram",))

    def settle_handler(args, **kwargs):
        del kwargs
        return settle_bet(args)
    ctx.register_tool(name="bet_add", toolset=TOOLSET, schema=ADD_SCHEMA, handler=add_handler,
                      default_platforms=("telegram",))
    ctx.register_tool(name="bet_settle", toolset=TOOLSET, schema=SETTLE_SCHEMA, handler=settle_handler,
                      default_platforms=("telegram",))

    # Slash commands are called as handler(raw_args, **context) and their text is the reply
    # (hermes_cli/plugin_command_dispatch.py at v0.23.6). A hint that starts with "<" would
    # keep a command out of Telegram's menu.
    def on_bets(raw_args="", **kwargs):
        del kwargs
        return command_bets(raw_args)

    def on_open(raw_args="", **kwargs):
        del raw_args, kwargs
        return command_open()
    ctx.register_command("bets", on_bets, description="Your betting record and totals. No AI.",
                         args_hint="[sport|book|market|month]")
    ctx.register_command("open", on_open, description="Your open bets and their line numbers. No AI.")
