"""Reaction-trigger I/O for the Zulip adapter (epic #149 / #163, #164).

``zulip.reaction_triggers`` (L0) is the pure half: matching an event against
the configured emoji map, eligibility of the target message, the dedupe key,
the subscription-gap diff and the synthetic turn's payload. This module is the
I/O half — fetching the reacted message, resolving the reacting user, writing
the audit rows, and handing the synthetic message back to the inbound chain.

``reaction_triggers`` is L0 and must stay dependency-free, which is why the
I/O cannot live there.

Layering: this module imports ``reaction_triggers`` (L0) and ``logger`` (L0),
so it sits at L1. It never imports ``zulip.adapter``; the adapter is an opaque
collaborator whose ``client``, ``_sdk_call``, ``_read_timeout``,
``_reaction_trigger_cfg``, ``_dedupe``, ``_audit_logger``, ``_streams_filter``,
``_bot_user_id`` and ``_handle_message`` are read at call time.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from .logger import mask_pii
from .reaction_triggers import (
    build_reaction_trigger_message,
    find_unsubscribed_streams,
    is_eligible_target_message,
    match_reaction_trigger,
    reaction_dedupe_key,
)

logger = logging.getLogger(__name__)


async def resolve_reaction_user(adapter: Any, user_id: str):
    """Resolve the reacting user's email (a reaction event carries no user
    object). Returns ``(email, full_name)``; email is ``None`` on failure."""
    user = await adapter.get_user_info(user_id)
    if user and user.get("email"):
        return user["email"], (user.get("full_name") or "")
    return None, None


async def fetch_message(adapter: Any, message_id: str) -> Optional[dict]:
    """Fetch a single Zulip message by id, bounded and best-effort."""
    try:
        mid = adapter._validate_message_id(message_id)
    except ValueError:
        return None
    try:
        result = await adapter._sdk_call(
            adapter.client.get_raw_message, mid, timeout=adapter._read_timeout
        )
    except Exception as e:
        logger.warning(
            "zulip reaction trigger: message fetch failed [id=%s error=%s]",
            mask_pii(message_id),
            mask_pii(str(e)),
        )
        return None
    if isinstance(result, dict) and result.get("result") == "success":
        message = result.get("message")
        if isinstance(message, dict):
            return message
    return None


async def handle_reaction_event(adapter: Any, event: dict) -> None:
    """Turn a configured reaction on the bot's own message into a turn.

    The synthetic turn carries the *reacting human* as its sender, so
    every authorisation and rate-limit decision is made about them. A
    reaction is never an authorisation bypass. (Epic #149 / #163)
    """
    matched = match_reaction_trigger(event, adapter._reaction_trigger_cfg)
    if not matched:
        return
    try:
        dedupe_key = reaction_dedupe_key(
            matched.message_id, matched.emoji, matched.user_id
        )
        if adapter._dedupe.check(dedupe_key):
            logger.debug(
                "zulip reaction trigger dedupe hit [msg=%s emoji=%s]",
                mask_pii(matched.message_id),
                matched.emoji,
            )
            return

        user_email, user_name = await resolve_reaction_user(adapter, matched.user_id)
        if not user_email:
            # Fail closed *and say so*: dispatching without an authorizable
            # sender would only produce a silent policy drop. (#164)
            logger.warning(
                "zulip reaction trigger dropped: could not resolve the "
                "reacting user's email [user_id=%s msg=%s emoji=%s]",
                mask_pii(matched.user_id),
                mask_pii(matched.message_id),
                matched.emoji,
            )
            await adapter._audit_logger.log_event(
                "reaction_trigger_dropped",
                {
                    "message_id": matched.message_id,
                    "emoji": matched.emoji,
                    "user_id": matched.user_id,
                    "reason": "unresolved_sender",
                },
            )
            return

        allowed, reason = adapter.reaction_authorization(user_email)
        if not allowed:
            if reason == "no_owner":
                logger.warning(
                    "zulip reaction trigger dropped: owner-only authority is "
                    "set but the bot owner could not be resolved [msg=%s emoji=%s]",
                    mask_pii(matched.message_id),
                    matched.emoji,
                )
            else:
                logger.info(
                    "zulip reaction trigger ignored: reactor is not the bot "
                    "owner [msg=%s emoji=%s sender=%s]",
                    mask_pii(matched.message_id),
                    matched.emoji,
                    mask_pii(user_email),
                )
            await adapter._audit_logger.log_event(
                "reaction_trigger_dropped",
                {
                    "message_id": matched.message_id,
                    "emoji": matched.emoji,
                    "user_id": matched.user_id,
                    "sender_id": user_email,
                    "reason": reason,
                },
            )
            return

        target = await fetch_message(adapter, matched.message_id)
        if not is_eligible_target_message(
            target,
            any_message=adapter._reaction_trigger_cfg.any_message,
            bot_user_id=getattr(adapter, "_bot_user_id", ""),
            bot_email=adapter.email or "",
        ):
            logger.info(
                "zulip reaction trigger ignored: ineligible target "
                "[msg=%s emoji=%s]",
                mask_pii(matched.message_id),
                matched.emoji,
            )
            return

        stream_name = str(target.get("display_recipient") or "").strip()
        if not stream_name:
            logger.info(
                "zulip reaction trigger ignored: no stream name [msg=%s]",
                mask_pii(matched.message_id),
            )
            return
        if (
            adapter._streams_filter is not None
            and stream_name.lower() not in adapter._streams_filter
        ):
            logger.info(
                "zulip reaction trigger ignored: stream not monitored "
                "[stream=%s]",
                mask_pii(stream_name),
            )
            return
        topic = str(target.get("subject") or "").strip() or "general"

        logger.info(
            "zulip reaction trigger fired [msg=%s emoji=%s sender=%s "
            "stream=%s topic=%s]",
            mask_pii(matched.message_id),
            matched.emoji,
            mask_pii(user_email),
            mask_pii(stream_name),
            mask_pii(topic),
        )
        await adapter._audit_logger.log_event(
            "reaction_trigger",
            {
                "message_id": matched.message_id,
                "emoji": matched.emoji,
                "sender_id": user_email,
                "stream": stream_name,
                "topic": topic,
            },
        )

        synthetic = build_reaction_trigger_message(
            target,
            matched,
            stream_name,
            topic,
            user_email=user_email,
            user_name=user_name,
        )
        await adapter._handle_message(synthetic)
    except Exception as e:
        logger.error(
            "zulip reaction trigger failed [msg=%s error=%s]",
            mask_pii(matched.message_id),
            mask_pii(str(e)),
        )


async def check_reaction_trigger_subscriptions(adapter: Any) -> None:
    """Warn about monitored streams the bot is not subscribed to (#164).

    Zulip only delivers ``reaction`` events for streams the user is
    subscribed to, while ``message`` events arrive anyway, so an
    unsubscribed monitored stream looks healthy while the trigger silently
    never fires.
    """
    if not adapter._reaction_trigger_cfg.enabled:
        return
    try:
        result = await adapter._sdk_call(
            adapter.client.get_subscriptions, {}, timeout=adapter._read_timeout
        )
    except Exception as e:
        logger.warning(
            "zulip reaction trigger subscription check failed: %s",
            mask_pii(str(e)),
        )
        return
    subscriptions = (
        result.get("subscriptions", []) if isinstance(result, dict) else []
    )
    subscribed = [
        str(s.get("name") or "")
        for s in subscriptions
        if isinstance(s, dict)
    ]
    if adapter._streams_filter is None:
        # "*" cannot be enumerated, so report what we are subscribed to
        # instead of pretending we verified the monitor set.
        logger.info(
            "zulip reaction triggers enabled; monitoring all streams; "
            "subscribed to: %s",
            ", ".join(sorted(n for n in subscribed if n)) or "(none)",
        )
        return
    missing = find_unsubscribed_streams(
        sorted(adapter._streams_filter), subscribed
    )
    if missing:
        logger.warning(
            "zulip reaction triggers will not fire in monitored streams "
            "the bot is not subscribed to: %s",
            ", ".join(missing),
        )
        await adapter._audit_logger.log_event(
            "reaction_trigger_subscription_gap",
            {"streams": missing},
        )
    else:
        logger.info(
            "zulip reaction triggers: bot is subscribed to every "
            "monitored stream"
        )
