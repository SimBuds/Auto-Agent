# Auto-Agent

Casey's personal Telegram bot for three money lanes: sports betting (Bet365,
theScore), margin and options trading (Questrade), and crypto (Kraken). It
looks up news on request, with a quote for each fact and a Sources list, and
runs scheduled jobs that message Casey, starting with a morning news digest.

**It is read-only.** It never places a bet, an order or a transfer, never
logs in to a sportsbook, broker or exchange, and holds no credentials for
one. It answers Casey only, in one Telegram DM.

**It is also Casey's interview practice (since 2026-12-04):** a local
journal, a Google Cloud pipeline into BigQuery with dbt and a dashboard,
and the digest published through Contentful to a small Next.js page with
GTM and GA4. Only public data leaves the PC, and Casey presses publish.
None of it is built yet. The plan is in [`PLAN.md`](PLAN.md), *Second
purpose*.

**Status: being set up (since 2026-12-01).** The setup guide below grows as
each step runs on the ZBOX. Progress is in [`PLAN.md`](PLAN.md), *Roadmap*.
This repo was earlier a test of Hermes in a VM (2026-09-25 to 2026-11-21).
That guide is in git at `fe9f7da`.

[Hermes Agent](https://github.com/NousResearch/hermes-agent) runs on the
ZBOX, an always-on mini PC. The model stays on the main PC's llama.cpp
router, reached through a reverse SSH tunnel that the PC opens. When the PC
is off, the bot answers "not online" from code.

```text
PC                                          ZBOX
  llama.cpp router 127.0.0.1:8080  <-----   Hermes Agent, base_url http://127.0.0.1:8080/v1
  aa-tunnel service: ssh -R  ------------>  (the tunnel's one forward)
Telegram (your phone)  <------------------  Hermes's Telegram gateway and cron
```

**You need:** the ZBOX running Debian with a `hermes` user, and the Local-LLM
router on the PC's loopback (models `gemma`, `qwen`, `lite`, context
131,072). This bot uses `qwen`.

[`PLAN.md`](PLAN.md) holds the purpose, what was learned behind each
setting, the persistence split and the roadmap.

## Setup guide

Each block says where it runs: `local terminal, host` (the PC) or `ZBOX`.
Every ZBOX command is run by Casey. A step that only a browser can do names
its console, such as `Google Cloud console` or `Contentful web app`. Casey
runs every command that creates or changes a cloud resource.

The steps land with the roadmap: reset the ZBOX, install Hermes and
`aa_guard` with `scripts/install-zbox.sh`, open the tunnel, then set up
Telegram. None has run yet.

## Using it

Everything happens in one plain DM with the bot. BotFather's Threaded Mode
stays off and no `dm_topics` are declared. Topics were tried and dropped
(2026-11-17): with Threaded Mode on there is no plain chat, every message
in All Messages opens a new topic, and deleting topics leaves Hermes
pointing at thread IDs that no longer exist. Send `/new` to start a fresh
session, and when a chat starts repeating itself: a session's earlier
replies steer the next ones. Messages sent while the gateway is down are
dropped, not queued. `/skills pending` lists skills waiting for approval.

### Asking for research

Send these in the chat, starting with `/new`, with the capitals filled in.
They are the patterns tested on tech topics in the VM test (2026-11-17),
with that test's own topic and setup replaced by placeholders. The
money-lane versions are tested in the roadmap's digest phase. Each asks for a quote per fact, because
tested replies were accurate where they quoted the page and drifted where
they did not: a number added, a word made stronger, or a fact credited to
the wrong source. Treat a reply as a map. Before acting on a claim, open its
link.

**News** (tested: quoted facts all held up)

```text
Search the web for the most important TOPIC news from the past 7 days. I care about WHO I AM AND WHAT I DO, so skip WHAT TO SKIP. Give me up to 5 items; fewer is fine. Check each page's own date and drop anything older than 7 days. For each: a bold one-line headline, the date, a short exact quote from the page that supports it, one sentence on why it matters to me, and the link. Every fact needs a quote or leave it out. End with a "Sources" list.
```

**Deep research** (tested: the core findings were real, some details
stretched)

```text
Research this question and answer it for me: QUESTION. Start with a 3-sentence answer. Then group the evidence under short headings, each claim with a short exact quote from the page and its link. Do not state the same finding twice. End with what is still uncertain and a "Sources" list. Keep it short enough to read on a phone.
```

Prices and odds change by the minute. Confirm on the source before acting.

### Scheduling from Telegram

Ask in the chat, in plain words: "every weekday at 8am, find the top three
news items for my watchlist and summarize them with links". Hermes creates
a cron job, and each run posts its result back in the chat. Ask "list my
scheduled tasks" or "remove the watchlist task" the same way. `/cron` does
not work in Telegram (it is CLI-only).

The model runs on the PC, so pick a time when the PC is usually on. A job
that fires while it is off posts "Not online. The PC was off, so this run
was skipped." and runs again at its next time.

Every scheduled job can only use the web tools, and the `aa_guard` plugin
(`hermes-plugin/aa_guard/`) refuses any job that asks for more: other
tools, a script, a working directory, or delivery anywhere but the chat it
came from. A refused request comes back as "Scheduling blocked by
aa_guard: ...". Why the guard exists is in PLAN.md, *What we learned*,
*Cron*. Widening it is a security change that Casey approves first.

### Offline reply

`aa_guard` also answers for a router that is not there. With
`AA_ROUTER_URL=http://127.0.0.1:8080` in `~/.hermes/.env` on the ZBOX, it
checks the router's `/health` before every model call. If nothing answers,
a chat message gets "Not online right now. The PC is off. Try again later."
and a scheduled job posts "Not online. The PC was off, so this run was
skipped.", with no model call. Unset, there is no check. It is unit tested
and has not yet run in a live Hermes. The details are in PLAN.md, *Model
and router* and *Cron*.

### The journal

A private record of your bets and trades, in one SQLite file on the PC. It
is not part of the bot: nothing in it reaches the ZBOX, Google Cloud or
Contentful, and the code uses no network. The file is created on first use
at `~/.local/share/auto-agent/journal.db`, readable by you only. Set
`AA_JOURNAL_DB` or pass `--db` to keep it somewhere else.

```bash
# Runs in: local terminal, host, from the repo folder. Each line adds or changes one row in your journal.
python3 journal/journal.py bet --book Bet365 --sport NHL --event "TOR v MTL" --selection TOR --odds 1.91 --stake 20
python3 journal/journal.py settle bet 1 --result loss        # win, loss, push or void
python3 journal/journal.py trade --account Questrade --lane option --symbol "XYZ 60C" --side long --qty 1 --price 2.00 --multiplier 100 --currency USD --fees 1.99
python3 journal/journal.py settle trade 1 --price 1.50 --fees 1.99
python3 journal/journal.py report                            # read-only
```

- Odds are decimal. Money is typed in dollars and stored in cents.
- `--date YYYY-MM-DD` backdates an entry. It defaults to today.
- `--lane` is `stock`, `option` or `crypto`, and `--side` is `long` or
  `short`. An option contract needs `--multiplier 100`.
- Each `bet` and `trade` line prints the row's number, which `settle` takes.
  The lines above are examples and are not safe to run twice: each run adds
  a row.
- A refused entry prints one `journal:` line and changes nothing.

`report` shows results by lane and currency, then a running total by day.
A bet's ROI is total profit over total stake, not the average of each
bet's return. Currencies are never added together. The SQL is in
`journal/schema.sql` (the `settled` view) and at the top of
`journal/journal.py`.

## Hermes config

The values the setup applies, and why.

| Key | Value | Why |
| --- | --- | --- |
| `model.provider` | `custom` | Any OpenAI-compatible server |
| `model.base_url` | `http://127.0.0.1:8080/v1` | The PC's router, through the tunnel |
| `model.default` | `qwen` | One pinned model, the best tool caller on the router |
| `model.default_headers` | `{Host: localhost:8080}` | Passes llama.cpp's localhost Host check (see PLAN.md, *Model and router*) |
| `model.api_key` | `local` | A placeholder: the router has no auth |
| `model.context_length` | `131072` | The router's context, stated rather than guessed |
| `skills.write_approval` | `true` | Skills Hermes writes wait in `~/.hermes/pending/skills/` until you approve them (`/skills pending`, `/skills approve`) |
| `auxiliary.background_review.enabled` | `false` | Stops the post-run review drafting skills and memory notes on its own |
| `platform_toolsets.telegram` | `[web, todo, clarify, session_search, memory, cronjob]` | Telegram chats can search the web, plan, ask you questions, search past chats, keep notes and schedule tasks (guarded by `aa_guard`). They cannot run commands or write files |
| `platform_toolsets.cron` | `[web]` | Every cron job can only search and read the web. Unset, cron jobs get Hermes's default tools, terminal included |

Leave the managed local runtime (`local_runtime`) off: the model lives on
the PC. A new skill is instructions Hermes reuses without asking, so read
its `SKILL.md` before trusting it.

### Router and models

- Model: `model.default`. Pin one, so Hermes never makes the router swap
  models.
- Context: `model.context_length` must match what the router serves. Read it
  on the PC with `curl -s http://127.0.0.1:8080/v1/models` (`--ctx-size` in
  each model's `args`). Below 512K, Hermes compacts the conversation at 75%
  of it, so a smaller value compacts sooner.

## Repo layout

| Path | What it is |
| --- | --- |
| `hermes-plugin/aa_guard/`, `hermes-plugin/test_aa_guard.py` | The plugin (cron guard and offline reply) and its tests. `python3 hermes-plugin/test_aa_guard.py` must end `passed=41 failed=0` |
| `journal/` | The local journal: `schema.sql`, `journal.py` and its tests. `python3 -B journal/test_journal.py` must end `passed=24 failed=0` |
| `PLAN.md`, `AGENTS.md` | The why and the roadmap, and the rules for coding agents |
