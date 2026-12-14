# Feature Details

The README is the install-and-configure guide. This page keeps the operator
details for the opt-in features, so the landing page stays short.
[Back to the README](../README.md).

- [Progressive Activity Trace](#progressive-activity-trace)
- [History-aware Context](#history-aware-context)
- [In-Channel Action Triggers](#in-channel-action-triggers)
- [Exec Approvals](#exec-approvals)
- [Sticky Engagement](#sticky-engagement)
- [Per-Session Queue](#per-session-queue)
- [Coordinate Multiple Bots in a Topic](#coordinate-multiple-bots-in-a-topic)
- [Stream Watching](#stream-watching)
- [Actionable Refs](#actionable-refs)

## Progressive Activity Trace

> `/summarise every open PR` → the topic shows one message that updates as work proceeds,
> ending as `**Done**` with a note such as `replied in 18s`.

By default a topic only sees the final reply, so a run that takes a while is invisible.
With `ZULIP_ACTIVITY_TRACE=1`, the plugin keeps **one** bot-owned status message per run and
edits it in place:

```
**Working**

✓ terminal — 1234 ms
✓ read — 30 ms
… browser
```

Each finished tool call adds a line: `✓` succeeded, `✗` failed, `…` still running, with the
tool's duration as the detail. When the run ends the header becomes `**Done**`, `**Failed**`
or `**Cancelled**` and a closing note is appended:

```
**Done**

✓ terminal — 1234 ms
✓ read — 30 ms

replied in 18s
```
and is **never deleted**, so the topic keeps its audit trail. If the gateway restarts
mid-run (deploy, crash, OOM), the orphaned board is closed out at next start as
`⚪ **Cancelled** — run interrupted by a gateway restart`, so a stale "Working" cannot
outlive the process that posted it.

Steps come from two sources, and both may be on at once:

| Mode | Source | Notes |
|------|--------|-------|
| **A — automatic** | each finished tool call | Nothing to configure |
| **B — agent-authored** | the `zulip_progress` tool | For intent a tool call cannot reveal; offered only while the trace is on |

`ZULIP_TRACE_TOOL_MATCHER` picks which tools become checkpoints:

```bash
ZULIP_TRACE_TOOL_MATCHER=terminal          # only shell commands
ZULIP_TRACE_TOOL_MATCHER=terminal,read     # an allowlist
ZULIP_TRACE_TOOL_MATCHER='!browser'        # everything except one noisy tool
```

Names match exactly and case-insensitively; a `!` denial always wins.

**Coalescing keeps it a status board, not a metronome:** `ZULIP_TRACE_COALESCE_MS`
(default 400) folds bursts into one edit, `ZULIP_TRACE_MAX_RATE` (default 2/s) caps edits,
and an unchanged render spends no edit at all.

**Long runs:** Zulip refuses content edits after the realm's message-edit window
(600 s by default). The board is rotated onto a fresh message every
`ZULIP_TRACE_BOARD_TTL` seconds (default 420); the previous board is closed as
"continued". If an edit is refused anyway, the terminal state is posted as a new
message, so a run can never leave a silent `Working` board.

**Failure policy:** tracing is best-effort and never blocking — a failed post drops that
trace, a failed edit is logged (and, at the end of a run, the terminal state is posted as
a new message), and a dead trace can never turn a successful reply into a failed dispatch.
Trace writes are credential-redacted, because trace edits bypass the normal outbound secret
guard.

Off by default, because it adds outbound writes.

## History-aware Context

> Someone asks *"didn't we hit this 502 before?"* → the bot answers with
> the earlier messages quoted in its prompt, instead of guessing.

Zulip is the only durable record of a topic, but by default the agent sees just the current
message plus whatever survived in its own memory. With `ZULIP_HISTORY_MODE` enabled, a
**bounded** slice of the current topic is added to the prompt as evidence:

```
[Topic history - recent messages quoted for context]
[Dana] same 502 on the auth service, it was the connection pool limit
[Bot] raised max_connections to 50 in commit 4f2c1ab
[Niyaz] it's back after the config revert
```

| Mode | Behaviour | When to use |
|------|-----------|-------------|
| `off` *(default)* | never harvest | you don't want the extra round-trip |
| `on-demand` | only when the message looks like a "do we know this?" question | **recommended** — no cost on ordinary turns |
| `always` | every inbound stream message carries the block | dense troubleshooting topics |

**Bounded on every axis:** `ZULIP_HISTORY_MAX_MESSAGES` (8), `ZULIP_HISTORY_WINDOW_HOURS`
(72) and `ZULIP_HISTORY_MAX_CHARS` (4000) cap the block, and selection keeps the *newest*
lines — a topic with months of history can't blow up the context window.

**Visibility follows the bot, not the requester.** History is fetched with the bot's
credentials, so it can include messages the requester cannot see directly — pre-subscription
history under a realm's stream-history setting, or a guest's restricted view. The limits
above bound volume, not visibility. Operators can set `ZULIP_HISTORY_MODE=off` or restrict
who may trigger the bot with `ZULIP_GROUP_POLICY=allowlist` + `ZULIP_GROUP_ALLOW_FROM`;
`SECURITY.md` records this as an explicit non-guarantee.

**Best-effort:** a slow harvest is logged and dropped behind a 2s timeout, so it can never
fail or stall a reply. **Streams and topics only** — DMs keep their isolated per-user
sessions.

## In-Channel Action Triggers

> The bot proposes a fix and ends with "say the word"; you react 👍 to
> *its* message; the agent proceeds in that same topic, with its reply and trace landing there.

```bash
ZULIP_REACTION_TRIGGERS='{"+1": "Proceed with the proposed step.", "check": "Ship it and open the PR."}'
```

React 👍 on the bot's own message in a monitored stream and the mapped instruction is
dispatched as a normal turn for **that same stream/topic session**.

**A reaction is a trigger, not an authorisation bypass.** The synthetic turn carries the
reacting human as its sender, so `ZULIP_DM_POLICY` / `ZULIP_GROUP_POLICY`, the allowlists,
the command gate and the rate limit all still apply to *them*. A reaction from a sender group
policy blocks does nothing. Under `ZULIP_APPROVAL_AUTHORITY=owner` — including the recommended
profile — only the bot owner's reaction may fire a trigger at all; a coworker's is ignored and
audited, and if no owner can be resolved nobody may fire.

| Rule | Why |
|------|-----|
| Only the bot's **own** messages by default | a reaction is an approval of the agent's proposal, not a licence to act on someone else's message (`ZULIP_REACTION_TRIGGER_ANY_MESSAGE=true` overrides) |
| Only the **bot owner** under `owner` authority | the reaction confirms work on the owner's bot; a shared topic must not let a reader continue it. `anyone` (the default) keeps the historical behaviour |
| The bot must be **subscribed** to the stream | Zulip only delivers `reaction` events to subscribers, and `message` events arrive anyway — so an unsubscribed stream fails **silently** |
| Streams only, and only monitored ones | DMs have no reaction surface in this flow |
| Fires **once** per (message, emoji, user) | taps, toggles and replayed events hit the on-disk dedupe store, so a restart cannot re-trigger work |
| **Audited** | each dispatch writes a `reaction_trigger` audit event |

Emoji names are the **Zulip API names**, not glyphs: 👍 is `+1`, 👀 is `eyes`. A name that
doesn't match a Zulip emoji never fires. With no map set, the `reaction` event type is not
even requested from Zulip.

Deliberately **not** supported: launching arbitrary named workflows or scripts. The trigger
is an instruction to the agent already in this conversation, so its blast radius equals
someone typing that sentence.

## Exec Approvals

Hermes stops before a dangerous command and asks the room. On Hermes `>= 0.21.3` the
Zulip adapter renders that prompt natively — one message of context and one zform
message whose buttons are **Allow Once / Allow Session / Always Allow / Deny**; on older
gateways the prompt is plain text with `/approve` and `/deny` instructions, and either
way the click or the typed command reaches the gateway (a slash command is never
mention-gated).

**Nobody answering is a refusal, and the bot says so.** Once the gateway's
`approvals.timeout` elapses the command does *not* run — on every host this plugin
supports. `ZULIP_APPROVAL_ON_TIMEOUT` decides what the *install promises* about that
silence, and therefore what the bot states and records:

| Value | What happens when nobody answers |
|-------|----------------------------------|
| `allow` *(default)* | Today's behaviour exactly: the gateway's own outcome stands and the bot adds nothing to the topic. |
| `deny` | The refusal is stated in the prompt's topic and recorded — one line saying the request was refused, plus an audit entry naming `timeout` as the decider. **The recommended profile sets this.** On hosts `>= 0.21.4` the gateway posts its own timeout notice, so the bot stays quiet instead of repeating it. |

Whichever value is set, a person's `/deny` is confirmed in the topic by the gateway, and
the bot does not duplicate it. Every resolved approval also lands in the audit log with
its choice, its decider (the person who clicked, or `timeout` / `policy` / `cancelled` /
`undelivered`) and the request id the plugin minted for the prompt, so "who let this run,
and did anyone?" is a lookup rather than a guess. This key is a policy statement, not a
second decision path: the buttons remain the only way to approve, and no setting can make
silence run a command.

**Who may decide.** The prompt lands in a *topic*, so on a shared work Zulip "anyone who
can read it" is a privilege escalation through a side channel: a coworker approves your bot
running a command on your host, with your credentials, and the audit names the coworker as
the decider of your bot.

| `ZULIP_APPROVAL_AUTHORITY` | What happens when someone decides |
|-------|-----------------------------------|
| `anyone` *(default)* | Today's behaviour exactly: anyone who can see the prompt may answer it. |
| `owner` | Only the bot owner may decide — the identity Zulip reports as the bot's `bot_owner_id`, or `ZULIP_OWNER_EMAIL` when you name it explicitly. Anyone else's `/approve` or `/deny` is refused: it is stated in the topic, audited with their identity, and **not counted**, so the prompt stays open for you and the timeout default still applies. **The recommended profile sets this.** If no owner can be resolved, nobody can decide — including you — and the bot says so in the topic and in the startup log, naming `ZULIP_OWNER_EMAIL` as the fix. |

A refusal is a rule, not a second UI: there is no approver list to configure, because a
set of approvers would recreate the problem it is meant to close. The same authority gates
[reaction triggers](#in-channel-action-triggers): under `owner`, only the bot owner's
reaction may continue a proposal.

## Sticky Engagement

> `@**hermes-bot** fix the typo in the README` → then, **without
> mentioning it again**, `and update the changelog too` → the bot answers both. Five
> minutes of silence ends it (`/unlisten` ends it immediately).

Re-mentioning a bot in every message is friction. With `ZULIP_ENGAGEMENT_MODE=sticky_topic`,
a mention opens a window in that topic during which follow-ups are answered without a
mention:

```bash
ZULIP_ENGAGEMENT_MODE=sticky_topic   # off (default) | sticky_topic
ZULIP_ENGAGEMENT_SCOPE=user          # user (default, only whoever mentioned it) | topic (anyone)
ZULIP_ENGAGEMENT_TTL_MINUTES=45      # idle window; 45 is the default
```

| Setting | Values | Example |
|---------|--------|-------------------|
| `ZULIP_ENGAGEMENT_MODE` | `off` *(default)*, `sticky_topic` | `off` = mention every time; `sticky_topic` = mention once |
| `ZULIP_ENGAGEMENT_SCOPE` | `user` *(default)*, `topic` | `user`: only your follow-ups; `topic`: anyone in the topic |
| `ZULIP_ENGAGEMENT_TTL_MINUTES` | default `45` | `5` = the window closes after 5 idle minutes |
| `ZULIP_ENGAGEMENT_EXPIRY_NOTICE` | `true` *(default)* | `true` = the bot posts "no longer listening" when the window lapses |
| `ZULIP_ENGAGEMENT_EXPIRY_SCAN_SECONDS` | default `30` | how often expiry is checked |

End it early with `stop listening`, `/unlisten` or `/stop-listening` in the topic.

**Bot traffic never keeps a window open.** A message whose sender is a bot — our own
send echoed back, or any address following Zulip's `<name>-bot@…` convention — is neither
answered *because* the topic is engaged nor allowed to refresh the idle TTL. Otherwise two
bots in one topic would keep each other's window open forever, outliving the human who
started the conversation. This is a loop-prevention invariant rather than a setting: no key
turns it off, so it cannot be re-enabled by accident. A bot that @mentions the bot
explicitly is a separate, deliberate act — mention gating is unchanged, it just does not
open a window of its own.

An invalid value here is logged and falls back safely (`off` / `user`) rather than
half-enabling the feature.

## Per-Session Queue

> In a shared topic, you ask for a long change; your teammate asks for a
> different one while it runs. Without this, their message is pushed *into* your running
> turn and redirects your work. With `ZULIP_SESSION_QUEUE=1`, theirs waits its turn.

A Zulip topic is **one conversation** with **one session**, so the bot works one request at
a time there — and the gateway's default is to steer a mid-run message into the running
turn. That is unfriendly to a shared room.

```bash
ZULIP_SESSION_QUEUE=1     # off by default
ZULIP_QUEUE_CAP=20        # how many may wait before a new one dispatches immediately
```

- A message arriving while a run is active for that topic (or DM) **waits** instead of
  steering it. **Separate topics are separate sessions and still run in parallel.**
- The waiting message gets an hourglass reaction — Zulip has no "queued input" surface — and
  the reaction disappears the moment its turn starts.
- Past the cap a message is dispatched **immediately rather than dropped**.
- Every transition is **audit-logged** as `session_queue_enqueue` / `session_queue_dequeue`
  (and `session_queue_overflow` past the cap) with the
  message id and queue depth, which is the durable proof the queue engaged.

Use separate topics for genuinely parallel work; use DMs for private work.

## Coordinate Multiple Bots in a Topic

If two Hermes bots reply in the same topic, each can start before the other
has finished posting. To let each bot read the previous reply before starting
its own turn, set these on every participating bot:

```bash
ZULIP_TOPIC_SESSIONS=true
ZULIP_TOPIC_LOCK_DIR=/path/to/shared/topic-locks
```

Create a dedicated directory on a local filesystem that supports `flock`, and
give the participating processes access as the same OS user. Containers on
one host can mount the same directory. Use the same Zulip site URL for each
bot. Leave `ZULIP_TOPIC_LOCK_DIR` unset to keep the default behavior.

The lock covers a single realm, channel ID and case-insensitive topic name.
After acquiring it, the bot fetches recent topic history from Zulip, even if
`ZULIP_HISTORY_MODE=off`, and keeps the lock through reply delivery. The usual
history limits still apply. If history cannot be read, the bot skips the turn
and logs the failure. Other topics can proceed in parallel. If the bot exits,
the OS releases the lock. Leave the empty lock files in place while the bots
are running so they all continue to lock the same files.

The lock has no hold-time limit or stale-holder takeover. If a live turn
hangs, its topic's waiters stay queued until that turn finishes or the
holder exits. The adapter does not publish a topic or digest warning for
lock contention. Restart the stuck gateway if its turn cannot be stopped.

This coordinates inbound stream turns on one host, including minutes
generated as a reply to an in-topic mention. DMs, slash commands, sends to
another topic, and bots without the setting are outside its scope. A cron
delivery or other direct send does not acquire the lock and can post during
a locked turn. Waiters have no guaranteed order. Wait until the topic is
idle before renaming or moving it.

## Stream Watching

> You want the bot to know what `#general` has been discussing without it
> answering every line.

Two flags exist for this, and **they are alternatives — pick one**:

| Flag | What happens | Example |
|------|--------------|-------------------|
| `ZULIP_SOFT_GATE=1` | **every** monitored stream message is dispatched; a message the bot was not addressed in is prefixed with `[Not addressed to you - observed stream traffic; answer only if it plainly needs you]` in the turn context, so the agent decides whether to speak | the bot sees the whole conversation and usually stays quiet |
| `ZULIP_OBSERVE_GROUP=1` | non-addressed messages are **not** dispatched; they're buffered per topic (20 msgs / 4000 chars / 200 topics) and quoted into the prompt the next time the bot **is** addressed | `@**hermes-bot** what did I miss?` → it answers from the buffer |

> ⚠️ **Do not enable both.** `soft_gate` dispatches everything, so messages never reach the
> drop path where observation happens — `ZULIP_OBSERVE_GROUP` becomes a no-op while
> `soft_gate` wins silently. They are mutually exclusive by construction.

The observed buffer arrives in the prompt under a clear label so the agent can tell quoted
context from the live message:

```
[Observed topic history - not addressed to you]
- Dana: I'm seeing a 502 on the auth service again
- Niyaz: it's the connection pool, bump max_connections
```

## Actionable Refs

> The agent writes `see https://github.com/owner/repo/pull/128` → if that
> PR exists you get a clickable `owner/repo#128` link; if it 404s, the URL is left exactly as
> written.

"I opened a PR" is readable but not *actionable*. This plugin validates GitHub references the
agent writes and turns the confirmed ones into labelled links:

```
before:  Shipped in https://github.com/owner/repo/pull/128 — CI is green
after:   Shipped in [owner/repo#128](https://github.com/owner/repo/pull/128) — CI is green
```

An explicit marker is also accepted, and validated the same way:

```
[[zulip_ref: https://github.com/owner/repo/actions/runs/12345 | CI is green]]
```

| Ref shape | Validated as |
|---|---|
| `github.com/<owner>/<repo>/pull/<n>` | a pull request |
| `github.com/<owner>/<repo>/issues/<n>` | an issue |
| `github.com/<owner>/<repo>/commit/<sha>` | a commit |
| `github.com/<owner>/<repo>/actions/runs/<id>` | an Actions run |

**This is always on** — there is no flag to set. It is safe to leave on because of how it
fails:

- **A bare URL that cannot be confirmed is left untouched** (a 404, a rate limit, a timeout,
  a malformed URL). Rendering never makes prose worse.
- **Only `https://github.com/...` is handled.** Anything else — internal hosts, lookalike
  domains such as `github.com.evil.com` — is rejected *before any network request*, and the
  API origin is a hardcoded `https://api.github.com`, so there is no configurable host to
  widen into an SSRF primitive.
- **No credentials are sent.** Validation is unauthenticated, so a private ref simply 404s
  and stays plain text. Outcomes are cached for ~10 minutes and at most 3 refs per message
  are validated, keeping a busy topic inside GitHub's 60/hour unauthenticated budget.
- **Best-effort** — each validation request is bounded by an 8s timeout and rendering never
  raises, so a slow or unreachable GitHub cannot fail or stall a send.

