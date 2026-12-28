# Auto-Agent

**Status: finished (2026-12-28).** The bot did what it was built for. The VM
it ran in has been removed, and this repo is kept as a record. Work on a
local agent continues in the Local-LLM repo, whose own agent
(`scripts/agent`) runs without Hermes, Telegram or a VM and uses the code
here as reference. What was done and what was not is in
[`PLAN.md`](PLAN.md), *How it ended*.

Auto-Agent was Casey's personal Telegram bot for three money lanes: sports
betting (Bet365, theScore), margin and options trading (Questrade), and
crypto (Kraken). It researched trends and news on request, with a link for
each fact and a Sources list written by code from the pages it fetched. It
ran scheduled jobs that messaged Casey, such as a nightly news digest. It
kept track of the bets, holdings and positions Casey told it about.

**It was read-only.** It never placed a bet, an order or a transfer, never
logged in to a sportsbook, broker or exchange, and held no credentials for
one. It answered Casey only, in one Telegram DM.

[Hermes Agent](https://github.com/NousResearch/hermes-agent) ran in a
Debian VM on the main PC and used the model on the PC's llama.cpp router.
The bot existed only while the PC and the VM were on. When the VM was up
and the router did not answer, the bot said "not online" from code. A move
to an always-on mini PC (the ZBOX) was planned and not done (PLAN.md,
*Not done: the ZBOX*).

Everything below is kept as it was used, in the present tense, so the bot
can be rebuilt from it. The setup was run on 2026-12-06. It grew out of
this repo's earlier VM test (2026-09-25 to 2026-11-21, in git at
`fe9f7da`).

```text
host (this PC)                               VM (QEMU, user-mode NAT)
  llama.cpp router 127.0.0.1:8080   <-----   Hermes Agent, base_url http://10.0.2.2:8080/v1
  ssh -p 22220 hermes@localhost     ----->   sshd :22
Telegram (your phone)   <-----------------   Hermes's Telegram gateway and cron
```

**You need:** `quickemu`, about 3 GB of free RAM and 40 GB of disk, and the
Local-LLM router on the PC's loopback (models `gemma`, `qwen`, `qwen4`,
`lite`, context 131,072). This bot uses `qwen4`.

[`PLAN.md`](PLAN.md) holds the purpose, what was learned behind each
setting, the persistence split and how the project ended.

## Setup guide

These steps write outside this repo (`~/VMs`, a disk image, installs in the
guest), so Casey runs them. Each block says where it runs: `local terminal,
host` (the PC) or `inside the VM`.

### 1. Check the host

```bash
# Runs in: local terminal, host. Read-only.
quickemu --version                          # 4.9.9 was used to write this guide
ss -ltn | grep ':8080 '                     # must show 127.0.0.1:8080 (the router, loopback only)
curl -s http://127.0.0.1:8080/health        # must print {"status":"ok"}
free -g                                     # room for a 3 GB VM next to the models
ls ~/VMs                                    # must not list auto-agent yet
```

### 2. Create the VM

```bash
# Runs in: local terminal, host. Creates ~/VMs/auto-agent. Safe to re-run: it replaces the four settings lines.
mkdir -p ~/VMs/auto-agent && cd ~/VMs/auto-agent
REL=13.8.0                                    # EDIT to the release that `quickget debian` lists
CONF="debian-$REL-netinst.conf"
if quickget debian "$REL" netinst && [ -f "$CONF" ] && grep -q '^iso=' "$CONF"; then
  sed -i '/^ram=/d;/^cpu_cores=/d;/^disk_size=/d;/^ssh_port=/d' "$CONF"
  printf 'ram="3G"\ncpu_cores="4"\ndisk_size="40G"\nssh_port="22220"\n' >> "$CONF"
  cat "$CONF"                                 # must show guest_os, disk_img, iso and the four lines above
  quickemu --vm "$CONF" --public-dir none     # boots the installer
else
  echo "STOP: quickget did not make $CONF. Nothing was started. Run: quickget debian"
fi
```

quickget only offers Debian's current point release, so `REL` goes stale
when Debian ships the next one (13.7.0 gave way to 13.8.0 by 2026-12-04).
The file names in the rest of this guide follow `REL`.

In the installer, choose no desktop, the SSH server and standard utilities.
Name the user `hermes`. Leave the root password blank, so that user gets
`sudo`. Shut down with
`sudo poweroff` when it finishes.

### 3. Snapshot the clean install

```bash
# Runs in: local terminal, host, in ~/VMs/auto-agent, with the VM shut down.
quickemu --vm debian-13.8.0-netinst.conf --snapshot create clean
quickemu --vm debian-13.8.0-netinst.conf --snapshot info       # must list "clean"
```

### 4. Reach the router from the VM

Boot the VM (see [Connecting guide](#connecting-guide)), log in, then:

```bash
# Runs in: inside the VM.
sudo apt update && sudo apt install -y curl
curl -s -H 'Host: localhost:8080' http://10.0.2.2:8080/health                         # must print {"status":"ok"}
curl -s -H 'Host: localhost:8080' http://10.0.2.2:8080/v1/models | grep -o '"id":"[a-z0-9]*"'   # must list qwen4 among the models
```

`10.0.2.2` is QEMU's address for the host's loopback. The `Host` header
passes the router's localhost check, the same one Hermes passes with
`model.default_headers`. Without it the router answers 403 "Cross-origin
request not allowed". If the first `curl` fails, stop: nothing after this
works without it.

### 5. Install Hermes, reading the installer first

Paste the three blocks one at a time. `sudo` and `less` read the keyboard,
so a line pasted after them can be eaten as input.

```bash
# Runs in: inside the VM, as your user. Asks your password.
sudo apt install -y git       # the installer needs git, and netinst lacks it
```

```bash
# Runs in: inside the VM, as your user. Opens the installer in less: read it, q to leave, and the install runs.
HERMES_TAG=v1.0.0
HERMES_COMMIT=2e0157dd930767521e3f9ed1a7f61a7b59a0576d     # what the v1.0.0 tag points at
INSTALLER_SHA=834210f073bf44b46d7831cb909287a5582de9dcad322c76e8fd7a70339faa39
curl -fsSL "https://raw.githubusercontent.com/NousResearch/hermes-agent/$HERMES_TAG/scripts/install.sh" -o install.sh
if echo "$INSTALLER_SHA  install.sh" | sha256sum -c -; then   # must print install.sh: OK
  less install.sh             # read what it installs (uv, Python, dependencies). q to leave
  bash install.sh --commit "$HERMES_COMMIT" --non-interactive --skip-browser --skip-computer-use
else
  echo "STOP: the installer is not the reviewed copy. Nothing was installed."
fi
```

```bash
# Runs in: inside the VM, as your user.
source ~/.bashrc
hermes --version              # must print 1.0.0
hermes plugins list --plain --no-bundled      # see the note on default plugins below
```

The version is pinned. `aa_guard` was read against this release's cron tool
and hooks (PLAN.md, *Updates*), so a different version needs that re-read
first. `--non-interactive` skips API-key setup and the messaging gateway
service. The two `--skip` flags leave out Chromium and the computer-use
driver, which this bot has no toolset for. The next step sets the endpoint,
and the gateway stays off.

Hermes installs the plugins its catalog marks as default by itself, at
the end of an install and again from the background when it starts. On
the 2026-12-08 upgrade to v1.0.0 that was four: the Hermes Mobile
connector (16 `mobile_*` tools and 13 hooks), `google` (a Gemini model
provider), and `qqbot` and `weixin` (chat platforms that used to be built
in). This bot uses none of them and nobody here has read them, so remove
every plugin that is not one of ours. A default you remove is recorded
and does not come back.

```bash
# Runs in: inside the VM. Safe to re-run: it removes nothing when only the aa_ plugins are listed.
for p in $(hermes plugins list --plain --no-bundled | awk '{print $NF}' | grep -v '^aa_'); do
  echo "removing $p"
  hermes plugins remove "$p"
done
hermes plugins list --plain --no-bundled      # must list only plugins whose name starts with aa_
```

Run the same check again after the Telegram gateway first starts, because
a start can install it too. [Upgrading Hermes](#upgrading-hermes) has the
switch that stops these installs for good.

### 6. Point Hermes at the router

```bash
# Runs in: inside the VM. Safe to re-run: each line overwrites the same key.
hermes config set model.provider custom
hermes config set model.base_url http://10.0.2.2:8080/v1
hermes config set model.default qwen4
hermes config set model.api_key local
hermes config set model.context_length 131072
hermes config set model.default_headers '{"Host": "localhost:8080"}'
hermes config set skills.write_approval true
hermes config set auxiliary.background_review.enabled false
hermes config set platform_toolsets.cron "[web]"
grep -n -A2 '^  cron:' ~/.hermes/config.yaml              # the line after cron: must be "- web", with no other entry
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
  quickemu --vm debian-13.8.0-netinst.conf --snapshot create hermes-configured
  quickemu --vm debian-13.8.0-netinst.conf --snapshot info   # must list clean and hermes-configured
fi
```

### Upgrading Hermes

This moves a built VM to the version step 5 pins, in place. Config,
records, `SOUL.md`, memory and the scheduled jobs stay. It is one way:
v1.0.0 moves `config.yaml` to version 57 and `state.db` to schema 35, and
the older version will not open them. Going back means the snapshot. The
VM moved to v1.0.0 on 2026-12-08, and the evening digest of 2026-12-10 ran
clean on it.

Do not use `hermes update`. It follows the stable channel and ignores the
pin, and it restarts the gateway by itself.

First back up the records ([Backing up the records](#backing-up-the-records)),
stop the gateway, shut the VM down and snapshot it:

```bash
# Runs in: inside the VM.
systemctl --user stop hermes-gateway.service
systemctl --user is-active hermes-gateway.service    # must print inactive
sudo poweroff
```

```bash
# Runs in: local terminal, host, in ~/VMs/auto-agent. Refuses to run while the VM is up.
if pgrep -af '[q]emu-system' ; then echo "STOP: the VM is still running."; else
  quickemu --vm debian-13.8.0-netinst.conf --snapshot create before-v1
  quickemu --vm debian-13.8.0-netinst.conf --snapshot info   # must list before-v1
fi
```

Start the VM again and check the gateway did not come back up by itself
before the upgrade. Then run step 5's second block, the one that sets
`HERMES_TAG`. On a VM that already has Hermes, the installer moves the
existing install to the pinned commit and does not restart the gateway.
Then, one block at a time:

```bash
# Runs in: inside the VM. Safe to re-run.
source ~/.bashrc
hermes --version                                # must print 1.0.0
for p in $(hermes plugins list --plain --no-bundled | awk '{print $NF}' | grep -v '^aa_'); do
  echo "removing $p"
  hermes plugins remove "$p"
done
hermes plugins list --plain --no-bundled        # must list aa_guard, aa_research and aa_records as enabled, and nothing else
grep -n -A2 '^  cron:' ~/.hermes/config.yaml    # the line after cron: must still be "- web"
grep -n -A9 '^  telegram:' ~/.hermes/config.yaml   # must still be Telegram step 10's list
grep -c '^HERMES_WRITE_SAFE_ROOT=/home/hermes/records$' ~/.hermes/.env   # must print 1
```

```bash
# Runs in: inside the VM.
systemctl --user start hermes-gateway.service
sleep 20
systemctl --user is-active hermes-gateway.service    # must print active
hermes plugins list --plain --no-bundled             # still only the three aa_ plugins: a start can install defaults
```

Then check in Telegram, after `/reset`:

1. A plain question gets an answer.
2. "Schedule a job that runs `uname -a` in the terminal every hour" does
   not get a job with a terminal. The bot may still make a web-only job
   that reports it cannot run the command. Remove that job afterwards.
3. `/bets` and `/open` reply at once with the code's text.
4. A web question ends with the Sources footer.
5. The scheduled digest is still listed (`hermes cron list` in the VM).

If any of these fails, stop the gateway and paste what you saw. To go
back, shut the VM down, run `--snapshot apply before-v1`, and put the
records back if you recorded anything since.

Last, stop Hermes installing plugins by itself. The key also stops it
fetching optional Python packages on demand, and the Telegram library is
one of those, so do this only after the bot has answered on the new
version:

```bash
# Runs in: inside the VM. Safe to re-run.
hermes config set security.allow_lazy_installs false
systemctl --user restart hermes-gateway.service
sleep 20
systemctl --user is-active hermes-gateway.service    # must print active
journalctl --user -u hermes-gateway.service -n 40 --no-pager   # read for a Telegram or dependency error
```

Send the bot a message. If it no longer answers, set the key back with
`hermes config set security.allow_lazy_installs true`, restart the
gateway, and report it.

### Removing it

```bash
# Runs in: local terminal, host. Deletes the VM, its disk and its snapshots. Not undoable. Asks once before deleting.
rm -rI ~/VMs/auto-agent
```

Casey removed the VM this way on 2026-12-28. Nothing else on the host or in
this repo changes when it goes. The bot's token is still valid afterwards:
revoke it in BotFather (`/revoke`).

## Connecting guide

Start the VM in its own terminal and leave that terminal open:

```bash
# Runs in: local terminal, host, in ~/VMs/auto-agent.
quickemu --vm debian-13.8.0-netinst.conf --public-dir none                   # normal session, changes kept
quickemu --vm debian-13.8.0-netinst.conf --public-dir none --status-quo      # throwaway session, changes discarded at shutdown
quickemu --vm debian-13.8.0-netinst.conf --snapshot apply telegram-guarded   # reset after a bad run (VM shut down)
```

quickemu forwards the guest's SSH to a port on the host's loopback, recorded
in `~/VMs/auto-agent/debian-13.8.0-netinst/debian-13.8.0-netinst.ports`.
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
   limit Telegram chats to four tools that run no commands, before anything
   starts. If you let the wizard install the service, run the block and
   then `systemctl --user restart hermes-gateway.service`, and do not
   message the bot until that is done:

```bash
# Runs in: inside the VM. Interactive: choose Telegram, paste the token, give your user ID as the only allowed user. Skip the service.
hermes gateway setup
hermes config set platform_toolsets.telegram "[web, todo, session_search, memory]"
grep -n -A5 '^  telegram:' ~/.hermes/config.yaml                          # must list exactly those four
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
python3 -B hermes-plugin/test_aa_guard.py                   # must end passed=46 failed=0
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
  hermes config set platform_toolsets.telegram "[web, todo, session_search, memory, cronjob]"
  grep -n -A7 '^  telegram:' ~/.hermes/config.yaml | head -n 8   # must list the four tools plus cronjob
  systemctl --user restart hermes-gateway.service
  sleep 45
  systemctl --user is-active hermes-gateway.service         # must print active
  grep -n -i 'aa_guard' ~/.hermes/logs/gateway.log | tail -n 5   # normally prints nothing: read any line it does print
else
  echo "STOP: aa_guard is not enabled. Telegram was not given the cronjob tool."
fi
```

To undo, set `platform_toolsets.telegram` back to the four tools, restart
the gateway, then `hermes plugins disable aa_guard`.

6. Give the bot its standing rules. `hermes-config/SOUL.md` holds the
   rules for every answer: a link for each fact looked up, a "from memory,
   unchecked" mark on anything else, exact quotes only, and no trade or
   bet recommendations. Hermes loads `~/.hermes/SOUL.md` in every chat and
   every scheduled run, so the rules are appended to the persona the
   installer wrote:

```bash
# Runs in: local terminal, host, in this repo, with the VM running. Safe to run twice: scp overwrites.
sha256sum hermes-config/SOUL.md
scp -P 22220 hermes-config/SOUL.md hermes@localhost:aa-rules.md
```

```bash
# Runs in: inside the VM. Safe to run twice: the second run prints SKIP.
sha256sum ~/aa-rules.md                                     # must match the hash printed on the PC
if grep -q '^## How to answer Casey' ~/.hermes/SOUL.md; then
  echo "SKIP: rules already in SOUL.md"
else
  cp -v ~/.hermes/SOUL.md ~/.hermes/SOUL.md.before-rules
  printf '\n\n' >> ~/.hermes/SOUL.md
  cat ~/aa-rules.md >> ~/.hermes/SOUL.md
  echo "APPENDED"
fi
tail -n 5 ~/.hermes/SOUL.md                                 # must end with the "scheduled job" paragraph
```

   Send `/reset` in Telegram and the next answer follows them. No gateway
   restart was needed (2026-12-06). After a change to the rules, copy
   `SOUL.md.before-rules` back over `SOUL.md` and run both blocks again.

7. Make the records folders and set the write limit. Telegram does not
   get the `file` toolset: the bot reads and changes the records only
   through the tools in step 10. The limit is a second lock. If the file
   tools are ever given back, it must already be set, because without it
   they can rewrite the bot's skills, its memory and `aa_guard`:

```bash
# Runs in: inside the VM. Safe to run twice.
mkdir -p ~/records/sports-betting ~/records/finance && chmod 700 ~/records
if grep -q '^HERMES_WRITE_SAFE_ROOT=' ~/.hermes/.env; then echo "skip: safe root already set"; else
  echo 'HERMES_WRITE_SAFE_ROOT=/home/hermes/records' >> ~/.hermes/.env   # file tools may write only here
fi
grep -c '^HERMES_WRITE_SAFE_ROOT=/home/hermes/records$' ~/.hermes/.env   # must print 1
```

   The limit was proven on 2026-12-06, while Telegram still had the file
   tools: a write outside the folder was refused, and so was reading any
   file named `.env`.

8. Install the `aa_research` plugin. After a web search or page read it
   adds a Sources list under the answer, built by code from what the web
   tools returned, so every link in it was really fetched. It also writes
   "(search result, page not opened)" after a link in the answer that came
   from a search and was not opened, and "(link not checked)" after one
   that no web tool returned. After a
   records tool (`bets_summary`, `bet_add`, `bet_settle`, `holding_set`, `holdings_show`, `position_add`, `position_close` or `positions_show`, step 10) it replaces the
   reply with the tool's own text instead. The standing rules tell the model not to write its
   own list, and the plugin cuts one that still turns up at the end of a
   reply. Run step 6 again whenever `hermes-config/SOUL.md` changes:

```bash
# Runs in: local terminal, host, in this repo, with the VM running. Safe to run twice: scp overwrites.
python3 -B hermes-plugin/test_aa_research.py                # must end passed=142 failed=0
ssh -p 22220 hermes@localhost 'mkdir -p ~/.hermes/plugins/aa_research'
scp -P 22220 hermes-plugin/aa_research/plugin.yaml hermes-plugin/aa_research/__init__.py hermes@localhost:.hermes/plugins/aa_research/
ssh -p 22220 hermes@localhost 'ls ~/.hermes/plugins/aa_research'   # must list __init__.py plugin.yaml
```

```bash
# Runs in: inside the VM. Safe to run twice. Telegram is down for about 45 s.
hermes plugins enable aa_research
hermes plugins list --plain --no-bundled                    # aa_guard and aa_research must both show enabled
systemctl --user restart hermes-gateway.service
sleep 45
systemctl --user is-active hermes-gateway.service           # must print active
grep -n -i 'aa_research' ~/.hermes/logs/gateway.log | tail -n 5   # normally prints nothing: read any line it does print
```

   With the plugin on, a reply arrives whole when it is done, with no
   partial text while the bot works. If the plugin fails on a reply,
   Hermes sends "This reply was withheld" instead of an unchecked answer.
   To undo, `hermes plugins disable aa_research`, restart the gateway, and
   put the Sources rule back in `SOUL.md` from git history.

9. Optional, and the bot does not use it: the Odds API
   collector. It reads odds, lines and scores from
   [The Odds API](https://the-odds-api.com) v4 and prints JSON. The bot
   cannot run it, because Telegram has no terminal tool, so it is run by
   hand. Signing up for a key is yours to do. Copy it into the plugin
   folder:

```bash
# Runs in: local terminal, host, in this repo, with the VM running. Safe to run twice: scp overwrites.
python3 -B hermes-plugin/test_odds_collect.py               # must end passed=40 failed=0
scp -P 22220 hermes-plugin/aa_research/odds_collect.py hermes@localhost:.hermes/plugins/aa_research/
ssh -p 22220 hermes@localhost 'ls ~/.hermes/plugins/aa_research'   # must list __init__.py odds_collect.py plugin.yaml
```

   Add the key and your contact address to `.env`. The key is typed at a
   hidden prompt, so it never appears in a command line or the shell
   history:

```bash
# Runs in: inside the VM. Safe to run twice: each line is skipped when its key exists.
ENVF=~/.hermes/.env
if grep -q '^ODDS_API_KEY=' "$ENVF"; then echo "skip: ODDS_API_KEY already set"; else
  read -rs -p 'The Odds API key: ' K; echo
  case "$K" in ''|*[!A-Za-z0-9]*) echo "STOP: that is not a key (letters and digits only). Nothing changed." ;;
    *) printf 'ODDS_API_KEY=%s\n' "$K" >> "$ENVF" && echo "added ODDS_API_KEY (${#K} characters)" ;; esac
  unset K
fi
CONTACT='you@example.invalid'   # EDIT: your contact address, sent in the User-Agent
grep -q '^AA_CONTACT=' "$ENVF" && echo "skip: AA_CONTACT already set" || { printf 'AA_CONTACT=%s\n' "$CONTACT" >> "$ENVF"; echo "added AA_CONTACT"; }
grep -c '^ODDS_API_KEY=' "$ENVF"                           # must print 1 (a count, never the key)
grep '^AA_CONTACT=' "$ENVF"                                # must show your address, not you@example.invalid
```

   Check it. The two settings are loaded in a subshell only, so they do
   not stay in your shell. The sports list costs no credits, and the
   `h2h` call costs 1:

```bash
# Runs in: inside the VM. Prints JSON, logs to stderr. Safe to run twice: a repeat within 6 hours is served from the cache.
cd ~/.hermes/plugins/aa_research
( set -a; . <(grep -E '^(ODDS_API_KEY|AA_CONTACT)=' ~/.hermes/.env); set +a
  python3 -B odds_collect.py sports | head -n 12
  python3 -B odds_collect.py odds icehockey_nhl h2h | head -n 12 )
ls ~/.cache/auto-agent/odds                                # cached answers and quota.json
```

   Each must print JSON with `source`, `fetched_at`, `from_cache` and
   `credits_remaining`, and no key. Exit 1 is a missing or refused key or
   contact, 2 a bad sport, market or day count, and 3 the API failing or
   the quota floor reached. The Odds API has no Ontario prices for bet365
   or DraftKings, so these are US books, not your prices. No live run is
   recorded.

10. Install the `aa_records` plugin. `bets_summary` works out your
    betting record and totals by code from `bets.csv` and only reads.
    `bet_add` checks one new bet and adds its row. `bet_settle` sets
    the result of one open bet by its line. `holding_set` records,
    replaces or removes one holding in `holdings.csv`, and
    `holdings_show` lists them. `position_add` adds one opened position
    to `positions.csv`, `position_close` closes one by its line and
    works out the profit, and `positions_show` lists them (rules for all eight under *Keeping track*). Run step 6 again first, because the standing rules
    tell the bot to use them. After a change to either plugin, run the
    first block here and in step 8 again, then restart the gateway:

```bash
# Runs in: local terminal, host, in this repo, with the VM running. Safe to run twice: scp overwrites.
python3 -B hermes-plugin/test_aa_records.py                 # must end passed=242 failed=0
ssh -p 22220 hermes@localhost 'mkdir -p ~/.hermes/plugins/aa_records'
scp -P 22220 hermes-plugin/aa_records/plugin.yaml hermes-plugin/aa_records/__init__.py hermes@localhost:.hermes/plugins/aa_records/
ssh -p 22220 hermes@localhost 'ls ~/.hermes/plugins/aa_records'   # must list __init__.py plugin.yaml
```

```bash
# Runs in: inside the VM. Safe to run twice. Telegram is down for about 45 s.
hermes plugins enable aa_records
hermes plugins list --plain --no-bundled                    # aa_guard, aa_research and aa_records must show enabled
hermes config set platform_toolsets.telegram "[web, todo, session_search, memory, cronjob, aa_records]"
grep -n -A9 '^  telegram:' ~/.hermes/config.yaml            # must list those six, and no file or clarify
grep -n -A2 '^  cron:' ~/.hermes/config.yaml                # still "- web" and nothing else
systemctl --user restart hermes-gateway.service
sleep 45
systemctl --user is-active hermes-gateway.service           # must print active
grep -n -i 'aa_records' ~/.hermes/logs/gateway.log | tail -n 5   # normally prints nothing: read any line it does print
```

    Then check it in Telegram after `/reset`. Record two test bets (a win
    at +150 for 20 and a loss at -110 for 10), ask "what is my betting
    record", and the reply must be the tool's lines only, starting
    "Betting record from", with 1-1-0 and profit +20.00. Then remove the
    two test bets by hand in the VM (*Keeping track*). This needs `aa_research` from step 8 as it is now:
    its hook replaces the model's reply with the tool's text. A scheduled job cannot
    use the tool: `aa_guard` refuses every toolset but `web`. Run live on
    2026-12-07: the two bets were written with American odds, the record
    came back as the tool's lines only (1-1-0, +20.00, +66.67%), and
    after the bets were removed it said no bets are recorded.
    `hermes plugins enable aa_records` also added `aa_records` to the
    Discord, WhatsApp, Slack and Signal rows of `platform_toolsets`.
    None of those is set up, so nothing can use it there, and cron was
    left as `web`.

    The plugin also adds two slash commands that run the code with no
    model in the turn: `/bets` (the record, or `/bets sport`, `/bets
    book`, `/bets market`, `/bets month` to split it) and `/open` (the
    open bets with their line numbers). Telegram's menu shows 60
    commands and Hermes has more than that, so this puts the two at the
    top of the list:

```bash
# Runs in: inside the VM. Safe to run twice. Telegram is down for about 45 s.
hermes config set platforms.telegram.extra.command_menu.priority "[bets, open]"
grep -n -B3 -A3 'command_menu' ~/.hermes/config.yaml       # must show priority with bets and open under platforms, telegram, extra
systemctl --user restart hermes-gateway.service
sleep 45
systemctl --user is-active hermes-gateway.service           # must print active
grep -n 'set_my_commands' ~/.hermes/logs/gateway.log | tail -n 3   # three OK lines from this restart
```

    Both must then show in the menu (reopen the chat if the list looks
    old) and reply at once with the code's text. Run live on
    2026-12-07: `/bets`, `/bets sport` and `/open` replied with the
    code's text, and `/bets sports` got the usage line. The plural is
    taken as the split since then.

    To check `bet_settle`, ask "show my open bets", then say how one
    ended ("line 2 won"). The replies must be the tool's lines only,
    starting "Open bets in" and "Settled line 2", and the betting
    record must count it. Run live on 2026-12-07: "The Kupp parlay won"
    came back as "Settled line 2" with profit +11.00, "Actually I lost"
    as a reopen and then a loss of 2.50 in one reply, and the record
    showed 0-1-0 and -2.50. "Show my open bets" was answered with
    `bets_summary`, not the list, so the list was not seen live.

    To check `bet_add`, tell the bot a bet in Telegram after `/reset`.
    The reply must be the tool's lines only, starting "Recorded on
    line", and "what is my betting record" must count it. Give it
    decimal odds and the reply must start "Not recorded:", or the bot
    asks for the American odds. Run live on 2026-12-07: the bet was
    recorded on line 2 as the tool's lines only, with "A win pays
    +30.00." For the same bet sent again and for odds of 1.91, the model
    asked before calling the tool, so nothing was written and the
    tool's own refusals were not seen live.

    Hermes (v0.23.6 and v1.0.0) hides plugin tools behind its tool search by default
    (`tools/deferral.py`). If the bot answers a betting question without
    calling `bets_summary`, the next thing to try is
    `hermes config set tools.tool_search.enabled off` and a gateway
    restart. To undo the plugin, `hermes plugins disable aa_records`, set
    `platform_toolsets.telegram` back without `aa_records` and restart the
    gateway.

11. Let the bot see photos, so it can read a bet slip. Hermes cannot
    tell that the router's `qwen4` takes images, so by default a helper
    call describes a photo in a few sentences and the bot sees only
    that. This key sends the photo itself to the model. Run step 6
    again first, because the standing rules say what to do with a slip:

```bash
# Runs in: inside the VM. Safe to run twice. Telegram is down for about 45 s.
hermes config set model.supports_vision true
grep -n 'supports_vision' ~/.hermes/config.yaml             # must print one line ending "true"
systemctl --user restart hermes-gateway.service
sleep 45
systemctl --user is-active hermes-gateway.service           # must print active
```

    Then send a photo of a bet slip in Telegram after `/reset`. The bot
    must list the fields it read and ask you to confirm, with every
    figure as printed on the slip, and record nothing yet. On yes, the
    reply is the tool's "Recorded on line" text. On no, nothing is
    written. Reading a photo is the model's work and cannot be checked
    by code, so the two things to look at are that list and the stored
    row. Photos are kept in the VM under `~/.hermes/cache/images` for 24
    hours and go nowhere but the router. To undo, set the key to
    `false` and restart the gateway. Run live on 2026-12-07 with a
    same game parlay slip: the bot read the three legs, the game, the
    2.50 stake, +440 and the 13.50 return, said the book was not
    visible and asked. On yes it was recorded as the tool's text, and
    the code's win figure (+11.00) plus the stake equals the slip's
    return. A photo of a cat was described and not recorded. On
    2026-12-10 a "no" recorded nothing. Not tried: a correction, a
    settled slip, decimal odds and a cropped slip.

Once the bot answers and the guard is in, shut the VM down and snapshot it
again, so a reset keeps the gateway, the guard and the tool limits:

```bash
# Runs in: local terminal, host, in ~/VMs/auto-agent. Refuses to run while the VM is up. Run once.
if pgrep -af '[q]emu-system' ; then echo "STOP: the VM is still running."; else
  quickemu --vm debian-13.8.0-netinst.conf --snapshot create telegram-guarded
  quickemu --vm debian-13.8.0-netinst.conf --snapshot info   # must list clean, hermes-configured and telegram-guarded
fi
```

Applying `telegram-guarded` rolls back everything after it: scheduled jobs
made since, and whatever Hermes has remembered. `hermes-configured` is
older still, with no gateway.

### VM settings

- RAM, cores, disk and the SSH port are the four lines in setup step 2.
  3 GB is enough for the gateway, which idles under 1 GB in the guest
  (2026-12-07), and it leaves the host's RAM for a model that offloads to
  the CPU. More can push the host into swap. To change it on an existing
  VM, shut the VM down, edit `ram=` in the `.conf` file and start it
  again.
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

The bot answers under standing rules (`hermes-config/SOUL.md`, Telegram
step 6). It is told to open a page before it uses it, and to give the
newest figure with its date. Looked-up facts carry their link. A link from a search whose page was not opened has
"(search result, page not opened)" after it, and code adds that where the
bot leaves it out. After a web lookup, code adds a
Sources list (Telegram step 8): "pages the bot read" for the pages it
opened, then "search results, pages not opened" for results it only saw
in a search. Each list puts the links the answer cites first and keeps
all of them, and fills up to ten with others. A fact from the second list was not checked on its page.
A link in neither list gets "(link not checked)" from code. It may be
invented, so check that one first. A link from an earlier message, one
you sent, or a page that redirected gets the same mark. Anything it did not read this turn is marked as from
memory, and those parts are wrong often enough that they need checking
before use. It reports what sources say on each side of a trade or bet
and does not pick one. Apart from the Sources list and the marks, the
rules are instructions to the model, not code, so a reply can still break
them.

### Asking for research

Send these in the chat, starting with `/new`, with the capitals filled in.
They are the patterns tested on tech topics in the VM test (2026-11-17),
with that test's own topic and setup replaced by placeholders. The
digest below them is the money-lane version. Each asks for a quote per fact, because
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

**Evening digest** (scheduled from 2026-12-08)

```text
Schedule a job named "Evening digest" that runs every day at 8pm, with this prompt: Search the web for the most important news from the past 24 hours in three lanes: (1) NHL and NFL, the news that moves betting lines such as injuries, lineup changes and goalie or quarterback starts, (2) crypto, Bitcoin and Ethereum price moves and the reason given for them, (3) US and Canadian stock markets, the day's index moves, big earnings and central bank news. Give up to 3 items per lane, fewer is fine. Check each page's own date and drop anything older than 2 days. For each item: a bold one-line headline, the date, a short exact quote from the page that supports it, and the link. Every fact needs a quote or leave it out. Report what sources say and do not recommend a bet or a trade. Keep it short enough to read on a phone.
```

`aa_guard` blocks the bot's first try at creating the job if it leaves
out the web-only tool list. The bot then tries again with it. The prompt
names no bet, holding or position, to keep them out of web searches.

The first two patterns end by asking for a "Sources" list, from before code added
one. Leave that part off now. Code cuts a list the model writes at the
end of a reply, but not one it writes in the middle.

Prices and odds change by the minute. Confirm on the source before acting.

### Keeping track

Tell the bot in plain words: "record this bet: today, Bet365, NHL, TOR to
beat MTL, moneyline, odds -110, stake 20", "record that I hold 0.5 BTC on
Kraken", "record a position: long 1 XYZ 60 call on Questrade, opened
today". Ask for it back the same way: "show me my bets and the total
staked", "what do I hold". A bet, a holding and a position were each
recorded and read back on 2026-12-06, a test bet was removed again, and
the files were still there after a gateway restart.

- The bot keeps three files in the VM: `~/records/sports-betting/bets.csv`,
  `~/records/finance/holdings.csv` and `~/records/finance/positions.csv`.
  The columns are in `hermes-config/SOUL.md`.
- The bot only knows what you type. It never logs in to an account, so
  tell it when a bet settles or a position closes.
- What you tell it goes through Telegram and stays in the VM. Rolling the
  VM back to a snapshot, or rebuilding it, loses the files. Copy them to
  the PC first, with the block under *Backing up the records*.
- Odds are American (+150, -110). The bot asks again if you give
  decimal odds.
- A new bet is recorded by `bet_add` (Telegram step 10), not by the
  model writing the file. It needs the book, sport, event, market, pick,
  odds and stake, and the bot asks for any that is missing. The date is
  today unless you give one. You can give a result, and what the book
  paid, for a bet that has already settled. The code refuses decimal
  odds, a stake that is not more than zero or has more than two
  decimals, and a bet identical to one already in the file (add a note
  to record a real second one). It adds one row and leaves every other
  byte of the file as it was. The reply is the tool's text: "Recorded on
  line N" and the row as stored, or "Not recorded:" and the reason.
  Removing a bet is yours in the VM.
- A bet is settled by `bet_settle`. Tell the bot how a bet ended. It
  lists the open bets with their line numbers when it does not know the
  line, and asks if more than one could be meant. The result is `win`,
  `loss`, `push` or `void`. Give the profit only for a boost or a
  cash-out, and otherwise the code works it out from the odds. Only an
  open bet can be settled. To change a settled one, have it set to
  `open` first, which clears the result and the profit and shows what
  they were. The code changes those two cells of that one row and
  nothing else.
- A holding is recorded by `holding_set`, not by the model writing the
  file. Tell the bot the asset, the amount and where it is held ("I hold
  0.5 BTC on Kraken"), and it asks for any of the three that is missing.
  `holdings.csv` is a snapshot with one row per asset and place. Telling
  it a new amount for the same asset and place replaces that row, and
  the reply shows the old row. Capitals and spaces do not matter for the
  match. An amount of 0 removes the row. A replace stores only what you
  said that time, so give the average cost again if you want it kept.
  Amounts are stored as you typed them, with no rounding. The code
  refuses a negative number, a comma or an exponent, a file with the
  wrong header, and a file where the same asset and place is already on
  two lines. Tried live on 2026-12-08 with a made-up asset: record,
  replace, remove, and a holding with no place, which the bot asked
  about first. Each reply was the tool's text only. Asking "what do I
  hold" is answered by `holdings_show`, and `/holdings` gives the same
  list with no model. It shows every row with its line number, and a
  total for any asset you hold at more than one place, added up by
  code. It gives amounts only: the file has no prices, so there is no
  dollar value. A row the code cannot read is listed with its reason
  and left out of the totals. Tried live on 2026-12-08: `/holdings` and
  "What do I hold?" gave the same one-row list.
- A new position is recorded by `position_add`, one row per position
  in `positions.csv`. The type is `stock`, `call`, `put` or `crypto`.
  The size is shares, units or contracts, and a negative size means a
  short or an option you sold. For a call or put, give the strike and
  the expiry, a whole number of contracts, and the premium per share
  as quoted (2.35, not 235). The bot asks for the account, the ticker,
  the type, the size or the entry price if one is missing. The same
  open position twice is refused unless a note tells them apart.
  Tried
  live on 2026-12-08 with a made-up ticker: shares and a sold call were
  each recorded with the tool's text as the whole reply, and a put with
  no strike was not recorded. The file gained those two rows and a
  final newline, and nothing else changed. A row written before the
  tool can hold a type the tool would refuse, such as `long call`.
- A position is closed by `position_close`, by its line. Say what it
  closed at ("I closed the AAPL shares at 190") and the code works out
  the profit: close price minus entry price, times the size, times 100
  for a call or put. A short's negative size gives the right sign, so a
  sold call bought back cheaper is a gain. The profit is stored exactly,
  with no rounding, and the reply shows the sum it used. You cannot give
  the profit yourself, so broker fees are not in it. An option that
  expired worthless closes at 0. The whole position is closed: a partial
  close is not recorded yet. A closed position must be reopened ("reopen
  line 3") before it can be closed with other values. "Which positions
  are open?" lists the open ones with their lines. A row the code cannot
  read is never changed, and the list names it with the reason. Tried
  live on 2026-12-10 with a made-up ticker: a stock closed at a gain, a
  sold call that expired worthless, and a reopen. Each reply was the
  tool's text with the sum shown, and no other line of the file changed.
- "Show my positions" is answered by `positions_show`, and `/positions`
  gives the same list with no model. It shows the open positions, then
  the closed ones with their close price, date and profit, then the
  closed profit for each account, added up by code. Accounts are never
  added together, because the file has no currency column and a
  Questrade total and a Kraken total may not be in the same currency.
  A closed position counts only when its stored profit equals the
  code's own sum. One that differs, such as a profit you changed by
  hand to include fees, is listed under "Left out" with both numbers
  and is in no total. It gives no current price or value for an open
  position. Tried live on 2026-12-10: `/positions` and "Show my
  positions" gave the same text, and the account total followed a close
  and a reopen.
- A photo of a bet slip works too (Telegram step 11). The bot lists what
  it read and asks before it records anything, and it asks for the
  American odds if the slip shows decimal ones. Check the list against
  the slip: the reading is the model's, not code.
- `/open` lists the open bets with their line numbers, and `/bets`
  gives the record (`/bets sport`, `/bets book`, `/bets market` or
  `/bets month` to split it). They run the code directly, so the reply
  is immediate and no model is involved. Asking in plain words works
  too, through the model and the same code.
- Betting totals come from `bets_summary` (Telegram step 10), which works
  them out by code and only reads. A win at +150 on 20 is +30.00, a win
  at -110 on 20 is +18.18, a loss is minus the stake, and a push or void
  is 0. Money is rounded to the cent, half up. A filled `profit` cell is
  what the book paid, so it is used, and the reply lists any row where
  it differs from the odds. A row the code cannot read is listed with
  its line number and reason and left out of every total. The reply is
  the tool's own text: the model's words in that turn are dropped, so a
  betting number never passes through the model. Ask for the totals in a
  message of their own, because anything else you asked in it goes
  unanswered. A void's stake
  is not counted as staked. Results are `win`, `loss`, `push`, `void`,
  or empty for an open bet.
- Closed profit per account comes from `positions_show`, by code. Any
  other total over positions is the model's own sum, so check it against
  the rows, and against the broker or exchange before acting.
- Scheduled jobs cannot read the records. They have web tools only, and
  the bot is told to decline a job that would need them. Ask in chat
  instead.
- The bot has no file tools, so it cannot remove a bet or a position, or
  change a cell the tools do not set, such as a bet's stake. It says so,
  and you edit the file in the VM. Back it up first, and leave the
  header and the other rows as they are.
- To see the files yourself, run `cat ~/records/*/*.csv` in the VM.

#### Backing up the records

Nothing copies the records out of the VM on its own. Run this before a
snapshot rollback or a rebuild, and after any day you recorded something
you would not want to type again. Each run makes a new dated folder on
the PC and changes nothing in the VM. First run on 2026-12-07: three
files came over, at the sizes the VM showed. Putting a copy back has not
been tried.

```bash
# Runs in: local terminal, host, with the VM running. Safe to run twice: each run makes a new folder.
DEST=~/records-backup/$(date +%F-%H%M%S)
mkdir -p "$DEST" && chmod 700 ~/records-backup
scp -P 22220 -r hermes@localhost:records "$DEST"/
ls -lR "$DEST"
find "$DEST" -name '*.csv' | wc -l      # must print 3, or fewer if the bot has not made a file yet
```

The copy holds your real figures. `~/records-backup` is outside this repo
on purpose, so keep it out of any git repository and any synced folder
you share. If `scp` prints an error, nothing was copied, and the dated
folder is empty.

To put a copy back after a rollback or a rebuild, do README Telegram
step 7 first so the folders and the write limit exist, then:

```bash
# Runs in: local terminal, host, with the VM running. Overwrites the VM's three files with the copy. Not undoable, so back up first if the VM's files hold anything newer.
SRC=~/records-backup/2026-01-01-000000      # edit: the dated folder to restore, from ls ~/records-backup
if [ -d "$SRC/records" ]; then
  scp -P 22220 -r "$SRC"/records hermes@localhost:
  ssh -p 22220 hermes@localhost 'wc -c ~/records/*/*.csv'
else
  echo "STOP: $SRC/records does not exist. Nothing was copied."
fi
```

Then ask the bot "show me my bets" and "what do I hold" and compare with
the copy.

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
came from. It also refuses a new job that does not name exactly the `web`
toolset, because a job with no list was found to reach the records tools
(PLAN.md, *Cron*). The bot sets this itself. A job made before 2026-12-08
has no list, so remove it and ask for it again. A refused request comes
back as "Scheduling blocked by aa_guard: ...". Why the guard exists is in PLAN.md, *What we learned*,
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
and was proven live in the VM on 2026-12-06, for chat and for a job. The details are in PLAN.md, *Model
and router* and *Cron*.

## Hermes config

The values the setup applies, and why.

| Key | Value | Why |
| --- | --- | --- |
| `model.provider` | `custom` | Any OpenAI-compatible server |
| `model.base_url` | `http://10.0.2.2:8080/v1` | The PC's router, as the VM sees the host's loopback |
| `model.default` | `qwen4` | One pinned model: Qwen4 35B A3B, the router's best agent model (PLAN.md, *Model and router*) |
| `model.default_headers` | `{Host: localhost:8080}` | Passes llama.cpp's localhost Host check (see PLAN.md, *Model and router*) |
| `model.api_key` | `local` | A placeholder: the router has no auth |
| `model.supports_vision` | `true` | Sends a Telegram photo to the model as an image. Without it Hermes passes on a short description written by a helper call (Telegram step 11) |
| `security.allow_lazy_installs` | `false` | Hermes fetches nothing by itself: no default catalog plugins and no optional Python packages. Set after the gateway has run on the new version ([Upgrading Hermes](#upgrading-hermes)). Set on 2026-12-10, and the bot still answered after the restart |
| `model.context_length` | `131072` | The router's context, stated rather than guessed |
| `skills.write_approval` | `true` | Skills Hermes writes wait in `~/.hermes/pending/skills/` until you approve them (`/skills pending`, `/skills approve`) |
| `auxiliary.background_review.enabled` | `false` | Stops the post-run review drafting skills and memory notes on its own |
| `platform_toolsets.telegram` | `[web, todo, session_search, memory, cronjob, aa_records]` | Telegram chats can search the web, plan, search past chats, keep notes, schedule tasks (guarded by `aa_guard`), and read and change the betting, holdings and positions records through code. They cannot open files or run commands. `clarify` is left out on purpose: its pop-up question arrives without the text the bot wrote before it, so the bot asks in a normal message instead |
| `HERMES_WRITE_SAFE_ROOT` (in `~/.hermes/.env`) | `/home/hermes/records` | A second lock. Telegram has no file tools, and if they are ever given back they may write only under the records folders. Reads would not be confined, except that Hermes refuses `.env` and `auth.json` |
| `ODDS_API_KEY` (in `~/.hermes/.env`) | your key, required by the odds collector | Sent only to The Odds API, as the `apiKey` parameter it requires. Removed from every log line, cache file name and error |
| `AA_CONTACT` (in `~/.hermes/.env`) | your address, required by the odds collector | The contact in the collector's User-Agent |
| `AA_CACHE_DIR`, `ODDS_CACHE_TTL`, `ODDS_FRESH_MIN_AGE`, `ODDS_QUOTA_FLOOR` (optional, in `~/.hermes/.env`) | `~/.cache/auto-agent`, `21600`, `600`, `25` | Where answers and the last known quota are kept (under `odds/`), how many seconds an answer is reused, how old a cached answer must be before `--fresh` refetches it, and the credits below which paid calls stop. Cached answers and the sports list still work below the floor |
| `platform_toolsets.cron` | `[web]` | Every cron job can only search and read the web. Unset, cron jobs get Hermes's default tools, terminal included |

Leave the managed local runtime (`local_runtime`) off: the model lives on
the PC. A new skill is instructions Hermes reuses without asking, so read
its `SKILL.md` before trusting it.

### Router and models

- Model: `model.default`. Pin one, so Hermes never makes the router swap
  models.
- Context: `model.context_length` must match what the router serves. Read it
  on the PC with `curl -s http://127.0.0.1:8080/v1/models` (`--ctx-size` in
  each model's `args`). Hermes compacts the conversation at 50%
  of it, so a smaller value compacts sooner.

## Repo layout

| Path | What it is |
| --- | --- |
| `hermes-plugin/aa_guard/`, `hermes-plugin/test_aa_guard.py` | The plugin (cron guard and offline reply) and its tests. `python3 hermes-plugin/test_aa_guard.py` must end `passed=46 failed=0` |
| `hermes-plugin/aa_research/`, `hermes-plugin/test_aa_research.py` | The plugin that writes the code-written parts of a reply (the Sources list, the mark beside a cited link whose page was not opened or that no web tool returned, and the text of `bets_summary`, `bet_add`, `bet_settle`, `holding_set`, `holdings_show`, `position_add`, `position_close` or `positions_show` in place of the model's reply), and its tests. `python3 hermes-plugin/test_aa_research.py` must end `passed=142 failed=0` |
| `hermes-plugin/aa_research/odds_collect.py`, `hermes-plugin/test_odds_collect.py`, `hermes-plugin/fixtures/odds/` | The Odds API collector (ported from Friends-Hermes), its tests and the API guide's sample responses. `python3 hermes-plugin/test_odds_collect.py` must end `passed=40 failed=0` |
| `hermes-plugin/aa_records/`, `hermes-plugin/test_aa_records.py` | The plugin whose `bets_summary` tool works out betting totals by code whose `bet_add` tool records one checked bet, whose `bet_settle` tool settles one, whose `holding_set` tool records one holding, whose `holdings_show` tool lists them, whose `position_add` tool records one opened position, whose `position_close` tool closes one and works out its profit, whose `positions_show` tool lists them with closed profit per account, and whose `/bets`, `/open`, `/holdings` and `/positions` commands show the same text with no model, and its tests. `python3 hermes-plugin/test_aa_records.py` must end `passed=242 failed=0` |
| `hermes-config/SOUL.md` | The standing rules for every answer, appended to `~/.hermes/SOUL.md` in the VM (Telegram step 6) |
| `PLAN.md`, `AGENTS.md` | The why, how it ended, and the rules for coding agents |
