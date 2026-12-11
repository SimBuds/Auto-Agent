"""aa_research: the code-written parts of a reply, on Telegram and in scheduled runs.

After a records tool (bets_summary, bet_add, bet_settle, holding_set, holdings_show, position_add, position_close or positions_show, plugin aa_records), the
reply is the tool's own text, so no betting number or holding passes through the model
(Phases 19, 20 and 22, Casey, 2026-12-07, Phases 24, 27, 28 and 29, 2026-12-08, and Phase 30, 2026-12-10). Otherwise,
after web tools, the model's reply gets a
code-written Sources footer. One plugin owns both, because Hermes v0.23.6
runs only the first rewrite of a turn (run_held_transforms in
hermes_cli/plugins_dispatch.py), so two rewriting plugins cannot both act.

The model's own list of sources can name pages it never opened. This footer is
built from what the web tools returned in the turn, so every link in it was
really fetched. The model was told not to write a list and wrote one anyway
(live, 2026-12-09), so a list at the end of its reply is cut before the footer
goes on, and search results that were not opened are listed under their own
label beside the pages read (Phase 32, Casey, 2026-12-10). A fetched link the reply
cites is never dropped from its list (Phase 34, Casey, 2026-12-10), and one it did
not open is marked beside the fact (Phase 36, Casey, 2026-12-10), as is a cited link that no
tool returned (Phase 37, Casey, 2026-12-11). Copied from Friends-Hermes friends_odds (web_sources,
remember_reply, sources_footer, final_reply), with its odds and Discord parts
left out. Rules: Auto-Agent IMPLEMENT.md Phase 7 (Casey, 2026-12-06).
Hook behaviour read in the v0.23.6 source: transform_llm_output fires once per
turn for every platform (agent/turn_finalizer.py), scheduled runs use platform
"cron" and deliver the transformed text (cron/scheduler.py).
"""
import json
import re
import threading
from urllib.parse import urlsplit

WEB_TOOLS = ("web_search", "web_extract")
RECORDS_FAILED = "Could not work out the betting totals: "
# Each records tool, and how its failure starts.
RECORDS_TOOLS = {"bets_summary": RECORDS_FAILED, "bet_add": "Not recorded: ", "bet_settle": "Not settled: ",
                 "holding_set": "Holding not changed: ", "holdings_show": "Could not read the holdings: ",
                 "position_add": "Position not recorded: ", "position_close": "Position not closed: ",
                 "positions_show": "Could not read the positions: "}
PLATFORMS = ("telegram", "cron")
MAX_SOURCES = 10  # per list, unless the reply cites more
READ_LABEL = "Sources (pages the bot read):"
SEARCH_LABEL = "Sources (search results, pages not opened):"
# A line that is only the word Sources: list, bold or heading marks, a bracketed note and a colon allowed.
SOURCES_LINE = re.compile(r"^[\s#*_>-]*sources\s*(\([^()]*\))?\s*:?[\s*_]*$", re.IGNORECASE)
# A link in a reply, and the characters that may follow one without being part of it.
LINK = re.compile(r"""https?://[^\s<>"\]]+""", re.IGNORECASE)
LINK_END = ".,;:!?*_)'`\u2019\u201d"
# The rest of a markdown link after its address: an angle bracket, a title, the closing bracket.
LINK_CLOSE = re.compile(r""">?(\s+("[^"\n]*"|'[^'\n]*'))?\)""")
# The mark hermes-config/SOUL.md tells the model to use. Code adds it where the model did not.
UNOPENED = "(search result, page not opened)"
# Code's mark on a link no web tool returned this turn: invented, or from an earlier message.
UNCHECKED = "(link not checked)"
# A page that says "not found" yet loads, as where nhl.com sends a missing one (Phase 39, Casey, 2026-12-11).
# Known only by the last part of its address, so one reported at an ordinary address is missed.
NOT_FOUND = re.compile(r"[^?#]*/(page-)?(404|not-?found)(\.\w+)?/?([?#]|$)", re.IGNORECASE)
# A query parameter that names where a click came from, not which page it is.
TRACKING = re.compile(r"(utm_\w+|\.tsrc|fbclid|gclid)(=|$)", re.IGNORECASE)

# Links seen this turn, keyed by turn_id: post_tool_call fills it and
# transform_llm_output empties it. Both hooks receive turn_id in v0.23.6.
_seen = {}
_seen_lock = threading.Lock()


def web_sources(tool_name, result):
    """URLs a web tool returned: search results, or the pages extract read without an error or
    landing on a "not found" page.
    Anything else gives no URLs, never an exception."""
    try:
        data = json.loads(result)
        if tool_name == "web_search":
            items = data["data"]["web"] if data.get("success") else []
        elif tool_name == "web_extract":
            items = [r for r in data["results"] if not r.get("error") and not NOT_FOUND.match(str(r.get("url")))]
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


def strip_model_sources(text):
    """The reply without a Sources list the model wrote at its end: a Sources line followed,
    to the end, only by lines that are blank or hold a link. Prose is never cut, and a reply
    that is nothing but a list comes back whole."""
    lines = text.split("\n")
    end = len(lines)
    while True:
        i, links = end, False
        while i > 0 and (not lines[i - 1].strip() or "http://" in lines[i - 1] or "https://" in lines[i - 1]):
            links = links or bool(lines[i - 1].strip())
            i -= 1
        if i == 0 or not links or not SOURCES_LINE.match(lines[i - 1]):
            break
        end = i - 1
    if end == len(lines):
        return text
    return "\n".join(lines[:end]).rstrip() or text


def page_key(url):
    """What makes two addresses the same page: scheme, www., host case, a trailing slash, a
    fragment and tracking parameters do not count. An address that cannot be parsed is its own key."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    query = "&".join(q for q in parts.query.split("&") if not TRACKING.match(q))
    return parts.netloc.lower().removeprefix("www."), parts.path.rstrip("/"), query


def link_ends(link):
    """The link, then each shorter reading of it. Punctuation after a link may or may not be part
    of the address, as in /Bruins_(NHL), so every reading of its end is tried, longest first."""
    yield link
    while link[-1] in LINK_END:
        link = link[:-1]
        yield link


def link_end(link):
    """The link without the punctuation after it. A closing bracket that the address itself
    opened stays, as in /Bruins_(NHL)."""
    while link[-1] in LINK_END and not (link[-1] == ")" and link.count("(") >= link.count(")")):
        link = link[:-1]
    return link


def cited_keys(text):
    """The page_key of every link in the text."""
    return {page_key(end) for link in LINK.findall(text) for end in link_ends(link)}


def found_pages(seen):
    """(pages read, search results not opened), each {page_key: the first address seen}."""
    def pages(name):
        out = {}
        for n, found in seen:
            if n == name:
                for u in found:
                    out.setdefault(page_key(u), u)
        return out
    read = pages("web_extract")
    return read, {k: u for k, u in pages("web_search").items() if k not in read}


def mark_links(text, seen):
    """The text with UNOPENED after each link whose page was in a search and was not opened
    (Phase 36), and UNCHECKED after each link no tool returned (Phase 37). A page that was read
    and a link already marked stay as they are."""
    read, searched = found_pages(seen)
    out, done = [], 0
    for m in LINK.finditer(text):
        before = text[:m.start()]
        if text.startswith("](", m.end()):
            continue  # the words of a markdown link: its address comes next and is the one marked
        link, mark = link_end(m.group()), UNCHECKED
        for end in link_ends(m.group()):
            if page_key(end) in read:
                mark = None
                break
            if page_key(end) in searched:
                link, mark = end, UNOPENED
                break
        if mark is None:
            continue
        end = m.start() + len(link)
        close = LINK_CLOSE.match(text, end) if before.endswith(("](", "](<")) else None
        if close:
            end = close.end()
        elif before.endswith("<") and text.startswith(">", end):
            end += 1
        if not text[end:].lstrip(LINK_END + " ").lower().startswith((UNOPENED, UNCHECKED)):
            out.append(f"{text[done:end]} {mark}")
            done = end
    return "".join(out) + text[done:]


def sources_footer(seen, text=""):
    """Pages read, then search results that were not opened, each page once. In each list the
    links the text cites come first and are all kept, and others fill it up to MAX_SOURCES, in
    first-seen order. Each list has its own label, so a search result is never shown as a
    page the bot read, and a figure taken from an unopened result is not hidden."""
    cited = cited_keys(text)

    def shown(found):
        first = [u for k, u in found.items() if k in cited]
        rest = [u for k, u in found.items() if k not in cited]
        return first + rest[:max(0, MAX_SOURCES - len(first))]
    read, searched = found_pages(seen)
    lists = ((READ_LABEL, read), (SEARCH_LABEL, searched))
    return "\n\n".join(label + "\n" + "\n".join(shown(found)) for label, found in lists if found) or None


def final_reply(response_text="", platform="", turn_id="", **kwargs):
    """transform_llm_output: after a records tool, the tool's text replaces the reply. After web
    tools, the model's reply gets the footer in place of any list of its own, and a mark after
    each link it cites and did not read. Otherwise None."""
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
    body = strip_model_sources(response_text)
    foot = sources_footer(seen, body)
    return f"{mark_links(body, seen)}\n\n{foot}" if foot else None


def register(ctx):
    ctx.register_hook("post_tool_call", remember_reply)
    # hold_stream: Telegram shows nothing until the rewrite, and a failed hook withholds the reply.
    ctx.register_hook("transform_llm_output", final_reply, hold_stream=True)
