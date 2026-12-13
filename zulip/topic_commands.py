"""``/topic-sessions`` and ``/continue`` rendering for the Zulip adapter (#312).

The conversation registry itself lives in ``zulip.routing`` (``RoutingState``
owns ``TopicConversationRegistry`` and the gateway session-store seam). This
module owns the two user-facing commands that read it: the listing, the
inheritance-checked switch, and the small helpers that enumerate gateway
sessions for a lineage.

Layering: this module imports ``routing`` (L4) for the conversation-id regex
and ``logger`` (L0), so it sits at L5. It never imports ``zulip.adapter``; the
adapter is an opaque collaborator whose ``_routing``, ``_session_store`` and
``_session_db`` are read at call time. ``RoutingState`` reaches the helpers
through the adapter's delegates, so no upward import is created.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from .logger import mask_pii
from .routing import _CONVERSATION_ID_RE

logger = logging.getLogger(__name__)

# Gateway session ids: <YYYYMMDD>_<HHMMSS>_<hex> (e.g. 20260928_180207_789321ca).
GATEWAY_SESSION_ID_RE = re.compile(r"^\d{8}_\d{6}_[0-9a-f]+$")


def _safe_label(value: Any) -> str:
    """Flatten a user-controlled topic label for a bot-authored reply.

    Topic names are user-supplied and can contain newlines, backticks and
    quotes. Interpolated raw, they can close the surrounding quote/emphasis and
    make the bot post arbitrary Markdown, including mentions.
    """
    return " ".join(
        str(value or "").replace("`", "'").replace('"', "'").split()
    )


def route_entries(adapter: Any) -> dict:
    """Live gateway routing entries keyed by ``session_key`` (public
    ``SessionStore.list_sessions()``; empty on any failure)."""
    store = getattr(adapter, "_session_store", None)
    if store is None:
        return {}
    try:
        entries = store.list_sessions() or []
    except Exception as exc:
        logger.debug("zulip store.list_sessions unavailable: %s", exc)
        return {}
    return {e.session_key: e for e in entries}


def entry_for_conversation(entries: dict, conversation_id: str):
    """The routing entry whose key tail is this conversation id."""
    for key, entry in entries.items():
        if key.rsplit(":", 1)[-1] == conversation_id:
            return key, entry
    return None, None


def observe_session_start(
    adapter: Any, stream_id: int, conversation_id: str
) -> None:
    """First sight of a conversation's live session records its start.

    Labels are per session (the topic name where the session was
    created — the current name for a freshly minted generation), not
    per lineage, so they stay truthful across renames between
    generations. First record wins; derivation (see
    ``derive_session_start``) covers sessions minted before the
    labels existed. Failures never disturb message flow.
    """
    if adapter._routing._conversations is None:
        return
    try:
        _key, entry = entry_for_conversation(
            route_entries(adapter), conversation_id
        )
        if entry is None or not entry.session_id:
            return
        if (
            adapter._routing._conversations.session_start(
                stream_id, entry.session_id
            )
            is None
        ):
            adapter._routing._conversations.record_session_start(
                stream_id, conversation_id, entry.session_id
            )
    except Exception:
        logger.debug(
            "zulip session-start observation failed [conv=%s]",
            conversation_id, exc_info=True,
        )


def topic_sessions_command_reply(adapter: Any, stream_id: int, topic: str) -> str:
    """``/topic-sessions`` (topic sessions): list this topic's session set.

    Read-only for bindings: the current session plus every former
    session, each labeled with the topic where it was created. The
    only write is the first-sight start-label record (v6): ``/new``
    is core-handled and never reaches this adapter, so a fresh
    generation checked before any message traffic must be observed
    here — otherwise its line falls back to the lineage origin
    (Topic261002-2 case). Bindings are not changed;
    ``/continue <session-id>`` (R7) switches.
    """

    if adapter._routing._conversations is None:
        return (
            "Topic sessions are disabled"
            " (set ZULIP_TOPIC_SESSIONS=true to enable them)."
        )
    current_id, current_origin, members = (
        adapter._routing._conversations.sessions_for_topic(stream_id, topic)
    )
    # First sight counts here too (see docstring): observe the live
    # session so its line below shows the name it was minted under.
    if current_id is not None:
        observe_session_start(adapter, stream_id, current_id)

    entries = route_entries(adapter)
    db = adapter._session_db()
    store_missing = getattr(adapter, "_session_store", None) is None

    def _lineage_sessions(conversation_id: str):
        """All known gateway sessions of one lineage, newest first,
        plus the currently-live id (None when the lineage has no live
        routing entry). Users never see the lineage id itself — only
        its gateway session ids, labeled with the lineage's origin."""
        key, entry = entry_for_conversation(entries, conversation_id)
        live = entry.session_id if entry is not None else None
        ids = []
        if db is not None and key is not None:
            try:
                rows = db.list_sessions_rich(
                    session_key=key, limit=50,
                    order_by_last_active=True, include_hidden=True,
                )
            except Exception as exc:
                logger.debug(
                    "zulip session enumeration unavailable [conv=%s]: %s",
                    conversation_id, exc,
                )
                rows = []
            for row in rows:
                sid = (row or {}).get("id") or (row or {}).get(
                    "session_id")
                if sid and sid not in ids:
                    ids.append(sid)
        if live is not None and live not in ids:
            ids.insert(0, live)
        return live, ids

    # Degraded mode (gateway store not wired): the gateway session ids
    # cannot be known, so lines render without ids rather than falling
    # back to lineage ids (which are plumbing, never user-facing).
    lines = []
    if store_missing:
        # Degraded (gateway store not wired): the gateway session ids
        # cannot be known, so lines render without ids rather than
        # falling back to lineage ids (plumbing, never user-facing).
        number = 0
        if current_id is not None:
            number += 1
            lines.append(
                f"{number}) **(current)**"
                f' — started in "{_safe_label(current_origin)}"'
            )
        for _member_id, member_origin in members:
            number += 1
            lines.append(f'{number}) — started in "{_safe_label(member_origin)}"')
        body = [f"📋 Sessions in this topic: {number}"]
        if lines:
            body += ["", *lines]
        if number > 1:
            body += [""]
            body.append(
                "Use `/continue <session-id>` to switch to another"
                " session."
            )
        logger.debug(
            "zulip /topic-sessions listing (degraded)"
            " [channel=%s topic=%r count=%d]",
            stream_id, mask_pii(topic), number,
        )
        return "\n".join(body)

    lines = []
    number = 0
    for is_current, origin, conv in (
        [(True, current_origin, current_id)] if current_id is not None else []
    ) + [(False, origin, member_id) for member_id, origin in members]:
        live, ids = _lineage_sessions(conv)
        for position, sid in enumerate(ids):
            number += 1
            if is_current and sid == live:
                marker = " **(current)**"
            elif not is_current and (
                sid == live or (position == 0 and live is None)
            ):
                marker = " **(last)**"
            else:
                marker = ""
            label = (
                adapter._routing._conversations.session_start(stream_id, sid)
                or origin
            )
            lines.append(
                f'{number}) `{sid}`{marker} — started in "{_safe_label(label)}"'
            )
    body = [f"📋 Sessions in this topic: {number}"]
    if lines:
        body += ["", *lines]
    if number > 1:
        body += [""]
        body.append(
            "Use `/continue <session-id>` to switch to another session."
        )
    logger.debug(
        "zulip /topic-sessions listing [channel=%s topic=%r count=%d]",
        stream_id, mask_pii(topic), number,
    )
    return "\n".join(body)


def continue_command_reply(
    adapter: Any, stream_id: int, topic: str, arg: str = ""
) -> str:
    """``/continue <gateway-session-id>`` (R7, inheritance-scoped).

    Switches this topic to a gateway session from ITS OWN session
    set — the lineages it created plus those handed to it by full
    renames (merges) — as listed by ``/topic-sessions``. Only a
    gateway session id is accepted (user ruling): lineage
    (conversation) ids are grouping labels, not switch tokens.
    Bare ``/continue`` does nothing: there is no implicit pick, and
    a session held by another topic (or orphaned) can never be
    named here, because its lineage is not part of this topic's set.
    """
    if adapter._routing._conversations is None:
        return (
            "Topic sessions are disabled"
            " (set ZULIP_TOPIC_SESSIONS=true to enable them)."
        )
    arg = (arg or "").strip()
    if not arg:
        return (
            "Usage: `/continue <session-id>` — switch this topic to one"
            " of its own gateway sessions (`YYYYMMDD_HHMMSS_hex`, as"
            " listed by `/topic-sessions`). `/continue` alone does"
            " nothing."
        )
    token = arg.split()[0]
    if GATEWAY_SESSION_ID_RE.fullmatch(token):
        return continue_to_gateway_session(adapter, stream_id, topic, token)
    return (
        "That is not a session id shown by `/topic-sessions`."
        " Nothing was changed."
    )


def continue_to_gateway_session(
    adapter: Any, stream_id: int, topic: str, session_id: str
) -> str:
    """/continue <gateway-session-id>: one-command switch.

    Resolves the gateway session (live via the routing index, past
    generations via the state-db seam), verifies its conversation
    belongs to THIS topic's own set (R7 inheritance law — a session
    held by another topic or orphaned is never reachable), re-binds
    the topic when needed, and switches the gateway session — all in
    one command.
    """
    store = getattr(adapter, "_session_store", None)
    if store is None:
        return (
            "Session switching is unavailable (no session store wired)."
            " Nothing was changed."
        )

    # 1. Resolve the session to its routing key / conversation.
    key = None
    entry = None
    try:
        entry = store.lookup_by_session_id(session_id)
    except Exception as exc:
        logger.debug("zulip lookup_by_session_id failed: %s", exc)
    if entry is not None:
        key = entry.session_key
    else:
        db = adapter._session_db()
        if db is not None:
            try:
                row = db.get_session(session_id)
            except Exception as exc:
                logger.debug("zulip get_session failed: %s", exc)
                row = None
            key = (row or {}).get("session_key")
    if not key:
        return (
            f"No session `{session_id}` was found — use a session id"
            " shown by `/topic-sessions`. Nothing was changed."
        )
    conversation_id = key.rsplit(":", 1)[-1]
    if not _CONVERSATION_ID_RE.fullmatch(conversation_id):
        return (
            "That session is not part of this topic's sessions — use a"
            " session id shown by `/topic-sessions`. Nothing was changed."
        )

    # 2. Inheritance verification (R7): the conversation must be part
    # of this topic's own set.
    current = adapter._routing._conversations.lookup(stream_id, topic)
    if current is None:
        return "This topic has no session yet — nothing to continue."
    if conversation_id == current and entry is not None:
        return f"Already talking in session `{session_id}` here."
    if conversation_id != current:
        member_ids = {
            member_id
            for member_id, _origin in adapter._routing._conversations.sessions_for_topic(
                stream_id, topic
            )[2]
        }
        if conversation_id not in member_ids:
            return (
                "That session is not one of this topic's sessions —"
                " use a session id shown by `/topic-sessions`."
                " Nothing was changed."
            )
        adapter._routing._conversations.rebind(stream_id, topic, conversation_id)

    # 3. Switch the gateway session under the lineage's key.
    entries = route_entries(adapter)
    expected = entries[key].session_id if key in entries else None
    try:
        switched = store.switch_session(
            key, session_id, expected_session_id=expected
        )
    except Exception as exc:
        logger.warning(
            "zulip switch_session failed [key=%s target=%s]: %s",
            mask_pii(key), session_id, exc,
        )
        switched = None
    origin = adapter._routing._conversations.sessions_for_topic(stream_id, topic)[1]
    if switched is None:
        if key not in route_entries(adapter):
            return (
                "The topic binding moved, but the gateway has no live"
                " route for that lineage yet — send a message and it"
                " will start there."
            )
        return (
            "That lineage moved while switching — please try"
            " `/continue` again."
        )
    adapter._routing._conversations.record_session_start(
        stream_id, conversation_id, session_id
    )
    label = (
        adapter._routing._conversations.session_start(stream_id, session_id) or origin
    )
    logger.debug(
        "zulip gateway session switched via /continue"
        " [channel=%s conv=%s session=%s topic=%r]",
        stream_id, conversation_id, session_id, mask_pii(topic),
    )
    return (
        f"🔗 This topic now talks in session `{session_id}`"
        f", started in **{_safe_label(label)}**."
    )
