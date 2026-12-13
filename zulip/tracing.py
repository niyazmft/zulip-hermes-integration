"""Activity-trace lifecycle and its durable records (epic #139).

One bot-owned status message per work item, edited in place: posted when the
gateway reports a run started (:func:`start_trace`), fed by the agent's own tool
calls (mode A, :func:`record_tool_step`) and progress notes (mode B,
:func:`record_progress_step`), and finalized with the outcome the gateway
reports (:func:`finish_trace`). :func:`recover_interrupted_traces` closes out a
trace whose process died before it could finalize, so a topic can never be left
showing ``Working`` forever (issue #161).

Layering: L3 — depends on L0–L2 (``activity_trace``, ``outbound``,
``zulip_client``, ``logger``) and the host's ``gateway.session_context``.

The adapter is passed in as an opaque collaborator and its state (``_traces``,
``_trace_cfg``, ``client``, ``_sdk_call``, ``_send_timeout``, ``_audit_logger``,
``_routed_topic``, ``_topic_cache``, ``_session_key_for_event``, ...) is read at
call time, so an instance patch of any of those still takes effect. ``adapter``
is deliberately never imported here — that would be a cycle, and the adapter's
own methods are thin delegates into this module.

``activity_trace.TraceConfig`` and ``outbound.metadata_topic`` are reached
through their owning modules rather than imported as names, so patching
``zulip.activity_trace`` / ``zulip.outbound`` keeps working.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Optional

from . import activity_trace
from . import history
from . import outbound
from . import routing
from .logger import mask_pii
from .secret_guard import block_secret_leaks_enabled, redact_secrets
from .zulip_client import parse_target

# Per-task session context published by the gateway (epic #139 / #159). Guarded
# like every other host symbol: on a gateway without it, tool steps simply
# cannot be attributed and are dropped rather than guessed at. Owned here, not
# in ``adapter``, so a ``setattr`` aimed at this module is the one that counts.
try:
    from gateway.session_context import get_session_env as _host_get_session_env
except ImportError:  # pragma: no cover - gateways without session context
    _host_get_session_env = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)


def trace_config() -> activity_trace.TraceConfig:
    """Resolve the trace configuration from the environment.

    Read through ``activity_trace`` rather than a local binding so a patch of
    ``zulip.activity_trace.TraceConfig`` still takes effect.
    """
    return activity_trace.TraceConfig.from_env()


def trace_key(chat_id: str, metadata: Any) -> str:
    """Session key for a trace: the chat plus the session's thread id.

    The component is the gateway's ``thread_id`` — the conversation id under
    stable topic sessions, the topic name in legacy name-keyed sessions — so a
    rename cannot change the identity of a run that is already in flight.
    """
    return f"{chat_id}\x00{outbound.metadata_topic(metadata) or ''}"


def trace_key_for_event(event: Any) -> str:
    """The trace identity for a gateway event, resolved once at start.

    The session's thread id is the stable identity; a topic *name* is only a
    fallback for hosts that do not publish one. The value is read from the
    source first (the host's session) and then the event metadata, never from
    the current topic name — a rename mid-run must not change the key.
    """
    source = getattr(event, "source", None)
    chat_id = str(getattr(source, "chat_id", "") or "")
    metadata = outbound.route_metadata(event)
    thread_id = ""
    for candidate in (
        getattr(source, "thread_id", None),
        metadata.get("thread_id") if isinstance(metadata, dict) else None,
    ):
        if candidate is not None and str(candidate).strip():
            thread_id = str(candidate).strip()
            break
    if not thread_id:
        thread_id = outbound.metadata_topic(metadata) or ""
    return f"{chat_id}\x00{thread_id}"


def trace_payload(
    adapter: Any, chat_id: str, metadata: Any, content: str
) -> Optional[dict]:
    """Send payload for a trace message, using the *reply* routing.

    Deliberately the same resolution the reply uses (``metadata_topic`` and
    ``parse_target``). Issue #143 was a second, drifting topic resolution, and a
    trace that lands in the wrong topic is worse than no trace.
    """
    try:
        target = parse_target(chat_id)
    except (TypeError, ValueError):
        return None
    if target["type"] == "dm":
        return {"type": "private", "to": target["user_ids"], "content": content}
    # Same resolution the reply path uses (_routed_topic): with stable
    # topic sessions metadata.topic is a conversation id, and a raw
    # send would materialize a ghost topic named like the id (#143 lesson:
    # no second, drifting resolution).
    topic = (
        adapter._routed_topic(target["stream_id"], metadata)
        or adapter._routing._topic_cache.get(chat_id, "general")
    )
    return {
        "type": "stream",
        "to": target["stream_id"],
        "topic": topic,
        "content": content,
    }


def note_trace_reply(adapter: Any, chat_id: str, metadata: Any) -> None:
    """Record that this work item actually produced a reply."""
    if adapter._traces:
        adapter._trace_replied.add(trace_key(chat_id, metadata))


def _session_aliases(adapter: Any, event: Any) -> list[str]:
    """Aliases that identify this event's run, as seen from the adapter.

    Owned by ``zulip.routing`` (session-key derivation); this is the trace
    module's call site, not a second definition.
    """
    return routing.session_aliases(adapter, event)


def _session_aliases_from_context() -> list[str]:
    """The same aliases, read from the *current* task's session context.

    Tool callbacks run outside the adapter, so this is how they recover
    which run they belong to. The hook payload's ``session_id`` is the
    agent-side durable id and is deliberately **not** used: it is derived
    differently from the adapter session key, so matching on it would be a
    guess.
    """
    if _host_get_session_env is None:
        return []
    try:
        key = _host_get_session_env("HERMES_SESSION_KEY") or ""
        chat_id = _host_get_session_env("HERMES_SESSION_CHAT_ID") or ""
        thread = _host_get_session_env("HERMES_SESSION_THREAD_ID") or ""
    except Exception:
        return []
    aliases: list[str] = []
    if key:
        aliases.append(f"key:{key}")
    if chat_id:
        aliases.append(f"route:{chat_id}\x00{thread}")
    return aliases


def trace_for_current_session(adapter: Any) -> Optional[activity_trace.ActivityTrace]:
    """The trace for the task we are running inside, or None.

    Shared by the tool hook (mode A) and the progress tool (mode B) so both
    attribute through exactly **one** code path — two would drift.
    """
    if not adapter._trace_cfg.enabled:
        return None
    aliases = _session_aliases_from_context()
    for alias in aliases:
        key = adapter._trace_sessions.get(alias)
        if key is not None:
            return adapter._traces.get(key)

    # Fallback for hosts whose session identity does not byte-match the
    # adapter's alias form: under stable topic sessions HERMES_SESSION_THREAD_ID
    # is a conversation id, not the human topic name the route alias embeds.
    # Resolve that id to its current topic through the adapter's own conversation
    # registry, so the match stays exact — a different topic never matches.
    chat_id = thread = ""
    if _host_get_session_env is not None:
        try:
            chat_id = str(_host_get_session_env("HERMES_SESSION_CHAT_ID") or "")
            thread = str(_host_get_session_env("HERMES_SESSION_THREAD_ID") or "")
        except Exception:
            chat_id = thread = ""
    if chat_id and thread:
        conversations = getattr(getattr(adapter, "_routing", None), "_conversations", None)
        current_name = getattr(conversations, "current_name", None)
        if callable(current_name):
            try:
                topic = current_name(int(chat_id), thread)
            except Exception:
                topic = None
            if topic:
                key = adapter._trace_sessions.get(f"route:{chat_id}\x00{topic}")
                if key is not None:
                    return adapter._traces.get(key)

    env = {
        name: (_host_get_session_env(name) if _host_get_session_env is not None else None)
        for name in (
            "HERMES_SESSION_KEY",
            "HERMES_SESSION_CHAT_ID",
            "HERMES_SESSION_THREAD_ID",
        )
    }
    logger.debug(
        "zulip trace attribution miss: aliases=%r sessions=%r traces=%r env=%r",
        [mask_pii(str(alias)) for alias in aliases],
        [mask_pii(str(key)) for key in adapter._trace_sessions],
        [mask_pii(str(key)) for key in adapter._traces],
        {
            name: (mask_pii(str(value)) if value is not None else None)
            for name, value in env.items()
        },
    )
    return None


def record_progress_step(adapter: Any, note: str) -> bool:
    """Add an agent-authored step (mode B). True when it was shown."""
    trace = trace_for_current_session(adapter)
    if trace is None:
        return False
    step = trace.step(str(note))
    trace.complete(step, ok=True)
    return step is not None


def record_tool_step(
    adapter: Any,
    *,
    tool_name: str = "",
    status: Optional[str] = None,
    duration_ms: int = 0,
    error_type: Optional[str] = None,
    **_: Any,
) -> None:
    """Attach a finished tool call to its work item's trace.

    A step whose run cannot be identified is **dropped**, never guessed into
    some other topic: a trace that narrates another conversation's work is
    worse than a trace with a gap.
    """
    # ZULIP_TRACE_TOOL_MATCHER (#176): a tool-heavy turn otherwise renders a
    # board far too long to read. The engine's coalescing bounds the API
    # cost, not the readability.
    if not adapter._trace_cfg.allows_tool(tool_name):
        return

    trace = trace_for_current_session(adapter)
    if trace is None:
        return

    ok = (status or "ok") != "error"
    detail = ""
    if ok and duration_ms:
        detail = f"{duration_ms} ms"
    elif not ok:
        detail = error_type or "failed"
    step = trace.step(str(tool_name or "tool"))
    trace.complete(step, ok=ok, detail=detail)
    if step is None:
        logger.debug("zulip trace step dropped: tool=%r", tool_name)


# ── durable trace records (issue #161) ──────────────────────────────────────


def trace_records_path(adapter: Any) -> Path:
    safe = "".join(
        ch if (ch.isalnum() or ch in "._-") else "_"
        for ch in (adapter.email or "default")
    )
    return Path(adapter._data_dir) / f"zulip_traces_{safe}.json"


def load_trace_records(adapter: Any) -> dict:
    try:
        with open(trace_records_path(adapter), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning("zulip: unreadable trace record file, starting fresh: %s", e)
        return {}


def save_trace_records(adapter: Any, records: dict) -> None:
    path = trace_records_path(adapter)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(records, fh)
        os.replace(tmp, path)
    except Exception as e:
        logger.debug("zulip: could not persist trace records: %s", e)


def trace_record_key(key: str, message_id: int) -> str:
    """Durable-record key for one trace, unique per posted board.

    Records used to be keyed by the session key (chat + topic) alone, so a new
    run in the same topic overwrote the previous run's record before recovery
    could close its orphaned board — the orphan then showed ``Working`` forever.
    The message id is what recovery edits, so it belongs in the key.
    """
    return f"{key}\x00{int(message_id)}"


def persist_trace_record(
    adapter: Any, key: str, chat_id: str, metadata: Any, message_id: int
) -> None:
    records = load_trace_records(adapter)
    records[trace_record_key(key, message_id)] = {
        "message_id": int(message_id),
        "chat_id": str(chat_id),
        "topic": outbound.metadata_topic(metadata) or "",
        "started_at": time.time(),
    }
    save_trace_records(adapter, records)


def drop_trace_record(adapter: Any, key: str, message_id: int | None = None) -> None:
    """Forget one trace's durable record (or every record under ``key``).

    ``message_id`` scopes the drop to the board that actually finished, so a
    run in the same topic does not erase an older orphan's record before
    recovery can close it.
    """
    records = load_trace_records(adapter)
    changed = False
    if message_id is not None:
        candidate = trace_record_key(key, message_id)
        if candidate in records:
            records.pop(candidate, None)
            changed = True
        # Legacy record written before records were keyed per trace.
        legacy = records.get(key)
        if isinstance(legacy, dict) and legacy.get("message_id") == message_id:
            records.pop(key, None)
            changed = True
    else:
        prefix = key + "\x00"
        for candidate in [k for k in records if k == key or k.startswith(prefix)]:
            records.pop(candidate, None)
            changed = True
    if changed:
        save_trace_records(adapter, records)


async def recover_interrupted_traces(adapter: Any) -> int:
    """Close out traces whose run died with the previous process.

    A trace can only be finalized by the process that created it, so an
    abrupt restart (deploy, crash, OOM) would leave the topic showing
    ``Working`` forever — the one case where "no trace is left permanently
    in progress" fails. Those records are collapsed here to a terminal
    cancelled board. (Issue #161)
    """
    records = load_trace_records(adapter)
    if not records:
        return 0

    content = "**Cancelled**\n\nrun interrupted by a gateway restart"
    recovered = 0
    for key, record in list(records.items()):
        message_id = record.get("message_id") if isinstance(record, dict) else None
        if not isinstance(message_id, int):
            # Unusable record: drop it rather than retry it every start.
            records.pop(key, None)
            continue

        ok = False
        try:
            result = await adapter._sdk_call(
                adapter.client.update_message,
                {"message_id": message_id, "content": content},
                timeout=adapter._send_timeout,
            )
            ok = isinstance(result, dict) and result.get("result") == "success"
        except Exception as e:
            logger.warning(
                "zulip: could not close interrupted trace [key=%s]: %s", key, e
            )

        if not ok:
            # Typical cause: the realm's message-edit window has passed.
            # Log it, post the terminal state as a new message (the board
            # itself can no longer be edited), and STILL clear the record,
            # otherwise every start retries an edit the server will keep
            # refusing.
            logger.warning(
                "zulip: interrupted trace left unfinalized"
                " [key=%s message=%s]",
                key,
                message_id,
            )
            try:
                payload = trace_payload(
                    adapter,
                    str(record.get("chat_id", "")),
                    {"topic": record.get("topic", "")},
                    content,
                )
                if payload is not None:
                    await adapter._sdk_call(
                        adapter.client.send_message,
                        payload,
                        timeout=adapter._send_timeout,
                    )
            except Exception as e:
                logger.warning(
                    "zulip: could not post the cancelled notice [key=%s]: %s", key, e
                )

        records.pop(key, None)
        recovered += 1
        try:
            await adapter._audit_logger.log_event(
                "activity_trace_recovered",
                {
                    "chat_id": mask_pii(str(record.get("chat_id", ""))),
                    "topic": str(record.get("topic", "")),
                    "message_id": message_id,
                    "finalized": ok,
                },
            )
        except Exception:
            pass  # auditing never blocks recovery

    save_trace_records(adapter, records)
    if recovered:
        logger.info("zulip: closed %d interrupted trace(s) after restart", recovered)
    return recovered


def redact_trace_content(adapter: Any, content: str) -> str:
    """Known host credentials out of a trace write (SECURITY.md non-guarantee #3).

    Trace messages are posted and edited through the SDK, not through
    ``send()``, so the outbound secret guard never sees them. They are still
    agent-authored text in a room every topic member can read, so the same
    known-secret list is applied here. Best-effort by contract: a trace must
    never fail to render because the guard could not be consulted.
    """
    if not content or not block_secret_leaks_enabled():
        return content
    try:
        secrets = adapter._known_secrets()
    except Exception:
        return content
    if not secrets:
        return content
    redacted, count = redact_secrets(content, secrets)
    if count:
        logger.warning(
            "zulip activity trace redacted %d host credential(s)", count
        )
    return redacted


def start_trace(adapter: Any, event: Any) -> None:
    """Begin a trace for a work item. Never raises, never blocks the run."""
    if not adapter._trace_cfg.enabled:
        return
    source = getattr(event, "source", None)
    chat_id = str(getattr(source, "chat_id", "") or "")
    metadata = outbound.route_metadata(event)
    if not chat_id:
        return

    key = trace_key_for_event(event)
    if key in adapter._traces:
        return  # already tracing this work item

    title = "Working"
    if isinstance(metadata, dict) and metadata.get("trace_title"):
        title = str(metadata["trace_title"])

    async def post(content: str) -> Optional[int]:
        content = redact_trace_content(adapter, content)
        payload = trace_payload(adapter, chat_id, metadata, content)
        if payload is None:
            return None
        # A trace message is an outbound send like any other, so it records
        # the same delivery outcome (issue #145).
        topic = outbound.metadata_topic(metadata)
        try:
            result = await adapter._sdk_call(
                adapter.client.send_message, payload, timeout=adapter._send_timeout
            )
        except Exception:
            await adapter._audit_logger.log_deliver_failed(
                "send_exception", chat_id=chat_id, topic=topic
            )
            raise
        if not isinstance(result, dict) or result.get("result") != "success":
            await adapter._audit_logger.log_deliver_failed(
                "api_error", chat_id=chat_id, topic=topic
            )
            return None
        try:
            message_id = int(result.get("id"))
        except (TypeError, ValueError):
            return None
        await adapter._audit_logger.log_deliver_payload(
            chat_id=chat_id, topic=topic, message_id=str(message_id)
        )
        return message_id

    async def edit(message_id: int, content: str) -> bool:
        content = redact_trace_content(adapter, content)
        result = await adapter._sdk_call(
            adapter.client.update_message,
            {"message_id": message_id, "content": content},
            timeout=adapter._send_timeout,
        )
        return isinstance(result, dict) and result.get("result") == "success"

    async def rotate_record(old_id: int, new_id: int) -> None:
        # The board moved; move its durable record with it so a later crash
        # still has a message id that can be edited.
        drop_trace_record(adapter, key, old_id)
        persist_trace_record(adapter, key, chat_id, metadata, new_id)

    trace = activity_trace.ActivityTrace(
        post, edit, adapter._trace_cfg, title=title, on_rotate=rotate_record
    )
    # What the model was asked to carry (#225): the context line is measured on
    # the turn that was dispatched, before admission, and rides the stamp.
    # Best-effort by contract -- a measurement that cannot be computed must
    # leave the board exactly as it was, never delay or break the trace.
    try:
        report = metadata.get("context_report") if isinstance(metadata, dict) else None
        trace.state.context = history.render_context_line(report)
    except Exception:
        logger.debug("activity trace: context measurement unavailable", exc_info=True)
    adapter._traces[key] = trace
    adapter._trace_started[key] = time.monotonic()
    for alias in _session_aliases(adapter, event):
        adapter._trace_sessions[alias] = key
    # Posted in the background: that is one API round-trip and the agent run
    # must not wait on it. ``finish_trace`` awaits this task before
    # finalizing, so a fast turn cannot leave a stale "Working" board.
    try:
        adapter._trace_start_tasks[key] = asyncio.get_running_loop().create_task(
            start_trace_and_persist(adapter, trace, key, chat_id, metadata)
        )
    except RuntimeError:  # no running loop (sync caller): the trace is inert
        pass


async def start_trace_and_persist(
    adapter: Any, trace: Any, key: str, chat_id: str, metadata: Any
) -> None:
    """Post the trace, then remember it so a later start can close it out.

    The record is written only once the post succeeded: with no message id
    there is nothing for recovery to finalize. (Issue #161)
    """
    ok = await trace.start()
    if ok and trace.message_id is not None:
        persist_trace_record(adapter, key, chat_id, metadata, trace.message_id)


async def finish_trace(adapter: Any, event: Any, outcome: Any) -> None:
    """Finalize a work item's trace. Never raises into the gateway loop."""
    if not adapter._trace_cfg.enabled:
        return
    source = getattr(event, "source", None)
    chat_id = str(getattr(source, "chat_id", "") or "")
    metadata = outbound.route_metadata(event)
    key = trace_key_for_event(event)
    trace = adapter._traces.pop(key, None)
    if trace is None:
        return

    task = adapter._trace_start_tasks.pop(key, None)
    if task is not None:
        try:
            await task
        except Exception:
            pass  # a failed post already dropped the trace

    started = adapter._trace_started.pop(key, None)
    for alias, mapped in list(adapter._trace_sessions.items()):
        if mapped == key:
            adapter._trace_sessions.pop(alias, None)
    elapsed = max(0.0, time.monotonic() - started) if started else 0.0
    replied = key in adapter._trace_replied
    adapter._trace_replied.discard(key)

    status = getattr(outcome, "value", outcome)
    try:
        if status == "cancelled":
            note = f"cancelled after {elapsed:.0f}s"
            if not replied:
                note += " — no reply sent"
            await trace.finish(note=note)
        elif status == "failure":
            note = f"run failed after {elapsed:.0f}s"
            if not replied:
                note += " — no reply sent"
            await trace.fail(note)
        elif replied:
            await trace.finish(note=f"replied in {elapsed:.0f}s")
        else:
            # The case that used to be invisible: the run produced nothing.
            await trace.finish(note=f"run finished in {elapsed:.0f}s — no reply sent")
    except Exception as e:
        logger.warning("activity trace finalize failed (dropped): %s", e)
    finally:
        # Finalized here, so a later start must not try again — even when the
        # final edit failed, or recovery would retry it forever. (#161)
        # Scope the drop to THIS board: an older orphan in the same topic
        # keeps its record for restart recovery.
        message_id = getattr(trace, "message_id", None)
        if message_id is not None:
            drop_trace_record(adapter, key, message_id)
