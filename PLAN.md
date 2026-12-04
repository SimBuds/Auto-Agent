# PLAN.md: Auto-Agent, a read-only money-lanes bot in Telegram

**Status: being set up (since 2026-12-01).** The repo was a finished test of
Hermes in a VM (2026-09-25 to 2026-11-21, see
[Earlier: the VM test](#earlier-the-vm-test)) and is now Casey's personal
Telegram bot for three money lanes. Since 2026-12-04 it is also Casey's
interview practice (see [Second purpose](#second-purpose-interview-practice)).
Progress is in the [Roadmap](#roadmap).

[Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research)
runs in a Debian VM on the main PC and uses the model on the PC's Local-LLM
router. Casey talks to it in one private Telegram chat. A move to the ZBOX,
an always-on mini PC, is deferred (Casey, 2026-12-04, see
[Deferred: the ZBOX](#deferred-the-zbox)). This file holds the purpose, the principles, the
shape, what the work has taught, and the roadmap. The setup steps are in
[`README.md`](README.md), written as each one runs.

---

## Purpose

A research assistant for three money lanes:

- **Sports betting:** Bet365 and theScore.
- **Margin and options trading:** Questrade.
- **Crypto:** Kraken.

What it does:

- **Looks up news on request** for any lane, with a short exact quote for
  each fact and a Sources list.
- **Runs scheduled jobs** through Hermes cron that message Casey. The first
  is a morning news digest across the three lanes.
- **Answers Casey only**, in one Telegram DM.

What it never does: place a bet, an order, a trade, a transfer or a
withdrawal, log in to a sportsbook, broker or exchange, or hold a credential
for one. It reads public data only. Hermes never publishes, submits, posts
or pushes anywhere but Casey's chat, and never touches Jobhunt or SEO-LLM
data. The one other outward channel is the digest page below, where Casey
presses publish. The rules are in `AGENTS.md`, *Project-specific rules*.

## Second purpose: interview practice

Added by Casey on 2026-12-04. The project is also hands-on practice for two
roles: a GCP and digital marketing technology role, and a Contentful role.
Casey's study notes (`~/Apps/Education/marketing-analytics/study/` and
`~/Apps/Education/contentful/study/`, read-only) flag what has only been
read about: BigQuery, dbt, a dashboard, the bucket to Pub/Sub to Cloud Run
to BigQuery pipeline, GTM and GA4, and any Contentful code. Each roadmap
phase from 12 on builds one of those on the bot's own data and names the
study day it practises.

What is decided:

- **A billed Google Cloud project**, with a budget alert created before
  anything else.
- **Only public data leaves the PC.** Prices, odds and news go to Google
  Cloud or Contentful. Casey's journal of bets and trades stays in a local
  SQLite file.
- **The daily digest is published through a free Contentful space** in
  `en-CA` and `fr-CA`. A small Next.js page reads it and carries GTM and
  GA4. Code creates a draft, and Casey presses publish.
- **Everything is built in this repo.** Account creation, billing,
  accepting terms and deploys are Casey's.
- **Each tool's current docs are read before it is used.** The notes were
  written from pages saved on 2026-11-23 and 2026-11-24.

```text
PC                              Google Cloud (public data only)                 Browser
  journal.db (stays local)        collectors (Cloud Scheduler, Cloud Run)
  first collector, by hand  -->   bucket --> Pub/Sub --> Cloud Run --> BigQuery
                                  dbt: staging models, one tested mart     -->  Data Studio dashboard
                                  checks                                   -->  alert in Telegram
  digest draft  --------------->  Contentful (en-CA, fr-CA), Casey publishes
                                  webhook --> Next.js page with GTM and GA4 -->  GA4 export into BigQuery
```

This is the planned shape. Each arrow is confirmed, or corrected here, as
its phase lands.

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
- **Public data only leaves the PC.** The journal never does, and no live
  identifier (project, bucket, space, measurement or container ID) goes in
  a tracked file.
- **Code writes the exact parts.** Where exactness matters (links, numbers,
  odds), code fetches and formats, and the model only judges or quotes.

## Shape

```text
host (this PC, on when Casey uses it)          VM (QEMU, user-mode NAT)                     Phone
  llama-server router 127.0.0.1:8080  <----    10.0.2.2:8080 (the host's loopback)
    qwen, one model at a time                    Hermes Agent, base_url 10.0.2.2:8080/v1    -->  Telegram, one DM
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

## Roadmap

The phases are planned in `IMPLEMENT.md` (untracked). Each lands as one
commit.

1. The docs describe this bot instead of the VM test (2026-12-01).
2. The docs describe the bot in a VM, with the VM guide restored
   (2026-12-04).
3. A new VM runs pinned Hermes, pointed at the router, with `aa_guard`.
4. Deferred with the ZBOX: the reverse SSH tunnel.
5. The Telegram gateway in the VM, the offline reply proven live for chat
   and cron, and RAM measured.
6. A scheduled morning digest across the three lanes, web tools only.
7. A code-written Sources footer on Telegram answers.
8. The Odds API collector, ported from Friends-Hermes.
9. Odds lines and scores in chat. The Odds API has no Ontario prices for
   bet365 or DraftKings, so replies say they show US books.
10. Cron jobs may use the odds tools, only with Casey's approval.

The second purpose, with the study day each phase practises (`A` is the
analytics course, `C` is the Contentful course):

11. The docs and project rules cover the second purpose (2026-12-04).
12. A local SQLite journal of bets and trades, entered from a command on
    the PC. A2, A3.
13. The Google Cloud account and project: a budget alert first, then one
    bucket and one dataset. A5, A2.
14. One collector writes public prices to the bucket, loaded by hand into a
    partitioned BigQuery table. A5, A2.
15. A file landing in the bucket loads itself through Pub/Sub and Cloud Run
    under least-privilege service accounts. A5.
16. Cloud Scheduler runs the first collector. A5.
17. The remaining collectors. A5.
18. A dbt project with staging models and one tested mart. A4, A3.
19. A Data Studio dashboard that reads only the mart. A4.
20. Data checks that alert Casey through the bot. A4, A5.
21. The Contentful content model as a migration script, in `en-CA` and
    `fr-CA`. C1, C2.
22. The digest written to Contentful as a draft in both locales. C2, C3.
23. A small Next.js page shows the published digest. C2.
24. A verified webhook refreshes the page on publish. C2.
25. GTM and GA4 on the page, with consent denied by default. A1, A6.
26. The GA4 export in BigQuery, with a dbt model on it. A3, A4.

Phases 20 and 22 need the bot. The others do not.

Later, only if Casey asks: price tools in chat on public market-data
endpoints, with no account credentials, and server-side GTM on Cloud Run.

---

## What we learned

Most of this comes from the VM test.

**Model and router**
- Use `qwen` (Casey, 2026-12-01). It made 39 of 39 tool calls in
  Local-LLM's tool test, `lite` 36, `gemma` 27. Pin one model so Hermes never
  makes the router swap. `freedom`, the uncensored tune of the same base that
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
  `agent/turn_context.py`). Unit tested only. Friends-Hermes ran the same
  check live on the ZBOX, but this copy has never run in a live Hermes. That
  is Roadmap phase 5. The text says the PC is off, which was the ZBOX's
  case. In the VM the same reply means the router is stopped or restarting.
- The router has one slot. Sub-agents and parallel tool calls wait their
  turn, and so do Jobhunt and SEO-LLM while Hermes works.
- An idle model sleeps after 10 minutes and frees its VRAM. Hermes makes no
  model calls while idle. A cold `qwen` load takes about 12 seconds.
- Every session starts by reading about 15.6K tokens of system prompt and
  tool definitions (about 14.5 seconds). Later turns reuse the cache.
  Generation runs at about 64 tokens per second.
- Thinking is on by default (`agent.reasoning_effort` medium).
- The context is 131,072 tokens, set by the router. Hermes compacts at 75%
  of it. Fewer toolsets leave more room. An oversized request gets HTTP 400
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
  `agent/conversation_loop.py`), never run in a live Hermes. Three things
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
- `hermes update` follows its channel and has kept every config key set
  here so far. It also tries to install the computer-use driver, which
  fails with no desktop and can be ignored.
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
  Roadmap phase 5 tests the guard live.

---

## Persistence split

The VM is disposable, so anything made by hand inside it needs a durable
home. This repo is that home. Restored from the VM test's table and
confirmed again as Roadmap phases 3 and 5 run.

| Location | Survives | Lost when |
|---|---|---|
| This repo (tracked in git) | Everything below, and the VM's removal | Never by a VM action |
| VM disk (`~/VMs/auto-agent`, Hermes's config, memory and skills) | Shutdown and reboot | `--snapshot apply` rolls it back, a `--status-quo` session discards changes, removing the VM deletes it |
| VM snapshots | Normal sessions and `--snapshot apply` | Deleted by name, or with the disk image. Not in git |

| Path in the VM | Holds | `--snapshot apply` | Rebuild |
|---|---|---|---|
| `~/.hermes/.env` | Bot token, allowed user ID, `AA_ROUTER_URL`, later the odds API key | Rolled back | Lost. Casey runs `hermes gateway setup` again and README Telegram step 5 |
| `~/.hermes/config.yaml` | Model, toolsets, headers | Rolled back | Lost. The README blocks re-apply them |
| `~/.config/systemd/user/`, `/var/lib/systemd/linger/hermes` | The gateway service and start at boot | Rolled back | Lost. README Telegram step 4 |
| `~/.hermes/plugins/aa_guard/` | The cron guard and offline reply | Rolled back, and so is `cronjob` in Telegram's toolsets | Lost. README Telegram step 5, guard before tool |
| `~/.hermes/cron/jobs.json` | Scheduled jobs | Rolled back | Lost. Recreate by asking in chat |
| `~/.hermes/memories/MEMORY.md` | Hermes's memory | Rolled back | Lost, by design |

The Google Cloud project, the Contentful space and the page get their rows
here as roadmap phases 13, 21 and 23 create them. The journal file
(`~/.local/share/auto-agent/journal.db` on the PC) is outside the VM and
this repo, and nothing rebuilds it: back it up yourself.

The token and Casey's user ID never go in this repo. A change made by hand
inside the VM (config, a reviewed skill, a job worth keeping) is copied
into this repo in the same phase that makes it.

---

## Deferred: the ZBOX

Casey deferred the move to the ZBOX on 2026-12-04, to get the bot running in
a VM first. The plan was Hermes bare metal on the ZBOX (reset in place,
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
bot. That VM is gone, and this bot gets a new one from the same guide,
updated in `README.md`.

- The VM took 6 GB of RAM and 4 cores. With `qwen` loaded, the PC had about
  3 GB free then. On 2026-12-04 the PC had 22 GB available.

## Open questions

- How much does thinking cost on a long research run, against thinking off?
- How does Hermes's compaction behave against the router's HTTP 400 on an
  oversized request?
- How does the digest text get from a cron run to Contentful? A cron job
  can only use the web tools and deliver to the chat. Roadmap phase 22
  decides.
- How does a cloud check reach Telegram without the main bot's token
  sitting in Google Cloud? Roadmap phase 20 decides.
- How much RAM does the gateway use with Telegram's toolsets and a long
  research reply? Roadmap phase 5 measures it in the VM. The ZBOX has 2 GB.

## Sources

- [hermes-agent repository](https://github.com/NousResearch/hermes-agent)
- [Hermes docs: Scheduled tasks (cron)](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron)
- [Hermes docs: Build a daily briefing bot](https://hermes-agent.nousresearch.com/docs/guides/daily-briefing-bot)
- [Hermes docs: Automation templates](https://hermes-agent.nousresearch.com/docs/guides/automation-templates)
- [Hermes docs: Local models](https://hermes-agent.nousresearch.com/docs/user-guide/local-models)
- [Fast.io: Hermes scheduled automations](https://fast.io/resources/hermes-agent-scheduled-automations-cron/)
- [Local AI automation with Hermes](https://njannasch-dev-astro.pages.dev/blog/hermes-agent-local-ai-automation/)
