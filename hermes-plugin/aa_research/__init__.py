"""aa_research: the code-written parts of a reply, on Telegram and in scheduled runs.

After a records tool (bets_summary, bet_add, bet_settle, holding_set, holdings_show, position_add or position_close, plugin aa_records), the
reply is the tool's own text, so no betting number or holding passes through the model
(Phases 19, 20 and 22, Casey, 2026-12-07, and Phases 24, 27, 28 and 29, 2026-12-08). Otherwise,
after web tools, the model's reply gets a
code-written Sources footer. One plugin owns both, because Hermes v0.23.6
runs only the first rewrite of a turn (run_held_transforms in
hermes_cli/plugins_dispatch.py), so two rewriting plugins cannot both act.

The model's own list of sources can name pages it never opened. This footer is
built from what the web tools returned in the turn, so every link in it was
really fetched. Copied from Friends-Hermes friends_odds (web_sources,
remember_reply, sources_footer, final_reply), with its odds and Discord parts
left out. Rules: Auto-Agent IMPLEMENT.md Phase 7 (Casey, 2026-12-06).
Hook behaviour read in the v0.23.6 source: transform_llm_output fires once per
turn for every platform (agent/turn_finalizer.py), scheduled runs use platform
"cron" and deliver the transformed text (cron/scheduler.py).
"""
import json
import threading

WEB_TOOLS = ("web_search", "web_extract")
RECORDS_FAILED = "Could not work out the betting totals: "
# Each records tool, and how its failure starts.
RECORDS_TOOLS = {"bets_summary": RECORDS_FAILED, "bet_add": "Not recorded: ", "bet_settle": "Not settled: ",
                 "holding_set": "Holding not changed: ", "holdings_show": "Could not read the holdings: ",
                 "position_add": "Position not recorded: ", "position_close": "Position not closed: "}
PLATFORMS = ("telegram", "cron")
MAX_SOURCES = 10
READ_LABEL = "Sources (pages the bot read):"
SEARCH_LABEL = "Sources (search results, pages not opened):"

# Links seen this turn, keyed by turn_id: post_tool_call fills it and
# transform_llm_output empties it. Both hooks receive turn_id in v0.23.6.
_seen = {}
_seen_lock = threading.Lock()


def web_sources(tool_name, result):
    """URLs a web tool returned: search results, or the pages extract read without an error.
    Anything else gives no URLs, never an exception."""
    try:
        data = json.loads(result)
        if tool_name == "web_search":
            items = data["data"]["web"] if data.get("success") else []
        elif tool_name == "web_extract":
            items = [r for r in data["results"] if not r.get("error")]
        else:
            return []
        return [i["url"] for i in items if isinstance(i, dict) and isinstance(i.get("url"), str) and i["url"]]
    except (ValueError, TypeError, AttributeError, KeyError):
        return []


def records_text(result, failed=RECORDS_FAILED):
    """(True, the tool's reply) or (False, why there is none). Never raises."""
    try:
        data = json.loads(result)
        if data.get("success") is True and isinstance(data.get("reply"), str) and data["reply"]:
            return True, data["reply"]
        if isinstance(data.get("error"), str) and data["error"]:
            return False, failed + data["error"]
    except (ValueError, TypeError, AttributeError):
        pass
    return False, failed + "the tool returned an unreadable result."


def remember_reply(tool_name="", result="", turn_id="", **kwargs):
    """post_tool_call: keep each web tool's URLs and each records tool's text for this turn's final reply."""
    del kwargs
    if not turn_id or (tool_name not in WEB_TOOLS and tool_name not in RECORDS_TOOLS):
        return
    if tool_name in RECORDS_TOOLS:
        entry = records_text(result, RECORDS_TOOLS[tool_name])
    else:
        entry = web_sources(tool_name, result)
    with _seen_lock:
        _seen.setdefault(turn_id, []).append((tool_name, entry))


def sources_footer(seen):
    """Pages read, else search results, deduped in first-seen order, at most MAX_SOURCES.
    The label says which, so a search result is never shown as a page the bot read."""
    def urls(name):
        out = []
        for n, found in seen:
            if n == name:
                for u in found:
                    if u not in out:
                        out.append(u)
        return out
    read = urls("web_extract")
    picked, label = (read, READ_LABEL) if read else (urls("web_search"), SEARCH_LABEL)
    if not picked:
        return None
    return label + "\n" + "\n".join(picked[:MAX_SOURCES])


def final_reply(response_text="", platform="", turn_id="", **kwargs):
    """transform_llm_output: after a records tool, the tool's text replaces the reply. After web
    tools, the model's reply gets the footer. Otherwise None."""
    del kwargs
    with _seen_lock:
        seen = _seen.pop(turn_id, [])
    if platform not in PLATFORMS or not response_text or not seen:
        return None
    records = [(name, entry) for name, entry in seen if name in RECORDS_TOOLS]
    if records:
        # A tool's success drops its own failed tries in the turn, never another tool's
        # failure: a bet that was not recorded is always said. A repeated text is shown once.
        worked = {name for name, (ok, _) in records if ok}
        shown = [text for name, (ok, text) in records if ok or name not in worked]
        return "\n\n".join(dict.fromkeys(shown))
    foot = sources_footer(seen)
    return f"{response_text}\n\n{foot}" if foot else None


def register(ctx):
    ctx.register_hook("post_tool_call", remember_reply)
    # hold_stream: Telegram shows nothing until the rewrite, and a failed hook withholds the reply.
    ctx.register_hook("transform_llm_output", final_reply, hold_stream=True)
