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

    def test_pages_read_win_over_search_results(self):
        self.remember("web_search", search("https://example.com/a", "https://example.com/b"))
        self.remember("web_extract", extract(("https://example.com/b", None)))
        self.assertEqual(self.final("answer"), f"answer\n\n{READ}\nhttps://example.com/b")

    def test_errored_page_is_left_out(self):
        self.remember("web_search", search("https://example.com/a"))
        self.remember("web_extract", extract(("https://example.com/x", "CRAWL_LIVECRAWL_TIMEOUT"),
                                             ("https://example.com/y", None)))
        out = self.final("answer")
        self.assertTrue(out.endswith(f"{READ}\nhttps://example.com/y"))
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
        text = "  Line one https://example.com/z\n\nSources:\n- https://example.com/z  "
        self.remember("web_search", search("https://example.com/a"))
        self.assertTrue(self.final(text).startswith(text + "\n\n"))

    def test_web_sources_helper_is_pure(self):
        self.assertEqual(self.p.web_sources("web_search", search("https://example.com/a")), ["https://example.com/a"])
        self.assertEqual(self.p.web_sources("web_extract", extract(("https://example.com/b", ""))),
                         ["https://example.com/b"])
        self.assertEqual(self.p.web_sources("read_file", "{}"), [])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    failed = len(result.failures) + len(result.errors)
    print(f"passed={result.testsRun - failed} failed={failed}")
    raise SystemExit(1 if failed else 0)
