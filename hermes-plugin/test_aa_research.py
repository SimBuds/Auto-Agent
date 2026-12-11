#!/usr/bin/env python3
"""Tests for the aa_research Hermes plugin. No Hermes, no network.

    python3 hermes-plugin/test_aa_research.py

Written from the Phase 7 scenarios in IMPLEMENT.md before the plugin. Tool
result shapes are from the v0.23.6 source: web_search returns
{"success", "data": {"web": [{"title", "url", "description", "position"}]}},
web_extract returns {"results": [{"url", "title", "content", "error"}]}, and a
fully failed extract is a plain {"error"}.
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load_plugin():
    spec = importlib.util.spec_from_file_location("aa_research", os.path.join(HERE, "aa_research", "__init__.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeCtx:
    def __init__(self):
        self.hooks = {}

    def register_hook(self, name, callback, **kw):
        self.hooks.setdefault(name, []).append((callback, kw))


READ = "Sources (pages the bot read):"
SEARCHED = "Sources (search results, pages not opened):"
UNCHECKED = "(link not checked)"


def search(*urls, success=True):
    return json.dumps({"success": success, "data": {"web": [
        {"title": f"t{i}", "url": u, "description": "d", "position": i} for i, u in enumerate(urls, 1)]}})


def extract(*pages):
    return json.dumps({"results": [{"url": u, "title": "t", "content": "c", "error": err} for u, err in pages]})


class Base(unittest.TestCase):
    def setUp(self):
        self.p = load_plugin()

    def remember(self, tool, result, turn="w1"):
        # The full v0.23.6 post_tool_call payload (tools/calls.py), so an unexpected keyword fails here.
        self.p.remember_reply(tool_name=tool, args={}, result=result, task_id="x", session_id="s",
                              tool_call_id="c", turn_id=turn, api_request_id="r", conversation_id="v",
                              duration_ms=5, status="ok", error_type=None, error_message=None,
                              middleware_trace=[])

    def final(self, text, turn="w1", platform="telegram"):
        # The v0.23.6 transform_llm_output payload (agent/turn_finalizer.py).
        return self.p.final_reply(response_text=text, session_id="s", model="qwen4", platform=platform, turn_id=turn)


class TestRegister(Base):
    def test_both_hooks_and_hold_stream_on_the_transform_only(self):
        ctx = FakeCtx()
        self.p.register(ctx)
        self.assertEqual(sorted(ctx.hooks), ["post_tool_call", "transform_llm_output"])
        self.assertEqual(ctx.hooks["post_tool_call"], [(self.p.remember_reply, {})])
        self.assertEqual(ctx.hooks["transform_llm_output"], [(self.p.final_reply, {"hold_stream": True})])


class TestFooter(Base):
    def test_search_only_lists_the_results_as_not_opened(self):
        self.remember("web_search", search("https://example.com/a", "https://example.com/b"))
        self.assertEqual(self.final("Paris is the capital."),
                         f"Paris is the capital.\n\n{SEARCHED}\nhttps://example.com/a\nhttps://example.com/b")

    def test_pages_read_come_first_and_unopened_results_follow(self):
        # Phase 32: a 2026-12-10 price reply quoted a search result beside two opened pages
        # and the footer hid it.
        self.remember("web_search", search("https://example.com/a", "https://example.com/b"))
        self.remember("web_extract", extract(("https://example.com/b", None)))
        self.assertEqual(self.final("answer"),
                         f"answer\n\n{READ}\nhttps://example.com/b\n\n{SEARCHED}\nhttps://example.com/a")

    def test_pages_read_with_no_search_is_the_read_list_alone(self):
        self.remember("web_extract", extract(("https://example.com/b", None)))
        self.assertEqual(self.final("answer"), f"answer\n\n{READ}\nhttps://example.com/b")

    def test_every_search_result_opened_gives_no_second_list(self):
        self.remember("web_search", search("https://example.com/a", "https://example.com/b"))
        self.remember("web_extract", extract(("https://example.com/a", None), ("https://example.com/b", None)))
        self.assertEqual(self.final("answer"), f"answer\n\n{READ}\nhttps://example.com/a\nhttps://example.com/b")

    def test_at_most_ten_in_each_list(self):
        self.remember("web_search", search(*[f"https://example.com/s{i}" for i in range(11)]))
        self.remember("web_extract", extract(*[(f"https://example.com/r{i}", None) for i in range(11)]))
        read, searched = self.final("answer").split(f"\n\n{SEARCHED}\n")
        self.assertEqual(read.count("https://"), 10)
        self.assertEqual(searched.count("https://"), 10)
        self.assertNotIn("r10", read)
        self.assertNotIn("s10", searched)

    def test_errored_page_is_left_out(self):
        self.remember("web_search", search("https://example.com/a"))
        self.remember("web_extract", extract(("https://example.com/x", "CRAWL_LIVECRAWL_TIMEOUT"),
                                             ("https://example.com/y", None)))
        out = self.final("answer")
        self.assertEqual(out, f"answer\n\n{READ}\nhttps://example.com/y\n\n{SEARCHED}\nhttps://example.com/a")
        self.assertNotIn("example.com/x", out)

    def test_every_page_errored_falls_back_to_search(self):
        self.remember("web_search", search("https://example.com/a"))
        self.remember("web_extract", extract(("https://example.com/x", "SCRAPE_SSL_ERROR")))
        self.assertEqual(self.final("answer"), f"answer\n\n{SEARCHED}\nhttps://example.com/a")

    def test_fully_failed_extract_falls_back_to_search(self):
        self.remember("web_search", search("https://example.com/a"))
        self.remember("web_extract", json.dumps({"error": "Content was inaccessible or not found"}))
        self.assertEqual(self.final("answer"), f"answer\n\n{SEARCHED}\nhttps://example.com/a")

    def test_duplicates_listed_once_in_first_seen_order(self):
        self.remember("web_extract", extract(("https://example.com/b", None), ("https://example.com/a", None)))
        self.remember("web_extract", extract(("https://example.com/b", None)))
        self.assertEqual(self.final("answer"), f"answer\n\n{READ}\nhttps://example.com/b\nhttps://example.com/a")

    def test_at_most_ten(self):
        self.remember("web_search", search(*[f"https://example.com/{i}" for i in range(12)]))
        out = self.final("answer")
        self.assertEqual(out.count("https://"), 10)
        self.assertIn("https://example.com/9\n", out + "\n")
        self.assertNotIn("example.com/10", out)

    def test_failed_search_adds_nothing(self):
        self.remember("web_search", search("https://example.com/a", success=False))
        self.assertIsNone(self.final("answer"))

    def test_unreadable_results_add_nothing_and_never_raise(self):
        for bad in ("not json", json.dumps({"results": "nope"}), json.dumps({"success": True, "data": None}),
                    json.dumps({"results": [{"url": 5}, "x", None]}), json.dumps([1, 2]), None, {"results": []}):
            self.remember("web_extract", bad)
            self.remember("web_search", bad)
        self.assertIsNone(self.final("answer"))

    def test_no_web_tool_adds_nothing(self):
        self.assertIsNone(self.final("answer"))

    def test_other_tools_are_ignored(self):
        self.remember("read_file", json.dumps({"results": [{"url": "https://example.com/f"}]}))
        self.remember("cronjob_manage", search("https://example.com/c"))
        self.assertEqual(self.p._seen, {})
        self.assertIsNone(self.final("answer"))

    def test_cron_runs_get_the_footer(self):
        self.remember("web_search", search("https://example.com/a"))
        self.assertEqual(self.final("digest", platform="cron"), f"digest\n\n{SEARCHED}\nhttps://example.com/a")

    def test_other_platforms_unchanged(self):
        for i, platform in enumerate(("cli", "discord", "", None)):
            self.remember("web_search", search("https://example.com/a"), turn=f"p{i}")
            self.assertIsNone(self.final("answer", turn=f"p{i}", platform=platform), platform)

    def test_empty_reply_unchanged(self):
        self.remember("web_search", search("https://example.com/a"))
        self.assertIsNone(self.final(""))

    def test_no_turn_id_keeps_nothing(self):
        self.remember("web_search", search("https://example.com/a"), turn="")
        self.assertIsNone(self.final("answer", turn=""))
        self.assertEqual(self.p._seen, {})

    def test_turns_do_not_mix(self):
        self.remember("web_search", search("https://example.com/a"), turn="t1")
        self.remember("web_search", search("https://example.com/b"), turn="t2")
        self.assertEqual(self.final("one", turn="t1"), f"one\n\n{SEARCHED}\nhttps://example.com/a")
        self.assertEqual(self.final("two", turn="t2"), f"two\n\n{SEARCHED}\nhttps://example.com/b")

    def test_a_turns_links_are_used_once(self):
        self.remember("web_search", search("https://example.com/a"))
        self.assertIsNotNone(self.final("answer"))
        self.assertIsNone(self.final("answer again"))
        self.assertEqual(self.p._seen, {})

    def test_a_skipped_platform_still_clears_its_turn(self):
        self.remember("web_search", search("https://example.com/a"))
        self.assertIsNone(self.final("answer", platform="cli"))
        self.assertEqual(self.p._seen, {})

    def test_model_text_is_kept_exactly(self):
        text = "  Line one https://example.com/z\n\n* sources say so  "
        self.remember("web_extract", extract(("https://example.com/z", None)))
        self.assertEqual(self.final(text), f"{text}\n\n{READ}\nhttps://example.com/z")

    def test_web_sources_helper_is_pure(self):
        self.assertEqual(self.p.web_sources("web_search", search("https://example.com/a")), ["https://example.com/a"])
        self.assertEqual(self.p.web_sources("web_extract", extract(("https://example.com/b", ""))),
                         ["https://example.com/b"])
        self.assertEqual(self.p.web_sources("read_file", "{}"), [])


class TestCitedLinks(Base):
    """Phase 34: the 2026-12-10 digest cited four links the full search list had dropped, and
    listed one page twice."""
    MANY = [f"https://example.com/s{i}" for i in range(12)]

    def listed(self, text, urls, name="web_search"):
        """The footer's links, in order, after a turn that fetched these urls."""
        if name == "web_search":
            self.remember(name, search(*urls))
        else:
            self.remember(name, extract(*[(u, None) for u in urls]))
        label = SEARCHED if name == "web_search" else READ
        return self.final(text).split(f"\n\n{label}\n", 1)[1].split("\n")

    def cited(self, text, url):
        """True when this link, fetched last of twelve, is kept because the text cites it."""
        got = self.listed(text, self.MANY[:11] + [url])
        self.assertEqual(len(got), 10)
        return got == [url] + self.MANY[:9]

    def test_a_cited_search_result_past_the_tenth_is_kept_first(self):
        got = self.listed("Up 3% https://example.com/s11", self.MANY)
        self.assertEqual(got, [self.MANY[11]] + self.MANY[:9])

    def test_a_cited_page_read_past_the_tenth_is_kept_first(self):
        got = self.listed("Up 3% https://example.com/s11", self.MANY, "web_extract")
        self.assertEqual(got, [self.MANY[11]] + self.MANY[:9])

    def test_more_than_ten_cited_links_are_all_kept(self):
        others = [f"https://example.com/other{i}" for i in range(5)]
        got = self.listed(" ".join(self.MANY), others + self.MANY)
        self.assertEqual(got, self.MANY)

    def test_cited_links_keep_first_seen_order(self):
        got = self.listed("https://example.com/s11 https://example.com/s10", self.MANY)
        self.assertEqual(got, self.MANY[10:] + self.MANY[:8])

    def test_a_markdown_link_is_a_citation(self):
        self.assertTrue(self.cited("Up 3% ([AP](https://example.com/last)).", "https://example.com/last"))

    def test_punctuation_after_a_link_is_not_part_of_it(self):
        for end in (".", ",", ";", ":", "!", "?", ")", ").", "**", "`", "'"):
            self.assertTrue(self.cited(f"See https://example.com/last{end} Then more.", "https://example.com/last"), end)

    def test_brackets_in_the_address_are_kept(self):
        url = "https://example.com/wiki/Bruins_(NHL)"
        for text in (f"See {url}.", f"See [it]({url}).", f"({url})"):
            self.assertTrue(self.cited(text, url), text)

    def test_www_a_slash_the_scheme_host_case_and_a_fragment_do_not_matter(self):
        for text in ("https://www.example.com/last", "https://example.com/last/", "http://example.com/last",
                     "https://EXAMPLE.com/last", "https://example.com/last#top"):
            self.assertTrue(self.cited(text, "https://example.com/last"), text)

    def test_a_different_path_or_path_case_is_not_a_citation(self):
        for text in ("https://example.com/last/more", "https://example.com/LAST", "https://other.com/last"):
            self.assertFalse(self.listed(text, self.MANY[:11] + ["https://example.com/last"])[0].endswith("/last"), text)

    def test_a_link_only_in_the_cut_block_is_not_a_citation(self):
        self.remember("web_search", search(*self.MANY))
        out = self.final("The answer\n\nSources:\nhttps://example.com/s11")
        self.assertEqual(out, f"The answer\n\n{SEARCHED}\n" + "\n".join(self.MANY[:10]))

    def test_a_cited_link_no_tool_returned_is_not_added(self):
        self.assertEqual(self.listed("https://example.com/made-up", self.MANY), self.MANY[:10])

    def test_a_tracking_copy_of_a_read_page_is_listed_once_as_read(self):
        page = "https://finance.yahoo.com/markets/crypto/articles/bitcoin-falls-back-below-50k-035250210.html"
        self.remember("web_search", search(page + "?.tsrc=rss"))
        self.remember("web_extract", extract((page, None)))
        self.assertEqual(self.final("answer"), f"answer\n\n{READ}\n{page}")

    def test_each_tracking_parameter_is_ignored_and_the_first_address_is_shown(self):
        for i, tag in enumerate(("utm_source=x", "utm_medium=y", ".tsrc=rss", "fbclid=1", "gclid=2")):
            first = f"https://example.com/t{i}?id=1&{tag}"
            self.assertEqual(self.listed("answer", [first, f"https://example.com/t{i}?id=1"]), [first])

    def test_any_other_query_is_a_different_page(self):
        urls = ["https://example.com/a?id=1", "https://example.com/a?id=2", "https://example.com/a", "https://example.com/a?src=x"]
        self.assertEqual(self.listed("answer", urls), urls)

    def test_a_malformed_address_never_raises(self):
        bad = "https://[broken/a"
        self.assertEqual(self.listed(f"See {bad} and http://[", [bad, "https://example.com/a"]), [bad, "https://example.com/a"])
        self.assertEqual(self.p.page_key(bad), bad)
        self.assertEqual(self.p.cited_keys(""), set())


class TestUnopenedMark(Base):
    """Phase 36: two briefs on 2026-12-10 cited four pages they had not opened, with no mark."""
    A, B = "https://example.com/a", "https://example.com/b"
    MARK = "(search result, page not opened)"

    def body(self, text, searched=(A,), read=(), platform="telegram"):
        """The reply above the footer, after a turn that found and read these pages."""
        self.remember("web_search", search(*searched))
        if read:
            self.remember("web_extract", extract(*[(u, None) for u in read]))
        out = self.final(text, platform=platform)
        return out[:out.index("\n\nSources (")]

    def test_a_link_only_seen_in_search_is_marked(self):
        self.assertEqual(self.body(f"TSX fell 2.34%. {self.A}"), f"TSX fell 2.34%. {self.A} {self.MARK}")

    def test_a_page_that_was_read_is_not_marked(self):
        self.assertEqual(self.body(f"Up 3% {self.A}", read=[self.A]), f"Up 3% {self.A}")

    def test_only_the_unopened_one_of_two_is_marked(self):
        self.assertEqual(self.body(f"- One {self.A}\n- Two {self.B}", [self.A, self.B], [self.A]),
                         f"- One {self.A}\n- Two {self.B} {self.MARK}")

    def test_a_link_cited_twice_is_marked_twice(self):
        self.assertEqual(self.body(f"- One {self.A}\n- Two {self.A}"),
                         f"- One {self.A} {self.MARK}\n- Two {self.A} {self.MARK}")

    def test_two_links_side_by_side_are_each_marked(self):
        self.assertEqual(self.body(f"{self.A} and {self.B}", [self.A, self.B]),
                         f"{self.A} {self.MARK} and {self.B} {self.MARK}")

    def test_the_mark_goes_before_punctuation_after_the_link(self):
        for end in (".", ",", ";", ")", ").", "**", "`"):
            self.assertEqual(self.body(f"See {self.A}{end} More"), f"See {self.A} {self.MARK}{end} More", end)

    def test_a_markdown_link_is_marked_after_its_closing_bracket(self):
        self.assertEqual(self.body(f"Up 3% [AP]({self.A})."), f"Up 3% [AP]({self.A}) {self.MARK}.")
        self.assertEqual(self.body(f"Up ([AP]({self.A}))"), f"Up ([AP]({self.A}) {self.MARK})")

    def test_a_markdown_link_with_a_title_still_works(self):
        for title in ('"the story"', "'the story'"):
            self.assertEqual(self.body(f"[AP]({self.A} {title}) said"), f"[AP]({self.A} {title}) {self.MARK} said")

    def test_a_markdown_link_whose_text_is_the_address_is_marked_once(self):
        self.assertEqual(self.body(f"[{self.A}]({self.A}) said"), f"[{self.A}]({self.A}) {self.MARK} said")

    def test_angle_brackets_stay_around_the_address(self):
        self.assertEqual(self.body(f"See <{self.A}> now"), f"See <{self.A}> {self.MARK} now")
        self.assertEqual(self.body(f"[AP](<{self.A}>) now"), f"[AP](<{self.A}>) {self.MARK} now")

    def test_brackets_in_the_address_are_not_split(self):
        url = "https://example.com/wiki/Bruins_(NHL)"
        self.assertEqual(self.body(f"See {url}.", [url]), f"See {url} {self.MARK}.")
        self.assertEqual(self.body(f"[it]({url})", [url]), f"[it]({url}) {self.MARK}")

    def test_www_and_a_slash_do_not_hide_an_unopened_page(self):
        for link in ("https://www.example.com/a", "http://example.com/a/", "https://EXAMPLE.com/a?utm_source=x"):
            self.assertEqual(self.body(f"See {link} now"), f"See {link} {self.MARK} now", link)

    def test_www_and_a_slash_do_not_mark_a_page_that_was_read(self):
        for link in ("https://www.example.com/a", "http://example.com/a/"):
            self.assertEqual(self.body(f"See {link}", read=[self.A]), f"See {link}", link)

    def test_a_page_whose_read_failed_is_marked(self):
        self.remember("web_search", search(self.A))
        self.remember("web_extract", extract((self.A, "SCRAPE_SSL_ERROR")))
        self.assertEqual(self.final(f"Up {self.A}"), f"Up {self.A} {self.MARK}\n\n{SEARCHED}\n{self.A}")

    def test_a_mark_the_model_wrote_is_not_doubled(self):
        for text in (f"Up {self.A} {self.MARK}", f"Up [AP]({self.A}) {self.MARK}.", f"Up **{self.A}** {self.MARK}",
                     f"Up {self.A}. (Search result, page not opened)"):
            self.assertEqual(self.body(text), text)

    def test_another_links_mark_does_not_count(self):
        self.assertEqual(self.body(f"{self.A} {self.B} {self.MARK}", [self.A, self.B]),
                         f"{self.A} {self.MARK} {self.B} {self.MARK}")

    def test_a_link_no_tool_returned_gets_the_other_mark(self):
        self.assertEqual(self.body("See https://example.com/made-up"), f"See https://example.com/made-up {UNCHECKED}")

    def test_a_longer_path_is_a_different_page(self):
        self.assertEqual(self.body(f"See {self.A}/more"), f"See {self.A}/more {UNCHECKED}")

    def test_a_cron_reply_is_marked(self):
        self.assertEqual(self.body(f"Up {self.A}", platform="cron"), f"Up {self.A} {self.MARK}")

    def test_other_platforms_and_records_turns_are_untouched(self):
        self.remember("web_search", search(self.A))
        self.assertIsNone(self.final(f"Up {self.A}", platform="cli"))
        self.remember("web_search", search(self.A))
        self.remember("bets_summary", json.dumps({"success": True, "reply": f"Bets {self.A}"}))
        self.assertEqual(self.final("model"), f"Bets {self.A}")

    def test_the_rest_of_the_text_is_kept_exactly(self):
        self.assertEqual(self.body(f"  Line *one*\t{self.A}\n\n\n  Two  (x) "),
                         f"  Line *one*\t{self.A} {self.MARK}\n\n\n  Two  (x) ")

    def test_the_footer_does_not_change(self):
        self.remember("web_search", search(self.B, self.A))
        self.assertEqual(self.final(f"Up {self.A}."), f"Up {self.A} {self.MARK}.\n\n{SEARCHED}\n{self.A}\n{self.B}")

    def test_malformed_links_never_raise(self):
        bad = "https://[broken/a"
        self.assertEqual(self.body(f"See {bad} http://[ https://", [bad]), f"See {bad} {self.MARK} http://[ {UNCHECKED} https://")


class TestUncheckedMark(Base):
    """Phase 37: a brief on 2026-12-11 cited a link that no tool had returned, with no mark."""
    A, B, X = "https://example.com/a", "https://example.com/b", "https://example.com/made-up"
    body = TestUnopenedMark.body

    def test_a_link_in_neither_list_is_marked(self):
        self.assertEqual(self.body(f"Up 3%. {self.X}"), f"Up 3%. {self.X} {UNCHECKED}")

    def test_it_is_marked_when_every_fetched_page_was_read(self):
        self.remember("web_extract", extract((self.B, None)))
        self.assertEqual(self.final(f"Up {self.X}"), f"Up {self.X} {UNCHECKED}\n\n{READ}\n{self.B}")

    def test_one_of_each_kind_gets_its_own_mark(self):
        self.assertEqual(self.body(f"- {self.B}\n- {self.A}\n- {self.X}\n- end", read=[self.B]),
                         f"- {self.B}\n- {self.A} {TestUnopenedMark.MARK}\n- {self.X} {UNCHECKED}\n- end")

    def test_a_link_cited_twice_is_marked_twice(self):
        self.assertEqual(self.body(f"{self.X} and {self.X}"), f"{self.X} {UNCHECKED} and {self.X} {UNCHECKED}")

    def test_the_mark_goes_before_punctuation_after_the_link(self):
        for end in (".", ",", ";", ":", "!", "?", ")", ").", "**", "`", "'"):
            self.assertEqual(self.body(f"See {self.X}{end} More"), f"See {self.X} {UNCHECKED}{end} More", end)

    def test_brackets_in_the_address_are_not_split(self):
        url = "https://example.com/wiki/Bruins_(NHL)"
        self.assertEqual(self.body(f"See {url}."), f"See {url} {UNCHECKED}.")
        self.assertEqual(self.body(f"(see {url})"), f"(see {url} {UNCHECKED})")
        self.assertEqual(self.body(f"[it]({url}) ok"), f"[it]({url}) {UNCHECKED} ok")

    def test_a_markdown_link_is_marked_once_after_its_closing_bracket(self):
        self.assertEqual(self.body(f"Up [AP]({self.X})."), f"Up [AP]({self.X}) {UNCHECKED}.")
        self.assertEqual(self.body(f"[{self.X}]({self.X}) ok"), f"[{self.X}]({self.X}) {UNCHECKED} ok")
        self.assertEqual(self.body(f'[AP]({self.X} "the story") ok'), f'[AP]({self.X} "the story") {UNCHECKED} ok')

    def test_angle_brackets_stay_around_the_address(self):
        self.assertEqual(self.body(f"See <{self.X}> now"), f"See <{self.X}> {UNCHECKED} now")

    def test_www_a_slash_and_punctuation_do_not_mark_a_page_that_was_read(self):
        for link in ("https://www.example.com/a", "http://example.com/a/", f"({self.A}).", f"[AP]({self.A}),"):
            self.assertEqual(self.body(f"See {link}", read=[self.A]), f"See {link}", link)

    def test_a_page_read_without_a_search_is_not_marked(self):
        self.remember("web_extract", extract((self.A, None)))
        self.assertEqual(self.final(f"Up {self.A}"), f"Up {self.A}\n\n{READ}\n{self.A}")

    def test_a_page_that_failed_and_was_not_in_a_search_is_marked(self):
        self.remember("web_search", search(self.A))
        self.remember("web_extract", extract((self.X, "SCRAPE_SSL_ERROR")))
        self.assertEqual(self.final(f"Up {self.X}"), f"Up {self.X} {UNCHECKED}\n\n{SEARCHED}\n{self.A}")

    def test_a_link_with_either_mark_is_not_marked_again(self):
        for mark in (UNCHECKED, TestUnopenedMark.MARK, "(Link not checked)"):
            for link in (self.A, self.X):
                self.assertEqual(self.body(f"Up {link} {mark}."), f"Up {link} {mark}.")

    def test_a_link_only_in_the_cut_block_adds_no_mark(self):
        self.assertEqual(self.body(f"The answer\n\nSources:\n{self.X}"), "The answer")

    def test_a_cron_reply_is_marked(self):
        self.assertEqual(self.body(f"Up {self.X}", platform="cron"), f"Up {self.X} {UNCHECKED}")

    def test_other_platforms_and_records_turns_are_untouched(self):
        self.remember("web_search", search(self.A))
        self.assertIsNone(self.final(f"Up {self.X}", platform="cli"))
        self.remember("web_search", search(self.A))
        self.remember("bets_summary", json.dumps({"success": True, "reply": f"Bets {self.X}"}))
        self.assertEqual(self.final("model"), f"Bets {self.X}")

    def test_no_link_fetched_this_turn_means_no_mark(self):
        self.assertIsNone(self.final(f"Up {self.X}"))
        self.remember("web_search", search(self.A, success=False))
        self.assertIsNone(self.final(f"Up {self.X}"))

    def test_the_footer_does_not_list_it(self):
        self.remember("web_search", search(self.A))
        self.assertEqual(self.final(f"Up {self.X}."), f"Up {self.X} {UNCHECKED}.\n\n{SEARCHED}\n{self.A}")

    def test_the_rest_of_the_text_is_kept_exactly(self):
        self.assertEqual(self.body(f"  Line *one*\t{self.X}\n\n\n  Two  (x) "),
                         f"  Line *one*\t{self.X} {UNCHECKED}\n\n\n  Two  (x) ")

    def test_malformed_links_never_raise(self):
        for bad in ("https://[broken/a", "http://[", "https://.", "https://)))", "https://*"):
            self.assertTrue(self.body(f"See {bad} now").endswith(" now"), bad)


class TestNotFoundPages(Base):
    """Phase 39: a brief on 2026-12-11 listed NHL.com's "not found" page as a page the bot read."""
    LOST, A, B = "https://www.nhl.com/errors/not-found", "https://example.com/a", "https://example.com/b"

    def read(self, *urls):
        return self.p.web_sources("web_extract", extract(*[(u, None) for u in urls]))

    def test_it_is_left_out_and_the_good_pages_stay(self):
        self.remember("web_extract", extract((self.A, None), (self.LOST, None), (self.B, None)))
        self.assertEqual(self.final("answer"), f"answer\n\n{READ}\n{self.A}\n{self.B}")

    def test_only_not_found_pages_fall_back_to_the_search_list(self):
        self.remember("web_search", search(self.A))
        self.remember("web_extract", extract((self.LOST, None)))
        self.assertEqual(self.final("answer"), f"answer\n\n{SEARCHED}\n{self.A}")

    def test_only_not_found_pages_and_no_search_adds_nothing(self):
        self.remember("web_extract", extract((self.LOST, None)))
        self.assertIsNone(self.final("answer"))

    def test_each_spelling_is_left_out(self):
        for end in ("404", "not-found", "notfound", "page-not-found", "Not-Found", "404.html", "not-found/",
                    "404?from=x", "not-found#top", "404.html/?a=b"):
            for start in ("https://example.com/", "https://example.com/errors/"):
                self.assertEqual(self.read(start + end), [], start + end)

    def test_an_ordinary_page_with_such_words_is_kept(self):
        for url in ("https://example.com/404-explained", "https://example.com/404/story", "https://example.com/not-found-footage",
                    "https://example.com/lost-and-not-found", "https://example.com/a1404", "https://example.com/a?q=/not-found",
                    "https://example.com/a#/404", "https://example.com/errors", "https://example.com/"):
            self.assertEqual(self.read(url), [url], url)

    def test_a_search_result_is_not_checked(self):
        self.assertEqual(self.p.web_sources("web_search", search(self.LOST)), [self.LOST])

    def test_a_cited_link_to_it_is_marked(self):
        self.remember("web_extract", extract((self.A, None), (self.LOST, None)))
        self.assertEqual(self.final(f"Up {self.LOST}"), f"Up {self.LOST} {UNCHECKED}\n\n{READ}\n{self.A}")

    def test_a_cited_search_result_that_landed_there_is_marked(self):
        self.remember("web_search", search(self.B))
        self.remember("web_extract", extract((self.A, None), (self.LOST, None)))
        self.assertEqual(self.final(f"Up {self.B}", platform="cron"),
                         f"Up {self.B} {TestUnopenedMark.MARK}\n\n{READ}\n{self.A}\n\n{SEARCHED}\n{self.B}")

    def test_a_bad_address_beside_a_good_one_drops_neither_and_never_raises(self):
        bad = "https://[broken/a"
        self.assertEqual(self.read(bad, self.LOST, self.A), [bad, self.A])
        for url in (None, 404, ""):
            self.assertEqual(self.read(url, self.A), [self.A], url)


class TestModelSources(Base):
    """Phase 32: the model wrote its own Sources block above the code's (seen live 2026-12-09)."""
    FOOT = f"\n\n{SEARCHED}\nhttps://example.com/a"

    def read_both(self):
        """The turn read the two pages these replies cite, so neither link is marked. Returns the footer."""
        self.remember("web_search", search("https://example.com/a"))
        self.remember("web_extract", extract(("https://example.com/z", None), ("https://example.com/y", None)))
        return f"\n\n{READ}\nhttps://example.com/z\nhttps://example.com/y" + self.FOOT

    def cut(self, block, body="  The answer https://example.com/z"):
        foot = self.read_both()
        self.assertEqual(self.final(f"{body}\n\n{block}"), body + foot)

    def kept(self, text):
        foot = self.read_both()
        self.assertEqual(self.final(text), text + foot)

    def test_a_block_under_the_codes_read_label_is_cut(self):
        self.cut(f"{READ}\nhttps://example.com/z\nhttps://example.com/y")

    def test_a_block_under_the_codes_search_label_is_cut(self):
        self.cut(f"{SEARCHED}\nhttps://example.com/z\n")

    def test_a_block_under_a_made_up_label_is_cut(self):
        self.cut("Sources (pages opened):\nhttps://example.com/z")

    def test_a_plain_block_with_dash_items_is_cut(self):
        self.cut("Sources:\n- https://example.com/z  \n- https://example.com/y\n\n")

    def test_a_bold_block_with_numbered_items_is_cut(self):
        self.cut("**Sources:**\n1. https://example.com/z\n2. http://example.com/y")

    def test_a_heading_block_with_markdown_links_is_cut(self):
        self.cut("## sources\n\n- [Sled Magazine](https://example.com/z)")

    def test_two_blocks_in_a_row_are_both_cut(self):
        self.cut(f"{SEARCHED}\nhttps://example.com/z\n\n{SEARCHED}\nhttps://example.com/y")

    def test_a_sources_line_followed_by_prose_is_kept(self):
        self.kept("Answer.\n\nSources:\nThe two reviews disagree on price.")

    def test_a_block_with_a_line_that_has_no_link_is_kept(self):
        self.kept("Answer.\n\nSources:\n- https://example.com/z\n- Sled Magazine, 2026")

    def test_a_block_in_the_middle_is_kept(self):
        self.kept("Answer.\n\nSources:\nhttps://example.com/z\n\nOne more thing.")

    def test_a_sentence_with_the_word_is_kept(self):
        self.kept("Sources disagree: https://example.com/z")
        self.kept("Answer.\n\nMy sources are below:\nhttps://example.com/z")

    def test_a_sources_line_with_nothing_under_it_is_kept(self):
        self.kept("Answer.\n\nSources:")

    def test_a_reply_that_is_only_a_block_is_kept_whole(self):
        self.kept("Sources:\nhttps://example.com/z")

    def test_no_footer_means_no_cut(self):
        text = "Answer.\n\nSources:\nhttps://example.com/z"
        self.assertIsNone(self.final(text))
        self.remember("web_search", search("https://example.com/a", success=False))
        self.assertIsNone(self.final(text))
        self.remember("web_search", search("https://example.com/a"))
        self.assertIsNone(self.final(text, platform="cli"))

    def test_a_cron_run_is_cut_too(self):
        self.remember("web_search", search("https://example.com/a"))
        self.assertEqual(self.final("Digest.\n\nSources:\nhttps://example.com/z", platform="cron"),
                         "Digest." + self.FOOT)

    def test_a_records_turn_is_the_tool_text_as_before(self):
        self.remember("web_search", search("https://example.com/a"))
        self.remember("bets_summary", json.dumps({"success": True, "reply": "Sources:\nhttps://example.com/z"}))
        self.assertEqual(self.final("model text"), "Sources:\nhttps://example.com/z")

    def test_strip_helper_is_pure(self):
        self.assertEqual(self.p.strip_model_sources("A\n\nSources:\nhttps://example.com/z"), "A")
        self.assertEqual(self.p.strip_model_sources("A"), "A")
        self.assertEqual(self.p.strip_model_sources(""), "")


def summary(reply=None, error=None, **extra):
    """A bets_summary result as aa_records returns it (Phase 18), or an error."""
    if reply is not None:
        return json.dumps({"success": True, "reply": reply, "instructions": "quote", **extra})
    return json.dumps({"success": False, "error": error, "instructions": "say so", **extra})


class TestRecordsReply(Base):
    """Phase 19 (Casey, 2026-12-07): after bets_summary the reply is the tool's text only."""

    def test_the_reply_is_the_tool_text_exactly(self):
        text = "Betting record from records/sports-betting/bets.csv, worked out by code: 2 rows.\nRecord: 1-1-0"
        self.remember("bets_summary", summary(text))
        self.assertEqual(self.final("You went 1-1 with a profit of +25.00!"), text)

    def test_two_calls_in_call_order(self):
        self.remember("bets_summary", summary("overall"))
        self.remember("bets_summary", summary("by sport"))
        self.assertEqual(self.final("answer"), "overall\n\nby sport")

    def test_the_same_text_twice_is_shown_once(self):
        self.remember("bets_summary", summary("overall"))
        self.remember("bets_summary", summary("overall"))
        self.assertEqual(self.final("answer"), "overall")

    def test_a_failed_call_is_shown_plainly_never_the_model_text(self):
        self.remember("bets_summary", summary(error="No bets file yet (records/sports-betting/bets.csv)."))
        self.assertEqual(self.final("You are up 40.00."),
                         "Could not work out the betting totals: No bets file yet (records/sports-betting/bets.csv).")

    def test_a_refused_call_is_shown_plainly(self):
        self.remember("bets_summary", json.dumps({"error": "group_by must be one of sport, book, market, month"}))
        self.assertEqual(self.final("answer"),
                         "Could not work out the betting totals: group_by must be one of sport, book, market, month")

    def test_a_success_wins_over_an_earlier_failure(self):
        self.remember("bets_summary", json.dumps({"error": "bad group_by"}))
        self.remember("bets_summary", summary("overall"))
        self.assertEqual(self.final("answer"), "overall")

    def test_an_unreadable_result_is_an_error_never_the_model_text(self):
        for bad in ("not json", json.dumps([1]), json.dumps({"success": True}), json.dumps({"success": True, "reply": 5}),
                    json.dumps({"success": True, "reply": ""}), None):
            self.remember("bets_summary", bad, turn="u")
            self.assertEqual(self.final("You are up 40.00.", turn="u"),
                             "Could not work out the betting totals: the tool returned an unreadable result.", bad)

    def test_a_failed_result_with_a_reply_key_is_still_a_failure(self):
        self.remember("bets_summary", json.dumps({"success": False, "reply": "stale totals", "error": "x"}))
        self.assertEqual(self.final("answer"), "Could not work out the betting totals: x")

    def test_a_warning_key_does_not_hide_the_reply(self):
        self.remember("bets_summary", summary("overall", _warning="team: not a parameter of bets_summary"))
        self.assertEqual(self.final("answer"), "overall")

    def test_records_win_over_web_and_no_footer_is_added(self):
        self.remember("web_search", search("https://example.com/a"))
        self.remember("web_extract", extract(("https://example.com/a", None)))
        self.remember("bets_summary", summary("overall"))
        self.assertEqual(self.final("answer with a link https://example.com/a"), "overall")

    def test_other_platforms_unchanged_and_the_turn_is_cleared(self):
        self.remember("bets_summary", summary("overall"))
        self.assertIsNone(self.final("answer", platform="cli"))
        self.assertEqual(self.p._seen, {})

    def test_records_turns_do_not_mix(self):
        self.remember("bets_summary", summary("one"), turn="t1")
        self.remember("web_search", search("https://example.com/b"), turn="t2")
        self.assertEqual(self.final("x", turn="t1"), "one")
        self.assertEqual(self.final("y", turn="t2"), f"y\n\n{SEARCHED}\nhttps://example.com/b")

    def test_a_recorded_bet_is_the_whole_reply(self):
        text = "Recorded on line 3 of records/sports-betting/bets.csv:\n  odds: +150"
        self.remember("bet_add", summary(text))
        self.assertEqual(self.final("Done! I recorded it at 2.50. Want me to add another?"), text)

    def test_a_bet_that_was_not_recorded_says_so_never_the_model_text(self):
        self.remember("bet_add", summary(error='odds "1.91" are not American odds.'))
        self.assertEqual(self.final("Recorded!"), 'Not recorded: odds "1.91" are not American odds.')
        self.remember("bet_add", "not json")
        self.assertEqual(self.final("Recorded!"), "Not recorded: the tool returned an unreadable result.")
        self.remember("bet_add", json.dumps({"error": "missing required parameter: stake"}))
        self.assertEqual(self.final("Recorded!"), "Not recorded: missing required parameter: stake")

    def test_an_add_then_a_summary_show_both_in_order(self):
        self.remember("bet_add", summary("Recorded on line 3"))
        self.remember("bets_summary", summary("overall"))
        self.assertEqual(self.final("answer"), "Recorded on line 3\n\noverall")

    def test_a_failed_add_is_not_hidden_by_a_summary_that_worked(self):
        self.remember("bet_add", summary(error="stake is missing."))
        self.remember("bets_summary", summary("overall"))
        self.assertEqual(self.final("Recorded, and here is your record."),
                         "Not recorded: stake is missing.\n\noverall")

    def test_a_failed_add_is_dropped_when_the_retry_recorded_it(self):
        self.remember("bet_add", summary(error="stake is missing."))
        self.remember("bet_add", summary("Recorded on line 3"))
        self.assertEqual(self.final("answer"), "Recorded on line 3")

    def test_a_settled_bet_is_the_whole_reply(self):
        self.remember("bet_settle", summary("Settled line 2 of records/sports-betting/bets.csv:\n  result: win"))
        self.assertEqual(self.final("Nice win! That pays $35."),
                         "Settled line 2 of records/sports-betting/bets.csv:\n  result: win")

    def test_a_bet_that_was_not_settled_says_so(self):
        self.remember("bet_settle", summary(error="there is no bet on line 9."))
        self.assertEqual(self.final("Settled!"), "Not settled: there is no bet on line 9.")

    def test_a_failed_settle_is_not_hidden_by_a_summary_that_worked(self):
        self.remember("bet_settle", summary(error="the bet on line 2 is already settled as win."))
        self.remember("bets_summary", summary("overall"))
        self.assertEqual(self.final("Done."), "Not settled: the bet on line 2 is already settled as win.\n\noverall")

    def test_a_holding_set_reply_is_the_whole_reply(self):
        self.remember("holding_set", summary("Updated line 3 of records/finance/holdings.csv:\nBTC 0.75 at Kraken."))
        self.assertEqual(self.final("Got it, you now hold 0.57 BTC!"),
                         "Updated line 3 of records/finance/holdings.csv:\nBTC 0.75 at Kraken.")

    def test_a_holding_that_was_not_changed_says_so(self):
        self.remember("holding_set", summary(error="amount is missing."))
        self.assertEqual(self.final("Recorded!"), "Holding not changed: amount is missing.")
        self.remember("holding_set", "not json")
        self.assertEqual(self.final("Recorded!"), "Holding not changed: the tool returned an unreadable result.")

    def test_a_failed_holding_is_dropped_when_the_retry_worked(self):
        self.remember("holding_set", summary(error="held_at is missing."))
        self.remember("holding_set", summary("Recorded on line 2"))
        self.assertEqual(self.final("answer"), "Recorded on line 2")

    def test_the_holdings_list_is_the_whole_reply(self):
        self.remember("holdings_show", summary("Holdings from records/finance/holdings.csv, listed by code: 1 row."))
        self.assertEqual(self.final("You hold about 0.6 BTC."),
                         "Holdings from records/finance/holdings.csv, listed by code: 1 row.")

    def test_holdings_that_could_not_be_read_say_so(self):
        self.remember("holdings_show", summary(error="No holdings file yet (records/finance/holdings.csv)."))
        self.assertEqual(self.final("You hold nothing."),
                         "Could not read the holdings: No holdings file yet (records/finance/holdings.csv).")

    def test_a_set_then_the_list_show_both(self):
        self.remember("holding_set", summary("Recorded on line 2"))
        self.remember("holdings_show", summary("Holdings from x"))
        self.assertEqual(self.final("ok"), "Recorded on line 2\n\nHoldings from x")

    def test_a_position_add_reply_is_the_whole_reply(self):
        self.remember("position_add", summary("Recorded on line 2 of records/finance/positions.csv:\nlong 100 AAPL."))
        self.assertEqual(self.final("Done, 10 shares recorded!"),
                         "Recorded on line 2 of records/finance/positions.csv:\nlong 100 AAPL.")

    def test_a_position_that_was_not_recorded_says_so(self):
        self.remember("position_add", summary(error="size is missing."))
        self.assertEqual(self.final("Recorded!"), "Position not recorded: size is missing.")
        self.remember("position_add", "not json")
        self.assertEqual(self.final("Recorded!"), "Position not recorded: the tool returned an unreadable result.")

    def test_a_position_close_reply_is_the_whole_reply(self):
        self.remember("position_close", summary("Closed line 2 of records/finance/positions.csv:\nprofit +250.00."))
        self.assertEqual(self.final("Closed, you made about $300!"),
                         "Closed line 2 of records/finance/positions.csv:\nprofit +250.00.")

    def test_a_position_that_was_not_closed_says_so(self):
        self.remember("position_close", summary(error="close_price is missing."))
        self.assertEqual(self.final("Closed!"), "Position not closed: close_price is missing.")
        self.remember("position_close", "not json")
        self.assertEqual(self.final("Closed!"), "Position not closed: the tool returned an unreadable result.")

    def test_the_open_positions_then_a_close_show_both(self):
        self.remember("position_close", summary("Open positions in x:\n  line 2: y"))
        self.remember("position_close", summary("Closed line 2"))
        self.assertEqual(self.final("ok"), "Open positions in x:\n  line 2: y\n\nClosed line 2")

    def test_the_open_list_then_a_settle_show_both(self):
        self.remember("bet_settle", summary("Open bets in records/sports-betting/bets.csv:\n  line 2: x"))
        self.remember("bet_settle", summary("Settled line 2"))
        self.assertEqual(self.final("ok"), "Open bets in records/sports-betting/bets.csv:\n  line 2: x\n\nSettled line 2")

    def test_the_positions_list_is_the_whole_reply(self):
        self.remember("positions_show", summary("Positions from records/finance/positions.csv, listed by code."))
        self.assertEqual(self.final("You made about $400."),
                         "Positions from records/finance/positions.csv, listed by code.")

    def test_positions_that_could_not_be_read_say_so(self):
        self.remember("positions_show", summary(error="No positions file yet (records/finance/positions.csv)."))
        self.assertEqual(self.final("You have no positions."),
                         "Could not read the positions: No positions file yet (records/finance/positions.csv).")

    def test_records_text_helper_is_pure(self):
        self.assertEqual(self.p.records_text(summary("overall")), (True, "overall"))
        self.assertEqual(self.p.records_text(json.dumps({"error": "x"})),
                         (False, "Could not work out the betting totals: x"))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    failed = len(result.failures) + len(result.errors)
    print(f"passed={result.testsRun - failed} failed={failed}")
    raise SystemExit(1 if failed else 0)
