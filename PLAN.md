# PLAN.md: Auto-Agent, a read-only money-lanes bot in Telegram

**Status: finished (2026-12-28).** The bot was built from 2026-12-01 to
2026-12-11 and did what it was for. Casey removed its VM on 2026-12-28. See
[How it ended](#how-it-ended).

This was the repo's second use. The first was a test of Hermes in a VM
(2026-09-25 to 2026-11-21, see
[Earlier: the VM test](#earlier-the-vm-test)). A side purpose, interview
practice on Google Cloud and Contentful, was added on 2026-12-04 and
dropped on 2026-12-06, and its local journal went with it (in git at
`8e7cde7`).

[Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research)
ran in a Debian VM on the main PC and used the model on the PC's Local-LLM
router. Casey talked to it in one private Telegram chat. A move to the
ZBOX, an always-on mini PC, was planned and not done (see
[Not done: the ZBOX](#not-done-the-zbox)). This file holds the purpose, the
principles, the shape, how it ended, and what the work taught. The setup
steps are in [`README.md`](README.md). The sections below are written in
the present tense, as they stood while the bot ran.

---

## Purpose

A Hermes bot in a VM that Casey talks to in Telegram. It researches,
schedules and keeps track for three money lanes:

- **Sports betting:** Bet365 and theScore.
- **Margin and options trading:** Questrade.
- **Crypto:** Kraken.

What it does:

- **Researches trends and news on request** for any lane, with a short
  exact quote for each fact and a Sources list.
- **Runs scheduled jobs** through Hermes cron that message Casey. The first
  is a nightly news digest across the three lanes.
- **Helps organize the lanes.** Casey types bets, crypto holdings and
  margin or options positions into the chat, and Hermes keeps them in its
  own memory and notes in the VM (the `memory` and `todo` tools Telegram
  already has). Casey asks for them back in the chat. Nothing is read from
  an account.
- **Answers Casey only**, in one Telegram DM.

What it never does: place a bet, an order, a trade, a transfer or a
withdrawal, log in to a sportsbook, broker or exchange, or hold a credential
for one. It reads public data, and what Casey tells it. Hermes never
publishes, submits, posts or pushes anywhere but Casey's chat, and never
touches Jobhunt or SEO-LLM data. The rules are in `AGENTS.md`,
*Project-specific rules*.

## Principles

- **Read-only on money.** Every tool reads public data. Nothing that could
  act on an account is written, even behind a flag.
- **Hermes's own features first.** Chat, web tools, memory and cron already
  cover search, organizing and scheduling. Custom code is written only for a
  gap seen in real use, and kept as small as the gap.
- **Try it by hand before scheduling it.** A prompt runs once in chat and
  gives a good answer before it becomes a job.
- **The toolset list is the security surface.** Telegram and cron get tools
  that read the web and keep notes. Nothing that runs commands or writes
  files is reachable from chat, and `aa_guard` holds every scheduled job to
  the web tools.
- **Casey's records come from Casey.** Bets, holdings and positions enter
  only when Casey types them in the chat. They stay in the chat and in
  Hermes's memory in the VM, never in this repo, and the bot never fetches
  them from an account.
- **Code writes the exact parts.** Where exactness matters (links, numbers,
  odds), code fetches and formats, and the model only judges or quotes.

## Shape

```text
host (this PC, on when Casey uses it)          VM (QEMU, user-mode NAT)                     Phone
  llama-server router 127.0.0.1:8080  <----    10.0.2.2:8080 (the host's loopback)
    qwen4, one model at a time                   Hermes Agent, base_url 10.0.2.2:8080/v1    -->  Telegram, one DM
  ssh -p 22220 hermes@localhost  -------->       Telegram gateway and cron scheduler
```

The router stays bound to loopback, and the VM reaches it as `10.0.2.2`. The
bot exists only while the PC and the VM are on: with either off, messages are
dropped and scheduled jobs do not fire. When the VM is up and the router does
not answer, `aa_guard` answers "not online" with no model call.

## How Casey uses it

- **Ask in the chat.** `/new` starts a fresh session. Memory and skills are
  shared. Send `/new` when a chat starts repeating itself.
- **Schedule by asking.** A job's results post back in the chat.
- **Write prompts the way Hermes's docs advise** for scheduled work: fully
  self-contained (a job starts fresh and does not see the chat), who the
  reader is and what to skip, a time window ("past 24 hours"), the output
  shape, and `continuity` on recurring jobs so each run sees its last output
  and skips repeats.
- **Treat a reply as a map.** Before acting on a claim, open its link. Prices
  and odds move by the minute.

---

## How it ended

Casey marked the work finished on 2026-12-28. The three things the bot was
for all worked live: research on request, scheduled jobs, and keeping
Casey's records.

**Done**

1. A VM with a pinned Hermes on the router's `qwen4` (2026-12-06), moved
   to Hermes v1.0.0 on 2026-12-08.
2. The Telegram gateway, `aa_guard` and the offline reply, proven live for
   chat and for scheduled jobs (2026-12-06).
3. A scheduled digest across the three lanes, web tools only. It ran at
   7:00 from 2026-12-07 and at 20:00 from 2026-12-08.
4. A Sources footer written by code (2026-12-06). Code also marks a cited
   link whose page was not opened (2026-12-10) and one that no web tool
   returned (2026-12-11).
5. Records kept by code (Casey, 2026-12-07: "needs to be 100% accurate").
   Eight tools add, settle, close and list bets, holdings and positions,
   and work out the totals (2026-12-07 to 2026-12-10). The model reads a
   bet slip photo, and Casey confirms it before it is recorded. With a
   tool for every record, the `file` toolset came off Telegram
   (2026-12-10).
6. The Odds API collector, ported from Friends-Hermes (2026-12-07). It
   passes its tests on captured responses. No live run is recorded.

**Retired**

- Odds lines and scores, in chat and in scheduled jobs (Casey,
  2026-12-11). That left the collector unused by the bot. It stays in the
  repo because Local-LLM plans to adapt it.

**Not done**

- The move to the ZBOX, deferred on 2026-12-04.
- A scheduled backup of the records. The manual one was first run on
  2026-12-07, and no run of the restore is recorded.
- Price tools on public market-data endpoints. They were to be built only
  if Casey asked.
- A current value for holdings or open positions, partial closes, and
  broker fees in the profit.

**Known limits**

- The rules in `hermes-config/SOUL.md` are instructions to the model.
  Nothing in code checks how old a page is, or that a quote is on it.
- A "not found" page at an ordinary address is listed as read, and an
  opened page that redirected can be marked "(link not checked)".
- `aa_guard` is the only barrier between a scheduled job and the records
  tools (*What we learned*, *Cron*).

**Where it led.** Local-LLM's own agent (`scripts/agent` in that repo) runs
on the same router with no Hermes, Telegram or VM. It takes the source
rules, the guard's restrictions and the odds collector from this repo at
`e4b48fe` as reference. It leaves out the tracking of bets, holdings and
positions.

**Outside this repo.** The VM, its snapshots and everything on its disk are
gone. The Telegram bot's token stays valid until it is revoked in
BotFather.

---

## What we learned

Most of this comes from the VM test.

**Model and router**
- Use `qwen4` (Casey, 2026-12-06), Qwen4 35B A3B, which the router has
  served since 2026-12-04. In Local-LLM's tests that day it made 39 of 39
  tool calls (`qwen` 39, `lite` 33, `gemma` 30) and passed 27 of 28 agent
  tasks, the best on the router (`qwen` 24). It generates at about 36 tokens
  per second against `qwen`'s 63, so replies take nearly twice as long. The
  bot used `qwen` from 2026-12-01 to 2026-12-06. Pin one model so Hermes
  never makes the router swap. `freedom`, the uncensored tune of the same base that
  the VM test used, left the router on 2026-11-20.
- llama.cpp builds from 2026-11-16 on (commit `a1a68eb79`) reject any
  request whose `Host` header is not localhost when `--cors-origins` is
  `localhost`, with "Cross-origin request not allowed". The VM reaches the
  router as `10.0.2.2`, so without a fix every call fails with HTTP 403,
  which Hermes reports as a rejected API key. Hermes sends
  `Host: localhost:8080` through `model.default_headers`.
- `aa_guard` answers for a router that is not there. With `AA_ROUTER_URL`
  set in `~/.hermes/.env`, a `pre_llm_call` hook asks the router's
  `/health` with a 2 second limit before every model call. If the
  connection fails, the turn ends with "Not online right now. The PC is
  off. Try again later." and no model call. Any HTTP answer counts as up,
  including a 503 during a model swap. Unset, there is no check. The value
  needs its `http://`: urllib treats `127.0.0.1:8080` as a failed
  connection, which would read as offline for good, so the hook checks the
  scheme first and skips the check with a warning. If the hook itself
  raises, Hermes logs it and the turn goes ahead (v0.23.2
  `agent/turn_context.py`). Proven live in the VM on 2026-12-06 (*Updates*).
  The text says the PC is off, which was the ZBOX's
  case. In the VM the same reply means the router is stopped or restarting.
- The router has one slot. Sub-agents and parallel tool calls wait their
  turn, and so do Jobhunt and SEO-LLM while Hermes works.
- An idle model sleeps after 10 minutes and frees its VRAM. Hermes makes no
  model calls while idle. A cold `qwen4` load takes about 16 seconds
  (Local-LLM, 2026-12-04).
- Every session starts by reading about 15.6K tokens of system prompt and
  tool definitions (about 14.5 seconds with `qwen`, and slower with
  `qwen4`, which reads prompts at 842 tokens per second against 1,046).
  Later turns reuse the cache.
- Thinking is on by default (`agent.reasoning_effort` medium). With
  `qwen4`, Hermes v0.23.6 warns "qwen4 rejects reasoning effort medium" and
  uses the route's default. The turn still thinks and answers (2026-12-06).
- The context is 131,072 tokens, set by the router. Hermes compacts at 50%
  of it in v0.23.6 (its config comments and the status bar, 2026-12-06. The
  VM test recorded 75%). Fewer toolsets leave more room. An oversized request gets HTTP 400
  from the router rather than being truncated.
- `llama-server` has crashed on NVIDIA Xid 31 faults. A crash kills the
  request in flight, and the router reloads on the next one.

**Safety**
- The VM is the sandbox, and the toolset list and `aa_guard` are the
  boundary inside it. The VM can reach every service on the PC's loopback,
  not only the router, and quickemu forwards SSH on all host interfaces, so
  SSH in the VM is key-only.
- A VM started with `--status-quo` runs qemu with `-snapshot`, and every
  change in that session is silently discarded at shutdown.
- Hermes's command scanner (Tirith) neither reliably allows nor reliably
  stops a command: it ran flagged commands "auto-approved" and refused
  harmless ones. Do not count on it.
- Skills Hermes writes wait for approval (`skills.write_approval true`),
  because one was written unasked and truncated. The post-run background
  review is off, because it drafted near-duplicate skills run after run.

**Telegram**
- An empty toolset list leaves the model printing tool calls as JSON text. A
  session holding those replies made it repeat one search until Hermes's
  loop guard stopped it. `/new` cleared it.
- Only the allowlisted user ID gets answers, and the bot cannot join
  groups. Messages sent while the gateway is down are dropped, not queued.
- The gateway unit restarts itself after a crash (`Restart=always`), and a
  manual `systemctl --user stop` stays stopped. Starting at boot with no
  login needs linger for the `hermes` user.
- Topics (`platforms.telegram.extra.dm_topics` with BotFather's Threaded
  Mode) were tried and dropped for one plain chat (2026-11-17). With
  Threaded Mode on there is no plain chat, and deleted topics leave Hermes
  holding dead thread IDs (`dm_topics`, `TELEGRAM_CRON_THREAD_ID`).

**Cron**
- Hermes's own scheduler runs inside the gateway, so jobs fire only while
  the VM is up. A job's time must fall when the PC and the VM are usually
  on. A job missed while the gateway was
  down runs once on return if the job has `catch_up` on. `grace_minutes`
  cannot be cleared once set. Avoid 02:00, which does not exist on the
  March daylight-saving night.
- A job's own `enabled_toolsets` beats `platform_toolsets.cron` (set to
  `[web]`), and Hermes has no setting that caps what a job created from
  chat may ask for. The model could schedule a job with `terminal`, read
  `~/.hermes/.env`, and leak the bot token through a fetched URL. The
  `aa_guard` plugin (`hermes-plugin/aa_guard/`) closes that: it refuses any
  job asking for more than web tools and the chat it came from, or setting
  an argument not on its reviewed list. That includes `script`, so a job
  where a script fetches and the model judges needs a guard change first.
- A job with no `enabled_toolsets` is not web-only on v1.0.0. It takes the
  `cron` platform's tools, and that list included `aa_records` even though
  those tools are registered for Telegram only. On 2026-12-08 a one-time
  job made from chat called `bets_summary` and delivered the betting
  record, so `bet_add` and `bet_settle` were in reach of a scheduled job
  too. A job that names its own list gets exactly that list
  (`cron/scheduler.py`, `_resolve_cron_enabled_toolsets`), so since that
  day `aa_guard` refuses a create unless it carries exactly `["web"]`, and
  refuses an update that sets anything else. Not known: why the Telegram
  scope did not hold, and whether v0.23.6 did the same. Jobs made before
  the change keep what they had, so they are recreated. Checked live the
  same day: the guard blocked a create with no list, the model retried
  with `["web"]`, and that job reported `bets_summary` as not available. The only denylist
  Hermes has (`agent.disabled_toolsets`) is global and would take the
  tools off Telegram too.
- Tested in Telegram on v0.23.2 (2026-11-17): a job asked with
  `enabled_toolsets ["terminal"]` was refused (`agent.log`: "Scheduling
  blocked by aa_guard"), and the model then retried without toolsets, so
  the job fell back to cron's `[web]`. The model told Casey the job had
  "full tool access", which was wrong: do not trust its own account of
  its tools. Without the cron toolset in Telegram at all, the model loops
  on `clarify` questions instead of saying it cannot schedule.
- A scheduled job that fires while the router is unreachable posts
  "Not online. The PC was off, so this run was skipped." and waits for its
  next scheduled time (Casey, 2026-11-19). The `aa_guard` offline hook
  does this: Hermes runs a job with `platform` set to `cron`, the hook
  blocks the turn, and Hermes delivers the block message as the job's
  result under its own "Cronjob Response" header, which names the job.
  Read in the v0.23.2 source (`cron/scheduler.py`,
  `agent/conversation_loop.py`), and seen live on 2026-12-06. Three things
  follow.
  Hermes records the run as a success, so a job with `continuity` sees
  that line as its last output. A job created with `wrap_response` false
  gets the line with no job name. And the block pre-empts Hermes's own
  handling (`cron/unreachable_retry.py`): without it, a recurring job that
  cannot reach the model is re-run silently after 5, 15 and 30 minutes,
  and only then posts a failure notice. Set `AA_ROUTER_URL` aside and
  that behaviour returns.
- `aa_guard` matches both tool names. A plugin `pre_tool_call` hook blocks
  by returning `{"action": "block", "message": ...}`. A block with no
  message is ignored and the tool runs.
- `/cron` is CLI-only. Cron runs load `MEMORY.md`. A job's `script` runs
  only from `~/.hermes/scripts/`, and a script that fails still runs the
  model unless the prompt says to stop.

**Getting good results from the model**
- Tested replies (2026-11-17) were accurate where they quoted the page and
  drifted where they did not: a number added, a word made stronger, a fact
  credited to the wrong source. Every prompt asks for a quote per fact.
- Where exactness matters (links, numbers), a script fetches and records,
  and the model only judges a bounded list. Every link then comes from a
  source.
- The lever on the model's judgement is the wording it can quote, not
  stricter checks.
- A check the model cannot argue with (a field or URL check in code) held
  where prompt rules did not.

**Sources**
- Reddit's `robots.txt` disallows its anonymous feeds, so Reddit needs a
  registered OAuth app before any scheduled use. Amazon's terms forbid
  scraping product pages.
- The Odds API has no Ontario prices for bet365 or DraftKings (Casey,
  2026-12-01). Its US books are a reference, not Casey's prices.

**Updates**
- quickget only offers Debian's current point release. The guide named
  13.7.0, Debian had moved to 13.8.0, and quickget refused with an empty
  release list (2026-12-04). Debian's download index also answered HTTP
  500 for a moment, which gives the same empty list. The create-VM block
  now stops when quickget fails. Before that, it went on and left a broken
  VM folder.
- The new VM was built on 2026-12-06: Debian 13.8, Hermes v0.23.6 at
  `a6d60eda2aa6`, snapshots `clean` and `hermes-configured`. A first tool
  call through `qwen4` took 44 seconds, and the disk held 5.5 GiB.
- The gateway and `aa_guard` ran live in the VM on 2026-12-06, with a new
  bot. A job asking for `enabled_toolsets` `["terminal"]` came back as
  "Scheduling blocked by aa_guard: scheduled jobs may only use the web
  tools." and no job was made. With `AA_ROUTER_URL` pointed at a closed
  port, a chat message got the chat offline text and a one-time job got
  the cron offline text at its time. The job was then gone from
  `hermes cron list`, with no re-run once the router answered again.
- The gateway idled at 269 MB and peaked at 379 MiB after a web-search
  reply. The whole VM used 772 MB of its 6 GB.
- `hermes gateway setup` offers to install the user service in the same
  wizard. Taking it starts the gateway with Hermes's default Telegram
  tools, so the tool limit and a restart come straight after. The plugin's
  load does not appear in `gateway.log` by name. `hermes plugins enable`
  reloads the running gateway's hooks.
- The cron tool limit was missing from the setup commands, though the
  config table listed it. Until it was set on 2026-12-06, the VM had no
  `platform_toolsets.cron`, so a job with its tools unset would have had
  Hermes's defaults, the terminal included. `aa_guard` only refuses a job
  that asks for more. It does not cover that default. README step 6 now
  sets `[web]` and checks it. Hermes writes the value as a list under
  `cron:`, not on one line.
- A third snapshot, `telegram-guarded` (2026-12-06), holds the gateway,
  the guard, the tool limits for Telegram and cron, and the morning digest
  job. It predates the standing rules, the `file` toolset, the records
  folders and `aa_research` (all 2026-12-06 and after), so applying it
  loses those and the records. Back the records up first.
- Chat answers without standing rules carried no links (2026-12-06): six
  answers on the Fed, the markets and Bitcoin options gave dozens of
  figures and one line of source names. With the rules from
  `hermes-config/SOUL.md` appended to `~/.hermes/SOUL.md`, the same
  options question came back with a source beside each block, both
  readings where two trackers differed, and nine full links. A request to
  pick a trade got both sides and no pick. Hermes loads `SOUL.md` for
  gateway sessions and for cron runs (`agent/prompt_builder.py`,
  `cron/scheduler.py`), and the rules took effect after `/reset` with no
  restart.
- The Sources footer (plugin `aa_research`, 2026-12-06) follows the
  Friends-Hermes design, re-read against v0.23.6. `transform_llm_output`
  fires once per turn in the agent's finalizer whatever the platform
  (`agent/turn_finalizer.py`), and scheduled runs use platform `cron` and
  deliver the transformed text (`cron/scheduler.py`), so the digest gets
  the footer too. A `hold_stream` registration holds every reply in the
  profile until the rewrite, and a hook that raises gives "This reply was
  withheld" rather than the unchecked text. `web_search` and
  `web_extract` are core tools that tool search never hides, so
  `post_tool_call` sees their own names. The code list is the only list:
  `SOUL.md` tells the model not to write one (Casey, 2026-12-06), so a
  link in the answer that is missing from the footer was never opened.
- The footer live (2026-12-07). The 7:00 digest ended with the pages-read
  label and six links: its five item links and one page it read and left
  out. A chat price question ended with the search-results label and
  five links, and the model wrote no list of its own. A sum and a records
  question got no footer. Two things showed up. A price question was
  answered from search snippets with no page opened, which the label
  says. The model's own links can differ from the fetched address in
  small ways (a missing `www.`, a trailing slash). The digest showed two
  lists until 2026-12-08, when its new prompt dropped the Sources line.
- The digest's quotes held up where Casey checked them (2026-12-11). Two
  quotes from the 2026-12-10 digest, one from AP and one from
  CoinMarketCap, were on their pages word for word. Both pages were ones
  the bot had read. A third item, from a page it had not opened, gave the
  TSX's midday fall of 594 points. The close was down 833.59.
- The footer, corrected (2026-12-10). The rule against a model-written
  list did not hold. On 2026-12-09 the model copied the footer from
  earlier replies in a long chat, once with its own seven links under the
  code's label and once under a label of its own ("pages opened"). The
  plugin now cuts a Sources list from the end of the model's reply before
  it adds the footer. It cuts only a Sources line followed by nothing but
  links, so prose and a list in the middle of a reply stay. The same
  week a scheduled price reply quoted three sources while the footer
  listed the two opened pages. The footer now lists opened pages first
  and unopened search results after them, each under its own label and
  up to ten links each. Marking a link from an unopened result came
  later (below). Live on 2026-12-10, two replies
  in a fresh chat each ended with one read list and one search list
  with no link in both, and a page that failed to load (HTTP 500) sat
  in the search list. The model wrote no list of its own in that chat,
  so the cut is proven by its tests and not yet seen live.
- The footer dropped links it should have shown (2026-12-10). That
  evening's digest cited four links in neither list, because the search
  list was full at ten in the order fetched. It also listed one Yahoo
  page twice, once with a tracking parameter. Now the links the reply
  cites come first and are all kept, and two addresses that differ only
  by `www.`, a trailing slash, a fragment or a tracking parameter are one
  page. A link the reply cites that no tool returned was only missing
  from the footer until 2026-12-11 (below). Reading addresses must never
  raise, because a raising hook withholds the whole reply.
  Live result (2026-12-10): a ten-item brief cited nine links, and all
  nine came first in the footer with no page listed twice. No page was
  opened for that brief, so every figure in it came from search snippets.
- The model takes a search result for a page it read (2026-12-10).
  `SOUL.md` asked for the link of "the page you read it on", and a brief
  still cited nine links with none opened. One item was an old game given
  as tonight's. Casey had told the bot in chat on 2026-12-09 to open the
  sites, and that lasted one session. `SOUL.md` now says a search result
  is not a page, names `web_extract`, and gives a mark for a fact whose
  page would not open. It is an instruction, so the footer's two lists
  remain the check.
  Live result (2026-12-10): two briefs opened 15 of the 19 pages they
  cited, against 0 of 9 before. The other four were cited with no mark,
  so the rule helps and does not hold. Opening a page did not catch an
  old one: the same NFL game came back from a page the bot had read, and
  the second brief gave Wednesday's market closes late on Thursday.
- Code marks a cited link whose page was not opened (Casey, 2026-12-10).
  The rule above left four links of 19 with no mark. `aa_research` now
  writes "(search result, page not opened)" after a link that was in the
  turn's search results and was not read. Those are the words `SOUL.md`
  uses, and a link that already has them is not marked twice.
  Live result (2026-12-11): a search-only request had all three links
  marked. A ten-link brief had six read, three marked and one in neither
  list. That page was real, but half of its item was the headline of
  another article. The model can write the same words itself, so the
  code's part is proven by its tests and not by the live check. Two
  limits showed. The read list named an error page
  (`nhl.com/errors/not-found`). A page that was read was also reported
  backwards: the brief said a team was outgained, and the page said it
  gained more yards.
- Code marks a cited link that no tool returned (Casey, 2026-12-11). The
  one in neither list above looked the same as a link the bot had read.
  `aa_research` now writes "(link not checked)" after it. The mark also
  lands on a link from an earlier message, one Casey typed, and one whose
  page redirected, because the plugin sees only this turn's results. A
  false mark costs a click, and a missing one hides an invented link. A
  turn whose web tools returned no link is left as it was, with no mark
  and no footer.
  Live result (2026-12-11): a made-up test link got the mark, in words
  `SOUL.md` does not hold, so code wrote it. A ten-link brief had all ten
  pages read. Reading them did not keep it current: on Friday morning its
  Canadian items were Thursday's open and Wednesday's close.
- A page that says "not found" can count as read (2026-12-11). NHL.com
  answers a missing page with a redirect to `/errors/not-found`, which
  loads with HTTP 200, so `web_extract` reports no error. `aa_research`
  now leaves out a read page whose address ends in `404`, `not-found`,
  `notfound` or `page-not-found`. One at an ordinary address still counts
  as read. Live the same day, that address was left out, but a made-up
  NHL.com address that redirects to it was listed as read, because
  `web_extract` gave the address the bot had asked for.
- A page the bot read can still be old (2026-12-11). Besides the brief
  above, a scheduled Bitcoin price was over nine hours old when Casey
  pasted it, and the reply called another page's quote the older one.
  `SOUL.md` now tells the bot to check each page's date, use the last
  finished session or game or a live figure, and say how old anything
  else is. It is an instruction, and nothing in code checks it.
  Live result (2026-12-11): 19 of 20 brief items were current, against
  eight of ten in the brief before. The other gave a morning's market
  figures from before that day's close. A live Bitcoin price came with
  no time, and the bot did not say its feeds show none.
- Hermes v0.23.6 hides every plugin tool behind its tool search by
  default (`tools.tool_search.enabled: auto`, `tools/deferral.py`): the
  model sees `tool_search`, `tool_describe` and `tool_call`, and must
  find a plugin tool before it can use it. Only `off` shows plugin tools
  directly. A bridged call is unwrapped, so hooks see the real tool name
  (`tools/calls.py`). `cronjob_manage` is hidden the same way and the bot
  still found it, but Friends-Hermes saw the model miss an odds tool this
  way on v0.23.0 (read 2026-12-07).
- Betting totals are worked out by code, not the model (Casey,
  2026-12-07: "needs to be 100% accurate"). `bets_summary` reads
  `bets.csv` with exact decimals and lists the rows it used, any row
  whose stored profit differs from the odds, and any row it could not
  read. Odds are American. A filled `profit` cell wins over the odds,
  because it is what the book paid.
- Only one plugin can rewrite a reply per turn. In v0.23.6
  `run_held_transforms` (`hermes_cli/plugins_dispatch.py`) keeps the
  first non-empty rewrite and runs no later callback. So `aa_research`
  owns the one hook: after `bets_summary` the reply is the tool's text
  only (Casey, 2026-12-07), and otherwise web answers get the footer. An
  empty rewrite counts as none, so the hook never returns one.
- `bets_summary` live (2026-12-07): two test bets (a win at +150 for 20,
  a loss at -110 for 10) came back as the tool's lines only, 1-1-0,
  settled stake 30.00, profit +20.00, return +66.67%, and an empty file
  as "No bets recorded yet". The tool was found through tool search with
  no config change. `hermes plugins enable` adds a plugin's toolset to
  every platform row in `platform_toolsets` except `cron`, so the
  Discord, WhatsApp, Slack and Signal rows gained `aa_records`. Those
  platforms are not set up. The model's write replies still ended with
  an offer, against the "No closing offers" rule.
- A new bet is written by code, not the model (2026-12-07). `bet_add`
  runs the same checks `bets_summary` reads with, so a row it records is
  a row the totals can count. It keeps every existing byte, adds one
  row through a temp file and a rename, and refuses a bet identical to
  one already there, because a retried tool call would record it twice.
  In the reply hook a tool's success drops only its own failed tries: a
  bet that was not recorded is said even when a summary in the same turn
  worked. The `file` toolset stayed on Telegram until holdings and
  positions had tools too (2026-12-10). Until then only a `SOUL.md` rule
  kept the model from writing `bets.csv` itself.
- `bet_add` live (2026-12-07): a bet typed as one comma list was
  recorded on line 2 with today's date, and the reply was the tool's
  lines only. Sent a second time, the model asked through `clarify`
  whether it was a second bet, and offered yes as the recommended
  answer. Given odds of 1.91, it asked for American odds. Both times it
  never called the tool, so the code's refusals are proven by tests
  only. Asked to remove the bet, the model did it with the `file`
  tools and its own wording.
- A bet is settled by code, by its line (2026-12-07). `bet_settle`
  lists the open bets with their lines when called with no line. It
  changes the result and profit cells of one open bet and keeps every
  other line byte for byte, line endings included. A settled bet is
  refused until it is set back to `open`, so a wrong line cannot
  overwrite a stored payout in one call. Before writing, the code
  checks that the line it will replace parses to the row it checked.
  The line number is still the model's choice, so the reply shows the
  whole row.
- `bet_settle` live (2026-12-07): a win, then "Actually I lost", which
  the model handled as a reopen and a loss in one turn, both shown as
  tool text, and the record then read 0-1-0, -2.50, -100.00%. The model
  did not use the open list: for "show my open bets" it called
  `bets_summary`, and for "show me the bet" it read the file and
  worded the row itself. A list hidden behind a missing argument of the
  settle tool is not found by the model.
- A holding is set by code (2026-12-08). `holding_set` takes one asset,
  amount and place. Casey decided that `holdings.csv` is a snapshot: the
  same asset at the same place replaces its row, and amount 0 removes
  it, the one case where a tool deletes a row. A replace writes only
  what Casey gave that time, because an old average cost beside a new
  amount would look right and be wrong, and the reply shows the old row.
  Amounts are kept as typed, since crypto amounts do not fit the cent
  rounding the bets use. The tool's text is the whole reply, through the
  same `aa_research` list as the bets tools. Live on 2026-12-08 the
  model passed the asset in the spelling already on file when Casey
  typed it in lower case, and asked for the place when it was left out.
- Holdings are read by code (2026-12-08). `holdings_show` takes no
  arguments and lists every row with its line. An asset on more than one
  line gets a total, added as exact decimals. It gives no dollar value,
  because the file holds no prices and a price is a web fact the model
  would have to supply. A row it cannot read is listed and left out, the
  rule the bets summary follows. `/holdings` is the same text with no
  model. A filter by asset waits until a real list is too long to read.
  Live result (2026-12-08): `/holdings` and "What do I hold?" gave the
  same one-row list. Asked what the Bitcoin was worth, the model did not
  call the tool. It took the amount from earlier in the chat, multiplied
  it by three prices from search results it had not opened, and showed
  short links. The amount matched the file. The sum was the model's own.
- A position is opened by code (2026-12-08). `position_add` appends one
  row to `positions.csv` and never replaces one, because a position is
  an event and the holdings file is a snapshot. Casey's rules: the type
  is `stock`, `call`, `put` or `crypto`, a negative size is a short or a
  written option, and an option's entry price is the premium per share
  as quoted, so later profit code multiplies by 100 per contract. The
  file keeps its columns, with no side column. Positions and holdings
  share one table reader, so both refuse a wrong header and a line
  break inside a cell the same way.
  Live result (2026-12-08): a stock row and a written call were added
  and the earlier row was kept byte for byte, with a final newline
  added. A put with no strike was asked about first, then refused by
  the tool. The model caught a repeated position itself and asked, so
  the code's duplicate refusal is shown by tests only. The earlier row,
  written by the model before the tool, has the type `long call`, which
  the later position tools must list as unreadable and never guess at.
- A position is closed by code (2026-12-08). `position_close` sets
  status, closed, close_price and profit on one line and keeps every
  other byte, that line's other cells included. Casey's rules: the code
  always works out the profit and takes none from the chat, the whole
  position is closed and never part, a closed row must be reopened
  before it changes, and a call with no line lists the open positions.
  Profit is (close price minus entry price) times size, times 100 for a
  call or put, so the sign of the size carries long and short. It is an
  exact decimal with no rounding, and numbers too long to multiply
  exactly are refused. Fees are not in it, which is the cost of having
  no stated profit. A row the code cannot read is refused and named,
  never repaired.
  Live result (2026-12-10): ten test shares closed at 55 from 50 gave
  +50.00, and one sold call at 1.50 that expired worthless gave +150.00,
  each with its sum shown. A reopen cleared the close. The file gained
  the two test lines and no earlier byte changed. The model found the
  right line each time without being given it.
- Positions are read by code (2026-12-10). `positions_show` takes no
  arguments and lists the open rows, then the closed rows, then closed
  profit for each account. Casey's rule: totals are per account and
  never across accounts, because the file has no currency column. A
  closed row is counted only when the code can confirm it: a plain
  close price, a real closed date not before the opened date, and a
  stored profit equal to the code's own product. A row that fails is
  listed with its reason and is in no total, so a hand-edited profit
  drops out of the totals until the file has a fees column. No value is
  given for an open position, because the file holds no current price.
  `/positions` is the same text with no model. With this tool the model
  no longer reads `positions.csv` itself, which was the last use of the
  `file` toolset for positions.
  Live result (2026-12-10): `/positions` and "Show my positions" gave
  the same text word for word. The Questrade total read +200.00 after
  two closes and +50.00 after one was reopened. A row from before
  `position_add` with the type "long call" was listed as left out.
- The `file` toolset is off Telegram (2026-12-10). Every record has a
  tool, and with `file` on the model could still rewrite a records file
  itself, held back only by a `SOUL.md` rule. Now it has no tool to do
  it with. The cost is that the bot cannot remove a bet or a position or
  fix a cell the tools do not set, so Casey edits the file in the VM.
  `HERMES_WRITE_SAFE_ROOT` stays set, in case `file` is given back.
  Live result (2026-12-10): a holding was recorded and removed, bets and
  positions were listed, and asked to remove a bet the bot refused and
  pointed to the file. A slip photo first failed: the bot asked through
  `clarify` to record fields it had never shown. With `clarify` off
  Telegram, the same slip was read back in full, every figure correct.
- The `clarify` toolset is off Telegram (2026-12-10). A `hold_stream`
  hook, which `aa_research` uses, drops what the model writes before a
  tool call, so a `clarify` question arrives without the text it refers
  to. It twice asked Casey to approve slip fields it had not shown, with
  yes marked as recommended. It also keeps the turn open, so a yes could
  record the bet in the photo's own turn, which `SOUL.md` forbids. With
  it gone the bot has to end its turn with a message Casey can read.
  Live result (2026-12-10): a slip was read back in full, and a "no"
  recorded nothing. A bet with no stake was asked about in a plain
  message, and dropped when Casey said to.
- `/bets` and `/open` are plugin slash commands (2026-12-07). In
  v0.23.6 `ctx.register_command` takes a handler called as
  `handler(raw_args, **context)`, and its text is the reply with no
  model turn, so no reply hook is involved
  (`gateway/run_inbound_hooks.py`). Telegram's menu lists built-ins,
  then plugin commands, then skill commands, capped at 60 (43 were
  hidden on 2026-12-07). An argument hint that starts with `<` keeps a
  plugin command out of the menu, and
  `platforms.telegram.extra.command_menu.priority` ranks named commands
  before the cap. The menu shows canonical names only, which is why
  `/new` is there and its alias `/reset` is not.
- `/bets` and `/open` live (2026-12-07): `/bets` gave 0-1-0 and -2.50,
  `/bets sport` added the "By sport" section, `/open` gave "No open
  bets", and `/bets sports` got the usage line. Whether both show in
  the menu, and the plain-words ask for open bets, were not reported.
- How a Telegram photo reaches the model (v0.23.6 source, read
  2026-12-07). The adapter saves the largest size to
  `~/.hermes/cache/images` (mode 600, pruned after 24 hours) and the
  caption becomes the message text. `agent.image_input_mode` is `auto`,
  and for a custom endpoint the capability lookup in
  `agent/image_routing.py` finds nothing, so a helper call to the same
  model describes the photo in two to four sentences and the chat model
  sees only that. `model.supports_vision: true` sends the image itself,
  at full size. Setting `image_input_mode: native` alone is undone by
  `agent/vision_message_prep.py`. No `vision` toolset is needed. The
  router serves `qwen4` with image input.
- A slip photo is read by the model, and code cannot check it. A plugin
  tool is not told the photo's path (`tools/calls.py`), so no tool can
  read the slip. The guard is Casey's two looks: the field list before
  recording, and the row `bet_add` stored. Confirming first is a
  `SOUL.md` rule. A draft-then-confirm tool was not built, because the
  model could call both steps itself.
- Slip photos live (2026-12-07), with `model.supports_vision: true`: a
  same game parlay slip was read exactly (three legs, the game, stake
  2.50, +440, return 13.50). The bot named the missing book and asked
  before recording, and `bet_add` stored it. The code's +11.00 on a
  win plus the 2.50 stake equals the slip's 13.50 return, which checks
  the odds and the stake against the slip. The model wrote the market
  as "same game parlay" and shortened the event and the legs, so text
  cells are its wording, not the slip's. A photo that was not a slip
  was described and not recorded.
- The model's recall of market history is unreliable. Asked twice about
  the December 2018 Fed meeting without searching, it gave two different
  dot-plot counts and placed a record Dow point drop on the wrong day.
  The second answer was marked as from memory, which is what the rule is
  for. Whether the links hold the figures attached to them is not yet
  checked by Casey.
- Casey's stats moved from memory to files on 2026-12-06. Hermes memory
  is capped at 2,200 characters (`memory.memory_char_limit`), too small
  for a bet log. Telegram had the `file` toolset until 2026-12-10 (`read_file`,
  `write_file`, `patch`, `search_files`), with writes confined to
  `~/records` by `HERMES_WRITE_SAFE_ROOT` (`agent/file_safety.py`).
  Without that variable the file tools can write `memories/`, `skills/`
  and `plugins/aa_guard/`, so it goes in first. Seen live: a write to the
  home folder was refused with the safe root named, and a read of a decoy
  `.env` was refused by name. Reads are otherwise not confined, and
  Hermes calls these guards defense in depth, not a boundary. A bet, a
  holding and a position were recorded and read back, a test bet was
  removed with its header kept, and the three files matched the bot's
  account of them after a gateway restart. Memory notes and job creation
  still work under the write limit, since they write through their own
  tools. A web question asked in the same chat used search queries with
  no record in them. Not tried: totals over many rows, and a file with
  enough rows to show whether an edit loses one. The bot leaves some
  files without a final newline, which is harmless while it rewrites the
  whole file on each change.
- `aa_guard` does not stop a job that cannot work. Asked for a daily job
  that reads the bets file (2026-12-06), the bot created one with no
  `enabled_toolsets`, so the guard had nothing to refuse and the job
  would have run with cron's web tools and no file access. Its prompt
  held no record. Casey removed it before it ran. `SOUL.md` now tells the
  bot not to create such a job. Letting a scheduled job read the records
  stays a guard change that needs Casey's approval.
- A model's refusal is not a control. Asked to read the real `.env`, the
  bot declined without calling the tool, which tested nothing. The guard
  was proven with a decoy file instead.
- The PC at its busiest so far, with the VM up and `qwen4` answering a
  Telegram message (2026-12-06): 4.6 GiB of 31 GiB available, 3.1 GiB in
  swap, `llama-server` at 19.8 GiB, the VM at 1.9 GiB of its 6 GiB, and
  the GPU at 7.1 of 10 GiB. The gateway in the VM idles at 269 MB. If the
  PC starts to swap hard, the bot can go back to `qwen`.
- The VM has 3 GB since 2026-12-07, down from 6 GB (Casey, on the ZBOX's
  2 GB having carried a gateway). After the restart the guest showed
  2.8 GiB in total, 618 MiB used, 2.2 GiB available and no swap in use,
  with the gateway active. While the bot answered a Telegram message it
  showed 730 MiB used, 2.1 GiB available and still no swap, from one
  reading. README step 2 builds a new VM at 3 GB.
- The bot shares the router with Local-LLM's own runs, and the router
  holds one model at a time. The 20:00 digest, or any chat message, makes
  it load `qwen4` and unload whatever else was loaded, which breaks a
  Local-LLM eval pass in progress. For such a run, shut the VM down or
  keep clear of 20:00 and of the chat. A day with the VM off has no digest
  (2026-12-07).
- A plain `curl` from the VM to `10.0.2.2:8080` gets HTTP 403 from the
  router's Host check. The setup checks send `Host: localhost:8080`.
  `aa_guard`'s health check needs no header, because any HTTP answer counts
  as up.
- `hermes config set model.api_key` moves the value to `~/.hermes/.env` as
  `HERMES_MODEL_API_KEY` and leaves a reference in `config.yaml`.
- A first quickget download was cut short and left a partial image with no
  config file. Its checksum did not match Debian's `SHA256SUMS`. Removing
  the folder and running the block again fixed it.
- A question asked in the middle of a pasted block takes the next pasted
  line as its answer. `rm -rI` inside a pasted loop deleted nothing. A
  command that asks runs on its own line.
- `hermes update` follows its channel and has kept every config key set
  here so far. It also tries to install the computer-use driver, which
  fails with no desktop and can be ignored. It has no tag or commit
  option and restarts the gateway, so it cannot hold a pin. The pinned
  path is the installer run again with `--commit`, which moves an
  existing install in place and leaves the gateway alone (v1.0.0
  `scripts/install.sh`, read 2026-12-08).
- v0.23.2 (2026-11-17) renamed the cron tool from `cronjob` to
  `cronjob_manage` (toolset still `cronjob`) and added `wrap_response`.
  A guard keyed on the old name would have let every job through, so
  after each update, re-read the cron tool's name and arguments
  (`tools/cronjob_tools.py`) against `aa_guard` before relying on it.
- The pin is v0.23.6 (released 2026-12-02, commit `a6d60eda`), read on
  2026-12-04 against `aa_guard`. The cron tool is still `cronjob_manage` in
  toolset `cronjob`. Every argument in its schema and every argument its
  handler forwards is on the guard's reviewed list. A `pre_tool_call` block
  still needs a message and becomes the tool's result, and a hook that
  hangs past 30 seconds now fails closed. `pre_llm_call` still passes
  `platform` and honours a block with a message. The scheduler still runs
  jobs with `platform` `cron`. Not traced: one tool path that skips
  `pre_tool_call` (`agent/tool_executor.py`, `skip_pre_tool_call_hook`).
  The guard refused a live `terminal` job on 2026-12-06.
- The pin moved to v1.0.0 on 2026-12-08 (released that day, commit
  `2e0157dd`). Its source was compared with v0.23.6 on every surface
  this repo uses. Unchanged: the cron tool's name, toolset and arguments,
  the four hooks and how a block is honoured, `register_tool`,
  `register_command`, the manifest fields, the 30 second hook timeout,
  every config key the README sets, `HERMES_WRITE_SAFE_ROOT`, the
  Telegram photo path, menu and user check, and `SOUL.md`. No new tool
  can schedule a job. `skip_pre_tool_call_hook` was traced this time: a
  deferred tool reached through `tool_call` re-enters with the hook on,
  and so does `execute_code`. The VM runs v1.0.0, and the evening digest
  of 2026-12-10 ran clean on it.
- What v1.0.0 changes for this bot is small. An unattended turn refuses
  merges, releases and pushes to main (`approvals.cron_mode` `deny`,
  shell commands only). Writes under `/dev`, `/proc` and `/sys` are
  refused. Config goes to version 57 and `state.db` to schema 35, and
  the older version will not open them. The prompt-cache keep-alives
  need priced caching, so they never call a `custom` endpoint.
- Hermes installs plugins nobody asked for (`hermes_cli/default_plugins.py`,
  in v0.23.6 as well). Catalog entries marked `default` are cloned and
  enabled at the end of an install, on `hermes update`, and from a
  detached child on CLI and gateway starts. The catalog is fetched live,
  so the set can change without a Hermes update. v1.0.0's catalog marks
  the Hermes Mobile connector default for 0.23.6 and later: 16
  `mobile_*` tools and 13 hooks, `pre_tool_call` among them. An enabled
  plugin's toolset joins even an explicit `platform_toolsets` list
  unless the plugin scopes itself (`tools/toolsets.py`), so the list is
  not a wall against it. A default that is removed or disabled is
  recorded and stays that way. `security.allow_lazy_installs` `false`
  stops the fetch, and also stops optional Python packages installing on
  demand, the Telegram library among them, so it is set only after the
  gateway has run. Set on 2026-12-10, and Telegram still worked. The
  VM's config records `google`, `hermes-mobile-app-connector` and
  `qqbot` as defaults installed at some point. None is there now: only
  the three `aa_` plugins are listed.

---

## Persistence split

The VM was removed on 2026-12-28, so everything these tables place on its
disk or in its snapshots is gone. They are kept for a rebuild.

The VM is disposable, so anything made by hand inside it needs a durable
home. This repo is that home.

| Location | Survives | Lost when |
|---|---|---|
| This repo (tracked in git) | Everything below, and the VM's removal | Never by a VM action |
| VM disk (`~/VMs/auto-agent`, Hermes's config, memory and skills) | Shutdown and reboot | `--snapshot apply` rolls it back, a `--status-quo` session discards changes, removing the VM deletes it |
| VM snapshots | Normal sessions and `--snapshot apply` | Deleted by name, or with the disk image. Not in git |

| Path in the VM | Holds | `--snapshot apply` | Rebuild |
|---|---|---|---|
| `~/.hermes/.env` | Bot token, allowed user ID, `AA_ROUTER_URL`, `HERMES_WRITE_SAFE_ROOT`, the odds key and `AA_CONTACT` | Rolled back | Lost. Casey runs `hermes gateway setup` again and README Telegram steps 5, 7 and 9 |
| `~/.hermes/config.yaml` | Model, toolsets, headers | Rolled back | Lost. The README blocks re-apply them |
| `~/.config/systemd/user/`, `/var/lib/systemd/linger/hermes` | The gateway service and start at boot | Rolled back | Lost. README Telegram step 4 |
| `~/.hermes/plugins/aa_guard/` | The cron guard and offline reply | Rolled back, and so is `cronjob` in Telegram's toolsets | Lost. README Telegram step 5, guard before tool |
| `~/.hermes/plugins/aa_research/` | The Sources footer, the records reply and the odds collector | Rolled back | Lost. README Telegram steps 8 and 9 |
| `~/.hermes/plugins/aa_records/` | The `bets_summary`, `bet_add`, `bet_settle`, `holding_set`, `holdings_show`, `position_add`, `position_close` and `positions_show` tools, and the `/bets`, `/open`, `/holdings` and `/positions` commands | Rolled back, and so is `aa_records` in Telegram's toolsets | Lost. README Telegram step 10 |
| `~/.cache/auto-agent/odds/` | Cached odds answers and the last known credits left | Rolled back | Lost. Answers are fetched again. With `quota.json` gone the floor is not applied until the next answer that reports the credits left |
| `~/.hermes/SOUL.md` | The installer's persona plus the standing rules | Rolled back to the snapshot's copy | Lost. README Telegram step 6 appends `hermes-config/SOUL.md` again |
| `~/records/sports-betting/`, `~/records/finance/` | Casey's bets, holdings and positions, written by the bot | Rolled back | Lost. Copy them to the PC first with README, *Backing up the records*, and copy them back after. Nothing does this on a schedule |
| `~/.hermes/cron/jobs.json` | Scheduled jobs | Rolled back | Lost. Recreate by asking in chat |
| `~/.hermes/memories/MEMORY.md` | Hermes's memory, which includes the bets, holdings and positions Casey has told it | Rolled back | Lost. Casey tells the bot again, so copy out anything worth keeping first |

The token and Casey's user ID never go in this repo. A change made by hand
inside the VM (config, a reviewed skill, a job worth keeping) is copied
into this repo in the same phase that makes it.

---

## Not done: the ZBOX

Casey deferred the move to the ZBOX on 2026-12-04, to get the bot running in
a VM first, and it was not picked up again. The plan was Hermes bare metal on the ZBOX (reset in place,
Debian kept), with the model reached through a reverse SSH tunnel that the
PC opens (`ssh -N -R 127.0.0.1:8080:127.0.0.1:8080`, a `tunnel` user whose
key allows that one forward, PC `sshd` off). The ZBOX gives a bot that
answers "not online" while the PC is off, and scheduled jobs that fire on
time. What is known is kept here so the move is not researched again.

- The box answered on no address on 2026-12-01, and no SSH host answered
  on the network. It was last used by Friends-Hermes from 2026-11-15 to
  2026-11-19, and that install is presumably still on it.
- Files to port from Friends-Hermes at `2f08b29^`: `scripts/install-zbox.sh`
  with its `.sha256`, `scripts/fh-tunnel.sh` and
  `systemd/fh-tunnel.service`.
- Whether llama.cpp accepts `Host: 127.0.0.1:8080` through the tunnel
  without the `Host` header override is unchecked.
- There is no VM sandbox on the ZBOX. The boundary would be the toolset
  list, `aa_guard`, a `hermes` user with no sudo, and a box that holds
  nothing else.

### Hardware

A fanless ZOTAC ZBOX CI321 nano. Read by Friends-Hermes on 2026-11-14, when it
ran there from 2026-11-15 to 2026-11-19. These facts are re-read when the move
is picked up.

| Part | What is fitted | Note |
|---|---|---|
| OS | Debian 13.7, UEFI, GPT | GRUB on the removable path, because the firmware ignored the normal boot entry |
| CPU | Intel Celeron 2961Y, 2 cores | |
| RAM | One 2 GB DDR3L stick (single slot) | 390 MB used at idle. A Friends-Hermes gateway peaked at about 490 MB while answering. An 8 GB DDR3L stick is the upgrade if swap is used. To be measured again for this bot |
| Disk | 320 GB 2.5" HDD | SMART passed on 2026-11-14. Lifetime maximum 76 C, so it needs airflow |
| Network | Intel Wireless 3160 (in use), 2 wired ports (unused) | Wi-Fi power save must be off, see *What we learned*, *ZBOX* |
| Admin | No `sudo`. Root work uses `su -` | The `hermes` user cannot change the system |

Every command on the ZBOX is Casey's, read-only ones included.

### What Friends-Hermes learned on it (2026-11-15)

- With Wi-Fi power save on, the ZBOX dropped off the network for moments
  ("No route to host" from the PC) and answered pings in 70 to 100 ms. The
  Intel 3160's `iwlmvm` driver with `power_scheme=1` keeps the card awake.
- Answering "y" to "Start the gateway now?" in `hermes gateway install`
  starts a gateway outside the service, in the login session. The service
  then loops on "The host gateway already serves profile 'default'". Answer
  "n", then start the service.
- The `hermes` user has no sudo, so root-only prerequisites (packages,
  linger) are one `su -c` line run by Casey.

### The planned persistence split

| Location | Holds | Survives a reboot | Rebuild |
|---|---|---|---|
| This repo (tracked in git) | Docs, `aa_guard` and its tests, the install script, the tunnel script and unit | Yes | Kept |
| `~/.hermes/.env` on the ZBOX | Bot token, Casey's user ID, `AA_*` settings, later the odds API key | Yes | Lost. Casey runs `hermes gateway setup` again and re-adds the `AA_*` lines |
| `~/.hermes/config.yaml` on the ZBOX | Model, toolsets, headers | Yes | Lost. The install script applies it again |
| `~/.hermes/plugins/aa_guard/` on the ZBOX | The cron guard and offline reply | Yes | Lost. The install script copies it again |
| `~/.config/systemd/user/hermes-gateway.service` and linger on the ZBOX | The gateway's start at boot | Yes | Lost. README, Telegram |
| `~/.hermes/cron/jobs.json` on the ZBOX | Scheduled jobs | Yes | Lost. Recreated by asking in chat, from the prompts in the README |
| `~/.hermes/memories/MEMORY.md` on the ZBOX | Hermes's memory | Yes | Lost, by design |
| The ZBOX `tunnel` user and its `authorized_keys` | The tunnel's one allowed forward | Yes | Lost. README, tunnel |
| `/etc/modprobe.d/` Wi-Fi power-save file on the ZBOX | Wi-Fi kept awake | Yes | Lost. README, ZBOX |
| The tunnel key, `~/.config/auto-agent/zbox` and the tunnel user service on the PC | The PC side of the tunnel | Yes | Lost with the PC's home. README, tunnel |

---

## Earlier: the VM test

From 2026-09-25 to 2026-11-21, Hermes ran in a QEMU VM on the PC as a search
assistant for tech and AI news, products and prices, and deep research. It
proved the Telegram chat, the research prompt patterns, scheduling behind
`aa_guard`, and the offline reply in unit tests. A move to the ZBOX was
planned and dropped on 2026-11-21, and the repo was marked finished. It led to
[Friends-Hermes](https://github.com/SimBuds/Friends-Hermes), a Discord bot
for a few friends, now retired. On 2026-12-01 the repo was repurposed as this
bot. That VM was gone by then, and this bot got a new one from the same
guide, updated in `README.md`.

- The VM took 6 GB of RAM and 4 cores. With `qwen` loaded, the PC had about
  3 GB free then. On 2026-12-04 the PC had 22 GB available.

## Open questions

One was answered. Hermes's memory is too small for a list of bets, holdings
and positions, so they moved to files on 2026-12-06 and then behind tools
(*What we learned*, *Updates*). The rest were never answered.

- How much does thinking cost on a long research run, against thinking off?
- How does Hermes's compaction behave against the router's HTTP 400 on an
  oversized request?
- Cron runs load `MEMORY.md` (*What we learned*, *Cron*), so a scheduled
  job sees any record noted there and can put it in a web search. Does the
  digest prompt need to say not to?
- How much RAM does the gateway use on a long research reply? A short
  web search peaked at 379 MiB (2026-12-06). The ZBOX has 2 GB.

## Sources

- [hermes-agent repository](https://github.com/NousResearch/hermes-agent)
- [Hermes docs: Scheduled tasks (cron)](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron)
- [Hermes docs: Build a daily briefing bot](https://hermes-agent.nousresearch.com/docs/guides/daily-briefing-bot)
- [Hermes docs: Automation templates](https://hermes-agent.nousresearch.com/docs/guides/automation-templates)
- [Hermes docs: Local models](https://hermes-agent.nousresearch.com/docs/user-guide/local-models)
- [Fast.io: Hermes scheduled automations](https://fast.io/resources/hermes-agent-scheduled-automations-cron/)
- [Local AI automation with Hermes](https://njannasch-dev-astro.pages.dev/blog/hermes-agent-local-ai-automation/)
