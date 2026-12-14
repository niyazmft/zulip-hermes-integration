# Security Policy

This document describes the security model of the **Zulip plugin for Hermes**
(`niyazmft/zulip-hermes-integration`), what the plugin actually guarantees, and —
just as importantly — what it does **not**.

Every claim below is meant to be checkable against the source. Where a claim maps
to code, the module and symbol are named (`zulip/adapter.py::ZulipAdapter.send`).
If this file and the code disagree, the code is wrong *and* this file is wrong;
please report either as a security issue.

> **Sibling repo warning.** The TypeScript sibling (`openclaw-zulip-bridge`) has
> its own `SECURITY.md`. The two share a thesis, not an implementation. Do not
> assume a control documented there exists here, or vice versa. This file
> documents the Python/Hermes adapter only.

---

## Supported Versions

| Component | Supported version |
|-----------|-------------------|
| Plugin | `1.16.2` — the current release; security fixes land on the latest release and `main` (`zulip/version.py::__version__`, `__repo__`) |
| Hermes gateway | `>= 0.18.2` (`zulip/version.py::__min_hermes__`) |

Security patches are applied to the latest release only. Older plugin versions are
not maintained. If you run a fork or an unreleased commit, state the exact commit
in any report.

### Version-gated features

Some capabilities require a newer gateway than the minimum. On an older gateway
the feature degrades gracefully; the plugin still loads and runs.

| Feature | First supported gateway | Behaviour below it |
|---------|-------------------------|--------------------|
| Native exec-approval buttons (Zulip `zform` widget) | Hermes `0.21.3` (`v2026.9.14`) | The gateway never calls the hook; approval prompts use the gateway's **plain-text** `/approve` / `/deny` instructions (`zulip/adapter.py`, guarded import of `gateway.platforms.base.ExecApprovalPrompt`). |
| Activity trace (`ProcessingOutcome` lifecycle hooks) | introduced alongside `ExecApprovalPrompt` | The hooks are never called, so the trace does not run (`zulip/adapter.py`, guarded import of `ProcessingOutcome`). |
| Per-task session context (`HERMES_SESSION_*`) | gateways that publish `gateway.session_context` | Tool steps cannot be attributed to a session and are dropped, never guessed (`zulip/adapter.py`, guarded import of `get_session_env`). |

The exec-approval widget maps each button to the same `/approve`-family message a
user would type, so authorization is identical either way
(`zulip/adapter.py::ZulipAdapter._EA_ZFORM_REPLY`).

### Known host limitation: background delivery on gateway ≤ v0.22.5

A gateway at or below **v0.22.5** admits a background completion only when the
source rebuilt from the session store's `origin` equals the route's last committed
envelope — `gateway/session_automation.py::_route_identity` compares the whole
dict, display labels included — and `origin` is written once, when the session is
created. A label that changes afterwards therefore never reaches the stored
origin, the comparison can never succeed again, and the completion is refused with
`admission_conflict` once a minute for as long as the gateway lives. Inbound
messages and normal replies are unaffected; only **background** deliveries
(`/review`, `delegate_task(background=true)`, a background process with
`notify=true`) are lost.

A label starts changing as soon as this adapter stamps `chat_topic`, which is what
v1.13.1 does on every message, so on such a host **every session created before
the upgrade** is exposed on upgrade day. Refreshing the stored origin's display
labels keeps them deliverable and is on by default
(`zulip/routing.py::refresh_origin_labels`, `ZULIP_ORIGIN_LABEL_REFRESH=0`
disables it); routing fields are never written and no entry is created. Two cases
remain open on those hosts, and closing them needs the host fix
([NousResearch/hermes-agent#142402](https://github.com/NousResearch/hermes-agent/issues/142402)):

- a topic or stream renamed with **no** message in between the rename and the
  completion;
- a second speaker in a shared topic, which fails the comparison on `user_id`.

The result is preserved in the host's durable ledger rather than lost, and can be
recovered by hand — see
[Background results never arrive](README.md#background-results-never-arrive).

---

## Reporting a Vulnerability

**Do not open a public GitHub issue for a security vulnerability.**

Please use GitHub's **private vulnerability reporting** for this repository
(Security → *Report a vulnerability* on the GitHub repo page). If you cannot use
that channel, contact the maintainer directly on GitHub: **[@niyazmft](https://github.com/niyazmft)**.

Please include:

- plugin version (`zulip/version.py::__version__`) and commit,
- Hermes gateway version,
- a minimal reproduction,
- the concrete impact (what an attacker gains, and from what position).

**Response expectation:** an acknowledgement within **48 hours**. If you do not
hear back, please ping the maintainer again. We will coordinate disclosure with
you and credit you unless you ask otherwise.

---

## Security Model

The plugin is a **Hermes platform adapter** loaded *in-process* by the gateway
(`zulip/adapter.py::register`). It receives `MessageEvent`s, hands them to the
gateway's agent, and sends the agent's replies back to Zulip. It is a transport
and policy layer, **not a sandbox**.

Trust boundaries:

- The **operator** chooses the Zulip realm, bot credentials, DM/stream policies
  and rate limits, and controls the gateway's tool policy.
- The **gateway** runs the agent and owns tool/filesystem policy.
- The **plugin** decides whether a given inbound message is delivered to the
  agent, and whether an outbound message is transmitted.

A user who can already make the agent run tools or read host files operates
*inside* the gateway's trust boundary. The plugin can constrain what leaves
through *this* platform; it cannot revoke what the agent was already allowed to
do. See [Explicit Non-Guarantees](#explicit-non-guarantees).

---

## Credential Handling

### Credentials the plugin uses

| Credential | Environment variable | Config field | Purpose |
|------------|----------------------|--------------|---------|
| Bot API key | `ZULIP_API_KEY` | `api_key` | Authenticates every Zulip API request |
| Bot email | `ZULIP_EMAIL` | `email` | Identifies the bot account |
| Realm URL | `ZULIP_SITE` | `site` | Zulip server endpoint |

### Resolution order

For the single-account path, **environment variables take precedence over the
platform config/extra**:

```python
self.api_key = os.getenv("ZULIP_API_KEY") or extra.get("api_key", "")
```

(`zulip/adapter.py::ZulipAdapter.__init__`.) Put the API key in the
environment, not a config file, so an agent that reads config files does not
automatically read the key as well.

**Multi-account is not supported.** The adapter is single-account: it reads one
`api_key`/`email`/`site` at construction, and `plugin.yaml` exposes no
`accounts:` option, so there is no way to configure more than one.

### Transmission

Zulip authenticates with **HTTP Basic** (`Authorization: Basic base64(email:api_key)`),
so the API key is sent on **every** request. The base URL is therefore required
to be `https://` and a public host:

- `zulip/probe.py::_normalize_base_url` rejects non-HTTP(S) schemes, `http://`,
  internal/private address literals, and `localhost` by default.
- The adapter validates `ZULIP_SITE` at construction and refuses to start on a
  bad value (`zulip/adapter.py::ZulipAdapter.__init__`, Issue #137).
- `ZULIP_ALLOW_INSECURE_HTTP=1` is an explicit operator opt-in for a self-hosted
  realm on a trusted network; it relaxes the scheme check and the
  private/localhost check **together**, and logs a warning when used
  (`zulip/probe.py::allow_insecure_http_enabled`, `_normalize_base_url`).

### `mask_pii()` — what it does and does not cover

`zulip/logger.py::mask_pii` is a **best-effort, pattern-based** redactor applied
at log call sites. It recognises:

- emails → `n***@domain.com`
- numeric IDs → length-aware (`12***78`)
- API-key-shaped strings (32+ alphanumeric, or 40+ base64) → `abcd***wxyz`
- IPv4 / IPv6 literals
- prefixed values (`user:`, `dm:`, `zulip:`, `stream:`)

It does **not** know the *values* of your credentials, and it is not applied to
every string automatically — it only protects the fields a call site chooses to
wrap. A credential pasted into free-form message text is **not** covered by
`mask_pii`; that is the job of the outbound secret guard below.

### Outbound secret guard (Issue #136)

`zulip/secret_guard.py` is the last hop before a message reaches Zulip. It
collects credential-shaped values from:

- the platform config tree (keys matching
  `(api[_-]?key|apikey|token|secret|passwd|password|credential)`,
  `SECRET_KEY_PATTERN`),
- credential-shaped environment variables,
- the adapter's own `api_key`, registered explicitly
  (`zulip/adapter.py::ZulipAdapter._known_secrets`),

ignoring any value shorter than `MIN_SECRET_LENGTH` (12 chars). When a known
value appears verbatim in outbound content, `find_leaked_secrets` matches it and
the send is **refused**:

- `zulip/adapter.py::ZulipAdapter.send` (normal delivery), and
- `zulip/adapter.py::_standalone_send` (out-of-process cron delivery).

Both fail closed and audit the refusal as `secret_leak_blocked`. The audit line
names only **where** the value came from (`sources`, e.g. `env.ZULIP_API_KEY`) and
**never the value** (`zulip/secret_guard.py::describe_leaked_secrets`). The guard
is enabled unless `ZULIP_BLOCK_SECRET_LEAKS` is set to a falsey value.

`zulip/secret_guard.py::redact_secrets` is the defence-in-depth companion for
writes that bypass `send()`. It is wired into every activity-trace post and
edit (`zulip/tracing.py::redact_trace_content`), replacing a **known** value
with `[redacted]` rather than dropping the status line. The exec-approval
prompt text is redacted the same way (`zulip/approvals.py`). File uploads are
covered by a content scan at the upload choke point
(`zulip/media.py::_scan_for_known_secrets`), because a credential copied into
`report.csv` is invisible to the message-text guard. Unknown, short or
transformed values remain outside this guarantee — see
[Explicit Non-Guarantees](#explicit-non-guarantees).

### What appears in logs vs the audit log

| Destination | Contents | Controls |
|-------------|----------|----------|
| Process logs (`logging`, `zulip.*` namespaces; format `message [k=v k=v]` via `zulip/logger.py::format_zulip_log`) | Operational messages: connection, polling, drops, rate-limit warnings, send/upload failures. Sensitive fields are wrapped in `mask_pii`. | The host's logging configuration (level, sink, retention). |
| Audit log (`zulip/audit_logger.py::AuditLogger`) | JSON-lines security events (see below), plus best-effort write-failure warnings on the process log. | Plugin-owned; see rotation below. |

The audit log path is `{HERMES_DATA_DIR or ~/.hermes}/audit/{account_id}.audit.log`,
where `account_id` is the bot email (or `default`) — set in
`zulip/adapter.py::ZulipAdapter.__init__`. It rotates at 1 MB, keeping the last 3
rotated files (`zulip/audit_logger.py`, `MAX_FILE_SIZE`, `MAX_ROTATED_FILES`).

### File permissions

State files the plugin persists are written with **`0600`**:

- DM/stream allowlist — `{data_dir}/zulip_allowlist.json`
  (`zulip/policy.py::PolicyEngine._save_to_disk`),
- queue state (`zulip/queue_manager.py`),
- dedupe state (`zulip/dedupe_store.py`).

The **audit log is created with the process umask**, not an explicit `chmod`
(`zulip/audit_logger.py::AuditLogger.log` opens the file for append). On a host
where `HERMES_DATA_DIR` is broader than the service account, tighten the
directory permissions yourself.

---

## Upload and Allowlist Guarantees

`zulip/media.py::upload_file_to_zulip` is the only path that attaches a local
file to a Zulip message. It applies, in order:

1. **Explicit name-based denylist, before any allowlist check.**
   `zulip/media.py::deny_reason` refuses:
   - any path component named `credentials`, `sessions` or `transcripts`;
   - a basename containing `credential`, `api_key`, `apikey`, `api-key`,
     `secret`, `token`, `passwd` or `password`;
   - a basename matching `*.env`/`.env*`, `*.audit.log*`,
     `zulip_allowlist.json`, `zulip_(dedupe|queue)_*.json`,
     `zulip_conversations_*.db`, `zulip_traces_*.json`, or
     `zulip_display_names.json`.

   A refusal raises `SensitiveUploadRefused` and is recorded as a
   `media_upload_blocked` audit event (`zulip/media.py::_audit_refused_upload`).
   This exists precisely because the data dir is *itself* an allowed root that
   holds the audit log and persisted state, so a root check alone can never
   refuse them (Issue #138). The denylist also overrides operator allow dirs: an
   allow dir cannot authorise a credential file.

2. **Atomic symlink rejection.** The file is opened with
   `os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK`, so a symlink is refused by
   the kernel in the same syscall that opens it — no `lstat`-then-`open` TOCTOU
   window — and a FIFO or device file cannot block the event loop. `fstat` on
   that descriptor requires a regular file (`zulip/media.py::upload_file_to_zulip`,
   `_resolve_candidate`).

3. **Root containment.** The realpath must be a true descendant of an allowed
   root. Containment uses `Path.relative_to`, not string-prefix matching, so
   `/tmp/allowed-but-not-really` is not accepted under `/tmp/allowed`
   (`zulip/media.py::_is_within`). Allowed roots are:
   - the system temp dir,
   - the plugin data dir (`HERMES_DATA_DIR`),
   - the bot workspace, `<tmp>/hermes_bot_workspace`,
   - every dir in `HERMES_MEDIA_ALLOW_DIRS`.

4. **Content scan for known credentials.** The already-open file is read in
   bounded chunks (with overlap, so a value split across a chunk boundary is
   still found) and checked against the adapter's known-secret list; the
   basename is checked too. A hit raises `SensitiveUploadRefused` and audits
   `media_upload_blocked` with a rule token, never the value or path
   (`zulip/media.py::_scan_for_known_secrets`). This is what closes the
   name-based bypass: a credential copied to `report.csv` is invisible to
   `deny_reason`.

5. **Local paths only.** Values in `media_files` that look like `http(s)://`
   URLs are rejected before upload (`zulip/adapter.py::ZulipAdapter.send`,
   `_standalone_send`).

### `HERMES_MEDIA_ALLOW_DIRS` semantics

`HERMES_MEDIA_ALLOW_DIRS` is a **defense-in-depth** layer, not the primary gate.
It is the same operator allowlist the gateway core already honours
(`gateway.platforms.base._media_delivery_allowed_roots` /
`filter_media_delivery_paths`). By the time a send reaches
`upload_file_to_zulip`, the gateway has already run its own allowlist **and**
denylist. The plugin:

- accepts a **colon- or comma-separated** list of absolute directories
  (`os.pathsep` or `,`), skipping empty/dud entries;
- resolves entries with `expanduser().resolve()`;
- deliberately must **not be stricter** than the gateway's own decision, or an
  operator-approved path (e.g. a screenshot cache dir) would be silently dropped
  a second time (comment in `zulip/media.py::upload_file_to_zulip`).

Because it is a *root* allowlist, it does not by itself prevent a sensitive file
that happens to live under an allowed root — that is what the name-based denylist
in step 1 is for.

---

## SSRF Filtering (`zulip/probe.py`)

### Base-URL validation

`zulip/probe.py::_normalize_base_url` is applied to `ZULIP_SITE` during the
health probe (`probe_zulip`) and at adapter construction
(`zulip/adapter.py::ZulipAdapter.__init__`). It rejects:

- any scheme other than `http`/`https` (`file://`, `gopher://`, …),
- `http://` unless `ZULIP_ALLOW_INSECURE_HTTP=1` (cleartext API key),
- host literals matching `_PRIVATE_PREFIXES` (`127.`, `10.`,
  `172.16.`–`172.31.`, `192.168.`, `169.254.`, `0.`, `255.`),
- the AWS metadata IP `169.254.169.254`,
- `localhost` / `localhost.localdomain`.

**Precision — what this is *not*.** `zulip/probe.py::_is_internal_host` is
**hostname string-prefix matching, not DNS resolution**. It does not catch:

- encoded IP forms (`0x7f000001`, decimal `2130706433`, IPv6-mapped
  `[::ffff:127.0.0.1]`),
- a public DNS name that resolves to a private address,
- IPv6 private ranges.

The `ZULIP_ALLOW_INSECURE_HTTP` opt-in relaxes the scheme **and** the
private/localhost checks together, and logs a warning when it does. That is by
design — a LAN Zulip *is* a private address — but it means the opt-in is a real
reduction in transport safety, not a no-op.

### Media-URL validation

`zulip/probe.py::_validate_media_url` accepts only `http(s)` and rejects
internal hosts and `localhost`; it is unit-tested
(`tests/test_probe.py`, `tests/test_secure_transport.py`).

**Live path.** Inbound uploads *are* fetched (`zulip/media.py::collect_inbound_media`
→ `fetch_upload`, called from `zulip/inbound.py`). The live path is stricter
than hostname matching alone:

- the request must match the configured Zulip site's scheme **and** netloc;
- redirects are refused, not followed, so the origin check cannot be defeated
  one hop later;
- the path must be a plain `/user_uploads/...` path — dot segments (raw or
  percent-decoded), backslashes, NULs, queries and fragments are refused before
  `requests` normalises them (`zulip/media.py::_is_plain_upload_path`);
- per-file, per-message-count and total-byte caps bound the work.

`zulip/probe.py::_validate_media_url` remains a helper for other callers and is
not the live inbound control; the same hostname/string-matching limitation
applies to it. The legacy `zulip/media.py::download_upload` now shares the same
origin/path/redirect checks but has no callers.

---

## Audit-Event Coverage

Events are written as JSON lines by `zulip/audit_logger.py`.

**Emitted today** (each with a calling site):

| Event | Meaning | Emitted from |
|-------|---------|--------------|
| `rate_limit_exceeded` | A sender exceeded the per-sender window | `zulip/adapter.py::_handle_message` |
| `policy_block` | Stream (`kind=stream`) or DM (`kind=dm`) denied by policy | `zulip/adapter.py::_handle_message` (two call sites) |
| `secret_leak_blocked` | Outbound message refused for containing a host credential | `zulip/adapter.py::ZulipAdapter._refuse_secret_leak`, `_standalone_send` |
| `media_upload_blocked` | An upload was refused by the name-based denylist | `zulip/media.py::_audit_refused_upload` |
| `activity_trace_recovered` | An interrupted trace message was finalized after restart | `zulip/adapter.py` (trace recovery path) |
| `dispatch_turn`, `deliver_payload`, `deliver_skipped`, `deliver_empty`, `deliver_failed` | Whether a reply was dispatched and what became of it (Issue #145) | `zulip/inbound_queue.py::SessionQueueController._dispatch_turn`, `zulip/outbound.py` |
| `approval_outcome` | An exec approval resolved: the choice, the decider (`timeout` / `policy` / a masked address) and the request id minted for the prompt | `zulip/adapter.py::ZulipAdapter.report_approval_outcome` |
| `approval_rejected` | A decision was refused because the sender is not the bot owner, and was therefore not counted | `zulip/adapter.py::ZulipAdapter.reject_approval_decision` |

**Defined but never emitted** (helpers exist, no call site — do not treat these
as coverage): `monitor_start`, `monitor_stop`, `auth_failure`
(`zulip/audit_logger.py::log_monitor_start`, `log_monitor_stop`,
`log_auth_failure`).

### Gaps — what is *not* audited

- **Delivery outcomes.** ``dispatch_turn`` and the ``deliver_*`` events pair up
  (Issue #145), so "ran and had nothing to send" and "never ran" are
  distinguishable — but they record only that a message was handed to Zulip,
  not that a human saw it, and an upload's own success is not a separate event.
- **Non-policy message drops.** Stream drops for "no trigger" (chatmode/mention
  gating), stream-filter misses, and self-message filtering are process-log
  `debug` lines, not audit events (`zulip/adapter.py::_handle_message`).
- **Allowlist / symlink refusals.** Only the *name-based denylist* refusal is
  audited. An upload refused because its path was outside an allowed root, or
  because it was a symlink, raises `ValueError` and is **not** audited
  (`zulip/media.py::upload_file_to_zulip`).
- **Recovery re-dispatch.** `zulip/recovery.py::recover_interrupted_messages`
  logs to the process log; it does not emit audit events.
- **Trace edits.** Activity-trace message edits go through the SDK directly, not
  through `send()`, and are not scanned by the secret guard.

Audit write failures are logged as a warning rather than silently dropped
(`zulip/audit_logger.py::AuditLogger.log`), but the audit log is a **local,
mutable file** — it is not append-only to a remote sink and is not tamper-proof.

---

## Explicit Non-Guarantees

These are the limits a reader must not assume away:

1. **The plugin cannot stop an agent from *reading* a config file or the
   environment.** Only the gateway's tool policy can. The outbound secret guard
   (`zulip/secret_guard.py`) stops the value being **transmitted**; it does not
   prevent the read (Issues #136/#137). If an agent is allowed to read a file
   holding a credential, the plugin cannot put that genie back in the bottle —
   it can only refuse to relay a message containing a value it recognises as a
   credential.
2. **The secret guard only catches *known* values.** It matches exact substrings
   of credentials collected from config, environment, and the adapter's own key,
   ignoring values under 12 characters. A credential read from some other source,
   a short secret, or a transformed encoding (base64, reversed, split across
   messages) is not caught. Disabling `ZULIP_BLOCK_SECRET_LEAKS` removes even
   that.
3. **Trace redaction covers known values only.** Trace status messages
   (including agent-authored `zulip_progress` notes) are posted/edited through
   the SDK, not through `send()`, so they get `redact_secrets()` rather than
   the blocking guard: a known credential is replaced with `[redacted]`, but a
   short, transformed or otherwise *unknown* secret still gets through. The
   same limit applies to the exec-approval prompt text and the upload content
   scan.
4. **`mask_pii()` is not a data-loss-prevention guarantee.** It masks fields at
   chosen call sites by pattern; it is not applied to all output and does not
   recognise arbitrary secret values.
5. **The SSRF checks are hostname/string based, not resolver based** (see
   [SSRF Filtering](#ssrf-filtering-zulipprobepy)).
6. **The rate limiter is in-memory, per process.** It resets on restart and is
   not shared across processes or profiles (`zulip/rate_limiter.py`).
7. **The plugin is not a sandbox for the agent's tools, filesystem, network, or
   memory.** Those are the gateway's and operator's responsibility.
8. **History harvest is limited by the bot's stream access, not the requester's.**
   With `ZULIP_HISTORY_MODE=on-demand` (or `always`), the plugin fetches recent
   topic history with the **bot's** credentials and quotes it into the agent's
   prompt (`zulip/history_fetch.py::fetch_stream_history`,
   `zulip/history_fetch.py::harvest_history_block`). A user who may trigger the
   bot but may not read those messages directly — for example under a realm
   stream-history restriction, or as a guest — can ask "what did we discuss?"
   and receive them in the bot's reply. The plugin has no per-message "can this
   requester see it?" API and cannot enforce one. Mitigations are operator
   policy: set `ZULIP_HISTORY_MODE=off`, or restrict who may trigger the bot
   with `ZULIP_GROUP_POLICY=allowlist` + `ZULIP_GROUP_ALLOW_FROM`; the message
   limits (`ZULIP_HISTORY_MAX_MESSAGES`, `ZULIP_HISTORY_WINDOW_HOURS`) bound
   volume, not visibility.
9. **Platform read/write helpers run as the bot (confused deputy).**
   `fetch_messages`, `search_messages`, `list_streams`, `get_user_info`,
   `star_message` and `delete_message` (`zulip/platform_api.py`,
   `zulip/adapter.py`) call the Zulip API with the bot's permissions. Tool calls
   carry no requester identity, so any user who can trigger the agent can ask it
   to use the bot's access — reading streams the requester is not in,
   enumerating users, or deleting/starring content the bot may act on. The
   gateway's tool policy is the only boundary; the plugin cannot bind these
   calls to the Zulip sender. In a multi-user realm, restrict who can trigger
   the bot (`ZULIP_GROUP_POLICY=allowlist` + `ZULIP_GROUP_ALLOW_FROM`) and
   restrict the agent's tool surface; do not treat bot credentials as a
   per-requester authorization model.

---

## Multi-User Data Isolation

### Direct messages — isolated per user (by default)

A DM's chat id encodes its recipient set:
`dm:<user_id>[,<user_id>…]` (`zulip/adapter.py::_private_chat_id`). The gateway
scopes session state by that id, so **one-to-one DMs get per-user sessions**. A
group DM carries *every* recipient in the id, so the group shares one session —
by design, not a bug.

Long DM conversations are rotated: after `ZULIP_DM_SESSION_TURN_LIMIT` turns
(default 20) the chat id gains a `:session:<n>` suffix, which starts a fresh
agent session and resets context (`zulip/adapter.py::_handle_message`).

### Streams — shared by design

For streams the chat id is the **stream id**, so by default every topic in a
stream maps to one session and all participants share that agent context and
memory. This is intentional for a teammate-style bot.

Operators can opt into per-topic sessions with `ZULIP_TOPIC_SESSIONS=1`, which
puts the topic into the event's `thread_id`; the gateway then scopes sessions per
topic (`zulip/adapter.py::_topic_sessions_enabled`). Even then, a topic is
**shared** by everyone posting in it — it is a conversation boundary, not a
per-user one.

Shared-topic engagement, group "observe" mode and self-message filtering are
tracked in Issues #155, #153 and #152.

### Reaction triggers — owner-only when approvals are owner-only

A reaction trigger dispatches its instruction as the **reacting human**, so in a
shared topic anyone who can see the bot's message and pass group policy could
otherwise continue a proposal the requester did not confirm (`zulip/reaction_io.py`,
`zulip/reaction_triggers.py`). The trigger follows the exec-approval posture:

- `ZULIP_APPROVAL_AUTHORITY=anyone` — the default — keeps the historical
  behaviour: any eligible reactor may fire a configured trigger (group policy and
  the per-sender rate limit still apply).
- `ZULIP_APPROVAL_AUTHORITY=owner` — including `ZULIP_PROFILE=recommended` —
  restricts triggers to the address `#214` resolves as the bot owner. A
  coworker's reaction is ignored and audited as `reaction_trigger_dropped` with
  `reason=not_owner`; if no owner can be resolved, **nobody** may fire
  (`reason=no_owner`), matching the exec-approval fail-closed rule.

The reaction itself never grants shell/exec authority: exec approvals remain
separately gated. This control is about who may confirm an agent instruction.

### Host-global scope is the operator's decision

The plugin does not partition the host's memory, tools, or filesystem per Zulip
user. Anything an agent can reach through the gateway is reachable regardless of
which user is talking. Restricting that is a gateway/tool-policy decision.

### Profile multiplexing caveat (Issue #156)

Settings such as `ZULIP_DM_POLICY`, `ZULIP_ALLOWED_USERS`,
`ZULIP_GROUP_POLICY`, `ZULIP_TOPIC_SESSIONS` and `HERMES_DATA_DIR` are read from
**process environment and a single data directory**, and the adapter is
instantiated once per configured platform entry. If a host multiplexes multiple
Hermes profiles through one process, or shares `HERMES_DATA_DIR` between them,
these settings (and the persisted allowlist / audit log) are **not isolated per
profile**. Running profiles as separate gateway processes with distinct data
dirs is the safe configuration until per-profile isolation is specified in
Issue #156.

---

## Operationally Recommended

1. **Use a dedicated bot account** with the minimum realm role it needs.
2. **Put the API key in the environment**, not a config file an agent might read.
3. **Keep HTTPS.** Only set `ZULIP_ALLOW_INSECURE_HTTP=1` for a trusted,
   self-hosted realm, and understand it also permits private/localhost hosts.
4. **Restrict DMs and streams.** Prefer `ZULIP_DM_POLICY=allowlist` or
   `pairing`, and set `ZULIP_GROUP_POLICY=allowlist` together with
   `ZULIP_GROUP_ALLOW_FROM`, rather than leaving `open` — the default is
   permissive for backward compatibility. The two allowlists are **separate
   and not interchangeable**: `ZULIP_ALLOWED_USERS` covers **DMs**, while
   `ZULIP_GROUP_ALLOW_FROM` covers **streams**. Setting
   `ZULIP_GROUP_POLICY=allowlist` while `ZULIP_GROUP_ALLOW_FROM` is empty
   blocks *everyone* from triggering the bot in streams, and setting
   `ZULIP_ALLOWED_USERS` alone leaves streams open to the whole realm.
5. **Leave the secret guard on** (`ZULIP_BLOCK_SECRET_LEAKS` unset/true).
6. **Tighten the data dir.** `chmod 700` `HERMES_DATA_DIR` so the `0600` state
   files and the umask-created audit log are not world-readable.
7. **Set a rate limit** (`ZULIP_MAX_MESSAGES_PER_MINUTE`, default 60 per sender).
8. **Review the audit log** at `{HERMES_DATA_DIR}/audit/` — and remember the
   [gaps](#gaps--what-is-not-audited) above when reading it.

### `ZULIP_PROFILE=recommended` moves security-relevant defaults

Setting the profile is a convenience posture, and it changes defaults that this
file otherwise tells you to set by hand. Stated plainly, because an operator who
sets it should know what they did not type:

* `ZULIP_DM_POLICY` becomes `allowlist`, and the allowlist is seeded with the
  **bot owner** resolved from Zulip (`ZulipAdapter.seed_bot_owner_dm_allowlist`,
  `zulip/policy.py::PolicyEngine.seed_dm_allowlist`). If the owner cannot be
  resolved, the allowlist stays **empty** — failing closed, so nobody can DM —
  and one warning names `ZULIP_OWNER_EMAIL` as the fix.
* `ZULIP_OBSERVE_GROUP` becomes on, so non-addressed stream messages are buffered
  as topic context and quoted into a later prompt. The buffer is bounded
  (`zulip/history.py::ObservedContextBuffer`) and, under this profile,
  conversation-scoped — only topics the bot was addressed in are kept
  (`zulip/history.py::AddressedTopicTracker`).
* `ZULIP_ACTIVITY_TRACE` becomes on: one bot-owned status message per run, edited
  in place.
* `ZULIP_APPROVAL_AUTHORITY` becomes `owner`: only the **bot owner** may decide
  an exec approval. A decision from anyone else is refused, stated in the topic
  and audited (`approval_rejected`) — and **not counted**, so the prompt stays
  open for the owner and the gateway's timeout still refuses an unanswered
  request. The owner is the same identity the DM allowlist is seeded from, so
  under this profile an unresolvable owner blocks **both** DMs and every
  approval decision until `ZULIP_OWNER_EMAIL` is set
  (`zulip/approval_outcomes.py::rejection_reason`,
  `zulip/adapter.py::ZulipAdapter.gate_approval_decision`).
* `ZULIP_APPROVAL_ON_TIMEOUT` becomes `deny`: an approval nobody answers is
  stated in the prompt's topic and audited with `timeout` as the decider. The
  **gateway** owns the approval timeout and refuses an unanswered request on
  every supported host, so this key changes what the install says and records,
  not what happens — no setting can make silence run a command
  (`zulip/settings.py::resolve_approval_on_timeout`).

**The stream posture does not move.** `ZULIP_GROUP_POLICY` stays `open`, so any
realm member who can mention the bot can also trigger it in a stream — exactly as
on an install with no profile. Setting the profile is **not** a substitute for
item 4 above.

An install **without** `ZULIP_PROFILE` is unaffected: the preset supplies a value
only for a knob the operator did not set, and only while the marker is present
(`zulip/runtime_scope.py::resolve_setting`). `tests/test_profile_gate.py` pins that
contract, and `docs/RECOMMENDED-PROFILE.md` is the full spec.
