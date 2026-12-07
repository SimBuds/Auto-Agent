"""aa_research: a code-written Sources footer on web answers, on Telegram and in scheduled runs.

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


def remember_reply(tool_name="", result="", turn_id="", **kwargs):
    """post_tool_call: keep each web tool's URLs for this turn's final reply."""
    del kwargs
    if not turn_id or tool_name not in WEB_TOOLS:
        return
    with _seen_lock:
        _seen.setdefault(turn_id, []).append((tool_name, web_sources(tool_name, result)))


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
    """transform_llm_output: after web tools, the model's reply gets the footer. Otherwise None."""
    del kwargs
    with _seen_lock:
        seen = _seen.pop(turn_id, [])
    if platform not in PLATFORMS or not response_text or not seen:
        return None
    foot = sources_footer(seen)
    return f"{response_text}\n\n{foot}" if foot else None


def register(ctx):
    ctx.register_hook("post_tool_call", remember_reply)
    # hold_stream: Telegram shows nothing until the footer is on, and a failed hook withholds the reply.
    ctx.register_hook("transform_llm_output", final_reply, hold_stream=True)
