# 📬 Zulip Plugin for Hermes

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://python.org)
[![Tests](https://github.com/niyazmft/zulip-hermes-integration/actions/workflows/ci.yml/badge.svg?branch=main&label=tests)](https://github.com/niyazmft/zulip-hermes-integration/actions/workflows/ci.yml)
[![Hermes](https://img.shields.io/badge/Hermes-%3E%3D0.18.2-green)](https://hermes-agent.nousresearch.com)
[![Latest Release](https://img.shields.io/github/v/release/niyazmft/zulip-hermes-integration?label=release)](https://github.com/niyazmft/zulip-hermes-integration/releases/latest)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Hermes is an open-source AI assistant that runs on a computer you control. This plugin gives
it a home in Zulip: your team can message it in a stream or a DM, and it answers where the
conversation already is.**

You can run Hermes on a laptop, a home server or a cloud machine, and point it at Zulip Cloud or
your own Zulip server. This is not an integration you add from Zulip's settings — you run it, and
you own it.

## Contents

**Getting started**

- [What this is](#what-this-is)
- [What it can and can't do](#what-it-can-and-cant-do)
- [How it fits together](#how-it-fits-together)
- [Before you start](#before-you-start)
- [Set it up](#set-it-up)
- [If it doesn't answer](#if-it-doesnt-answer)
- [What you can ask it to do](#what-you-can-ask-it-to-do)
- [Words you'll see](#words-youll-see)

**Reference** — you don't need any of this to get started

- [Manual install](#manual-install-without-the-prompts) · [Updating](#updating) ·
  [Features](#features) · [Configuration](#configuration) · [Slash Commands](#slash-commands)
- [Configuration Reference](#configuration-reference) · [Troubleshooting](#troubleshooting) ·
  [Contributing](#contributing) · [Documentation](#documentation)

## What this is

When setup is finished you have, in any stream the bot is subscribed to and in DMs:

- **A helper you can talk to, not a search box.** Mention it in a topic and it answers in the
  same topic, remembering the thread. It can read files, run commands and work on repositories —
  and it asks before doing anything consequential.
- **Visible progress.** 👀 while it works, ✅ when done, and optionally a status message in the
  topic that updates as steps finish.
- **Limits you choose.** Who may DM it, who may trigger it in a stream, rate limits, and a log of
  what it refused and why.

## What it can and can't do

- It runs on the computer where you install it. Nothing runs on Zulip's servers.
- It can read files there and run commands you ask for, and it asks for approval before
  potentially destructive actions.
- It talks only to your Zulip server and to the AI model provider Hermes is configured with.
- It sees only the streams it is subscribed to, and it acts as a bot account with its own API
  key — never your Zulip password.

## How it fits together

![Where the bot runs: your team, your Zulip server, your computer running Hermes, and the AI model provider](docs/assets/how-it-runs.svg)

People talk in Zulip; Hermes answers from your computer, and asks the AI model you configured
when it needs one. Nothing has to run on Zulip's servers.

## Before you start

- **A computer you control.** macOS or Linux. On Windows, use WSL (Windows Subsystem for Linux)
  and follow Hermes's notes for it.
- **Hermes installed** — version `>= 0.18.2`. Check with `hermes --version`; you should see a
  version line. If you don't, [install Hermes first](https://hermes-agent.nousresearch.com) and
  come back to this page.
- **A Zulip account where you can add a bot.** [Create a free Zulip Cloud
  organization](https://zulip.com/new), or use your team's Zulip. Then, in Zulip:
  **Settings → Bots → Add a new bot → Generic bot**. Copy the bot's **email address** and
  **API key** — you will paste them in a minute. If you don't see "Bots", ask your Zulip
  administrator to give you permission.

## Set it up

Five short steps. Each one says what you should see when it worked.

### 1. Install the plugin

```bash
mkdir -p ~/.hermes/plugins
git clone https://github.com/niyazmft/zulip-hermes-integration.git ~/.hermes/plugins/zulip
hermes plugins enable zulip
```

You should see `Plugin zulip/zulip enabled.` If Hermes asks about installing a Python
dependency, answer **yes**.

> ⚠️ Keep the whole folder. The plugin is many small files that work together, so copying only
> `adapter.py` will not load.

### 2. Connect it to your Zulip

```bash
hermes gateway setup
```

Choose **Zulip** if it asks which platform to set up, then paste, in order:

1. your Zulip site URL, like `https://your-org.zulipchat.com`;
2. the bot's email address;
3. the bot's API key (it is not shown as you type).

When it asks **"Use the recommended setup?"**, answer **yes**. That turns on the sensible
defaults — answering @mentions, showing progress, and keeping DMs for you.

### 3. Tell Hermes to run the Zulip platform

```bash
hermes config set gateway.platforms.zulip.enabled true
```

Newer Hermes stores this at `platforms.zulip.enabled` and says so; either form works.

### 4. Start the gateway

```bash
hermes gateway
```

Leave this window open. You should see `✓ zulip connected`.

### 5. Say hello

- **Private message:** search the bot's name in Zulip and send `hello`.
- **Stream:** first open **Stream settings → Subscribers** and add the bot, then type `@`, pick
  the bot from the list and write `hello`.

A reply means it works. The 👀 and ✅ you see are its status reactions.

> A bot only sees streams it is subscribed to. If you add it to a stream but never subscribe it,
> it will never see those messages.

## If it doesn't answer

Three checks cover almost every case:

1. **Is the gateway still running?** The terminal should still show Hermes. If it stopped, run
   `hermes gateway` again.
2. **Is the bot subscribed to the stream?** Open **Stream settings → Subscribers** and add it.
3. **Did you mention it?** In a stream, type `@` and pick the bot. A DM needs no mention.

Still stuck? The [troubleshooting table](#troubleshooting) below lists the technical causes, and
[SUPPORT.md](SUPPORT.md) says where to ask.

## What you can ask it to do

- "Summarise what happened in this topic while I was away."
- "Turn these notes into a checklist for Friday."
- "Find the open issues in my repository and send me a CSV."
- "Draft a reply to this message, but don't post it."
- "Explain this file and tell me what looks wrong."

In a private message you can just keep typing. In a stream, mention the bot again for each new
request unless an administrator has turned on follow-ups for that topic.

## Words you'll see

| Word | What it means |
|------|---------------|
| **bot** | The Zulip account the assistant speaks through. You create it once and give it a name. |
| **stream** / **topic** | Zulip's room and thread. The bot answers in the topic where you asked. |
| **DM** | A direct, private message between you and the bot. |
| **gateway** | The background program that keeps Hermes connected to chat apps, including Zulip. |
| **API key** | A long password that lets Hermes act as the bot. It is not your account password. |
| **settings file** | `~/.hermes/.env`, where Hermes stores the three Zulip values. |

## For operators and developers

Everything below is the detailed reference. You do not need any of it to get started, and none
of it changes what the bot does by default.

### Manual install, without the prompts

If you would rather edit files than answer questions:

```bash
# Only if Hermes reports the Zulip SDK is missing:
pip install "zulip>=0.9.0"

mkdir -p ~/.hermes/plugins
rm -rf ~/.hermes/plugins/zulip
git clone https://github.com/niyazmft/zulip-hermes-integration.git ~/.hermes/plugins/zulip
hermes plugins enable zulip
```

Then put three values in `~/.hermes/.env`:

```bash
ZULIP_API_KEY=your-bot-api-key
ZULIP_EMAIL=your-bot@your-org.zulipchat.com
ZULIP_SITE=https://your-org.zulipchat.com
```

The repository ships [`.env.example`](.env.example) — a commented template with every setting
and its default. Start from that instead of a blank file, and **uncomment
`ZULIP_PROFILE=recommended`** there: it is the recommended posture, and leaving it commented
gets you the plain legacy defaults.

Enable the platform, either with the command or by editing `~/.hermes/config.yaml`:

```bash
hermes config set gateway.platforms.zulip.enabled true
```

```yaml
gateway:
  platforms:
    zulip:
      enabled: true
```

Then start the gateway with `hermes gateway`.

> ⚠️ Install the whole repository, not individual files — the plugin is dozens of modules
> that import from each other, so copying only `adapter.py` fails to load. The module map is
> in [CONTRIBUTING.md § Project Layout](CONTRIBUTING.md#project-layout).

### Container / system-wide install

To install for every user on the host instead:

```bash
HERMES_PATH=$(python3 -c "import hermes_cli; print(hermes_cli.__path__[0])")
rm -rf "$HERMES_PATH/../plugins/platforms/zulip"
git clone https://github.com/niyazmft/zulip-hermes-integration.git \
  "$HERMES_PATH/../plugins/platforms/zulip"
```

### Updating

```bash
bash ~/.hermes/plugins/zulip/update.sh     # pulls latest, verifies checksums, restarts
```

On a remote host, wrap it: `ssh user@device "bash ~/.hermes/plugins/zulip/update.sh"`.
Or by hand:

```bash
cd ~/.hermes/plugins/zulip && git pull origin main && hermes gateway restart
```

### What the recommended setup turns on

The plugin reads dozens of knobs, but a fresh install needs none of them. Answering **yes** to
*"Use the recommended setup?"* writes one line to `.env` — `ZULIP_PROFILE=recommended` — and
asks nothing else. `.env` stays at three credentials plus that one line. That marker turns on a
complete shared-room teammate: mention-gated streams, DMs for the bot's Zulip owner only, the
activity trace, on-demand history, observation, per-session queueing, per-topic sessions and
owner-only reaction triggers. Sticky engagement and actionable refs stay off. Any `ZULIP_*`
value you set later still wins over it.

To see what it decided — every value with its source, `env` / `profile` / `default` — or to
change it, use the commands under
[Inspecting and changing settings](#inspecting-and-changing-settings).

The [Configuration Reference](#configuration-reference) below covers the six decisions that
matter and where the rest of the surface lives.

**Unset `ZULIP_PROFILE` and none of this applies.** An install without the marker
behaves exactly as it did before the flag existed — that is a tested contract, not
a hope. The full spec is in
[docs/RECOMMENDED-PROFILE.md](docs/RECOMMENDED-PROFILE.md).

### Inspecting and changing settings

With `ZULIP_PROFILE=recommended` you should rarely need to set anything, but
`zulip config` answers "what did it decide for me?" by printing the knobs that matter
with the **source** of each value — `env` (you set it), `profile` (supplied by the
preset) or `default` (the built-in). The profile itself is the first row, which is
the point: it is the one setting that decides all the others.

```bash
bash ~/.hermes/plugins/zulip/config.sh             # the settings that matter
bash ~/.hermes/plugins/zulip/config.sh --advanced  # every knob the plugin reads
bash ~/.hermes/plugins/zulip/config.sh --wizard    # change them, interactively
```

`config.sh` needs the same Python that runs the gateway, because importing the
plugin imports the Hermes host. It finds that automatically from the `hermes`
launcher; set `ZULIP_PYTHON=/path/to/that/python` if it cannot.

The wizard writes **only deviations** to `.env`: answering with the value the
profile (or the built-in default) already supplies removes the entry instead of
restating it, so the file stays a short list of where this install differs
rather than a copy of the profile.

The wizard asks the profile **first**, before any other question, because it is
the baseline those answers are measured against. Answer `recommended` to switch
an existing install on, or `off` to return it to the legacy defaults (which
removes the marker). The rest of the run is then measured against what you
chose, and entries the new posture supplies verbatim are pruned, so `.env` stays
a list of real deviations either way.

You can still make the switch with one explicit edit:

```bash
# ~/.hermes/.env
ZULIP_PROFILE=recommended
```

DM the bot, or @-mention it in a stream it is subscribed to.

### Verification from the logs

Send one message and confirm the bot answers:

```
# In a DM
hello

# In a stream (the bot must be subscribed to it)
@**hermes-bot** hello
```

A reply means the plugin loaded, authenticated and connected. If nothing arrives:

```bash
grep -i zulip ~/.hermes/logs/gateway.log | tail -20
```

You should see `zulip probe ok`, `zulip bot authenticated` and
`zulip connection established`. If you see `zulip drop` instead, the message was
filtered — see [Troubleshooting](#troubleshooting).

## Features

**Core** — work as soon as credentials are set:

| Feature | What it does | Use it when |
|---------|--------------|-------------|
| **Streams & Topics** | talk to the bot in public streams; replies stay threaded to the topic they came from | the work should be visible to the team |
| **DMs** | private messages, with per-user session isolation and policy controls | it's between you and the bot |
| **Slash Commands** | `/streams`, `/user`, `/pin`, `/unpin` are handled by the plugin; `/model`, `/reasoning`, `/fast`, `/pick-model` open a button picker; the rest passes through to Hermes | you want a quick answer without spending a model call |
| **Status Reactions** | 👀 while working → ✅ when done (⚠️ on error) | you want to know the turn is alive without reading it |
| **Typing Indicator** | Zulip shows the bot as typing while it works | you want to see it is alive without reading a reply |
| **File Attachments** | inbound uploads are downloaded, cached where the host caches media, and attached to the turn — an image is handed to the model for vision, any other file's path is named to the agent; outbound files are sent as uploads | you're handing the bot a file, or want one back |
| **Persistent Event Queue** | resumes from where it left off across restarts | you restart the gateway |
| **Durable Deduplication** | an on-disk store stops a replayed event being processed twice | a restart or reconnect might replay a message |
| **Bot Workspace** | sandboxed file storage under `{data_dir}/workspace/`, path traversal and symlinks refused | the bot generates a report you want back |
| **SSRF Protection** | rejects internal IPs, localhost and cloud-metadata endpoints | a user can hand the bot a URL |
| **Secret Guard** | blocks an outbound message containing a host credential value | you don't want a token pasted into a room |

**Opt-in** — each is one flag away, and documented in its own section:

| Feature | What it does | Turn it on when |
|---------|--------------|-----------------|
| [**Progressive Activity Trace**](docs/FEATURES.md#progressive-activity-trace) | one status message per run, edited in place as work proceeds | long runs look like silence |
| [**History-aware Context**](docs/FEATURES.md#history-aware-context) | quotes real earlier messages from this topic into the prompt | people ask "didn't we hit this before?" |
| [**In-Channel Action Triggers**](docs/FEATURES.md#in-channel-action-triggers) | a 👍 on the bot's own message dispatches an instruction as a turn | you'd rather react than type "go ahead" |
| [**Sticky Engagement**](docs/FEATURES.md#sticky-engagement) | follow-ups continue without re-mentioning the bot | a conversation takes more than one message |
| [**Per-Session Queue**](docs/FEATURES.md#per-session-queue) | a message arriving mid-run waits instead of steering the running turn | several people share one topic |
| [**Stream Watching**](docs/FEATURES.md#stream-watching) | watch a busy stream, or silently remember what it says | the bot should know the room without answering it |
| [**Actionable Refs**](docs/FEATURES.md#actionable-refs) | GitHub links the agent writes are validated before rendering | you want to trust the links in a reply |

**Admin & security**:

| Feature | What it does | Use it when |
|---------|--------------|-------------|
| **DM Policies** | `open`, `allowlist`, `pairing` or `disabled` | you need to control who can reach the bot privately |
| **Group Policy** | who may trigger the bot in streams (`open`, `allowlist`, `disabled`) | a stream is busier than the bot should answer |
| **Rate Limiting** | per-sender sliding window (default 60 msg/min) | one noisy sender could otherwise flood it |
| **Audit Logging** | JSON-line log recording policy blocks, reaction-trigger outcomes, upload refusals and queue transitions | you need to prove what happened, after the fact |
| **Health Probe** | pre-flight server check with SSRF protection and `health_status` logging | you're diagnosing a connection problem |

## Feature Details

The deep dives — activity trace, history context, reaction triggers, exec approvals,
sticky engagement, the per-session queue, multi-bot coordination, stream watching and
actionable refs — live in [docs/FEATURES.md](docs/FEATURES.md). The tables above are the
summary; this page stays the install-and-configure guide.

## Configuration

Credentials are set in [Set it up](#set-it-up). This section covers how the bot decides
**when** to answer; the full surface is in [`.env.example`](.env.example) and
[the Configuration Reference](#configuration-reference).

### Stream trigger modes

`ZULIP_CHATMODE` decides **when** the bot answers in a stream:

| Mode | The bot answers when… | Example |
|------|----------------------|-------------------|
| `onmessage` *(default)* | every message in a monitored stream | everyone in `#general` is talking to the bot |
| `oncall` | it is @-mentioned | `@**hermes-bot** what changed today?` |
| `onchar` | a prefix is typed (`ZULIP_ONCHAR_PREFIXES`, default `!,>`) | `> summarise this thread` |

`ZULIP_REQUIRE_MENTION=true` (default) additionally requires a mention in `onmessage` mode,
which makes `onmessage` behave like `oncall`. If you want a quiet stream, prefer `oncall`
and leave this alone.

A mention is detected from Zulip's own `mentioned` flag first; text matching is a fallback
that recognises `@Soju`, `@**Soju**`, `@_**Soju**`, `@**Soju|12**` and a hand-typed
`@soju-bot`, for both the display name and the email local-part.

**A native slash command is never mention-gated.** `/help`, `/model`, `/stop`, `/approve`,
`/deny` and the plugin's own commands reach the gateway in any mode, including `oncall` in a
quiet topic with no engagement. The trigger gate is about conversation, and a command is not
conversation; the sender rate limit, the stream filter, group policy and stream policy still
apply to it, and an admin-only command is still the gateway's decision.

## Slash Commands

Messages starting with `/` are intercepted before they reach the agent. Plugin commands
never invoke the model themselves — they answer directly, or delegate to the agent when the
request needs judgement:

| Command | What it does | Use it when | Example |
|---------|--------------|-------------|---------|
| `/streams` | lists the streams the bot can see (or asks the AI to manage them) | you've forgotten what the bot is watching | `/streams` → a list of names |
| `/user` | looks up a Zulip user (or asks the AI) | you need someone's id or email | `/user niyaz@org.zulipchat.com` → name, id, status |
| `/pin` | stars the message you are replying to (or asks the AI) | a decision should stay easy to find | reply with `/pin` → ⭐ added |
| `/unpin` | un-stars it (or asks the AI) | the topic has moved on | `/unpin` → ⭐ removed |
| `/unlisten`, `/stop-listening` | ends a [sticky engagement](docs/FEATURES.md#sticky-engagement) early | the bot is still answering and shouldn't be | `/unlisten` → "Stopped listening in this topic" |
| `/pick-model` | renders the interactive model picker (providers → models, paginated buttons) | you want to switch models without typing an id | `/pick-model` → a provider list; `/pick-model openrouter` → straight to its models |

Bare `/model` renders the same picker through the gateway's own hook. Both forms are
**initiator-only**, single-use, and expire after ten minutes; each page turn replaces the
previous form rather than stacking a second one. Clients that do not render Zulip `zform`
widgets get the gateway's text listing (`/model`) or an actionable text list (`/pick-model`).
Switching itself is always the gateway's path — the plugin never sets a model.

`/reasoning` and `/fast` render the same way when called with no argument: a flat row of
one-tap buttons with `✓` on the current value. They share the picker's token scheme,
authorization and expiry, and when the widget cannot be sent the gateway's own text status
card stands — that hook has no custom fallback by design.

The adapter methods behind these commands — `list_streams()`, `get_user_info()`,
`fetch_messages()`, `star_message()`, `delete_message()` — run with the **bot's** Zulip
permissions, and the plugin does not know which human asked. In a multi-user realm, restrict
who may trigger the bot (`ZULIP_GROUP_POLICY=allowlist` + `ZULIP_GROUP_ALLOW_FROM`) and the
agent's tool surface; those are the real boundary. See `SECURITY.md` for the confused-deputy
non-guarantee.

Add your own:

```python
from zulip.commands import register_command

@register_command("ping")
def _cmd_ping(args, chat_id, sender_email, sender_name):
    return "🏓 Pong!"          # user types /ping, sees 🏓 Pong!
```

> ⚠️ Do not register a name the gateway already owns, or the gateway command will never run.

## Sending Files

> The agent saves `report.csv` to its workspace and sends it; the topic
> gets a clickable download link.

```python
from zulip.workspace import BotWorkspace

ws = BotWorkspace()
path = ws.save_text("report.csv", "id,value\n1,42\n")

await adapter.send(
    chat_id="dm:42",
    content="Here is your report:",
    media_files=[path]
)
```

Available methods: `save_text()`, `save_bytes()`, `save_json()`, `read_text()`,
`list_files()`, `clear()`. Temp files auto-delete after upload; path traversal and symlinks
are rejected.

## Configuration Reference

Six decisions change what the bot *is*. Everything else has a defensible default, and a
fresh install needs none of it.

| Decision | Variable | Values |
|----------|----------|--------|
| Who may DM the bot | `ZULIP_DM_POLICY` | `open` *(default)* / `allowlist` / `pairing` / `disabled` |
| Who may trigger it in streams | `ZULIP_GROUP_POLICY` (+ `ZULIP_GROUP_ALLOW_FROM`) | `open` *(default)* / `allowlist` / `disabled` |
| When it answers in a stream | `ZULIP_CHATMODE` | `onmessage` *(default)* / `oncall` / `onchar` |
| Who owns it | `ZULIP_OWNER_EMAIL` | found automatically under `ZULIP_PROFILE=recommended` |
| What the model is told | `ZULIP_PROMPT_PRESET` | `off` *(default)* / `full` / `lean` — [what each adds](docs/PROMPT-PRESETS.md) |
| Every default at once | `ZULIP_PROFILE` | `recommended` — see [the spec](docs/RECOMMENDED-PROFILE.md) |

**The rest of the surface lives in two places, and neither is this file:**

- **[`.env.example`](.env.example)** — the annotated reference: every knob the plugin reads,
  grouped, with its default and what it does. Copy it over `~/.hermes/.env` and uncomment.
- **`bash ~/.hermes/plugins/zulip/config.sh --advanced`** — every knob *this* installed
  version reads, with the value in force and the layer that supplied it (`env` / `profile` /
  `default`). That is the authoritative answer for a running install, because it reads the
  same manifest the setup prompt does.

Each feature section above also names its own knobs, which is why they are not repeated here.

**Pairing mode:** a new user DMs the bot → the bot replies with a code that lasts 24 hours
and works once → an admin approves it → they can DM immediately.

```bash
python3 -m zulip.pairing list                              # who is waiting
python3 -m zulip.pairing approve PAIR-ABC123               # approve by code
python3 -m zulip.pairing approve them@org.zulipchat.com    # or by email
python3 -m zulip.pairing revoke them@org.zulipchat.com     # take access away
```

Pending requests are stored next to the allowlist, and the running gateway notices a change
on the next DM it handles — there is nothing to restart. `allowlist` mode is the simpler
choice when you do not want a code at all: it just reads `ZULIP_ALLOWED_USERS`.

## Troubleshooting

| Problem | Cause | Fix |
|---------|-------|-----|
| `zulip package not installed` | SDK missing from Hermes's env | `pip install "zulip>=0.9.0"` in that same environment |
| `No adapter available for zulip` | plugin failed to import | check the log for a syntax/import error; confirm the whole repo was installed |
| Bot silent in a stream | not subscribed, or trigger mode requires a mention | subscribe the bot in Stream settings; check `ZULIP_CHATMODE` |
| Bot replies to everything | `ZULIP_CHATMODE=onmessage` with `ZULIP_REQUIRE_MENTION=false` | switch to `oncall`, or set `ZULIP_REQUIRE_MENTION=true` |
| `Invalid or unsafe ZULIP_SITE` | `http://`, localhost or an IP | use an `https://` host, or opt in with `ZULIP_ALLOW_INSECURE_HTTP` |
| Reaction trigger does nothing | bot not subscribed to that stream | Zulip delivers `reaction` events only to subscribers — subscribe and retry |
| Sticky follow-ups ignored | window lapsed, or an invalid mode fell back to `off` | re-mention the bot; check the log for a rejected `ZULIP_ENGAGEMENT_MODE` |
| Messages held mid-run | `ZULIP_SESSION_QUEUE=1` working as intended | wait for the hourglass to clear; check `session_queue_dequeue` in the audit log |
| `ZULIP_OBSERVE_GROUP` seems dead | `ZULIP_SOFT_GATE` is also on | they are mutually exclusive — see [Stream Watching](docs/FEATURES.md#stream-watching) |
| No activity trace | `ZULIP_ACTIVITY_TRACE` unset | tracing is opt-in; set it to `1` |
| Background results never arrive | host defect on gateway ≤ v0.22.5, or an unrelated route mismatch | check the log for `admission_conflict`; see [background results never arrive](#background-results-never-arrive) |
| Setup wizard shows instructions only | `setup_fn=interactive_setup` not passed to `register()` | reinstall the plugin from source |

### Background results never arrive

A `/review`, a `delegate_task(background=true)` or any background process with `notify=true`
finishes, but nothing is posted to the topic and the log repeats this once a minute for as long
as the gateway lives:

```
WARNING gateway.run: Watch notification not admitted for zulip chat=<stream>: admission_conflict
```

The cause is on the host, not in this plugin. A gateway at or below **v0.22.5** admits a
background completion only when the source rebuilt from the session store's `origin` equals the
route's last committed envelope — `gateway/session_automation.py::_route_identity` compares the
whole dict, display labels included — and `origin` is written once, when the session is created.
A label that changes afterwards never reaches the stored origin, so the comparison can never
succeed again ([NousResearch/hermes-agent#142402](https://github.com/NousResearch/hermes-agent/issues/142402)).

This plugin keeps those labels in step — `zulip/routing.py::refresh_origin_labels` relabels each
live conversation at startup and each inbound message before the envelope is committed, without
ever writing a routing field (`ZULIP_ORIGIN_LABEL_REFRESH=0` disables it). Two cases remain open
on those hosts: a topic or stream renamed with **no** message in between, and a second speaker in
a shared topic. Both close when the host stops treating display labels as route identity.

**The result is not lost.** It stays in the host's durable ledger (`state.db`, table
`async_delegations`), and can be recovered by hand:

```bash
HOST_DB="${HERMES_DATA_DIR:-$HOME/.hermes}/state.db"

# 1. Find the rows that completed but were never delivered.
sqlite3 "$HOST_DB" "SELECT delegation_id, state, delivery_state, delivery_attempts,
                           datetime(completed_at,'unixepoch')
                      FROM async_delegations
                     WHERE state != 'running' AND delivery_state = 'pending'
                     ORDER BY completed_at;"

# 2. Read the result.
sqlite3 "$HOST_DB" "SELECT result_json FROM async_delegations WHERE delegation_id = '<id>';"
```

Post that text in the topic it belongs to (the row's `event_json` names the chat and thread),
then mark the row delivered so a restart replay cannot duplicate it:

```bash
sqlite3 "$HOST_DB" "UPDATE async_delegations
                       SET delivery_state = 'delivered', updated_at = strftime('%s','now')
                     WHERE delegation_id = '<id>';
```

Stop the gateway before writing, or the replay may post a second copy between the read and the
update. Rows older than the host's replay cap are already dropped by the host on startup, and a
`dropped` row still keeps its `result_json`, so the read above works either way.

More detail, including the gateway-compatibility matrix, lives in [AGENTS.md](AGENTS.md).

## Contributing

```bash
git clone https://github.com/YOU/zulip-hermes-integration.git
cd zulip-hermes-integration
bash scripts/setup-hooks.sh          # install the pre-push hook

# ... make changes ...

python3 -m pytest tests/             # the full unit suite
bash .githooks/pre-push              # checksums + syntax + manifest + tests
```

See **[CONTRIBUTING.md](CONTRIBUTING.md)** for development setup, the checks CI runs and the
repo-specific rules (the updater manifest, `plugin.yaml` declarations, `checksums.txt`).

Then open a PR. `main` is protected: PR required, linear history, squash merge, and the
`zulip-bridge` GitHub Actions job must pass — the **Tests** badge at the top of this file is
that workflow's live status. No test *count* is written down here: a copied number is wrong the
moment the next test lands, and a published one needs a branch and a write-permission job to
stay true.

## Documentation

- **[AGENTS.md](AGENTS.md)** — the runtime guide the agent itself reads: addressing rules, metadata, injected context labels, troubleshooting
- **[CONTRIBUTING.md](CONTRIBUTING.md)** — development setup, what CI runs, the module map and repo-specific rules
- **[SECURITY.md](SECURITY.md)** — threat model, credential handling, explicit non-guarantees
- **[`.env.example`](.env.example)** — the annotated reference for every setting
- **[docs/FEATURES.md](docs/FEATURES.md)** — the operator detail for the opt-in features summarized above
- **[docs/RECOMMENDED-PROFILE.md](docs/RECOMMENDED-PROFILE.md)** — what `ZULIP_PROFILE=recommended` turns on, and the precedence rule
- **[docs/PROMPT-PRESETS.md](docs/PROMPT-PRESETS.md)** — what the prompt adds to a turn, and the part no preset can remove
- **[docs/DEVICE-MATRIX.md](docs/DEVICE-MATRIX.md)** — the two test devices, the four host/plugin cells they cover, and how to verify one
- **[docs/STABLE-TOPIC-SESSIONS.md](docs/STABLE-TOPIC-SESSIONS.md)** — why a topic keeps its session across a rename
- **[docs/PARITY.md](docs/PARITY.md)** — how this adapter's behaviour stays level with the OpenClaw sibling, and the matrix behind it
- **[SUPPORT.md](SUPPORT.md)** — where to ask for help
- **[docs/RELEASING.md](docs/RELEASING.md)** — release procedure
- **[CHANGELOG.md](CHANGELOG.md)** — release history
- **[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)** — the community standard

## Related

**Part of a single Zulip adapter family for open-source AI agents.** This repo is the
**Hermes (Nous Research)** adapter (Python); its sibling,
[`openclaw-zulip-bridge`](https://github.com/niyazmft/openclaw-zulip-bridge), does the same
thing for the **OpenClaw** agent (TypeScript). Same thesis, two runtimes: bring a self-hosted
AI agent into threaded, topic-first Zulip chat as a full teammate — sovereign, no chat-vendor
lock-in. The pattern Slack and Block's Buzz are racing to productize, delivered **open source**
and **self-hosted**.

- [Hermes plugin docs](https://hermes-agent.nousresearch.com/docs/developer-guide/adding-platform-adapters)
- [Zulip API documentation](https://zulip.com/api/)

## License

MIT License — see [LICENSE](LICENSE).
