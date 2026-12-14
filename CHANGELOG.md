# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [1.16.2] - 2026-12-14

1.16.1 removed two modules that no code imported, but an updater only replaces
the files in the new manifest — existing installs kept the old copies on disk.
This patch removes them from those installs and teaches the updater to prune
retired files from now on.

### Highlights
- **Upgrades now leave a clean tree:** the updater removes retired modules after a successful update, and the plugin removes any still present on its first start — only the explicitly retired file names, only regular files, never a symlink, a custom module or a user file. ([#335](https://github.com/niyazmft/zulip-hermes-integration/issues/335))

### Fixed
- **`admin_actions.py` and `fallback_reader.py` are pruned from existing
  installs.** `zulip/updater.py` gains `prune_retired_files()`, called after a
  verified update and from `register()` on process start. It deletes only the
  names in `RETIRED_FILES`, skips symlinks and non-regular files, and logs a
  best-effort failure without failing the update or the gateway.
- **Orphaned bytecode for a retired module is removed too**, so an updated tree
  does not look as if the module still exists.

### Internal
- **Pruning is covered by tests:** successful update, aborted update, idempotence,
  symlink refusal, orphaned `.pyc` removal, and the `register()` call site.

## [1.16.1] - 2026-12-14

A security-hardening release. It closes the remaining credential exfiltration paths around
uploads, approval prompts and traces; bounds the stable-topic registry and its per-message
relabel; and ties reaction-trigger authority to the owner-only approval posture. The two
read-amplification limits the plugin cannot remove are now written down as non-guarantees,
the parity matrix is reconciled with the sibling, and two shipped modules with no caller are
gone.

### Highlights
- **Credentials can no longer leave through an upload, a prompt or a trace:** inbound upload links are path-validated before the bot's authenticated request, outbound file bytes and names are scanned for known credentials, and approval prompts plus trace posts/edits are redacted. ([#329](https://github.com/niyazmft/zulip-hermes-integration/pull/329))
- **A topic flood no longer grows the stable-session registry without bound:** `live_holders` is capped, definite drops skip pre-resolution, and per-message origin relabel touches one lane instead of the whole routing index. ([#331](https://github.com/niyazmft/zulip-hermes-integration/pull/337))
- **A reaction confirms work only for the owner when approvals are owner-only:** under `ZULIP_APPROVAL_AUTHORITY=owner` — including the recommended profile — a coworker's reaction is ignored and audited, and an unresolved owner fails closed. ([#332](https://github.com/niyazmft/zulip-hermes-integration/pull/338))
- **The limits that remain are written down, and dead surface is gone:** `SECURITY.md` records history and platform-helper read amplification as non-guarantees, the parity matrix is reconciled with a six-month guard, and the two uncalled modules were removed. ([#333](https://github.com/niyazmft/zulip-hermes-integration/issues/333), [#334](https://github.com/niyazmft/zulip-hermes-integration/issues/334), [#335](https://github.com/niyazmft/zulip-hermes-integration/pull/340), [#326](https://github.com/niyazmft/zulip-hermes-integration/pull/341))

### Security
- **Inbound upload links are path-validated.** A crafted `/user_uploads/...` link with
  `..` segments could make `requests` normalise the path onto another same-origin
  Zulip endpoint and send the bot's authenticated `GET` there, with the response then
  handed to the agent as an attachment. Dot segments (raw or percent-encoded),
  backslashes, NULs, queries and fragments are now refused before the request
  (`zulip/media.py::fetch_upload`, `_is_plain_upload_path`).
- **Uploaded file contents are secret-scanned.** The name denylist could not see a
  credential copied to `report.csv`, so a file containing a known credential was
  uploaded. The already-open file is now scanned in bounded chunks (with overlap) and
  its basename checked; a hit is refused and audited with a rule token, never the
  value. SECURITY.md's documented non-guarantees are updated to match.
- **Exec-approval prompts and activity-trace posts/edits are redacted for known
  credentials** (`zulip/approvals.py`, `zulip/tracing.py`), closing the direct-SDK
  paths that bypassed `send()`; the upload basename is checked by the same scan.
- **DM policy now runs before plugin commands**, so a blocked DM cannot use
  `/pick-model`, `/streams`, `/user`, `/pin` or `/unpin`.
- **Group-policy-blocked senders no longer enter quoted context** (observed buffer and
  harvested history), and display names/topic labels are flattened before quoting.
- **Upload handling refuses non-regular files and does not block on a FIFO**; inbound
  attachment fetching is capped per message and in total bytes.
- **Audit rotation keeps the name it prunes**, so rotated files no longer accumulate
  forever; same-second rotations no longer overwrite each other.
- **Hardening:** state-file denylist entries, refused-upload audit reason tokens,
  session-keyed picker initiators (so a second `/model` in another topic cannot bind
  the first picker to the wrong user, and DM session rotation still resolves), Markdown-
  safe command arguments, profile-aware approval-authority fallback, user-lookup operand
  validation, and `BotWorkspace` containment via `Path.relative_to`.
- **The stable-topic registry is bounded and pre-resolution is gated (#331).**
  `live_holders` is capped at 5000 session-less rows per account, with the
  oldest evicted first; rows that own a gateway session are never evicted.
  The poll loop now resolves a conversation only for messages that can reach a
  turn (mention, onchar, slash command, soft gate, `onmessage`, reaction trigger
  or engaged follow-up), so unaddressed traffic can no longer mint persistent
  rows. Per-message origin relabel is lane-indexed instead of scanning the whole
  routing index.
- **Reaction triggers now follow `ZULIP_APPROVAL_AUTHORITY` (#332).** Under
  `owner` (and the recommended profile), only the bot owner's reaction may fire
  a configured trigger; a coworker's is ignored and audited, and an unresolved
  owner fails closed. The default `anyone` posture is unchanged.
- **Documented two read-amplification paths as explicit non-guarantees
  (#333, #334).** `SECURITY.md` now states that history harvest uses the bot's
  stream access (not the requester's), and that the platform read/write helpers
  run as the bot with no requester binding — the confused-deputy boundary is
  the gateway's tool policy. `AGENTS.md` tells the agent not to present harvested
  history as requester-visible or to use those helpers to exceed the requester's
  own access.

### Fixed
- **An oversized `ZULIP_STREAM_OVERRIDES` no longer raises `UnboundLocalError`.**
  The size guard called a helper defined below it; the defensive “ignore the
  bad value” path now actually ignores it.
- **Chat context counters are bounded.** `_message_counts` / `_last_message_time`
  grew with every rotated DM session; both are now bounded LRU maps, as are the
  per-stream topic cache and DM turn counters.
- **Background tasks are retained until completion**, so recovery and
  delete-event work cannot be garbage-collected mid-run, and the adapter owns
  the reference set it already used for coordinated turns.
- **The display-name cache no longer rewrites its file for every message.** An
  unchanged name is persisted at most once per refresh window; a changed name
  still writes immediately.
- **`safe_delete_temp_file` uses true path containment**, not a string prefix
  (`/tmp_evil` is no longer treated as inside `/tmp`).
- **Cleaned unused imports/locals and two undefined annotation names**
  (`Optional`, `Any`).

### Changed
- **Parity matrix reconciled with the sibling after Phases 2/3 (#326).**
  Fifteen status corrections, notes for the per-topic-session and CI-gate
  divergences, `last_reviewed` bumped to 2026-12-14, and new guards that fail
  when the review is older than six months or the capability set changes
  silently.

### Removed
- **Removed two shipped modules with no production caller (#335).**
  `zulip/admin_actions.py` duplicated `platform_api`'s read helpers and its
  stream CRUD had no caller at all; `zulip/fallback_reader.py` was only read by
  its own tests. Both leave `PLUGIN_FILES`, the layer map and `checksums.txt`.
  Existing installs may keep the files on disk after an update; nothing imports
  them.

### Docs
- **README and `AGENTS.md` were audited, not just appended to; the README was
  split.** Reaction authority, history/platform non-guarantees and helper
  permissions are stated once and cross-referenced; duplicated setup
  instructions and repeated soft-gate/observe detail were removed; the
  slash-command summary now matches the plugin; and the nine opt-in feature
  deep dives moved to `docs/FEATURES.md`, leaving the README an
  install-and-configure guide.

## [1.16.0] - 2026-12-13

This release finishes the decomposition of `zulip/adapter.py`, gives the config wizard the
one setting it could not change, and closes two isolation gaps: sticky-engagement settings
no longer leak between multiplexed Hermes profiles, and bot turns in one topic now queue
behind each other instead of interleaving. The adapter is 1,118 lines smaller, and every
extracted concern keeps a thin delegate with a test that a stale call fails loudly.

### Highlights
- **The wizard can finally set the posture:** `zulip config --wizard` asks the profile question first, so an existing install switches to `ZULIP_PROFILE=recommended` (or back to the legacy defaults) without hand-editing `.env`, and entries the new posture supplies are pruned so the file stays a list of real deviations. ([#299](https://github.com/niyazmft/zulip-hermes-integration/pull/325))
- **The adapter is a composition root again:** five I/O halves moved into focused modules, taking `zulip/adapter.py` from 3,315 to 2,197 lines, with 29 new ownership tests pinning that a stale call raises `AttributeError` rather than silently no-oping. ([#307](https://github.com/niyazmft/zulip-hermes-integration/issues/307), [#320](https://github.com/niyazmft/zulip-hermes-integration/pull/320), [#321](https://github.com/niyazmft/zulip-hermes-integration/pull/321), [#322](https://github.com/niyazmft/zulip-hermes-integration/pull/322), [#323](https://github.com/niyazmft/zulip-hermes-integration/pull/323), [#324](https://github.com/niyazmft/zulip-hermes-integration/pull/324))
- **One bot, one turn per topic:** a second message in a topic now waits behind the running turn instead of being steered into it, so two people in a shared topic cannot redirect each other's work. ([#306](https://github.com/niyazmft/zulip-hermes-integration/pull/306))
- **Engagement settings follow the active profile:** the five `ZULIP_ENGAGEMENT_*` settings resolve through the profile scope rather than the process environment, closing a leak between multiplexed profiles. ([#314](https://github.com/niyazmft/zulip-hermes-integration/pull/319))

### Added
- **The config wizard asks the posture.** It runs before the curated questions, accepts
  `recommended` or `off` (which removes the marker), measures the rest of the run against
  the chosen baseline, and prunes entries the new posture supplies verbatim. ([#299](https://github.com/niyazmft/zulip-hermes-integration/pull/325))
- **Bot turns serialize per topic on one host.** A message arriving while its topic is
  mid-run joins that topic's FIFO queue instead of steering the active turn. ([#306](https://github.com/niyazmft/zulip-hermes-integration/pull/306))

### Fixed
- **Sticky-engagement settings no longer read `os.getenv`.** Mode, scope, TTL, scan
  interval and the expiry notice all resolve through `runtime_scope`, so two profiles served
  by one gateway process no longer share one profile's values. ([#314](https://github.com/niyazmft/zulip-hermes-integration/pull/319))
- **The manifest declares `zulip` as a `python_dependency`.** A fresh install is told about
  the SDK it needs instead of failing at import time. ([#304](https://github.com/niyazmft/zulip-hermes-integration/pull/304))

### Docs
- **README and `docs/RECOMMENDED-PROFILE.md` document the wizard posture question**, the
  pruning rule, and the fact that switching back to the legacy defaults is supported. The
  *Locked design decisions* table names the wizard path now that it exists.

### Internal
- **Epic #307 is complete.** Picker I/O (`picker_io.py`), reaction-trigger I/O
  (`reaction_io.py`), history fetch and owner seeding (`history_fetch.py`), engagement I/O
  (`engagement_io.py`) and topic-session commands (`topic_commands.py`) each own their
  behaviour and take the adapter as an opaque collaborator. ([#320](https://github.com/niyazmft/zulip-hermes-integration/pull/320), [#321](https://github.com/niyazmft/zulip-hermes-integration/pull/321), [#322](https://github.com/niyazmft/zulip-hermes-integration/pull/322), [#323](https://github.com/niyazmft/zulip-hermes-integration/pull/323), [#324](https://github.com/niyazmft/zulip-hermes-integration/pull/324))
- **Dead code and hygiene cleanup.** Duplicate assignment, unused updater scaffolding,
  unreachable markdown chunking/table helpers, an undefined annotation and two logger
  idioms. ([#313](https://github.com/niyazmft/zulip-hermes-integration/pull/316))
- **`can_dm` is a one-line view of `check_dm`.** The duplicated four-mode switch is gone, so
  a new mode cannot silently diverge between the two paths. ([#315](https://github.com/niyazmft/zulip-hermes-integration/pull/318))
- **Private vulnerability reporting is enabled** for the repository, matching what
  `SECURITY.md` asks reporters to use. ([#317](https://github.com/niyazmft/zulip-hermes-integration/issues/317))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — [#304](https://github.com/niyazmft/zulip-hermes-integration/pull/304), [#318](https://github.com/niyazmft/zulip-hermes-integration/pull/318), [#319](https://github.com/niyazmft/zulip-hermes-integration/pull/319), [#320](https://github.com/niyazmft/zulip-hermes-integration/pull/320), [#321](https://github.com/niyazmft/zulip-hermes-integration/pull/321), [#322](https://github.com/niyazmft/zulip-hermes-integration/pull/322), [#323](https://github.com/niyazmft/zulip-hermes-integration/pull/323), [#324](https://github.com/niyazmft/zulip-hermes-integration/pull/324), [#325](https://github.com/niyazmft/zulip-hermes-integration/pull/325)
- [@henss](https://github.com/henss) — [#306](https://github.com/niyazmft/zulip-hermes-integration/pull/306)
- [@jamesyshd19-cmyk](https://github.com/jamesyshd19-cmyk) — [#316](https://github.com/niyazmft/zulip-hermes-integration/pull/316)

## [1.15.2] - 2026-10-31

A one-line release with a diagnostic purpose. A plugin command is answered before the
gateway dispatches, so `/streams`, `/pin` and the rest wrote nothing at all to
`gateway.log` -- and a working reply became indistinguishable from a message that never
arrived, which is how a healthy bot got investigated as a broken one.

### Highlights
- **Plugin commands are visible in `gateway.log`.** A command now logs its name and a masked sender where it used to log nothing, so a reply that was answered directly can be told apart from one that was never received -- the arguments are never logged, and a command the plugin does not own is not claimed.

### Internal
- **Plugin commands leave a trace in `gateway.log`.** A command is answered before the gateway dispatches, so `/streams`, `/pin` and the rest produced none of the `inbound message` / `response ready` lines a turn does; a working reply was indistinguishable from a message that never arrived. The command name is logged, never its arguments, and a command the plugin does not own is not logged at all.

## [1.15.1] - 2026-10-31

A patch release about believing your own verification. The compatibility gate was
reading the host version from installed metadata, so a container-flattened install
that reports `0.0.0` was rejected as below the declared floor -- a supported host
failing a check that claimed to support it. Fixing that exposed how unreliable the
hand-run device check was, so it is a script now, and the two dependencies that
were quietly wrong (`PyYAML` for the config view, the Zulip SDK for setup) are
either unnecessary or installable where a person can see it.

### Highlights
- **A gate that grades the real host:** an install that records `0.0.0` in its dist-info no longer reads as an unsupported Hermes -- the gate falls back to the host's own `hermes --version`, and an unstamped install is reported as unknown rather than below the floor.
- **Device checks that can be trusted:** one command stages the working tree on a device, runs the real-host gate there, cross-checks the version it detected, and names which of the four host/plugin cells the device is in -- replacing a hand run that produced four confident false passes in one afternoon.
- **Two dependencies that stopped being problems:** `config.sh --advanced` reads the manifest without PyYAML, so a host shipping only `ruamel.yaml` still lists every knob, and setup offers once to install the Zulip SDK into the interpreter the gateway itself runs from.

### Added
- **Two test devices are now verifiable in one command.** `scripts/verify_device.sh` stages the working tree on a device, runs the real-host gate there, cross-checks the host version it detects against `hermes --version`, and names the state the device is in (`host new/old`, `plugin new/old`); `--matrix` covers both fixtures, and `docs/DEVICE-MATRIX.md` explains the four cells and why one device deliberately stays behind.
- **Setup offers to install the Zulip SDK.** When it is not importable, `hermes gateway setup` asks once (default yes), installs into the interpreter the gateway itself runs from, re-probes, and continues if the install fails. One call site, never at import.

### Fixed
- **The compatibility gate no longer grades a placeholder version.** `scripts/check_compat.py` read the host version from installed metadata, and an editable or container-flattened install reports `0.0.0` (lab-hermes does), so a supported host was rejected as below the declared floor. It now falls back to `hermes --version` and treats an unstamped install as unknown rather than as an incompatibility.
- **`config.sh --advanced` no longer needs PyYAML.** The manifest is read directly when `import yaml` fails, so a host that ships only `ruamel.yaml` still lists every declared knob.
- **`zulip config` shows the profile.** `ZULIP_PROFILE` — the one setting that decides every other row — was visible only under `--advanced`. It is the first row of the curated view now, with its value and source.
- **`ZULIP_QUEUE_MAX_ACTIVE_SECONDS` is declared.** It was read by the adapter and documented nowhere; the manifest-parity scanner now follows `resolve_int_setting`, so the knob reaches setup and `--advanced`.

### Docs
- **One owner per claim.** `README.md` is an introduction again: the six decisions that matter plus pointers to `.env.example` (the annotated reference) and `config.sh --advanced` (the effective view). The 143-line duplicated environment table is gone.
- **`.env.example` is the annotated reference**, and now lists every declared knob, including the four it was missing.
- **`AGENTS.md` documents the picker commands** and states that a picker reply is not a message; its gateway table gains the 0.21.4 row for the host's own approval-timeout notice.
- **Every doc is linked from the README**, including `docs/DEVICE-MATRIX.md`, `docs/PARITY.md` and `docs/STABLE-TOPIC-SESSIONS.md`, which nothing referred to.

### Internal
- `tests/test_doc_surface.py` ties the documentation set together: declared knobs must appear in `.env.example`, every `docs/*.md` must be linked from the README, and every command the plugin answers must be named in `AGENTS.md`.

## [1.15.0] - 2026-10-28

Two surfaces got a better shape this release: **what a person chooses**, and **what the model is told**. Choosing a model or a reasoning level is now a row of buttons in the conversation rather than a command whose syntax you have to remember, and the instruction block is split so an operator can trim domain guidance without being able to remove the rules that make replies work. Alongside them, the status board can finally say how much context a turn carried.

The #289 host limitation is unchanged and still applies: on a gateway at or below v0.22.5 a background result for a session created before the upgrade can be refused with `admission_conflict`. The plugin refreshes the stored origin's display labels to keep those sessions deliverable, but a topic renamed with no message in between, and a second speaker in a shared topic, still need the host fix (upstream [NousResearch/hermes-agent#142402](https://github.com/NousResearch/hermes-agent/issues/142402)).

### Highlights
- **A choice is a button, not a syntax to remember:** bare `/model` renders a provider → model picker and `/pick-model` brings the same form to the paths the host's hook does not cover, while `/reasoning` and `/fast` render flat one-tap rows — all initiator-only, single-use, expiring after ten minutes, with every page turn replacing the form it supersedes. ([#192](https://github.com/niyazmft/zulip-hermes-integration/issues/192), [#193](https://github.com/niyazmft/zulip-hermes-integration/issues/193))
- **The prompt is split into a core no preset can shrink and sections a preset may drop:** identity, how a reply is produced, how a message reaches you and how topics work are a fixed tuple that no preset value can address, everything else is selectable, `ZULIP_PROMPT_PRESET` picks `off`/`full`/`lean`, and the static text is rendered as a byte-stable prefix so a provider can cache it across turns. ([#223](https://github.com/niyazmft/zulip-hermes-integration/issues/223))
- **A turn now says how much context the model was asked to carry:** the status board shows one line of quoted-history and observed-context characters plus an approximate token count, and tells a harvest that found nothing apart from one that timed out or failed — counts and outcomes only, never a message body. ([#225](https://github.com/niyazmft/zulip-hermes-integration/issues/225))

### Added
- **`/reasoning` and `/fast` render one-tap buttons instead of a text status card.** Both commands already had a fixed, short set of choices and the gateway already exposed `send_choice_picker`, so Zulip was the last chat adapter leaving that on the table. The hook shares #192's plumbing outright — same token shape (`cp:` page, `cg:` choice, `cx:` cancel), same registry rules (initiator-only, single-use, 10-minute TTL, bounded), same delete-and-repost flow — and differs only in the shape of the form: one heading taken from the gateway's own `title`, one button per choice with `✓` on the current value, and no navigation row unless a list ever exceeds twelve. The values and labels come from the gateway, so nothing is hard-coded here, and `on_choice_selected` performs the change: the plugin applies nothing itself. A failed send returns `success=False` so the gateway keeps its own text status card — this hook deliberately has no custom fallback — and typed `/reasoning <level>` / `/fast <mode>` never enter the picker path at all. ([#193](https://github.com/niyazmft/zulip-hermes-integration/issues/193))
- **Bare `/model` renders an interactive picker on Zulip, and `/pick-model` brings the same picker to hosts that do not call the hook.** A wall of text is a poor way to choose among dozens of models, and Zulip's `zform` widget only offers buttons — so the picker is a paginated drill-down: providers at ten per page, then that provider's models at nine per page, with `✓` on the current one, `◀`/`▶` navigation, `Back to providers` and `Cancel`. Provider and model data is the gateway's own listing (`list_picker_providers`), so nothing is hard-coded here, and the switch itself runs through the gateway's existing callback — the plugin never sets a model. Every reply token (`mp:`, `mm:`, `mg:`, `mx:`) is consumed in the inbound gate before the session queue and before dispatch, so a button click can never reach the agent as chat. Pickers are **initiator-only**, **single-use** and expire after ten minutes, each page turn deletes the form it replaces (zform cannot be edited in place, and two live forms would be two switches), and a widget send that fails returns `success=False` so the gateway posts its native text listing instead — with `/pick-model` falling back to an actionable `Reply /model <provider>/<model>` list of its own. ([#192](https://github.com/niyazmft/zulip-hermes-integration/issues/192))
- **The prompt surface is split into a core no preset can shrink and sections a preset may drop.** One large block of instructions was re-sent every turn with no line between *product behaviour* and *domain guidance*, so an operator could not trim the second without risking the first — and the risk is not cosmetic: a prompt missing the addressing or threading rule produces a bot that answers the wrong message or answers outside its topic. `zulip/prompt.py` makes the split structural: `CORE` is a fixed tuple holding exactly identity, how a reply is produced, how a message reaches you and how topics work, and `SECTIONS` is the addressable set (`domain`, `repos`, `tooling`, `formatting`) that a preset selects from. The core is not addressable by a preset at all, so no preset value can reach it, and the suite renders every preset and asserts the core verbatim. The static text is emitted as a byte-stable prefix with any dynamic content after it — nothing in it may carry a timestamp, message id or per-turn count — so a provider that caches prompt prefixes can cache it across turns. `ZULIP_PROMPT_PRESET` selects `off` (the default, which renders nothing and leaves the turn byte-identical to before), `full` (the complete set) or `lean` (core plus what a chat-shaped bot needs); an unknown value warns once and falls back to `full`, never to `lean`, because degrading to the trimmed set would withhold guidance nobody chose to drop. It resolves through the same profile gate as every other preset knob, at call time, and rendering goes through `channel_context` — the one per-turn text channel that survives native admission. Changing it never touches delivery, addressing, threading, reactions, chunking or approvals: those live in the adapter, not in the prompt. ([#223](https://github.com/niyazmft/zulip-hermes-integration/issues/223))
- **The status board can say how much context the model was asked to carry.** The numbers already existed at the moment a turn is dispatched — `zulip/history.py` bounds both quoted blocks — but nothing surfaced them, so "the bot gave a thin answer" and "the bot ignored what I said" were unresolvable from the room: an owner could not tell an empty harvest (a fact about the conversation) from one that hit its cap or timed out (a fact about our behaviour). The trace now records one line per turn, measured on the rendered block body and never on its text — `context: history 1,204 chars · observed 380 chars (3 msgs) · ~396 tok` — carried from `_quoted_topic_history` to `start_trace` as counts on the adapter stamp, because `metadata` cannot cross native admission. A block that was not injected is omitted rather than shown as zero, so a turn that harvested nothing leaves the board exactly as short as it was; a harvest that was *attempted* and produced nothing is labelled with **which** way it failed (`empty`, `timed out`, `failed`), because a slow realm is not an empty one. Approximate tokens are labelled approximate on purpose: no tokenizer ships here, and a precise-looking wrong number is worse than an honest estimate. Measurement is best-effort by contract — a report that cannot be read leaves the board unchanged rather than delaying or breaking the trace. ([#225](https://github.com/niyazmft/zulip-hermes-integration/issues/225))

### Docs
- **The prompt presets are documented, including what a trimmed one drops.** `docs/PROMPT-PRESETS.md` sits beside [the profile spec](docs/RECOMMENDED-PROFILE.md) and states the split plainly: what the four non-removable core rules are and what each one fixes in place, the three presets with `lean`'s two dropped sections named, the precedence and call-time resolution, and the honest caveat that the text lands in the user turn rather than the system prompt because the gateway owns that surface. It closes with the runnable way to verify — `off` is a no-op, `lean` shrinks the block, `render_static()` prints exactly what is sent — and a table of the ten tests that hold the document true. Ten drift guards in `tests/test_prompt_docs.py` fail CI if a preset or section is added without being documented, so the page cannot quietly become wrong. ([#223](https://github.com/niyazmft/zulip-hermes-integration/issues/223))

## [1.13.1] - 2026-10-27

A patch release for one reason. **v1.13.0 refuses every inbound message on a host whose native admission closed the metadata contract**, and an installed copy could not get the fix that was already merged: it still reported `1.13.0`, and the updater compares against the GitHub release tag, so every check answered `✅ Already up to date.` while the bot answered nothing. This release exists to cut the tag that carries it. If you are on v1.13.0 and the bot is silent in every stream and DM, upgrading is the whole fix; hosts that were already working see only the trace and board changes below.

### Highlights
- **The bot answers again on hosts whose native admission closed the metadata contract:** the adapter's context no longer rides `MessageEvent.metadata`, which the host's native session authority refuses wholesale because it accepts only the WhatsApp adapter's keys; it now rides the event as `_zulip_meta` and the topic also goes on the session source, so a stream and each of its topics keep their own route, delivery-audit and queue keys after admission instead of collapsing onto one chat-only key. ([#288](https://github.com/niyazmft/zulip-hermes-integration/pull/288), [#290](https://github.com/niyazmft/zulip-hermes-integration/issues/290))
- **The activity trace records its checkpoints, and a board can always be closed out:** the live-adapter registry is now a process-global slot that every module namespace shares, flushes hop onto the trace's owning loop with `call_soon_threadsafe` instead of failing on the hook's thread, durable records are keyed per board so a second run cannot overwrite the first one's message id, and a board rotates onto a fresh message before Zulip's 600-second edit window closes so an outcome is never invisible. ([#273](https://github.com/niyazmft/zulip-hermes-integration/issues/273), [#274](https://github.com/niyazmft/zulip-hermes-integration/pull/274))
- **One host limitation travels with this release, and it is a host fix that closes it:** on a gateway at or below v0.22.5 a background result for a session created *before* the upgrade can still be refused with `admission_conflict`. Refreshing the stored origin's display labels keeps those sessions deliverable, and `ZULIP_ORIGIN_LABEL_REFRESH=0` turns that off; a topic renamed with no message in between, and a second speaker in a shared topic, remain broken until the host stops treating display labels as route identity. ([#289](https://github.com/niyazmft/zulip-hermes-integration/issues/289), upstream [#142402](https://github.com/NousResearch/hermes-agent/issues/142402))

### Fixed
- **Every inbound message is admitted again on hosts whose native admission closed the metadata contract.** The host's native session authority accepts only the WhatsApp adapter's metadata keys and refuses the whole event otherwise (`gateway.session_envelope._native_metadata` → `invalid_params`), so the topic, stream id and turn counters this adapter stamped on `MessageEvent.metadata` refused every stream and DM message before it was stored — nothing to retry, and the sender only saw the refusal notice. The adapter's context now rides the event as `_zulip_meta`, the topic also goes on the session source, which is serialized across admission, and `outbound.route_metadata()` is the single place the route is rebuilt from the stamp or the source — so trace, delivery-audit and queue keys keep their per-topic identity, and a stream's topics do not collapse onto one chat-only key after admission. The soft gate's tag moves with it: under `ZULIP_SOFT_GATE` an unaddressed stream message now carries `[Not addressed to you - observed stream traffic; answer only if it plainly needs you]` in the turn context — a host field that survives admission — so watching a stream still differs from being asked.
- **The activity trace records its checkpoints again.** The progressive board posted a bare `**Working**` and every step was dropped: the live-adapter registry was a plain per-module `WeakSet`, and the plugin is imported under more than one module namespace, so the sync `post_tool_call` hook and the `zulip_progress` tool iterated an empty set while the adapter sat in another copy's (`adapters=0` in the diagnostic log). The registry now lives in a process-global slot every copy shares. Flushes could also not be scheduled from the hook's thread at all — `asyncio.get_running_loop()` raises there — so `ActivityTrace` captures its owning loop at creation and hops onto it with `call_soon_threadsafe`, and a coalesced edit can finally be applied mid-run. And under stable topic sessions the session identity is an opaque conversation id, not the human topic name: the trace is keyed on that id (names are aliases only), the route alias registers it, and a reply sent under it counts as a reply instead of ending the board with `no reply sent`. ([#273](https://github.com/niyazmft/zulip-hermes-integration/issues/273), [#272](https://github.com/niyazmft/zulip-hermes-integration/issues/272))
- **A status board can no longer be orphaned, and a long run can always be finalized.** Durable records were keyed by chat and topic, so the next run in a topic overwrote the previous run's message id and startup recovery could not close the orphan it left behind; records are now keyed per board, recovery closes every one it finds, and a refused edit posts the `Cancelled` notice instead of only logging. The board also no longer outlives Zulip's message-edit window (600 s by default): it rotates onto a fresh message every `ZULIP_TRACE_BOARD_TTL` seconds (default 420, `0` disables), the old board is closed as "continued", and the durable record moves with it. A terminal edit that is refused anyway is posted as a new message, so an outcome is never invisible — while a transient edit failure no longer posts a duplicate board next to one that is still editable.

## [1.13.0] - 2026-10-18

This release is about the failure paths that looked like success. A version check that could not reach GitHub printed "Already up to date"; an answered run was also reported as "run ended without a reply"; a mention the server flagged was handed to the agent unstripped and logged at debug. Each of those is now a distinct, visible fact — and the same discipline was turned on the compatibility gate, whose own fatal paths are now proven to fire. Alongside it, a file a user uploads finally reaches the agent as a file, a message the gateway missed while it was down is caught up in its own topic, and the client path notices when it has gone deaf.

### Highlights
- **A failure can no longer wear the reassuring answer:** the self-updater separates "nothing newer" from "the lookup did not answer" and exits `3` instead of printing "Already up to date"; the delivery audit keys dispatch and delivery on the same session, so an answered run is not also reported as "run ended without a reply"; and a mention the server flagged but our matcher could not find is surfaced at WARNING and stripped instead of passed through. ([#264](https://github.com/niyazmft/zulip-hermes-integration/issues/264), [#272](https://github.com/niyazmft/zulip-hermes-integration/issues/272), [#226](https://github.com/niyazmft/zulip-hermes-integration/issues/226))
- **A file a user uploads reaches the agent as a file:** inbound uploads are extracted from the live message only, fetched same-site without following redirects, size-capped before and after reading, and cached where the host caches media — so an image is attached to the model's turn and any other file's path is named to the agent. ([#271](https://github.com/niyazmft/zulip-hermes-integration/issues/271))
- **A message the gateway missed is caught up, in its own topic:** startup recovery now scans addressed stream traffic as well as DMs, preserves `stream_id` and the topic, claims the poll loop's dedupe key before dispatching, bounds the pass, and logs why it skipped — so a missed @mention is answered once, where it was written. ([#220](https://github.com/niyazmft/zulip-hermes-integration/issues/220), [#227](https://github.com/niyazmft/zulip-hermes-integration/issues/227))
- **The client path notices when it is deaf:** registration retries are jittered instead of lining up across a restart storm, a poll loop that is alive but no longer reading forces re-registration rather than waiting forever, and a rate-limit hint is honoured as its own condition instead of a generic error. ([#224](https://github.com/niyazmft/zulip-hermes-integration/issues/224))
- **The compatibility gate now checks namespaces, and its own failure paths:** the plugin's command names are compared against the host's own registry, so a shadowing command fails the build naming it (`reasoning` and `fast` were already host-owned), and every fatal path of the gate is proven to fire rather than assumed. ([#251](https://github.com/niyazmft/zulip-hermes-integration/issues/251), [#250](https://github.com/niyazmft/zulip-hermes-integration/issues/250))

### Added
- **A file a user uploads now reaches the agent as a file.** Inbound uploads were never downloaded: `extract_upload_urls` and `download_upload` existed and nothing called them, so a screenshot arrived as `[image.jpeg](/user_uploads/…)` — a server path the host resolved under the profile folder — and the vision tool answered "media file not found". The inbound path now extracts upload links from the **live** message only (never from the quoted-history block), fetches them with the bot's own credentials and refuses anything that is not the configured site (another scheme, another host, a protocol-relative link, a redirect), enforces `ZULIP_MEDIA_MAX_MB` against both the declared and the actual size, and hands the bytes to the host's media cache (`gateway.platforms.base.cache_media_bytes`, present at the declared floor) so an image is attached to the model's turn and any other file's path is named to the agent. The extraction pattern now matches Markdown — the plugin never asks Zulip for `apply_markdown` — so the closing `)` of a link no longer becomes part of the path and 404s. A refused or failed upload adds one line to the turn, so the agent can say why it has no file instead of meeting a dead link. ([#271](https://github.com/niyazmft/zulip-hermes-integration/issues/271))

### Fixed
- **An answered run is no longer also reported as "run ended without a reply".** The delivery audit arms a key on dispatch and checks it on delivery, and the two sides derived that key from different metadata: dispatch from the event metadata, which carries the topic **name**, and delivery from the gateway's send metadata, whose `thread_id` is the session identity — the stable topic-session conversation id when `ZULIP_TOPIC_SESSIONS` is on, and empty when it is off. Every answered run therefore also recorded `deliver_empty`, posted the silent-run notice and replaced its ✅ with ⚠️, in **both** configurations: the host never puts a topic name in send metadata, so a topic fallback on the dispatch side could never agree with it. Both sides now call one `inbound_queue.route_key`, whose only component is the session's `thread_id`; the topic label is never read, so the two cannot drift apart again. Genuinely silent runs are still reported. ([#272](https://github.com/niyazmft/zulip-hermes-integration/issues/272))

- **A version check that failed is no longer reported as "Already up to date".** The release lookup returned `None` both for "the latest release is not newer" and for "the lookup did not answer", so `zulip update --check-only` printed the reassuring answer and exited `0` when GitHub had not been reached at all — a rate limit, a DNS failure, a proxy, a 5xx. The two facts now have two values (`UpdateCheck.status`: `update`, `current`, `failed`), the failure is printed to **stdout** with its reason rather than only to `logger.warning`, and it exits **3**, so `update.sh`, cron and CI can tell "checked, nothing newer" from "could not check". The connect-time notifier warns on a failed lookup instead of silently deciding there is no update, and never claims an update exists when it does not know. An incomplete install is still reported as incomplete (exit `2`) whatever the lookup did: the integrity answer does not depend on the network. ([#264](https://github.com/niyazmft/zulip-hermes-integration/issues/264))

### Internal
- **Release pages are short and reader-first, and their highlights are written rather than derived.** The body leads with the version, a one-paragraph summary, themed `**Highlights**` and a scale line; the curated prose and GitHub's generated PR list sit in collapsed `<details>` sections, closing with links to the rendered changelog, the raw Markdown and the compare range. A missing `### Highlights` block is an error, and the suite enforces a floor on highlight length and a ceiling on the visible page. v1.10.0, v1.10.1, v1.11.0 and v1.12.0 were regenerated. ([#265](https://github.com/niyazmft/zulip-hermes-integration/issues/265), [#266](https://github.com/niyazmft/zulip-hermes-integration/pull/266), [#267](https://github.com/niyazmft/zulip-hermes-integration/issues/267), [#268](https://github.com/niyazmft/zulip-hermes-integration/pull/268))
- **Every release now credits every contributor.** v1.5.0, v1.6.0, v1.7.0 and v1.8.0 mentioned no contributor at all, so @jamie-dit's v1.8.0 contribution was credited nowhere on its page; all four gained a `### Contributors` section and a compare link, and a re-audit of all 13 releases against GitHub's own `by @user` record reports no missing author. ([#267](https://github.com/niyazmft/zulip-hermes-integration/issues/267), [#268](https://github.com/niyazmft/zulip-hermes-integration/pull/268))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — every PR in this range ([#266](https://github.com/niyazmft/zulip-hermes-integration/pull/266), [#268](https://github.com/niyazmft/zulip-hermes-integration/pull/268), [#270](https://github.com/niyazmft/zulip-hermes-integration/pull/270), [#275](https://github.com/niyazmft/zulip-hermes-integration/pull/275), [#276](https://github.com/niyazmft/zulip-hermes-integration/pull/276), [#277](https://github.com/niyazmft/zulip-hermes-integration/pull/277), [#278](https://github.com/niyazmft/zulip-hermes-integration/pull/278), [#279](https://github.com/niyazmft/zulip-hermes-integration/pull/279), [#280](https://github.com/niyazmft/zulip-hermes-integration/pull/280), [#281](https://github.com/niyazmft/zulip-hermes-integration/pull/281), [#282](https://github.com/niyazmft/zulip-hermes-integration/pull/282), [#283](https://github.com/niyazmft/zulip-hermes-integration/pull/283), [#284](https://github.com/niyazmft/zulip-hermes-integration/pull/284), [#285](https://github.com/niyazmft/zulip-hermes-integration/pull/285))

## [1.12.0] - 2026-10-07

Approvals became the milestone's subject because they are where a chat surface
touches the operator's host: a prompt is posted into a shared topic, runs a
command with the operator's credentials, and until now anyone who could read that
topic could answer it. This release closes that, records every decision, and
makes what silence means an explicit promise — while a stream bot's own traffic
can no longer keep a conversation alive, and a slash command can no longer be
swallowed before the gateway that owns it sees it.

### Highlights
- **Approvals are owned, and every decision is on the record:** `ZULIP_APPROVAL_AUTHORITY=owner` refuses a decision from anyone but the bot owner, states the refusal in the topic and does not count it, so the prompt stays open for the owner; every resolved approval is audited with its choice, its decider and the request id minted for the prompt; and `ZULIP_APPROVAL_ON_TIMEOUT=deny` posts one refusal line where the host posts no timeout notice of its own. ([#228](https://github.com/niyazmft/zulip-hermes-integration/issues/228), [#262](https://github.com/niyazmft/zulip-hermes-integration/pull/262), [#222](https://github.com/niyazmft/zulip-hermes-integration/issues/222), [#261](https://github.com/niyazmft/zulip-hermes-integration/pull/261))
- **A failed or empty turn no longer ends in silence:** a run the gateway reports as FAILURE or CANCELLED corrects the ✅ it was given and marks ⚠️, and a run that delivered nothing posts one short line in its own route instead of leaving the room with a tick and no answer. ([#219](https://github.com/niyazmft/zulip-hermes-integration/issues/219), [#257](https://github.com/niyazmft/zulip-hermes-integration/pull/257))
- **A conversation cannot be kept alive by traffic that was never addressed to us:** another bot's message in an engaged topic is no longer accepted *because* the topic is engaged, and can never refresh the idle TTL — so a window opened by a human cannot outlive them. ([#221](https://github.com/niyazmft/zulip-hermes-integration/issues/221), [#258](https://github.com/niyazmft/zulip-hermes-integration/pull/258))
- **A slash command is not conversation:** `/approve`, `/deny`, `/model` and every other gateway-native command now reach the gateway from a mention-gated stream — the fix that made the exec-approval buttons work under the recommended profile — while the sender rate limit, the stream filter, group policy and stream policy keep their order and their effect. ([#259](https://github.com/niyazmft/zulip-hermes-integration/issues/259), [#260](https://github.com/niyazmft/zulip-hermes-integration/pull/260))

### Added
- **Owner-only exec approvals.** `ZULIP_APPROVAL_AUTHORITY=owner` — the recommended profile's value — refuses a decision from anyone but the bot owner: it is stated in the topic, audited with the decider, and **not counted**, so the prompt stays open for the owner and the unanswered-approval default still applies. A refusal is enforced on the inbound path a decision already takes, so the button path and the plain-text fallback cannot differ, and it holds on gateways that never render a widget. The owner identity is the one the DM allowlist is seeded from (`bot_owner_id` fetched from Zulip, or the explicit `ZULIP_OWNER_EMAIL`); with none resolvable the feature fails closed — nobody may decide — and both the startup log and the room name the setting that fixes it. ([#228](https://github.com/niyazmft/zulip-hermes-integration/issues/228), [#262](https://github.com/niyazmft/zulip-hermes-integration/pull/262))
- **Approval outcomes are recorded, and a refusal can be stated.** Every resolved exec approval now lands in the audit log with its choice, its decider (the person who clicked, or `timeout` / `policy` / `cancelled` / `undelivered`) and the request id minted for the prompt, so "who let this run, and did anyone?" is a lookup rather than a guess. `ZULIP_APPROVAL_ON_TIMEOUT=deny` — also the recommended profile's value — additionally posts one refusal line in the prompt's own topic where the host posts no timeout notice of its own (hosts below 0.21.4), and stays quiet where it does. ([#222](https://github.com/niyazmft/zulip-hermes-integration/issues/222), [#261](https://github.com/niyazmft/zulip-hermes-integration/pull/261))

### Fixed
- **A turn that failed, or that produced nothing, no longer ends in silence.** A run the gateway reports as FAILURE or CANCELLED corrects the ✅ it was given and marks ⚠️, and a run that delivered nothing posts one short line in its own route instead of leaving the room with a tick and no answer. ([#219](https://github.com/niyazmft/zulip-hermes-integration/issues/219), [#257](https://github.com/niyazmft/zulip-hermes-integration/pull/257))
- **Another bot's traffic can no longer keep a topic engaged.** Sticky engagement accepted any message in an engaged topic and refreshed its idle TTL, so a second bot answering there kept the window open with traffic that was never addressed to us — outliving the human who opened it. A bot sender is now skipped by a pure sender check (our own identity, or the realm's `<name>-bot@…` address convention): not accepted *because* the topic is engaged, and never allowed to refresh the TTL. A loop-prevention invariant, deliberately not configurable. ([#221](https://github.com/niyazmft/zulip-hermes-integration/issues/221), [#258](https://github.com/niyazmft/zulip-hermes-integration/pull/258))
- **A slash command in a mention-gated stream never reached the gateway.** The trigger gate sits before the command interception, so `/approve`, `/deny`, `/model`, `/help` and every other gateway-native command sent in a mention-gated stream was dropped before the host that owns it saw it. Under the recommended profile that made the exec-approval buttons dead: a click sends an ordinary `/approve` or `/deny` from the clicker, so the window lapsed into a refusal as if nobody had answered. A command is not conversation — it now bypasses the *trigger* gate only, while the sender rate limit, the stream filter, group policy and stream policy keep their order and their effect, and slash-command authorization stays the host's. ([#259](https://github.com/niyazmft/zulip-hermes-integration/issues/259), [#260](https://github.com/niyazmft/zulip-hermes-integration/pull/260))

### Docs
- The two new approval keys are documented where an operator will look for them: a `## Exec Approvals` section and both rows of the environment reference in `README.md`, the opt-in behaviour table in `AGENTS.md`, the parity matrix, `.env.example`, and the recommended-profile spec — which also states plainly that the gateway owns the approval timeout and refuses an unanswered request either way, so no setting can make silence run a command.
- Local deployment-target names were removed from the changelog and from test comments, so the repository describes the environment rather than somebody's box. ([#254](https://github.com/niyazmft/zulip-hermes-integration/pull/254))

### Internal
- `CONTRIBUTING.md § Rules That Bite` gained class 9 — *state kept alive by traffic that was never addressed to us* — with the engagement loop as its first instance and the new tests named as partial coverage; the recommended-profile preset tables gained both approval knobs. ([#258](https://github.com/niyazmft/zulip-hermes-integration/pull/258))
- The suite now fails when `zulip/plugin.yaml` or `CHANGELOG.md` states a version other than `zulip/version.py::__version__`, which is the source of truth. ([#256](https://github.com/niyazmft/zulip-hermes-integration/pull/256))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — [#254](https://github.com/niyazmft/zulip-hermes-integration/pull/254), [#256](https://github.com/niyazmft/zulip-hermes-integration/pull/256), [#257](https://github.com/niyazmft/zulip-hermes-integration/pull/257), [#258](https://github.com/niyazmft/zulip-hermes-integration/pull/258), [#260](https://github.com/niyazmft/zulip-hermes-integration/pull/260), [#261](https://github.com/niyazmft/zulip-hermes-integration/pull/261), [#262](https://github.com/niyazmft/zulip-hermes-integration/pull/262)

## [1.11.0] - 2026-10-06

### Highlights
- **`ZULIP_PROFILE=recommended` switches on the whole product in one line:** mention-gated streams, a DM allowlist seeded from the bot owner, sticky topic engagement, history context, the activity trace and reaction triggers — resolved as **env > preset > default**, so an explicit `ZULIP_*` still wins and an install that has never heard of the key behaves exactly as it did before. ([#237](https://github.com/niyazmft/zulip-hermes-integration/pull/237), [#238](https://github.com/niyazmft/zulip-hermes-integration/pull/238), [#245](https://github.com/niyazmft/zulip-hermes-integration/pull/245))
- **“What is this bot actually set to?” is now answerable:** `zulip config` prints the effective value of every knob *and* which layer supplied it, the installer asks one recommended-setup question instead of presenting every knob, and the owner's Zulip ID is seeded into the DM allowlist so an allowlisted DM policy cannot lock the owner out of their own bot. ([#245](https://github.com/niyazmft/zulip-hermes-integration/pull/245), [#240](https://github.com/niyazmft/zulip-hermes-integration/pull/240), [#239](https://github.com/niyazmft/zulip-hermes-integration/pull/239))
- **Observation, not eavesdropping:** `ZULIP_OBSERVE_GROUP` buffers non-addressed stream messages as bounded per-topic context, so "what did I miss?" is answered from evidence rather than from a guess. ([#246](https://github.com/niyazmft/zulip-hermes-integration/pull/246))
- **Updates and compatibility got honest:** `update.sh` no longer claims a restart that never happened and now ships inside the package; topic sessions are rename-proof, so renaming a topic no longer silently starts a new conversation; and the real-host `compat` gate, which was not actually running, now asserts the declared 0.18.2 floor instead of failing on capabilities it had mistaken for requirements. ([#207](https://github.com/niyazmft/zulip-hermes-integration/pull/207), [#208](https://github.com/niyazmft/zulip-hermes-integration/pull/208), [#187](https://github.com/niyazmft/zulip-hermes-integration/pull/187), [#231](https://github.com/niyazmft/zulip-hermes-integration/pull/231), [#233](https://github.com/niyazmft/zulip-hermes-integration/pull/233))

### Added
- **The recommended profile — `ZULIP_PROFILE=recommended`.** One preset that switches on the whole product: mention-gated streams, a DM allowlist seeded from the bot owner, sticky topic engagement, history context, the activity trace and reaction triggers — instead of a wall of prompts answered one at a time. Resolution is **env > preset > default**, so any `ZULIP_*` variable set explicitly still wins, and an install that has never heard of the key behaves exactly as it did before (migration-safe). `zulip config` prints the effective value *and* which of the three layers supplied it. ([#237](https://github.com/niyazmft/zulip-hermes-integration/pull/237), [#238](https://github.com/niyazmft/zulip-hermes-integration/pull/238), [#245](https://github.com/niyazmft/zulip-hermes-integration/pull/245))
- **`zulip config`** — an effective-configuration view and a curated wizard, so "what is this bot actually set to?" is answered without reading the README and guessing. ([#245](https://github.com/niyazmft/zulip-hermes-integration/pull/245))
- **One-question setup**: the installer asks a single recommended-setup question rather than presenting every knob. ([#240](https://github.com/niyazmft/zulip-hermes-integration/pull/240))
- **DM allowlist seeded from the bot owner**: under the recommended profile the owner's Zulip ID is read at connect time, so an allowlisted DM policy does not lock the owner out of their own bot. `ZULIP_OWNER_EMAIL` is the escape hatch. ([#239](https://github.com/niyazmft/zulip-hermes-integration/pull/239))
- **Conversation-scoped observation**: `ZULIP_OBSERVE_GROUP` buffers non-addressed stream messages as bounded per-topic context, so "what did I miss?" is answered from evidence rather than from a guess. Mutually exclusive with the soft gate, which dispatches everything. ([#246](https://github.com/niyazmft/zulip-hermes-integration/pull/246))
- **`docs/RECOMMENDED-PROFILE.md`** — the spec, the acceptance criteria, and what "recommended" deliberately does *not* turn on. ([#247](https://github.com/niyazmft/zulip-hermes-integration/pull/247))

### Fixed
- **`update.sh` claimed a restart that never happened** ([#207](https://github.com/niyazmft/zulip-hermes-integration/pull/207)), and **was not shipped inside the package**, so the install path the README documents did not exist ([#208](https://github.com/niyazmft/zulip-hermes-integration/pull/208)).
- **Topic sessions were keyed on a name that a topic rename changed**, so renaming a topic silently started a new conversation; conversation keys are now rename-proof. ([#187](https://github.com/niyazmft/zulip-hermes-integration/pull/187))
- **The declared compatibility floor was right and the gate was wrong.** The real-host `compat` job was not actually running, and once it ran it reported a false failure because it treated the pre-0.21.3 typing helpers as *requirements* rather than *capabilities*. The floor stays **0.18.2**, and is now asserted against a real 0.18.1 host on every run. ([#231](https://github.com/niyazmft/zulip-hermes-integration/pull/231), [#233](https://github.com/niyazmft/zulip-hermes-integration/pull/233), fixes [#230](https://github.com/niyazmft/zulip-hermes-integration/issues/230))
- **The README test count was hardcoded** and had already gone stale; it is published from CI now. ([#234](https://github.com/niyazmft/zulip-hermes-integration/pull/234))

### Docs
- **`CONTRIBUTING.md § Rules That Bite` is now a defect-class ledger** rather than a list of solved problems: 7 classes, each with its instances and the guard that stops it, 3 of them marked `open` because nothing catches them yet. Linked from `AGENTS.md`, and guarded by a test that fails if a `guarded` row names a guard that no longer exists. ([#249](https://github.com/niyazmft/zulip-hermes-integration/pull/249))
- **Community file set** — `CONTRIBUTING.md`, `SUPPORT.md`, `CODE_OF_CONDUCT.md`, issue templates and `CODEOWNERS`. ([#236](https://github.com/niyazmft/zulip-hermes-integration/pull/236))

### Internal
- **The adapter god-object was decomposed** into focused modules, with the per-session queue, the `/events` poll loop and the docs hardened alongside it. ([#210](https://github.com/niyazmft/zulip-hermes-integration/pull/210))
- CI: the `compat` gate reports on every PR so it can be made a required check ([#242](https://github.com/niyazmft/zulip-hermes-integration/pull/242)); workflow actions moved off the deprecated Node 20 runtime ([#232](https://github.com/niyazmft/zulip-hermes-integration/pull/232)); security gates added ([#235](https://github.com/niyazmft/zulip-hermes-integration/pull/235)); the badge branch and the parity workflow removed, as each cost more to maintain than the number it served ([#235](https://github.com/niyazmft/zulip-hermes-integration/pull/235), [#229](https://github.com/niyazmft/zulip-hermes-integration/pull/229)).
- **The test suite no longer writes into the developer's real `~/.hermes`.** ([#244](https://github.com/niyazmft/zulip-hermes-integration/pull/244))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — [#187](https://github.com/niyazmft/zulip-hermes-integration/pull/187), [#207](https://github.com/niyazmft/zulip-hermes-integration/pull/207), [#208](https://github.com/niyazmft/zulip-hermes-integration/pull/208), [#210](https://github.com/niyazmft/zulip-hermes-integration/pull/210), [#229](https://github.com/niyazmft/zulip-hermes-integration/pull/229), [#231](https://github.com/niyazmft/zulip-hermes-integration/pull/231), [#232](https://github.com/niyazmft/zulip-hermes-integration/pull/232), [#233](https://github.com/niyazmft/zulip-hermes-integration/pull/233), [#234](https://github.com/niyazmft/zulip-hermes-integration/pull/234), [#235](https://github.com/niyazmft/zulip-hermes-integration/pull/235), [#236](https://github.com/niyazmft/zulip-hermes-integration/pull/236), [#237](https://github.com/niyazmft/zulip-hermes-integration/pull/237), [#238](https://github.com/niyazmft/zulip-hermes-integration/pull/238), [#239](https://github.com/niyazmft/zulip-hermes-integration/pull/239), [#240](https://github.com/niyazmft/zulip-hermes-integration/pull/240), [#242](https://github.com/niyazmft/zulip-hermes-integration/pull/242), [#244](https://github.com/niyazmft/zulip-hermes-integration/pull/244), [#245](https://github.com/niyazmft/zulip-hermes-integration/pull/245), [#246](https://github.com/niyazmft/zulip-hermes-integration/pull/246), [#247](https://github.com/niyazmft/zulip-hermes-integration/pull/247), [#249](https://github.com/niyazmft/zulip-hermes-integration/pull/249)

## [1.10.1] - 2026-10-01

### Highlights
- **Updating can no longer strand a broken install:** `zulip update` reads the file list out of the release it is installing rather than the installed manifest, so a release that adds a module is fetched in full; `update.sh` runs `updater.py` directly, so it can repair a tree whose `zulip` package no longer imports; and `--check-only` reports an incomplete install (exit 2) instead of "Already up to date". ([#205](https://github.com/niyazmft/zulip-hermes-integration/pull/205), fixes [#204](https://github.com/niyazmft/zulip-hermes-integration/issues/204))

### Fixed
- **`zulip update` could not install a release that adds a module**: the updater fetched only the files named in the *installed* `PLUGIN_FILES`, so a module a release added was never downloaded — while `version.py`, which is in that older list, was. The result was a tree reporting the new version, shipping a new `adapter.py`, and failing to import (`ModuleNotFoundError: No module named 'zulip.display_names'`). Reproduced on a low-power aarch64 device going v1.9.1 → v1.10.0. The manifest is now parsed as data out of the release being installed, the updater no longer imports the package it is replacing, and `--check-only` reports an incomplete install (exit 2) rather than "Already up to date". ([#205](https://github.com/niyazmft/zulip-hermes-integration/pull/205), fixes [#204](https://github.com/niyazmft/zulip-hermes-integration/issues/204))
- **`update.sh` could not repair a broken install**: it invoked `python3 -m zulip.updater`, which imports the `zulip` package — precisely what fails on a tree a partial update has broken. It now runs `updater.py` directly, and `updater.py` has no relative imports so that works. ([#205](https://github.com/niyazmft/zulip-hermes-integration/pull/205))

### Internal
- **CHANGELOG ordering**: the `[1.10.0]` entry had been inserted where the old `## [Unreleased]` section sat — between `[1.6.0]` and `[1.0.0]` — instead of at the top. Moved, and this entry added above it. ([#205](https://github.com/niyazmft/zulip-hermes-integration/pull/205))

## [1.10.0] - 2026-10-01

### Highlights
- **The bot can show its work:** an opt-in progressive activity trace keeps one bot-owned status message per run, edited in place as tools finish and closed out as **Done**, **Failed** or **Cancelled** — with an orphaned board closed as `Cancelled` at the next start, so a stale "Working" cannot outlive the process that posted it. ([#173](https://github.com/niyazmft/zulip-hermes-integration/pull/173), [#174](https://github.com/niyazmft/zulip-hermes-integration/pull/174), [#175](https://github.com/niyazmft/zulip-hermes-integration/pull/175), [#178](https://github.com/niyazmft/zulip-hermes-integration/pull/178), [#180](https://github.com/niyazmft/zulip-hermes-integration/pull/180))
- **Streams became a place the bot can take part in:** a reaction on the bot's own message dispatches a configured instruction as a turn in that topic with the reacting human as its sender, sticky topic engagement answers follow-ups without a re-mention, and `ZULIP_SOFT_GATE` / `ZULIP_OBSERVE_GROUP` let it watch traffic that was not addressed to it. ([#183](https://github.com/niyazmft/zulip-hermes-integration/pull/183), [#184](https://github.com/niyazmft/zulip-hermes-integration/pull/184), [#188](https://github.com/niyazmft/zulip-hermes-integration/pull/188))
- **Conversations stopped losing context and crossing wires:** history-aware context quotes a bounded slice of the current topic into the prompt, the per-session queue makes a mid-run message wait behind the running turn instead of steering into it, and replies, typing indicators and approval prompts route by the session's originating topic. ([#188](https://github.com/niyazmft/zulip-hermes-integration/pull/188), [#189](https://github.com/niyazmft/zulip-hermes-integration/pull/189), [#144](https://github.com/niyazmft/zulip-hermes-integration/pull/144))
- **Links, credentials and delivery got harder to get wrong:** GitHub links the agent writes are validated before they render, a message carrying a host credential value is refused, a group DM replies to every recipient, and whether a turn delivered anything is recorded rather than assumed. ([#186](https://github.com/niyazmft/zulip-hermes-integration/pull/186), [#171](https://github.com/niyazmft/zulip-hermes-integration/pull/171), [#169](https://github.com/niyazmft/zulip-hermes-integration/pull/169))

### Added
- **Progressive activity trace**: one bot-owned status message per run, edited in place as work proceeds (`✓ terminal — 1234 ms`), closed out as `**Done**`, `**Failed**` or `**Cancelled**`. Mode A adds a checkpoint per finished tool call; mode B offers the agent a `zulip_progress` tool for intent a tool call cannot reveal. Opt-in via `ZULIP_ACTIVITY_TRACE`. An orphaned board is closed as `Cancelled` at the next start, so a stale "Working" cannot outlive the process that posted it. ([#173](https://github.com/niyazmft/zulip-hermes-integration/pull/173), [#174](https://github.com/niyazmft/zulip-hermes-integration/pull/174), [#175](https://github.com/niyazmft/zulip-hermes-integration/pull/175), [#178](https://github.com/niyazmft/zulip-hermes-integration/pull/178), [#180](https://github.com/niyazmft/zulip-hermes-integration/pull/180))
- **In-channel action triggers**: a reaction on the bot's own stream message dispatches a configured instruction as a turn in that same topic. The synthetic turn carries the reacting human as its sender, so every existing authorisation decision still applies to *them*. Fires once per (message, emoji, user) and is audited. Off unless `ZULIP_REACTION_TRIGGERS` is set. ([#183](https://github.com/niyazmft/zulip-hermes-integration/pull/183), fixes [#163](https://github.com/niyazmft/zulip-hermes-integration/issues/163), [#164](https://github.com/niyazmft/zulip-hermes-integration/issues/164))
- **Sticky topic engagement**: after a mention, follow-ups in that topic are answered without re-mentioning the bot — `ZULIP_ENGAGEMENT_MODE=sticky_topic`, with `user`/`topic` scope, an idle TTL, an expiry notice and `/unlisten` to end it early. ([#184](https://github.com/niyazmft/zulip-hermes-integration/pull/184), fixes [#165](https://github.com/niyazmft/zulip-hermes-integration/issues/165), [#166](https://github.com/niyazmft/zulip-hermes-integration/issues/166))
- **History-aware context**: quotes a bounded slice of the current topic into the prompt, so "have we seen this before?" is answered from evidence rather than memory. `off` / `on-demand` / `always`, capped by message count, window and characters. ([#188](https://github.com/niyazmft/zulip-hermes-integration/pull/188), fixes [#148](https://github.com/niyazmft/zulip-hermes-integration/issues/148))
- **Stream watching**: `ZULIP_SOFT_GATE` dispatches every monitored stream message tagged `addressed=true/false`; `ZULIP_OBSERVE_GROUP` instead buffers non-addressed messages as bounded per-topic context. The two are mutually exclusive — soft gate dispatches everything, so the observe path is never reached. ([#188](https://github.com/niyazmft/zulip-hermes-integration/pull/188), fixes [#153](https://github.com/niyazmft/zulip-hermes-integration/issues/153))
- **Per-session message queue**: a message arriving mid-run waits behind the running turn instead of steering into it, so one person cannot redirect another's work. Separate topics still run in parallel, and past the cap a message dispatches immediately rather than being dropped. ([#189](https://github.com/niyazmft/zulip-hermes-integration/pull/189), fixes [#151](https://github.com/niyazmft/zulip-hermes-integration/issues/151))
- **Actionable refs**: GitHub pull, issue, commit and Actions-run links the agent writes are validated against the API before being rendered as links. An unconfirmable URL is left exactly as written, so rendering never makes prose worse. ([#186](https://github.com/niyazmft/zulip-hermes-integration/pull/186), fixes [#150](https://github.com/niyazmft/zulip-hermes-integration/issues/150))
- **DM pairing approval**: `python3 -m zulip.pairing list | approve | revoke`. Pending requests are persisted, so a code survives a gateway restart, and a running gateway picks an approval up on its next DM without a restart. ([#201](https://github.com/niyazmft/zulip-hermes-integration/pull/201), fixes [#198](https://github.com/niyazmft/zulip-hermes-integration/issues/198))
- **Secret guard**: refuses to send a message containing a host credential value. ([#171](https://github.com/niyazmft/zulip-hermes-integration/pull/171), fixes [#136](https://github.com/niyazmft/zulip-hermes-integration/issues/136))
- **Inbound hygiene and profile scoping**: model reasoning blocks are stripped from outbound text, display names are cached, and plugin state is scoped per Hermes profile. ([#186](https://github.com/niyazmft/zulip-hermes-integration/pull/186), fixes [#152](https://github.com/niyazmft/zulip-hermes-integration/issues/152), [#156](https://github.com/niyazmft/zulip-hermes-integration/issues/156))
- **Delivery audit**: records whether a turn actually delivered anything, so a run that produces no reply is no longer silent. ([#186](https://github.com/niyazmft/zulip-hermes-integration/pull/186), fixes [#145](https://github.com/niyazmft/zulip-hermes-integration/issues/145))
- **`ZULIP_SITE` must be https**, sensitive uploads are denied, and `PLUGIN_FILES` gained the modules added since. ([#172](https://github.com/niyazmft/zulip-hermes-integration/pull/172), fixes [#137](https://github.com/niyazmft/zulip-hermes-integration/issues/137), [#138](https://github.com/niyazmft/zulip-hermes-integration/issues/138))

### Fixed
- **Gateway-native slash commands were shadowed**: the plugin registered `/help`, `/status` and `/model`, so those never reached the gateway that owns them. They now fall through untouched. ([#191](https://github.com/niyazmft/zulip-hermes-integration/pull/191), fixes [#190](https://github.com/niyazmft/zulip-hermes-integration/issues/190))
- **Bare GitHub URLs were never validated**: the refs renderer only recognised `[[zulip_ref: …]]` markers, so ordinary URLs written in prose passed through unrendered. ([#195](https://github.com/niyazmft/zulip-hermes-integration/pull/195), fixes [#194](https://github.com/niyazmft/zulip-hermes-integration/issues/194))
- **User lookup called a method the SDK does not have**: `get_user_info` used `client.get_user`, which does not exist, so every reaction trigger was silently dropped and the display-name cache returned `None` on a miss. Now resolved through the methods the installed SDK actually exposes. ([#197](https://github.com/niyazmft/zulip-hermes-integration/pull/197), fixes [#196](https://github.com/niyazmft/zulip-hermes-integration/issues/196))
- **Group DMs replied only to the sender** instead of preserving the full recipient set. ([#169](https://github.com/niyazmft/zulip-hermes-integration/pull/169), fixes [#154](https://github.com/niyazmft/zulip-hermes-integration/issues/154))
- **Replies, typing indicators and approval prompts were not routed by the session's originating topic**, so a reply could land in the wrong topic. ([#144](https://github.com/niyazmft/zulip-hermes-integration/pull/144))
- **The event queue could serve a stale event set**: it now records the event types it registered for and re-registers when that set changes. ([#181](https://github.com/niyazmft/zulip-hermes-integration/pull/181), fixes [#162](https://github.com/niyazmft/zulip-hermes-integration/issues/162))
- **`/events` poll loop paced**, and the server's long-poll budget is learned rather than assumed. ([#170](https://github.com/niyazmft/zulip-hermes-integration/pull/170), fixes [#146](https://github.com/niyazmft/zulip-hermes-integration/issues/146))
- **`PLUGIN_FILES` was missing `activity_trace.py` and `secret_guard.py`**, so `zulip update` would fetch neither. ([#177](https://github.com/niyazmft/zulip-hermes-integration/pull/177))

### Docs
- **README, AGENTS.md and SETUP.md audited against the source.** Corrected fabricated and stale claims — test counts that disagreed with each other, a `ZULIP_EDIT_PLACEHOLDER` that does not exist, a `"Thinking..." placeholder` removed long ago, invented rendered examples, and a Python floor that did not match the syntax in use — documented the environment variables that had no coverage, and folded three overlapping install sections into one path. ([#199](https://github.com/niyazmft/zulip-hermes-integration/pull/199), [#200](https://github.com/niyazmft/zulip-hermes-integration/pull/200), [#202](https://github.com/niyazmft/zulip-hermes-integration/pull/202))
- **Contract gates, `SECURITY.md` and the sibling parity spec**. ([#182](https://github.com/niyazmft/zulip-hermes-integration/pull/182), fixes [#141](https://github.com/niyazmft/zulip-hermes-integration/issues/141), [#142](https://github.com/niyazmft/zulip-hermes-integration/issues/142), [#140](https://github.com/niyazmft/zulip-hermes-integration/issues/140))

### Internal
- **Generated release notes for contributor credit**, driven by `.github/release.yml`. ([#135](https://github.com/niyazmft/zulip-hermes-integration/pull/135))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — [#135](https://github.com/niyazmft/zulip-hermes-integration/pull/135), [#169](https://github.com/niyazmft/zulip-hermes-integration/pull/169), [#170](https://github.com/niyazmft/zulip-hermes-integration/pull/170), [#171](https://github.com/niyazmft/zulip-hermes-integration/pull/171), [#172](https://github.com/niyazmft/zulip-hermes-integration/pull/172), [#173](https://github.com/niyazmft/zulip-hermes-integration/pull/173), [#174](https://github.com/niyazmft/zulip-hermes-integration/pull/174), [#175](https://github.com/niyazmft/zulip-hermes-integration/pull/175), [#177](https://github.com/niyazmft/zulip-hermes-integration/pull/177), [#178](https://github.com/niyazmft/zulip-hermes-integration/pull/178), [#180](https://github.com/niyazmft/zulip-hermes-integration/pull/180), [#181](https://github.com/niyazmft/zulip-hermes-integration/pull/181), [#182](https://github.com/niyazmft/zulip-hermes-integration/pull/182), [#183](https://github.com/niyazmft/zulip-hermes-integration/pull/183), [#184](https://github.com/niyazmft/zulip-hermes-integration/pull/184), [#186](https://github.com/niyazmft/zulip-hermes-integration/pull/186), [#188](https://github.com/niyazmft/zulip-hermes-integration/pull/188), [#189](https://github.com/niyazmft/zulip-hermes-integration/pull/189), [#191](https://github.com/niyazmft/zulip-hermes-integration/pull/191), [#195](https://github.com/niyazmft/zulip-hermes-integration/pull/195), [#197](https://github.com/niyazmft/zulip-hermes-integration/pull/197), [#199](https://github.com/niyazmft/zulip-hermes-integration/pull/199), [#200](https://github.com/niyazmft/zulip-hermes-integration/pull/200), [#201](https://github.com/niyazmft/zulip-hermes-integration/pull/201), [#202](https://github.com/niyazmft/zulip-hermes-integration/pull/202)
- [@AungDev](https://github.com/AungDev) — [#144](https://github.com/niyazmft/zulip-hermes-integration/pull/144)

## [1.9.2] - 2026-09-20

### Added
- **Native exec-approval buttons (zform widget)**: exec-approval prompts for dangerous commands now render as clickable **Allow Once / Allow Session / Always Allow / Deny** buttons in Zulip web/desktop. `ZulipAdapter` overrides the gateway's `_send_exec_approval_prompt` hook — which is what flips `supports_exec_approval_buttons()` to native-button mode — and attaches a `zform` choices widget via the message-send `widget_content` parameter (the same mechanism the official `trivia_bot` uses). Each button's canned reply is the equivalent plain-text command (`/approve`, `/approve session`, `/approve always`, `/deny`), so a click resolves through the existing authorization path with identical permissions. The approval text (command + reason) is sent as a separate message because a rendered widget replaces its own message body; clients without widget support show both messages as plain text. Requires **Hermes ≥ 0.21.3**. ([#131](https://github.com/niyazmft/zulip-hermes-integration/pull/131), fixes [#130](https://github.com/niyazmft/zulip-hermes-integration/issues/130))

### Fixed
- **Plugin failed to load on gateways predating the exec-approval hook**: `ExecApprovalPrompt` was imported unconditionally, so on Hermes ≤ 0.21.2 the entire adapter raised `ImportError` instead of merely disabling the new buttons (reproduced on a Hermes 0.20.0 gateway). The type is now imported defensively — older gateways keep the plain-text `/approve` prompt and load normally. ([#132](https://github.com/niyazmft/zulip-hermes-integration/pull/132))
- **Stale `checksums.txt`**: `adapter.py` changed without regenerating `checksums.txt`, which would have made `zulip update` abort with a checksum mismatch for every user. ([#132](https://github.com/niyazmft/zulip-hermes-integration/pull/132))

### Docs
- **Gateway compatibility**: README table documenting the Hermes ≥ 0.21.3 requirement for native approval buttons and the plain-text fallback on older gateways. ([#132](https://github.com/niyazmft/zulip-hermes-integration/pull/132))

### Internal
- **CI verifies `checksums.txt`**: CI now regenerates the checksums exactly as `.githooks/pre-push` does and fails if the committed file is stale, closing the gap that let [#131](https://github.com/niyazmft/zulip-hermes-integration/pull/131) ship a broken updater manifest. ([#133](https://github.com/niyazmft/zulip-hermes-integration/pull/133))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — [#132](https://github.com/niyazmft/zulip-hermes-integration/pull/132), [#133](https://github.com/niyazmft/zulip-hermes-integration/pull/133)
- [@AungDev](https://github.com/AungDev) — [#131](https://github.com/niyazmft/zulip-hermes-integration/pull/131)

## [1.9.1] - 2026-09-08

### Added
- **Hard outbound message-length cap**: `ZulipAdapter.send()` and `_standalone_send()` now truncate content to `ZULIP_MAX_MESSAGE_LENGTH` (default 20000, `0` disables) *before* chunking, appending a `[...message truncated]` marker. Mirrors the sibling OpenClaw plugin's `maxMessageLength` guard — prevents very long content from breaking downstream consumers (e.g. memory plugins) that fail on oversized messages. ([#272](https://github.com/niyazmft/openclaw-zulip-bridge/pull/280))
- **Relative-path resolution for file uploads**: `upload_file_to_zulip()` now resolves bare relative filenames (e.g. `haiku.txt` from the agent workspace) against candidate roots in order — the given path, the bot workspace, the data dir, then tmpdir — each still gated by the allowlist and the `O_NOFOLLOW` symlink check. Previously a relative path resolved against the process CWD and was silently dropped. Mirrors the sibling OpenClaw plugin's relative-attachment resolution. ([#268](https://github.com/niyazmft/openclaw-zulip-bridge/pull/283))

## [1.9.0] - 2026-09-04

### Added
- **Native `MEDIA:` image/file delivery**: `ZulipAdapter` now overrides `send_image_file()` and `send_document()` (shared `_send_uploaded_media()` helper). Hermes core's `MEDIA:<path>` pipeline previously fell through to the base class's "Couldn't deliver the image attachment" stub for every screenshot/attachment; images/files are now uploaded via `upload_file_to_zulip()` and embedded inline (`![name](url)` for images, `[name](url)` for documents). Also hardens `upload_file_to_zulip()`: honors the `HERMES_MEDIA_ALLOW_DIRS` allowlist, replaces the `str.startswith()` containment check with `Path.relative_to()` (closes the sibling-directory prefix hole), and strips the `/api` suffix from `base_url` before appending the server-root-relative upload URI (fixes the double-slash 404). ([#121](https://github.com/niyazmft/zulip-hermes-integration/pull/121), [#123](https://github.com/niyazmft/zulip-hermes-integration/issues/123))

### Docs
- **Sibling-adapter cross-link**: README banner now points at the related `openclaw-zulip-bridge` project. ([#120](https://github.com/niyazmft/zulip-hermes-integration/pull/120))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — [#120](https://github.com/niyazmft/zulip-hermes-integration/pull/120)
- [@oxedom](https://github.com/oxedom) — [#121](https://github.com/niyazmft/zulip-hermes-integration/pull/121)

## [1.8.1] - 2026-08-25

### Added
- **Out-of-process delivery**: register a `standalone_sender_fn` (`_standalone_send`) on the Hermes `PlatformEntry` so `deliver: zulip[:<stream_id>[:<topic>]]` cron jobs can send when no gateway adapter is live in the calling process (`hermes cron run <job>`, cron in its own process). Previously such sends failed with `No live adapter for platform 'zulip'`. Supports streams (`<stream_id>`), DMs (`dm:<user_id>`), the `zulip:<stream>:<topic>` thread segment as topic, inline `[[zulip_topic: …]]` directives, `ZULIP_RESPONSE_PREFIX`, media uploads, and `ZULIP_SEND_TIMEOUT`. ([#115](https://github.com/niyazmft/zulip-hermes-integration/pull/115))

### Fixed
- **Session-scoped DM parsing**: `_parse_target()` now strips the `:session:N` suffix from DM chat IDs (e.g. `dm:1032616:session:1`) so replies to rotated DM sessions are delivered correctly. Previously `int()` choked on the extra colons and silently dropped the message. ([#116](https://github.com/niyazmft/zulip-hermes-integration/pull/116), fixes [#111](https://github.com/niyazmft/zulip-hermes-integration/issues/111))
- **Startup recovery**: `recover_interrupted_messages()` called `Client.get_private_messages`, which does not exist in the zulip SDK, so every gateway start logged `zulip recovery: failed [error='Client' object has no attribute 'get_private_messages']` and interrupted DMs were never re-dispatched. It now fetches the last 100 direct messages via `Client.get_messages` (`is:dm` narrow). ([#114](https://github.com/niyazmft/zulip-hermes-integration/pull/114))
- **Queue re-registration**: the adapter now also re-registers its event queue when Zulip returns `BAD_REQUEST` with an "event newer than … pruned" message, not just `BAD_EVENT_QUEUE_ID`. Prevents the bot getting stuck on a stale queue. ([#112](https://github.com/niyazmft/zulip-hermes-integration/pull/112))
- **Cron delivery**: register `cron_deliver_env_var="ZULIP_HOME_CHANNEL"` on the platform entry so Hermes cron accepts `deliver: zulip[:<stream_id>]` targets. Previously preflight blocked such jobs with "delivery platform 'zulip' is not a known cron delivery target" and never ran them. ([#113](https://github.com/niyazmft/zulip-hermes-integration/pull/113))
- **Queue re-registration test coverage**: restored test coverage for the `BAD_EVENT_QUEUE_ID` recovery path in `tests/test_integration.py`. The queue-expiration test is now parametrized to cover both `BAD_EVENT_QUEUE_ID` and the `BAD_REQUEST` "pruned" cases. ([#118](https://github.com/niyazmft/zulip-hermes-integration/pull/118))

### Contributors
- [@niyazmft](https://github.com/niyazmft) — [#116](https://github.com/niyazmft/zulip-hermes-integration/pull/116), [#118](https://github.com/niyazmft/zulip-hermes-integration/pull/118)
- [@denniswebb](https://github.com/denniswebb) — [#112](https://github.com/niyazmft/zulip-hermes-integration/pull/112), [#113](https://github.com/niyazmft/zulip-hermes-integration/pull/113), [#114](https://github.com/niyazmft/zulip-hermes-integration/pull/114), [#115](https://github.com/niyazmft/zulip-hermes-integration/pull/115)

## [1.8.0] - 2026-08-06

### Added
- **Rate Limiting**: Per-sender sliding-window rate limiter (`RateLimiter`) with configurable `ZULIP_MAX_MESSAGES_PER_MINUTE` (default 60). Prevents message floods from exhausting resources.
- **Audit Logging**: Persistent JSON-line audit logger (`AuditLogger`) with 1MB rotation, 3 rotated files. Logs auth failures, rate limit hits, policy blocks, and monitor lifecycle events.
- **Admin Actions**: Stream CRUD (list/create/update/delete), user info, member info via `zulip/admin_actions.py`.
- **Message Pin/Star**: `star_message()` method on adapter — star/unstar messages.
- **New Commands**: `/streams`, `/user`, `/pin`, `/unpin` — admin-facing commands with natural language fallback to AI.
- **Connection Pooling**: `requests.HTTPAdapter` configured on Zulip client sessions (pool_connections=10, pool_maxsize=20) with retry on 429/5xx.

### Changed
- **TOCTOU Fix**: `_safe_delete_temp_file()` now uses `stat(follow_symlinks=False)` before unlink to prevent symlink swap races.
- **TOCTOU Fix**: `upload_file_to_zulip()` now uses `os.open()` with `O_NOFOLLOW` for atomic symlink rejection.
- **Input Validation**: All user-facing string inputs (search, fetch, subscribe) validated with 10KB max length.
- **JSON Size Limit**: `ZULIP_STREAM_OVERRIDES` capped at 10KB to prevent DoS.
- **Fallback Reader**: Trajectory file reads capped at 10MB to prevent OOM.
- **Updater Security**: HTTPS SSLContext verification added to update downloads.
- **Message ID Validation**: Overflow guard added (max 2^63-1).
- **PII Masking**: `mask_pii()` now detects IPv4, IPv6, and API key patterns.
- **Recovery Keys**: Sender email now SHA-256 hashed (16-char prefix) in recovery session keys.
- **File Permissions**: All persisted JSON files (dedupe, queue, policy) set to 0600.
- **Queue Debounce**: Increased from 2s to 5s for lower write frequency.
- **PLUGIN_FILES**: Updated to include new `admin_actions.py`, `audit_logger.py`, `rate_limiter.py`.

### Security
- Rate limiting prevents message flood attacks
- Audit trail for all security-relevant events
- TOCTOU races eliminated in temp file cleanup and media upload
- Input length validation prevents DoS via oversized queries
- PII leakage reduced via enhanced masking patterns
- Recovery session keys no longer contain plaintext emails
- Persisted data protected with restrictive file permissions

## [1.7.0] - 2026-07-27

### Added
- **Network Timeouts**: All Zulip SDK calls wrapped with `asyncio.wait_for()` via `_sdk_call()` helper. Configurable via `ZULIP_CONNECT_TIMEOUT` (30s), `ZULIP_READ_TIMEOUT` (60s), `ZULIP_SEND_TIMEOUT` (90s). Prevents gateway event loop from hanging on degraded networks.
- **Stream Filtering**: `ZULIP_STREAMS` env var restricts monitoring to specific stream names (default: `*` for all). Messages from non-monitored streams are silently dropped.
- **Response Prefix**: `ZULIP_RESPONSE_PREFIX` prepends a string to every outbound message (e.g. emoji branding).
- **Group Policy**: Separate `ZULIP_GROUP_POLICY` (`open`/`allowlist`/`disabled`) and `ZULIP_GROUP_ALLOW_FROM` for stream messages. Independent from DM policy.
- **Topic Resolution**: `resolve_topic(stream_id, topic)` method prepends `✔ ` to mark topics as resolved. Skips already-resolved topics.

### Changed
- `reactions.py` updated to accept optional `timeout` parameter on `add_reaction`/`remove_reaction`.
- `plugin.yaml` documented 6 new env vars.

## [1.6.0] - 2026-07-22

### Added
- **Admin Command Framework**: `/help`, `/status`, `/model` commands intercepted before AI dispatch. Extensible via `@register_command` decorator.
- **DM Policy & Pairing System**: Four policy modes — `open`, `allowlist`, `pairing`, `disabled`. Pairing mode generates random 6-char codes for secure onboarding.
- **Performance Caching**: LRU client cache (50 entries) + target cache (500 entries) to reduce repeated allocations.
- **Health Probe**: Pre-flight SSRF-safe connection validation with structured `health_status` logging.
- **Security Hardening**: SSRF URL validation, symlink rejection in workspace/media uploads, path traversal blocking.
- **Multi-Account Config**: `AccountResolver` supports backward-compatible single-account and multi-account configs.

### Changed
- `adapter.py` now uses cached clients via `_get_cached_client()` instead of creating new `Client()` instances per reconnect.
- `_send_single()` now uses `_parse_target()` cache for DM vs stream resolution.
- `update.sh` deployment script now runs `hermes gateway restart` in background via `nohup`.

## [1.0.0] - 2026-07-15

### Added
- Initial Zulip platform adapter for Hermes Gateway
- Stream and DM message support
- Basic event queue polling
- Topic threading via `_topic_cache`
- **Persistent Event Queue**: `ZulipQueueManager` persists `queue_id` + `last_event_id` to disk, survives gateway restarts, handles `BAD_EVENT_QUEUE_ID` gracefully
- **Message Deduplication**: `ZulipDedupeStore` prevents duplicate processing with 5-minute TTL and debounced disk persistence
- **Text Processing**: `strip_html_to_text()`, `chunk_text()` (length/newline modes), `extract_topic_directive()` for inline topic changes
- **Reaction Status Indicators**: Configurable emoji reactions (👀/✅/⚠️) for start/success/error states
- **Message Chunking**: Long responses split into multiple Zulip messages; topic directives extracted and applied
- **Inbound Media**: Download Zulip attachments with size validation and same-origin filtering
- **Outbound Uploads**: Send files via `/user_uploads` with path traversal security
- **Stream Trigger Modes**: `onmessage` (all), `oncall` (mention only), `onchar` (prefix trigger) with `ZULIP_CHATMODE`
- **Structured Logging**: Machine-parseable `[k=v]` format with PII masking for emails, IDs, and stream names

### Changed
- `adapter.py` refactored to use all new modules: queue manager, dedupe store, reactions, chunking, triggers, logging
