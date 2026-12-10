"""aa_records: Casey's bets file, read and written by code.

A model's sum cannot be made exact, so the bot calls bets_summary for any
betting record or total, and this code does the arithmetic. It only reads.
bet_add records one bet: every field is checked, one row is added, and no
other byte of the file changes (Phase 20). bet_settle sets the result and
profit of one open bet by its line, or lists the open bets (Phase 22). Both
write that one file only. The slash commands /bets and /open reply with the
same code-written text and no model runs (Phase 23). holding_set records one
holding in ~/records/finance/holdings.csv: the same asset at the same place
replaces its row, amount 0 removes it, and no other byte changes (Phase 24,
Casey 2026-12-08). holdings_show and /holdings list that file by code and
only read (Phase 27). position_add records one opened position in
~/records/finance/positions.csv: a stock, call, put or crypto position, with a
negative size for a short or a written option, added as one row (Phase 28).
position_close closes or reopens one by its line, with the profit worked out
by code (Phase 29). positions_show and /positions list that file by code and
only read: open rows, closed rows whose stored profit the code can confirm,
and closed profit per account, never across accounts, because the file has no
currency column (Phase 30, Casey 2026-12-10).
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
from decimal import Decimal, Inexact, InvalidOperation, ROUND_HALF_UP, localcontext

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


def _write(path, data, mode, shown=SHOWN_PATH, prefix=".bets."):
    """Replace a records file with data. The file is the old one or the new one, never half of
    each, and no temp file is left behind. Raises RecordsError."""
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=prefix, suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError as e:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)
        raise RecordsError(f"Could not write {shown}: {e.strerror}.") from None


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


HOLD_HEADER = ("updated", "asset", "amount", "held_at", "avg_cost", "notes")
HOLD_SHOWN = "records/finance/holdings.csv"
# Stored as typed, so no digit is rounded away: plain digits with an optional decimal part.
PLAIN_NUMBER = re.compile(r"^[0-9]+(\.[0-9]+)?$")
NOT_HELD = "Tell the user the holding was not recorded, changed or removed, and why. Do not say it was."


def holdings_path():
    root = os.environ.get("AA_RECORDS_DIR") or os.path.expanduser("~/records")
    return os.path.join(root, "finance", "holdings.csv")


def _plain_number(params, name, required):
    value = _cell(params, name, required=required)
    if value and not PLAIN_NUMBER.match(value):
        raise RowError(f'{name} "{value}" is not a plain number such as 0.5 or 1200 (no sign, comma or exponent)')
    return value


def new_holding(params, today):
    """holding_set arguments to a row dict as it will be stored. Raises RowError."""
    row = {"asset": _cell(params, "asset"), "amount": _plain_number(params, "amount", True),
           "held_at": _cell(params, "held_at"), "avg_cost": _plain_number(params, "avg_cost", False),
           "notes": _cell(params, "notes", required=False)}
    row["updated"] = _date_cell(params, "updated", today.isoformat())
    return row


def _date_cell(params, name, default=None):
    """A real date as YYYY-MM-DD, or the default when left out. No default means required."""
    value = _cell(params, name, required=default is None) or default
    try:
        if not DATE.match(value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise RowError(f'{name} "{value}" is not a date written as YYYY-MM-DD') from None
    return value


def _holding_shown(row):
    out = f"{row['asset']} {row['amount']} at {row['held_at']}, updated {row['updated']}"
    if row["avg_cost"]:
        out += f", average cost {row['avg_cost']}"
    if row["notes"]:
        out += f", note: {row['notes']}"
    return out + "."


def _read_table(path, header, shown, what):
    """(the file's lines as bytes, [cells per line]) with the header checked. Raises RecordsError."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        records = list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))
    except FileNotFoundError:
        raise RecordsError(f"No {what} file yet ({shown}).") from None
    except UnicodeDecodeError:
        raise RecordsError(f"{shown} is not UTF-8 text.") from None
    except OSError as e:
        raise RecordsError(f"Could not read {shown}: {e.strerror}.") from None
    except csv.Error as e:
        raise RecordsError(f"{shown} cannot be read as a table: {e}.") from None
    if not records or tuple(h.strip().lstrip("\ufeff") for h in records[0]) != header:
        raise RecordsError(f"{shown} does not start with the expected header: {','.join(header)}")
    lines = data.splitlines(keepends=True)
    if len(lines) != len(records):
        # Line numbers would no longer point at rows. Never write on a guess.
        raise RecordsError(f"{shown} has a line break inside a cell. Fix it by hand. Nothing was changed.")
    return lines, records


def read_holdings(path):
    return _read_table(path, HOLD_HEADER, HOLD_SHOWN, "holdings")


def set_holding(path, row):
    """Record, replace or remove one holding. Every other line is kept byte for byte. Returns
    (what was done, the line, the old row or None). Raises RowError or RecordsError."""
    remove = Decimal(row["amount"]) == 0
    none_to_remove = RowError(f"there is no {row['asset']} at {row['held_at']} in {HOLD_SHOWN} to remove")
    if not os.path.exists(path):
        if remove:
            raise none_to_remove
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
        except OSError as e:
            raise RecordsError(f"Could not write {HOLD_SHOWN}: {e.strerror}.") from None
        lines, records, mode = [",".join(HOLD_HEADER).encode() + b"\n"], [list(HOLD_HEADER)], 0o600
    else:
        lines, records = read_holdings(path)
        try:
            mode = os.stat(path).st_mode & 0o777
        except OSError as e:
            raise RecordsError(f"Could not read {HOLD_SHOWN}: {e.strerror}.") from None

    def key(asset, held_at):
        return asset.strip().casefold(), held_at.strip().casefold()
    found = [n for n, cells in enumerate(records[1:], start=2)
             if len(cells) == len(HOLD_HEADER) and key(cells[1], cells[3]) == key(row["asset"], row["held_at"])]
    if len(found) > 1:
        raise RowError(f"{row['asset']} at {row['held_at']} is on lines {' and '.join(map(str, found))} of "
                       f"{HOLD_SHOWN}. Fix it by hand so it is on one line. Nothing was changed")
    text = io.StringIO()
    csv.writer(text, lineterminator="").writerow([row[name] for name in HOLD_HEADER])
    new = text.getvalue().encode()
    old = None
    if found:
        line = found[0]
        old = {name: cell.strip() for name, cell in zip(HOLD_HEADER, records[line - 1])}
        was = lines[line - 1]
        if remove:
            del lines[line - 1]
        else:
            lines[line - 1] = new + was[len(was.rstrip(b"\r\n")):]
        done = "Removed" if remove else "Updated"
    else:
        if remove:
            raise none_to_remove
        ending = b"\r\n" if lines[0].endswith(b"\r\n") else b"\n"
        if not lines[-1].endswith((b"\n", b"\r")):
            lines[-1] += ending
        lines.append(new + ending)
        line, done = len(lines), "Recorded on"
    _write(path, b"".join(lines), mode, shown=HOLD_SHOWN, prefix=".holdings.")
    return done, line, old


def format_holding(done, line, row, old):
    head = f"{done} line {line} of {HOLD_SHOWN}:\n"
    if done == "Removed":
        return head + _holding_shown(old)
    return head + _holding_shown(row) + (f"\nIt was: {_holding_shown(old)}" if old else "")


def holding_set(params, today=None):
    """One holding_set call to a JSON string. Never raises for a bad request or file."""
    try:
        row = new_holding(params or {}, today or date.today())
        with _write_lock:
            done, line, old = set_holding(holdings_path(), row)
    except (RowError, RecordsError) as e:
        return json.dumps({"success": False, "error": str(e).rstrip(".") + ".", "instructions": NOT_HELD})
    return json.dumps({"success": True, "reply": format_holding(done, line, row, old), "instructions": QUOTE})


def list_holdings(records):
    """([(line, row dict)], [(line, reason)]) for every data row of read_holdings()'s records."""
    rows, skipped = [], []
    for line, cells in enumerate(records[1:], start=2):
        if not cells or all(not c.strip() for c in cells):
            continue
        if len(cells) != len(HOLD_HEADER):
            skipped.append((line, f"it has {len(cells)} columns, not {len(HOLD_HEADER)}"))
            continue
        row = {name: cell.strip() for name, cell in zip(HOLD_HEADER, cells)}
        if not row["asset"]:
            skipped.append((line, "it has no asset"))
        elif not PLAIN_NUMBER.match(row["amount"]):
            skipped.append((line, f'the amount "{row["amount"]}" is not a plain number'))
        elif not row["held_at"]:
            skipped.append((line, "it does not say where it is held"))
        else:
            rows.append((line, row))
    return rows, skipped


def format_holdings(rows, skipped):
    """The whole holdings_show reply. Amounts are added as exact decimals, never as floats."""
    if not rows and not skipped:
        return f"No holdings in {HOLD_SHOWN}."
    if rows:
        out = [f"Holdings from {HOLD_SHOWN}, listed by code: {len(rows)} row{'' if len(rows) == 1 else 's'}."]
        out += [f"  line {line}: {_holding_shown(row)}" for line, row in rows]
    else:
        out = [f"No holdings in {HOLD_SHOWN} could be read."]
    by_asset, by_place = {}, {}
    for line, row in rows:
        asset = by_asset.setdefault(row["asset"].casefold(), {"name": row["asset"], "sum": Decimal("0"), "lines": []})
        asset["sum"] += Decimal(row["amount"])
        asset["lines"].append(line)
        place = by_place.setdefault((row["asset"].casefold(), row["held_at"].casefold()),
                                    {"name": f"{row['asset']} at {row['held_at']}", "lines": []})
        place["lines"].append(line)
    totals = [f"  {a['name']} {a['sum']:f} on {_lines(a['lines'])}." for a in by_asset.values() if len(a["lines"]) > 1]
    if totals:
        out += ["Totals for assets on more than one line:"] + totals
    if skipped:
        out += ["Left out:"] + [f"  line {line}: {why}." for line, why in skipped]
    twice = [f"  {p['name']} on {_lines(p['lines'])}." for p in by_place.values() if len(p["lines"]) > 1]
    if twice:
        out += ["On more than one line, so fix the file by hand:"] + twice
    return "\n".join(out)


def holdings_show(params=None):
    """One holdings_show call to a JSON string. Reads only. Never raises for a bad file."""
    del params
    try:
        reply = format_holdings(*list_holdings(read_holdings(holdings_path())[1]))
    except RecordsError as e:
        return json.dumps({"success": False, "error": str(e).rstrip(".") + ".",
                           "instructions": "Tell the user this plainly. Do not list any holding yourself."})
    return json.dumps({"success": True, "reply": reply, "instructions": QUOTE})


def command_holdings(raw_args=""):
    """/holdings: the holdings_show text. Reads only."""
    del raw_args
    return _plain(holdings_show())


POS_HEADER = ("opened", "account", "underlying", "type", "strike", "expiry", "size", "entry_price", "status",
              "closed", "close_price", "profit", "notes")
POS_SHOWN = "records/finance/positions.csv"
POS_TYPES = ("stock", "call", "put", "crypto")
OPTIONS = ("call", "put")
SIGNED_NUMBER = re.compile(r"^-?[0-9]+(\.[0-9]+)?$")
NOT_OPENED = "Tell the user the position was not recorded, and why. Do not say it was recorded."
# What makes two open rows the same position. A note tells two real ones apart.
POS_SAME = ("opened", "account", "underlying", "type", "strike", "expiry", "size", "entry_price", "notes")


def positions_path():
    root = os.environ.get("AA_RECORDS_DIR") or os.path.expanduser("~/records")
    return os.path.join(root, "finance", "positions.csv")


def new_position(params, today):
    """position_add arguments to a row dict as it will be stored. Raises RowError."""
    row = dict.fromkeys(POS_HEADER, "")
    row["account"], row["underlying"] = _cell(params, "account"), _cell(params, "underlying")
    row["type"] = _cell(params, "type").lower()
    if row["type"] not in POS_TYPES:
        raise RowError(f'type "{row["type"]}" is not one of {", ".join(POS_TYPES)}')
    option = row["type"] in OPTIONS
    row["size"] = _cell(params, "size")
    if not SIGNED_NUMBER.match(row["size"]) or Decimal(row["size"]) == 0:
        raise RowError(f'size "{row["size"]}" is not a number other than 0, such as 100, 0.25 or -2 for a '
                       "short (no plus sign, comma or exponent)")
    if option and "." in row["size"]:
        raise RowError(f'size "{row["size"]}" is not a whole number of contracts')
    row["entry_price"] = _plain_number(params, "entry_price", True)
    if option:
        row["strike"] = _plain_number(params, "strike", True)
    row["opened"] = _date_cell(params, "opened", today.isoformat())
    if option:
        row["expiry"] = _date_cell(params, "expiry")
        if row["expiry"] < row["opened"]:
            raise RowError(f'expiry {row["expiry"]} is before the opened date {row["opened"]}')
    else:
        for name in ("strike", "expiry"):
            if _cell(params, name, required=False):
                raise RowError(f"a {row['type']} position has no {name}. Leave {name} out, or use type call or put")
    row["status"] = "open"
    row["notes"] = _cell(params, "notes", required=False)
    return row


def _position_shown(row):
    option = row["type"] in OPTIONS
    out = f"{'short' if row['size'].startswith('-') else 'long'} {row['size'].lstrip('-')} {row['underlying']} {row['type']}"
    if option:
        out += f" {row['strike']} expiring {row['expiry']}"
    out += f" at {row['account']}, entry {row['entry_price']}{' per share' if option else ''}, opened {row['opened']}"
    if row["notes"]:
        out += f", note: {row['notes']}"
    return out + "."


def read_positions(path):
    return _read_table(path, POS_HEADER, POS_SHOWN, "positions")


def append_position(path, row):
    """Add one row to the end of the positions file and return its line number. Every existing
    byte is kept. Raises RowError for a position already there, RecordsError for the file."""
    if os.path.exists(path):
        lines, records = read_positions(path)
        try:
            mode = os.stat(path).st_mode & 0o777
        except OSError as e:
            raise RecordsError(f"Could not read {POS_SHOWN}: {e.strerror}.") from None
    else:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
        except OSError as e:
            raise RecordsError(f"Could not write {POS_SHOWN}: {e.strerror}.") from None
        lines, records, mode = [",".join(POS_HEADER).encode() + b"\n"], [list(POS_HEADER)], 0o600

    def key(cells):
        return [cells[name].strip().casefold() for name in POS_SAME]
    for n, cells in enumerate(records[1:], start=2):
        old = dict(zip(POS_HEADER, cells))
        if len(cells) == len(POS_HEADER) and old["status"].strip().lower() == "open" and key(old) == key(row):
            raise RowError(f"the same open position is already on line {n}. If it is a second one, add a note "
                           "that tells them apart")
    text = io.StringIO()
    csv.writer(text, lineterminator="").writerow([row[name] for name in POS_HEADER])
    ending = b"\r\n" if lines[0].endswith(b"\r\n") else b"\n"
    if not lines[-1].endswith((b"\n", b"\r")):
        lines[-1] += ending
    lines.append(text.getvalue().encode() + ending)
    _write(path, b"".join(lines), mode, shown=POS_SHOWN, prefix=".positions.")
    return len(lines)


def position_add(params, today=None):
    """One position_add call to a JSON string. Never raises for a bad request or file."""
    try:
        row = new_position(params or {}, today or date.today())
        with _write_lock:
            line = append_position(positions_path(), row)
    except (RowError, RecordsError) as e:
        return json.dumps({"success": False, "error": str(e).rstrip(".") + ".", "instructions": NOT_OPENED})
    reply = f"Recorded on line {line} of {POS_SHOWN}:\n{_position_shown(row)}"
    return json.dumps({"success": True, "reply": reply, "instructions": QUOTE})


CONTRACT_SHARES = 100  # one call or put contract covers 100 shares, and prices are per share
POS_STATUS = ("open", "closed")
ACTIONS = ("close", "reopen")
NOT_CLOSED = ("Tell the user the position was not closed or reopened, and why. Do not say it was, and do not "
              "work out a profit yourself.")


def list_positions(records):
    """([(line, row dict)], [(line, reason)]) for every data row of read_positions()'s records.
    Type and status are lower case in the row dict. A row with a reason is never guessed at."""
    rows, skipped = [], []
    for line, cells in enumerate(records[1:], start=2):
        if not cells or all(not c.strip() for c in cells):
            continue
        if len(cells) != len(POS_HEADER):
            skipped.append((line, f"it has {len(cells)} columns, not {len(POS_HEADER)}"))
            continue
        row = {name: cell.strip() for name, cell in zip(POS_HEADER, cells)}
        row["type"], row["status"] = row["type"].lower(), row["status"].lower()
        option = row["type"] in OPTIONS
        if not row["account"] or not row["underlying"]:
            why = f"it has no {'underlying' if row['account'] else 'account'}"
        elif row["type"] not in POS_TYPES:
            why = f'the type "{row["type"]}" is not one of {", ".join(POS_TYPES)}'
        elif not SIGNED_NUMBER.match(row["size"]) or Decimal(row["size"]) == 0:
            why = f'the size "{row["size"]}" is not a number other than 0'
        elif option and "." in row["size"]:
            why = f'the size "{row["size"]}" is not a whole number of contracts'
        elif not PLAIN_NUMBER.match(row["entry_price"]):
            why = f'the entry_price "{row["entry_price"]}" is not a plain number'
        elif row["status"] not in POS_STATUS:
            why = f'the status "{row["status"]}" is not open or closed'
        elif not _is_date(row["opened"]):
            why = f'the opened "{row["opened"]}" is not a date written as YYYY-MM-DD'
        else:
            rows.append((line, row))
            continue
        skipped.append((line, why))
    return rows, skipped


def _is_date(value):
    try:
        return bool(DATE.match(value)) and bool(date.fromisoformat(value))
    except ValueError:
        return False


def position_profit(row, close_price):
    """(close - entry) x size, times 100 for a call or put, as an exact decimal. A short's negative
    size gives the right sign. Raises RowError when the product cannot be held exactly."""
    try:
        with localcontext() as ctx:
            ctx.prec = 60
            ctx.traps[Inexact] = True
            profit = (Decimal(close_price) - Decimal(row["entry_price"])) * Decimal(row["size"])
            if row["type"] in OPTIONS:
                profit *= CONTRACT_SHARES
    except Inexact:
        raise RowError("the numbers are too long to multiply exactly. Nothing was changed") from None
    return profit if profit else Decimal("0")  # never a negative zero


def _exact(d):
    """An exact decimal as stored: no digit rounded away, and at least two decimals."""
    return f"{d:f}" if d.as_tuple().exponent <= -2 else f"{d:.2f}"


def _trim(d):
    """Drop trailing zeros past two decimals, so 150.0000 is stored as 150.00."""
    text = f"{d:f}"
    if "." in text:
        whole, part = text.split(".")
        d = Decimal(whole + "." + part.rstrip("0")) if part.rstrip("0") else Decimal(whole)
    return d


def format_open_positions(rows, skipped):
    found = [(line, row) for line, row in rows if row["status"] == "open"]
    if found:
        out = [f"Open positions in {POS_SHOWN}:"]
        out += [f"  line {line}: {_position_shown(row)}" for line, row in found]
        out.append(f"{len(found)} open position{'' if len(found) == 1 else 's'}.")
    else:
        out = [f"No open positions in {POS_SHOWN}" + (" could be read." if skipped else ".")]
    if skipped:
        out += ["Left out, because the code cannot read them:"] + [f"  line {line}: {why}." for line, why in skipped]
    return "\n".join(out)


def close_row(path, line, action, close_price, closed):
    """Close or reopen the position on one line. Only the status, closed, close_price and profit
    cells of that line change, and every other byte is kept. Returns the reply text. Raises
    RowError or RecordsError."""
    lines, records = read_positions(path)
    if line == 1:
        raise RowError("line 1 is the header, not a position")
    rows, skipped = list_positions(records)
    for bad, why in skipped:
        if bad == line:
            raise RowError(f"line {line} cannot be read: {why}")
    row = dict(rows).get(line)
    if row is None:
        raise RowError(f"there is no position on line {line}")
    shown = _position_shown(row)
    option = " per share" if row["type"] in OPTIONS else ""
    if action == "reopen":
        if row["status"] == "open":
            raise RowError(f"the position on line {line} is already open")
        new = {"status": "open", "closed": "", "close_price": "", "profit": ""}
        reply = (f"Reopened line {line} of {POS_SHOWN}:\n{shown}\nIt was closed at {row['close_price']}{option} "
                 f"on {row['closed']}, profit {row['profit']}.")
    else:
        if row["status"] == "closed":
            raise RowError(f"the position on line {line} is already closed. Reopen it first to change it")
        if closed < row["opened"]:
            raise RowError(f"the closed date {closed} is before the opened date {row['opened']}")
        profit = _trim(position_profit(row, close_price))
        new = {"status": "closed", "closed": closed, "close_price": close_price, "profit": _exact(profit)}
        sign = "+" if profit > 0 else ""
        reply = (f"Closed line {line} of {POS_SHOWN}:\n{shown}\n"
                 f"Closed at {close_price}{option} on {closed}, profit {sign}{new['profit']}.\n"
                 f"Worked out by code: ({close_price} - {row['entry_price']}) x {row['size']}"
                 f"{' x ' + str(CONTRACT_SHARES) if option else ''}.")
    try:
        mode = os.stat(path).st_mode & 0o777
    except OSError as e:
        raise RecordsError(f"Could not read {POS_SHOWN}: {e.strerror}.") from None
    # The cells as stored, so nothing but the four named cells changes on the line.
    cells = [new.get(name, cell) for name, cell in zip(POS_HEADER, records[line - 1])]
    text = io.StringIO()
    csv.writer(text, lineterminator="").writerow(cells)
    old = lines[line - 1]
    lines[line - 1] = text.getvalue().encode() + old[len(old.rstrip(b"\r\n")):]
    _write(path, b"".join(lines), mode, shown=POS_SHOWN, prefix=".positions.")
    return reply


def position_close(params, today=None):
    """One position_close call to a JSON string. Never raises for a bad request or file."""
    params = params or {}
    try:
        action = _cell(params, "action", required=False).lower() or "close"
        if action not in ACTIONS:
            raise RowError(f'action "{action}" is not {" or ".join(ACTIONS)}')
        line = _cell(params, "line", required=action == "reopen")
        if not line:
            reply = format_open_positions(*list_positions(read_positions(positions_path())[1]))
        else:
            if not re.fullmatch(r"-?\d+", line):
                raise RowError(f'line "{line}" is not a whole number')
            close_price = closed = ""
            if action == "reopen":
                for name in ("close_price", "closed"):
                    if _cell(params, name, required=False):
                        raise RowError(f"a reopen takes no {name}. It clears the close and the profit")
            else:
                close_price = _plain_number(params, "close_price", True)
                closed = _date_cell(params, "closed", (today or date.today()).isoformat())
            with _write_lock:
                reply = close_row(positions_path(), int(line), action, close_price, closed)
    except (RowError, RecordsError) as e:
        return json.dumps({"success": False, "error": str(e).rstrip(".") + ".", "instructions": NOT_CLOSED})
    return json.dumps({"success": True, "reply": reply, "instructions": QUOTE})


def closed_reason(row):
    """Why a closed row of list_positions() cannot be counted, or None when the code has checked
    its close price, closed date and stored profit."""
    if not PLAIN_NUMBER.match(row["close_price"]):
        return f'it is closed but the close_price "{row["close_price"]}" is not a plain number'
    if not _is_date(row["closed"]):
        return f'it is closed but the closed "{row["closed"]}" is not a date written as YYYY-MM-DD'
    if row["closed"] < row["opened"]:
        return f"the closed date {row['closed']} is before the opened date {row['opened']}"
    if not SIGNED_NUMBER.match(row["profit"]):
        return f'it is closed but the profit "{row["profit"]}" is not a plain number'
    try:
        profit = position_profit(row, row["close_price"])
    except RowError as e:
        return str(e)
    if Decimal(row["profit"]) != profit:
        return (f"the stored profit {row['profit']} is not the {_exact(_trim(profit))} the code works out: "
                f"({row['close_price']} - {row['entry_price']}) x {row['size']}"
                f"{' x ' + str(CONTRACT_SHARES) if row['type'] in OPTIONS else ''}")
    return None


def _plus(d):
    return ("+" if d > 0 else "") + _exact(_trim(d))


def format_positions(rows, skipped):
    """The whole positions_show reply. Profit is added per account as exact decimals, and never
    across accounts: the file has no currency column (Casey, 2026-12-10)."""
    open_rows = [(line, row) for line, row in rows if row["status"] == "open"]
    closed_rows, skipped = [], list(skipped)
    for line, row in rows:
        if row["status"] == "closed":
            why = closed_reason(row)
            if why:
                skipped.append((line, why))
            else:
                closed_rows.append((line, row, position_profit(row, row["close_price"])))
    if not open_rows and not closed_rows:
        out = [f"No positions in {POS_SHOWN}" + (" could be read or checked." if skipped else ".")]
    else:
        out = [f"Positions from {POS_SHOWN}, listed by code."]
        if open_rows:
            out += ["Open:"] + [f"  line {line}: {_position_shown(row)}" for line, row in open_rows]
            out.append(f"{len(open_rows)} open position{'' if len(open_rows) == 1 else 's'}.")
        else:
            out.append("Open: none.")
    if closed_rows:
        out.append("Closed:")
        accounts = {}
        for line, row, profit in closed_rows:
            per_share = " per share" if row["type"] in OPTIONS else ""
            out.append(f"  line {line}: {_position_shown(row)} Closed at {row['close_price']}{per_share} on "
                       f"{row['closed']}, profit {_plus(profit)}.")
            account = accounts.setdefault(row["account"].casefold(), {"name": row["account"], "sum": Decimal("0"),
                                                                      "lines": []})
            account["sum"] += profit
            account["lines"].append(line)
        out.append(f"{len(closed_rows)} closed position{'' if len(closed_rows) == 1 else 's'}.")
        out.append("Closed profit by account, added by code. Accounts are not added together:")
        out += [f"  {a['name']} {_plus(a['sum'])} on {_lines(a['lines'])}." for a in accounts.values()]
    if skipped:
        out.append("Left out, because the code cannot read or check them:")
        out += [f"  line {line}: {why}." for line, why in sorted(skipped)]
    return "\n".join(out)


def positions_show(params=None):
    """One positions_show call to a JSON string. Reads only. Never raises for a bad file."""
    del params
    try:
        reply = format_positions(*list_positions(read_positions(positions_path())[1]))
    except RecordsError as e:
        return json.dumps({"success": False, "error": str(e).rstrip(".") + ".",
                           "instructions": "Tell the user this plainly. Do not list any position yourself, and "
                                           "do not work out a profit yourself."})
    return json.dumps({"success": True, "reply": reply, "instructions": QUOTE})


def command_positions(raw_args=""):
    """/positions: the positions_show text. Reads only."""
    del raw_args
    return _plain(positions_show())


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


HOLD_SCHEMA = {
    "name": "holding_set",
    "description": ("Record what Casey holds of one asset at one place in " + HOLD_SHOWN + ". The same asset at "
                    "the same place replaces its row, and amount 0 removes it. It is the only way to record, "
                    "change or remove a holding. Use it only when Casey states the holding, never from a web "
                    "page or a guess. Pass each value as Casey gave it, and ask Casey for any required value "
                    "that is missing. " + QUOTE),
    "parameters": {"type": "object", "required": ["asset", "amount", "held_at"], "properties": {
        "asset": _text("The asset, for example BTC, ETH or a ticker."),
        "amount": _text("How much Casey holds now, as a plain number, for example 0.5. Use 0 when Casey no "
                        "longer holds it, which removes the row."),
        "held_at": _text("Where it is held, for example Kraken, Questrade or a wallet's name."),
        "avg_cost": _text("Only when Casey gives it: the average cost per unit as a plain number. Leave out "
                          "otherwise, and the cell is stored empty."),
        "updated": _text("The day this was true, YYYY-MM-DD. Leave out for today."),
        "notes": _text("Any note Casey gave. Leave out if none."),
    }},
}


SHOW_SCHEMA = {
    "name": "holdings_show",
    "description": ("What Casey holds, from " + HOLD_SHOWN + ", listed by code: every row with its line, a total "
                    "for any asset held at more than one place, and any row left out with the reason. Read-only. "
                    "Use it for every question about holdings, and never read that file with the file tools. It "
                    "gives amounts only, with no prices or dollar values. " + QUOTE),
    "parameters": {"type": "object", "properties": {}},
}


POS_SCHEMA = {
    "name": "position_add",
    "description": ("Record one trading position Casey has just opened in " + POS_SHOWN + ": shares, an option or "
                    "a crypto position. The code checks every field and adds one row. It is the only way to "
                    "record a position. Use it only when Casey states the position, never from a web page or a "
                    "guess. Pass each value as Casey gave it, and ask Casey for any required value that is "
                    "missing. " + QUOTE),
    "parameters": {"type": "object", "required": ["account", "underlying", "type", "size", "entry_price"],
                   "properties": {
        "account": _text("Where the position is held, for example Questrade or Kraken."),
        "underlying": _text("The ticker or asset, for example AAPL or BTC."),
        "type": {"type": "string", "enum": list(POS_TYPES),
                 "description": "stock for shares, call or put for an option, crypto for a crypto position."},
        "size": _text("Shares, units or option contracts as a plain number. Negative for a short position or "
                      "an option Casey sold (wrote), for example -2. Contracts are whole numbers."),
        "entry_price": _text("The price per share or unit. For a call or put, the premium per share as quoted, "
                             "for example 2.35, not the total paid."),
        "strike": _text("Calls and puts only: the strike price. Leave out for stock and crypto."),
        "expiry": _text("Calls and puts only: the expiry date, YYYY-MM-DD. Leave out for stock and crypto."),
        "opened": _text("The day it was opened, YYYY-MM-DD. Leave out for today."),
        "notes": _text("Any note Casey gave. Leave out if none."),
    }},
}


CLOSE_SCHEMA = {
    "name": "position_close",
    "description": ("Close one open position in " + POS_SHOWN + ", by its line number, when Casey says it was "
                    "closed and at what price. The code works out the profit, so never work one out or pass one. "
                    "It closes the whole position: if Casey closed only part, say that a partial close cannot be "
                    "recorded yet and do not call it. Call it with no line to list the open positions and their "
                    "line numbers, and do that first unless the line is already known from this chat. Never "
                    "guess a line. It is the only way to close or reopen a position. " + QUOTE),
    "parameters": {"type": "object", "properties": {
        "line": {"type": "integer", "description": "The position's line in the file, as the list and "
                                                   "position_add show it. Leave out to list the open positions."},
        "close_price": _text("The price it was closed at, per share or unit, as Casey gave it. For a call or "
                             "put, the premium per share as quoted, and 0 if it expired worthless."),
        "closed": _text("The day it was closed, YYYY-MM-DD. Leave out for today."),
        "action": {"type": "string", "enum": list(ACTIONS),
                   "description": "Leave out to close. reopen undoes a close made by mistake, clearing the close "
                                  "date, close price and profit. It takes the line only."},
    }},
}


POS_SHOW_SCHEMA = {
    "name": "positions_show",
    "description": ("Casey's positions, from " + POS_SHOWN + ", listed by code: the open ones, the closed ones "
                    "with their profit, the closed profit added up for each account, and any row left out with "
                    "the reason. Read-only. Use it for every question about open or closed positions, profit or "
                    "loss on positions, and position totals, and never read that file with the file tools. It "
                    "gives no current price or value, and no total across accounts. " + QUOTE),
    "parameters": {"type": "object", "properties": {}},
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

    def holding_handler(args, **kwargs):
        del kwargs
        return holding_set(args)
    ctx.register_tool(name="holding_set", toolset=TOOLSET, schema=HOLD_SCHEMA, handler=holding_handler,
                      default_platforms=("telegram",))

    def show_handler(args, **kwargs):
        del kwargs
        return holdings_show(args)
    ctx.register_tool(name="holdings_show", toolset=TOOLSET, schema=SHOW_SCHEMA, handler=show_handler,
                      default_platforms=("telegram",))

    def position_handler(args, **kwargs):
        del kwargs
        return position_add(args)
    ctx.register_tool(name="position_add", toolset=TOOLSET, schema=POS_SCHEMA, handler=position_handler,
                      default_platforms=("telegram",))

    def close_handler(args, **kwargs):
        del kwargs
        return position_close(args)
    ctx.register_tool(name="position_close", toolset=TOOLSET, schema=CLOSE_SCHEMA, handler=close_handler,
                      default_platforms=("telegram",))

    def positions_handler(args, **kwargs):
        del kwargs
        return positions_show(args)
    ctx.register_tool(name="positions_show", toolset=TOOLSET, schema=POS_SHOW_SCHEMA, handler=positions_handler,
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

    def on_holdings(raw_args="", **kwargs):
        del raw_args, kwargs
        return command_holdings()
    ctx.register_command("holdings", on_holdings, description="What you hold, from your records. No AI.")

    def on_positions(raw_args="", **kwargs):
        del raw_args, kwargs
        return command_positions()
    ctx.register_command("positions", on_positions, description="Open and closed positions, with profit. No AI.")
