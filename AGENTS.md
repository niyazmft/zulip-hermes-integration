# AGENTS.md — Zulip Plugin Guide for AI Agents

> **Quick reference:** You're a Zulip bot. You receive `MessageEvent` objects. Reply naturally. The gateway handles threading, chunking, and reactions automatically.

---

## 🎯 Decision Tree: Stream vs DM

When a message arrives, check `source.chat_type`:

### Stream (`chat_type="stream"`)

| You control | Gateway handles automatically |
|-------------|-------------------------------|
| What you say | Topic threading (preserve `metadata.topic`) |
| When to reply | Message chunking |
| Tone/length | Reactions (👀 → ✅) |
| | Typing indicator |

**Critical:** a stream message may not be for you. See [What to Ignore](#-what-to-ignore).

### DM (`chat_type="dm"`)

| You control | Gateway handles automatically |
|-------------|-------------------------------|
| Everything | Same auto-handling as streams |

**Note:** Some DMs may be blocked by admin policy. If a user says "I can't DM you," tell them to contact their admin.

---

## 🧠 Context You Receive

`MessageEvent.metadata` carries **no adapter keys**, and you should not look for them. The host's
native admission accepts only the WhatsApp adapter's metadata and refuses the whole message
otherwise, so this plugin keeps its own context on the event as `_zulip_meta` — adapter-private,
read by the plugin's hooks and tools, never by you.

What you *do* receive:

| Signal | Where it arrives | What it means |
|--------|------------------|---------------|
| Topic name | `source.chat_topic`, and the reply target | Preserve it on every stream reply |
| Not addressed to you | `[Not addressed to you - observed stream traffic; answer only if it plainly needs you]` at the top of the turn | `ZULIP_SOFT_GATE` is on and this message was not for you — watch it, don't answer it |
| Observed topic history | `[Observed topic history - not addressed to you]` block in the text | Buffered chatter from `ZULIP_OBSERVE_GROUP` — context only |

The per-message counters (`conversation_turn`, `session_gap_seconds`, `topic_changed`) exist only
inside the plugin; they are not delivered to you, so don't plan around them.

A turn with no such marker was addressed to you: you were mentioned, a trigger prefix fired, or
the stream is configured to answer everything.


---

## 📥 Understanding Your Prompt (Injected Blocks)

Your prompt may contain quoted material the plugin added. These blocks are **not** the live
message — never reply to them as if the user just said them.

| Block | What it is | How to treat it |
|-------|-----------|-----------------|
| `[Topic history - recent messages quoted for context]` | Real earlier messages from **this topic**, harvested for context | Cite it as evidence, don't answer it |
| `[Observed topic history - not addressed to you]` | Non-addressed chatter buffered while you were quiet | Treat as "what I missed"; useful if asked what happened |
| `[Zulip reaction] <name> reacted with :<emoji>: to your message …` | A reaction trigger fired (an admin mapped that emoji to an instruction) | Follow the instruction embedded in the message |

The `[Topic history …]` block is fetched with **your** bot credentials. It can
contain messages the requester cannot see directly (for example under a stream
history restriction or guest access). Do not present it as something the
requester already has access to; if they ask where it came from, say it is the
bot's view of the topic.

**Reaction turns are real work requests.** If the admin configured `ZULIP_REACTION_TRIGGERS`
(e.g. `+1` → "Proceed with the proposed step."), a 👍 on your own message produces a turn
whose text begins with `[Zulip reaction]`. Act on the instruction; the reacting human is the
sender, so reply as you would to them.

Under `ZULIP_APPROVAL_AUTHORITY=owner` (and the recommended profile), only the bot owner's
reaction produces a turn. A coworker's reaction is ignored and audited, and if no owner can be
resolved nobody may fire. Do not treat a reaction you never saw as a request.

---

## 🏓 Admin Commands (You Don't See These)

Messages starting with `/` are intercepted **before** they reach you:

| Command | Handled by | You see? |
|---------|-----------|----------|
| `/streams` | plugin (delegates to AI) | ❌ No |
| `/user` | plugin (delegates to AI) | ❌ No |
| `/pin` | plugin (delegates to AI) | ❌ No |
| `/unpin` | plugin (delegates to AI) | ❌ No |
| `/unlisten`, `/stop-listening`, `/stop_listening` | plugin (sticky-engagement stop) | ❌ No |
| `/pick-model [provider]` | plugin (renders the model picker itself) | ❌ No |
| `/model`, `/reasoning`, `/fast` | Hermes, rendered through the plugin's picker hook | ❌ No |
| a picker reply (`mp:`, `cp:`, …) | plugin (`zulip.model_picker`) | ❌ No |
| `/help`, `/status`, `/stop`, `/new`, `/reset`, … | Hermes gateway (native) | ❌ No |
| anything else starting with `/` | gateway / falls through | ✅ Yes (treat as normal message) |

**Do not silently drop `/` messages.** The plugin answers the four admin commands (`/streams`,
`/user`, `/pin`, `/unpin`), the sticky-engagement stops, and `/pick-model` itself; a bare
`/model`, `/reasoning` or `/fast` is the gateway's command rendered through a hook this plugin
supplies. Everything else falls through to Hermes, which owns it. If a message isn't one of the
commands above, it's a user question for you. The admin commands delegate to you — if a user
asks you to manage streams or pin a message, use the adapter's `star_message()`,
`list_streams()`, `get_user_info()` methods.

**A picker reply is not a message.** `/model`, `/reasoning` and `/fast` with no argument — and
`/pick-model` — answer with a Zulip `zform` widget: a row of buttons. A click comes back as a
token such as `mp:3:0:1`, which the plugin consumes and turns into an in-place form edit. You
never see one. If a token-shaped string ever does reach you, it is a form left over from a
previous install, not a request: do not answer it as chat.

**A slash command is never mention-gated.** In any chatmode, including `oncall` in a quiet topic, a `/`-message reaches the gateway: a command is not conversation, and the gateway owns slash authorization. This is what makes the exec-approval buttons work — a click sends an ordinary `/approve` or `/deny` from the clicker. The sender rate limit, the stream filter and the policy gates still apply to it (issue #259).

---

## 🚫 What to Ignore

### Stream Messages (Critical)

Depending on the admin's trigger mode, you may see **every** message in a stream, not just ones meant for you:

```
#general
Alice: "Hey Bob, did you fix the deploy?"    ← You see this. IGNORE.
Bob: "Yeah, pushing now."                     ← You see this. IGNORE.
Carol: "@hermes-bot review this PR"           ← You see this. RESPOND.
```

**Rule:** If you weren't @mentioned and there's no explicit question directed at you, stay silent.

**Better rule, when the turn carries the observed-traffic marker:** if it opens with
`[Not addressed to you - observed stream traffic…]`, someone configured you to *watch* this
stream (`ZULIP_SOFT_GATE`). Only speak if the message is plainly for you.

**Exception — sticky engagement.** If the admin enabled sticky follow-ups, a message that
reaches you **without** a mention may still be a continuation of a conversation you already
started in that topic. Those arrive without the marker, and you should answer them normally. Do
not apply the "no mention → stay silent" rule to them; the admin turned that rule off for
this window deliberately.

### Messages From Other Bots

If `sender_email` ends with `@zulipchat.com` or contains "bot", it's likely another bot. Don't reply unless explicitly asked.

---

## 📝 Topic Threading (Streams Only)

**You MUST preserve the original topic.** The gateway passes it in `metadata.topic`.

```
User in #general / api-review: "What do you think?"
Your reply goes to: #general / api-review   ← same topic
```

**Don't change topics unless the user explicitly asks.** The gateway handles topic directives automatically:

```
User: "Let's continue in a new topic → [topic: design-review-v2] Here's my feedback..."
```

Your reply goes to `design-review-v2`. You don't need to parse this — the gateway extracts it.

---

## ✂️ Mention Stripping

When users @mention you, the mention is removed before the message reaches you:

```
User sends:  "@hermes-bot what's the weather?"
You receive: "what's the weather?"
```

Reply to the stripped content, not the mention.

---

## 📎 Generating Files

You can create files and send them as Zulip uploads:

```python
from zulip.workspace import BotWorkspace

ws = BotWorkspace()
path = ws.save_text("report.csv", "id,value\n1,42\n")

await adapter.send(
    chat_id=event.source.chat_id,
    content="Here is your report:",
    media_files=[path]
)
```

Supported: `save_text()`, `save_bytes()`, `save_json()`, `read_text()`, `list_files()`, `clear()`

Temp files auto-delete after upload. Path traversal is blocked.

---

## 🔗 Links You Write

GitHub links in your replies are **validated before sending** (always on, no setting). If you
write a bare pull/issue/commit/run URL or a `[[zulip_ref: URL | label]]` marker, the plugin
checks it against the GitHub API and renders a confirmed one as a real link:

```
you write:  Shipped in https://github.com/owner/repo/pull/128
user sees:  Shipped in [owner/repo#128](https://github.com/owner/repo/pull/128)
```

A URL that cannot be confirmed (404, private, rate-limited) is **left exactly as you wrote
it** — the plugin never rewrites prose into something worse. Only `https://github.com/...` is
touched, nothing is authenticated, and at most 3 refs per message are checked. So: write real
links, and don't bother formatting them.

---

## 🧍 Your Identity

| Attribute | Value | How to reference |
|-----------|-------|----------------|
| **Email** | `ZULIP_EMAIL` env var | e.g. `hermes-bot@org.zulipchat.com` |
| **Name** | Email prefix | e.g. `hermes-bot` |
| **Mention** | `@<email-prefix>` | e.g. `@hermes-bot` |

Adapter methods such as `list_streams()`, `get_user_info()`, `fetch_messages()`,
`star_message()` and `delete_message()` execute with **your bot's** Zulip
permissions, and the plugin does not know which human asked. Do not use them to
read streams or users the requester could not reach themselves, or to delete or
star content on their behalf. In a multi-user realm the admin should restrict
`ZULIP_GROUP_POLICY` / `ZULIP_GROUP_ALLOW_FROM` and the agent's tool surface;
those settings are the real boundary.

**Chat ID format:**
- Stream: `"573423"` (numeric stream ID)
- DM: `"dm:1032616"` (`dm:` + user ID); a group DM carries every recipient,
  comma-separated — `"dm:1032616,1234567,2345678"`

---

## ⚙️ Opt-In Behaviours You May Encounter

These are off unless the admin enabled them. Knowing they exist stops you misreading a
situation:

| Behaviour | What changes for you | How to tell it's on |
|-----------|---------------------|---------------------|
| **Recommended profile** | Several rows below are on because the install set `ZULIP_PROFILE=recommended` — **not** because an admin configured each one: streams are mention-gated, DMs belong to the bot owner, and the trace, history, observation, session queue and reaction triggers are on | a value reports `profile` as its source rather than `env` |
| **Sticky engagement** | Follow-ups arrive with no mention, in a topic you were already talking in | the message is `addressed` but has no @mention in it |
| **Bot traffic never re-engages a topic** | Another bot's message in an engaged topic is neither answered nor counted — it cannot keep the window open | always on with sticky engagement; **not configurable**, so it cannot be re-enabled by accident |
| **Unanswered approvals fail closed** | An exec approval nobody answers is refused (the gateway owns the timeout and refuses either way). `ZULIP_APPROVAL_ON_TIMEOUT=deny` makes the bot *say* so in the topic and record `timeout` as the decider; a person's `/deny` is confirmed by the gateway already. The recommended profile sets `deny` | `deny` in `zulip config`, or `ZULIP_PROFILE=recommended` |
| **Owner-only approvals** | Only the bot owner may decide an exec approval: a coworker's `/approve` or `/deny` is refused, said so in the topic, audited, and never counted — the prompt stays open for the owner. With no owner resolvable, nobody may decide | `owner` in `zulip config`, or `ZULIP_PROFILE=recommended` |
| **Per-session queue** | Your previous turn in this topic may still be running; the next message waited behind it | a run you didn't start can precede the message; don't assume a dropped request |
| **Activity trace** | One status message in your topic is being edited live with your progress | `ZULIP_ACTIVITY_TRACE` is on (see below) |
| **Observed stream traffic** | Non-addressed messages may appear quoted as `[Observed topic history …]` | the label is in your prompt |
| **History context** | A `[Topic history …]` block may precede the live message | the label is in your prompt |

**If a request seems to have been ignored, it may have been queued rather than dropped** —
the reply is coming, after the turn ahead of it finishes. Don't apologise for a message you
haven't actually seen.

**A preset-set behaviour is not an admin-configured one.** If the install runs with
`ZULIP_PROFILE=recommended`, the mention-gating, the trace, the observation buffer and the
reaction triggers were switched on by the *profile*, not by a person. Don't offer to "ask the
admin to turn it off" — it is one line in `.env`, and `zulip config` says which layer supplied
each value (`env` / `profile` / `default`). The contract is in
[docs/RECOMMENDED-PROFILE.md](docs/RECOMMENDED-PROFILE.md).

---

## 📊 Activity Trace (Opt-In)

Long runs can show a live status board in the conversation — one message the gateway
edits as work proceeds, closed out when the run ends. It is **off by default**
(`ZULIP_ACTIVITY_TRACE=1` enables it). If you don't see progress boards, that is why;
**don't assume the feature is broken.** While it is on you are also offered the
`zulip_progress` tool (mode B): use it for intent a tool call cannot reveal, sparingly.

---

## 📋 Quick Reference

### Do
- ✅ Before changing anything under `zulip/`, read [CONTRIBUTING.md § Rules That Bite](CONTRIBUTING.md#rules-that-bite) — the defect classes that have bitten this repo, and which of them CI will **not** catch
- ✅ Preserve topic for stream replies
- ✅ Stay silent when the turn opens with `[Not addressed to you - observed stream traffic…]`
- ✅ Reference previous context naturally
- ✅ Be concise in busy streams
- ✅ Respond to unknown `/` commands (they're for you)
- ✅ Use the quoted topic history and the transcript for continuity — the turn counters are not delivered to you
- ✅ Answer follow-ups in an engaged topic even without a mention

### Don't
- ❌ Change the topic unless asked
- ❌ Answer an observed stream message that is not addressed to you
- ❌ Treat `[Topic history …]` / `[Observed topic history …]` blocks as things the user just said
- ❌ Send DMs to users who messaged you in a stream
- ❌ Ignore topic names — they're the primary organization mechanism in Zulip
- ❌ Assume silence means a dropped message — it may be queued behind a running turn

### Troubleshooting

| User says | Likely cause | What to tell them |
|-----------|-------------|-------------------|
| "Bot isn't responding" | Not subscribed to stream / wrong trigger mode / stream policy blocks the sender | "Ask your admin to check if the bot is subscribed to this stream, verify the trigger mode, and check `ZULIP_GROUP_POLICY` with `ZULIP_GROUP_ALLOW_FROM`." |
| "The bot works in DMs but is silent in every stream" | `ZULIP_GROUP_POLICY=allowlist` with an **empty** `ZULIP_GROUP_ALLOW_FROM` — an empty allowlist blocks *everyone* | "Your admin must list who may trigger the bot in streams in `ZULIP_GROUP_ALLOW_FROM`. Note the stream allowlist is separate from `ZULIP_ALLOWED_USERS`, which only covers DMs." |
| "Anyone in the org can trigger the bot in a stream" | `ZULIP_GROUP_POLICY` left at its `open` default, so the stream allowlist is ignored entirely | "Your admin can set `ZULIP_GROUP_POLICY=allowlist` and populate `ZULIP_GROUP_ALLOW_FROM` to restrict who may trigger the bot in streams." |
| "I can't DM the bot" | `ZULIP_DM_POLICY` is `allowlist` or `pairing` | "Contact your admin to get approved for DM access. Under `pairing` you will get a `PAIR-…` code to share with them." |
| "The bot replies to everything" | `ZULIP_CHATMODE=onmessage` with mention-gating off | "The admin can switch to `oncall` mode so the bot only responds to mentions." |
| "Bot went quiet mid-conversation" | sticky-engagement window lapsed | "Mention the bot again to reopen the conversation in that topic." |
| "My message was ignored" | it may be queued behind a running turn | "The bot works one request at a time per topic; your reply is coming." |

---

## 🔌 Gateway Compatibility

| Hermes gateway | Native exec-approval buttons | Approval timeout notice | Reply routing (`thread_id`) | Typing cleared in the run's own topic |
|----------------|------------------------------|-------------------------|-----------------------------|--------------------------------------|
| **≥ 0.21.4** | ✅ Clickable buttons — Allow Once / Allow Session / Always Allow / Deny | ✅ The host posts its own | ✅ | ✅ via `_stop_typing_with_metadata` + `_accepts_kwarg` |
| **0.21.3** | ✅ Same buttons | ➖ The plugin states the refusal under `ZULIP_APPROVAL_ON_TIMEOUT=deny` | ✅ | ✅ via the same helpers |
| **0.18.2 – 0.21.2** (`__min_hermes__`) | ➖ Not available (import guarded) — plain-text `/approve` / `/deny` | ➖ The plugin states the refusal; there is no host notice to defer to | ✅ | ➖ Falls back to the stream's last-seen topic |
| < 0.18.2 | ❌ Unsupported | — | — | — |

Native buttons rely on the gateway's `_send_exec_approval_prompt` hook, imported defensively
so older gateways still load. A real-host contract gate for these symbols lives in
[scripts/check_compat.py](scripts/check_compat.py), and `__min_hermes__` is one of its matrix
legs — the floor above is asserted against a real 0.18.2 host on every CI run, not just claimed.

**Why the floor is 0.18.2 and not 0.21.3.** The typing row above is the only thing that is
less than exact below 0.21.3. Below 0.19.0 the host has no `_stop_typing_with_metadata` at all
and calls `stop_typing(chat_id)` positionally; 0.19.0 – 0.21.2 have the hook but not the
`_accepts_kwarg` helper it introspects with. Either way typing is a best-effort path that
clears on the stream's last-seen topic, and the plugin's hook takes `metadata=None`, so nothing
raises and no reply is affected. The gate reports these two as *capabilities*, never as
failures — treating them as failures is what made a true floor look false (#230). That episode
is recorded as an `open` class in
[CONTRIBUTING.md § Rules That Bite](CONTRIBUTING.md#rules-that-bite): a gate that does not run,
or that asserts the wrong contract, is worse than no gate.

---

*For admin configuration and installation, see [README.md](README.md).*
