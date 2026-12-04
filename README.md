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

**Status: being set up (since 2026-12-01).** Progress is in
[`PLAN.md`](PLAN.md), *Roadmap*. The setup guide below has not been run for
this bot yet. It is the guide from this repo's earlier VM test (2026-09-25
to 2026-11-21, in git at `fe9f7da`), updated.

[Hermes Agent](https://github.com/NousResearch/hermes-agent) runs in a
Debian VM on the main PC and uses the model on the PC's llama.cpp router.
The bot exists only while the PC and the VM are on. When the VM is up and
the router does not answer, the bot says "not online" from code. A move to
an always-on mini PC (the ZBOX) is deferred (PLAN.md, *Deferred: the ZBOX*).

```text
host (this PC)                               VM (QEMU, user-mode NAT)
  llama.cpp router 127.0.0.1:8080   <-----   Hermes Agent, base_url http://10.0.2.2:8080/v1
  ssh -p 22220 hermes@localhost     ----->   sshd :22
Telegram (your phone)   <-----------------   Hermes's Telegram gateway and cron
```

**You need:** `quickemu`, about 6 GB of free RAM and 40 GB of disk, and the
Local-LLM router on the PC's loopback (models `gemma`, `qwen`, `lite`,
context 131,072). This bot uses `qwen`.

[`PLAN.md`](PLAN.md) holds the purpose, what was learned behind each
setting, the persistence split and the roadmap.

## Setup guide

These steps write outside this repo (`~/VMs`, a disk image, installs in the
guest), so Casey runs them. Each block says where it runs: `local terminal,
host` (the PC) or `inside the VM`. A step that only a browser can do names
its console, such as `Google Cloud console` or `Contentful web app`.

### 1. Check the host

```bash
# Runs in: local terminal, host. Read-only.
quickemu --version                          # 4.9.9 was used to write this guide
ss -ltn | grep ':8080 '                     # must show 127.0.0.1:8080 (the router, loopback only)
curl -s http://127.0.0.1:8080/health        # must print {"status":"ok"}
free -g                                     # room for a 6 GB VM next to the models
ls ~/VMs                                    # must not list auto-agent yet
```

### 2. Create the VM

```bash
# Runs in: local terminal, host. Creates ~/VMs/auto-agent. Safe to re-run: it replaces the four settings lines.
mkdir -p ~/VMs/auto-agent && cd ~/VMs/auto-agent
quickget debian 13.7.0 netinst                # with no release, quickget debian lists them
CONF=debian-13.7.0-netinst.conf               # EDIT if quickget wrote a different name
sed -i '/^ram=/d;/^cpu_cores=/d;/^disk_size=/d;/^ssh_port=/d' "$CONF"
printf 'ram="6G"\ncpu_cores="4"\ndisk_size="40G"\nssh_port="22220"\n' >> "$CONF"
cat "$CONF"                                   # must show the four lines above
quickemu --vm "$CONF" --public-dir none       # boots the installer
```

In the installer, choose no desktop, the SSH server and standard utilities.
Name the user `hermes`. Leave the root password blank, so that user gets
`sudo`. Shut down with
`sudo poweroff` when it finishes.

### 3. Snapshot the clean install

```bash
# Runs in: local terminal, host, in ~/VMs/auto-agent, with the VM shut down.
quickemu --vm debian-13.7.0-netinst.conf --snapshot create clean
quickemu --vm debian-13.7.0-netinst.conf --snapshot info       # must list "clean"
```

### 4. Reach the router from the VM

Boot the VM (see [Connecting guide](#connecting-guide)), log in, then:

```bash
# Runs in: inside the VM.
sudo apt update && sudo apt install -y curl
curl -s http://10.0.2.2:8080/health                         # must print {"status":"ok"}
curl -s http://10.0.2.2:8080/v1/models | grep -o '"id":"[a-z]*"'   # must list your models
```

`10.0.2.2` is QEMU's address for the host's loopback. If the first `curl`
fails, stop: nothing after this works without it.

### 5. Install Hermes, reading the installer first

```bash
# Runs in: inside the VM, as your user.
sudo apt install -y git       # the installer needs git, and netinst lacks it
HERMES_TAG=v0.23.6
HERMES_COMMIT=a6d60eda2aa6d0bf59189a79647ca8e35600a141     # what the v0.23.6 tag points at
INSTALLER_SHA=8d965a522cc93defb2690c3928591fb0a2a8b85e8ed727efe385cf868a89068a
curl -fsSL "https://raw.githubusercontent.com/NousResearch/hermes-agent/$HERMES_TAG/scripts/install.sh" -o install.sh
if echo "$INSTALLER_SHA  install.sh" | sha256sum -c -; then   # must print install.sh: OK
  less install.sh             # read what it installs (uv, Python, dependencies). q to leave
  bash install.sh --commit "$HERMES_COMMIT" --non-interactive --skip-browser --skip-computer-use
else
  echo "STOP: the installer is not the reviewed copy. Nothing was installed."
fi
source ~/.bashrc
hermes --version              # must print 0.23.6
```

The version is pinned. `aa_guard` was read against this release's cron tool
and hooks (PLAN.md, *Updates*), so a different version needs that re-read
first. `--non-interactive` skips API-key setup and the messaging gateway
service. The two `--skip` flags leave out Chromium and the computer-use
driver, which this bot has no toolset for. The next step sets the endpoint,
and the gateway stays off.

### 6. Point Hermes at the router

```bash
# Runs in: inside the VM. Safe to re-run: each line overwrites the same key.
hermes config set model.provider custom
hermes config set model.base_url http://10.0.2.2:8080/v1
hermes config set model.default qwen
hermes config set model.api_key local
hermes config set model.context_length 131072
hermes config set model.default_headers '{"Host": "localhost:8080"}'
hermes config set skills.write_approval true
hermes config set auxiliary.background_review.enabled false
grep -n -E 'base_url|default:|context_length|write_approval|Host:' ~/.hermes/config.yaml
grep -n -A1 'background_review:' ~/.hermes/config.yaml   # the line after must show enabled: false
grep -n 'local_runtime' -A2 ~/.hermes/config.yaml         # nothing, or enabled: false
```

This block is the durable copy of Hermes's config: re-run it after
restoring an older snapshot. Each key is explained under
[Hermes config](#hermes-config).

### 7. Check it, then snapshot

Run `hermes` and give it a task that needs one tool call:

```text
Use your terminal tool to run `uname -r`, then tell me the kernel version in one line.
```

It should run the command without asking and answer in one line. On the
host, the router's log should show the requests, and after 10 idle minutes
the model should unload or sleep (with Local-LLM: `llm status`). Then shut
the VM down and snapshot it:

```bash
# Runs in: local terminal, host, in ~/VMs/auto-agent. Refuses to run while the VM is up.
if pgrep -af '[q]emu-system' ; then echo "STOP: the VM is still running."; else
  quickemu --vm debian-13.7.0-netinst.conf --snapshot create hermes-configured
  quickemu --vm debian-13.7.0-netinst.conf --snapshot info   # must list clean and hermes-configured
fi
```

### Removing it

```bash
# Runs in: local terminal, host. Deletes the VM, its disk and its snapshots. Not undoable. Asks once before deleting.
rm -rI ~/VMs/auto-agent
```

Nothing on the host or in this repo changes when the VM is removed. The
bot's token is still valid afterwards: revoke it in BotFather (`/revoke`).

## Connecting guide

Start the VM in its own terminal and leave that terminal open:

```bash
# Runs in: local terminal, host, in ~/VMs/auto-agent.
quickemu --vm debian-13.7.0-netinst.conf --public-dir none                   # normal session, changes kept
quickemu --vm debian-13.7.0-netinst.conf --public-dir none --status-quo      # throwaway session, changes discarded at shutdown
quickemu --vm debian-13.7.0-netinst.conf --snapshot apply hermes-configured  # reset after a bad run (VM shut down)
```

quickemu forwards the guest's SSH to a port on the host's loopback, recorded
in `~/VMs/auto-agent/debian-13.7.0-netinst/debian-13.7.0-netinst.ports`.
This repo uses 22220 (set in step 2) and the user `hermes`:

```bash
# Runs in: local terminal, host. An interactive shell in the VM.
ssh -p 22220 hermes@localhost
```

Copying files into the VM with `scp` uses an SSH key. Install it once, with
the VM running. It asks for the password one last time:

```bash
# Runs in: local terminal, host. Safe to run twice: a key already there is skipped.
ssh-copy-id -p 22220 hermes@localhost
ssh -p 22220 -o BatchMode=yes hermes@localhost true; echo "key check exit=$?"   # must print 0
```

quickemu forwards the port on all of the host's interfaces, so turn off
password login once the key works:

```bash
# Runs in: inside the VM. Keys only for SSH, then a config check and a reload. Safe to run twice.
echo 'PasswordAuthentication no' | sudo tee /etc/ssh/sshd_config.d/10-no-password.conf
sudo sshd -t && echo "sshd config OK"
sudo systemctl reload ssh
```

### Telegram

You talk to Hermes by DM with a Telegram bot. The gateway runs as a service
in the VM and answers your user ID only. The token never leaves the VM.

1. In Telegram, message **@BotFather**: `/newbot` (a username ending in
   `bot`), then `/setjoingroups` and choose **Disable**, so the bot cannot
   be added to a group. Leave group privacy on. Keep the token for the
   setup prompt only, never in a command line, chat or note.
2. Find your numeric user ID: message @userinfobot (Android), or in
   Telegram Desktop turn on Settings, Advanced, Experimental, "Show Peer
   IDs in Profile".
3. In the VM, run the setup, answer the service question with "Skip", then
   limit Telegram chats to five tools that run no commands, before anything
   starts:

```bash
# Runs in: inside the VM. Interactive: choose Telegram, paste the token, give your user ID as the only allowed user. Skip the service.
hermes gateway setup
hermes config set platform_toolsets.telegram "[web, todo, clarify, session_search, memory]"
grep -n -A5 '^  telegram:' ~/.hermes/config.yaml                          # must list exactly those five
grep -c '^TELEGRAM_BOT_TOKEN=' ~/.hermes/.env                              # must print 1 (a count, never the token)
grep '^TELEGRAM_ALLOWED_USERS=' ~/.hermes/.env | cut -d= -f2 | tr ',' '\n' | grep -c .   # must print 1
grep -c -E '^(TELEGRAM_GROUP_ALLOWED|GATEWAY_ALLOW_ALL)' ~/.hermes/.env       # must print 0
```

4. Install the service, and let it start at boot with no login:

```bash
# Runs in: inside the VM. Choose "User service". Safe to run twice.
hermes gateway install
sudo loginctl enable-linger hermes
loginctl show-user hermes -p Linger                  # must show Linger=yes
systemctl --user is-active hermes-gateway.service    # must print active
```

Send `/new` when a chat starts repeating itself: a session's earlier
replies steer the next ones. Messages sent while the VM is off or
rebooting are dropped, not queued. `/skills pending` lists skills waiting
for approval.

5. Install the `aa_guard` plugin, then give Telegram the `cronjob` toolset.
   The guard must be enabled before the tool is added:

```bash
# Runs in: local terminal, host, in this repo, with the VM running. Safe to run twice: scp overwrites.
python3 -B hermes-plugin/test_aa_guard.py                   # must end passed=41 failed=0
ssh -p 22220 hermes@localhost 'mkdir -p ~/.hermes/plugins/aa_guard'
scp -P 22220 hermes-plugin/aa_guard/plugin.yaml hermes-plugin/aa_guard/__init__.py hermes@localhost:.hermes/plugins/aa_guard/
ssh -p 22220 hermes@localhost 'ls ~/.hermes/plugins/aa_guard'   # must list __init__.py plugin.yaml
```

```bash
# Runs in: inside the VM. Safe to run twice. Telegram is down for about 30 s.
hermes plugins enable aa_guard
if grep -q '^AA_ROUTER_URL=' ~/.hermes/.env; then echo "skip: AA_ROUTER_URL already set"; else
  echo 'AA_ROUTER_URL=http://10.0.2.2:8080' >> ~/.hermes/.env   # turns on the "not online" reply
fi
grep -c '^AA_ROUTER_URL=http://10.0.2.2:8080$' ~/.hermes/.env   # must print 1
hermes plugins list --plain --no-bundled                    # aa_guard must show enabled
if hermes plugins list --plain --no-bundled | grep -Eq '^enabled[[:space:]].*[[:space:]]aa_guard$'; then
  hermes config set platform_toolsets.telegram "[web, todo, clarify, session_search, memory, cronjob]"
  grep -n -A7 '^  telegram:' ~/.hermes/config.yaml | head -n 8   # must list the five tools plus cronjob
  systemctl --user restart hermes-gateway.service
  sleep 45
  systemctl --user is-active hermes-gateway.service         # must print active
  grep -n -i 'aa_guard' ~/.hermes/logs/gateway.log | tail -n 5   # a load line for aa_guard, and no error
else
  echo "STOP: aa_guard is not enabled. Telegram was not given the cronjob tool."
fi
```

To undo, set `platform_toolsets.telegram` back to the five tools, restart
the gateway, then `hermes plugins disable aa_guard`.

### VM settings

- RAM, cores, disk and the SSH port are the four lines in setup step 2.
  6 GB and 4 cores leave room for a model that offloads to the CPU. More
  can push the host into swap.
- A different port or user: use them in your SSH and `scp` commands.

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

The scheduler runs in the VM, so a job only fires while the PC and the VM
are on. Pick a time when they usually are. A job that fires while the
router does not answer posts "Not online. The PC was off, so this run was
skipped." and runs again at its next time.

Every scheduled job can only use the web tools, and the `aa_guard` plugin
(`hermes-plugin/aa_guard/`) refuses any job that asks for more: other
tools, a script, a working directory, or delivery anywhere but the chat it
came from. A refused request comes back as "Scheduling blocked by
aa_guard: ...". Why the guard exists is in PLAN.md, *What we learned*,
*Cron*. Widening it is a security change that Casey approves first.

### Offline reply

`aa_guard` also answers for a router that is not there. With
`AA_ROUTER_URL=http://10.0.2.2:8080` in `~/.hermes/.env` in the VM (Telegram
step 5 adds it), it
checks the router's `/health` before every model call. If nothing answers,
a chat message gets "Not online right now. The PC is off. Try again later."
and a scheduled job posts "Not online. The PC was off, so this run was
skipped.", with no model call. Unset, there is no check. The wording was
written for the ZBOX, where an unreachable router meant the PC was off. In
the VM it means the router is stopped or restarting. It is unit tested
and has not yet run in a live Hermes. The details are in PLAN.md, *Model
and router* and *Cron*.

### The journal

A private record of your bets and trades, in one SQLite file on the PC. It
is not part of the bot: nothing in it reaches the VM, Google Cloud or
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
| `model.base_url` | `http://10.0.2.2:8080/v1` | The PC's router, as the VM sees the host's loopback |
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
