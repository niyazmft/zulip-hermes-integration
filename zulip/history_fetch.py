"""Topic-history fetch and bot-owner seeding for the Zulip adapter (#148, #214).

``zulip.history`` (L1) is the pure half: the observed-topic buffer, the
addressed-topic tracker, block rendering and measuring, and ``ContextReport``.
This module is the fetch half — the bounded ``get_messages`` harvest, the
``GET /users/me`` owner resolution that seeds the DM allowlist, and the
per-turn quoted-context assembly that ties both together.

Layering: this module imports ``history`` (L1), ``commands`` (L1), ``policy``
(L1), ``zulip_client`` (L0) and ``logger`` (L0), so it sits at L2. It never
imports ``zulip.adapter``; the adapter is an opaque collaborator whose client,
``_sdk_call``, timeouts and history settings are read at call time.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from . import history
from .commands import is_command
from .logger import mask_pii
from .policy import bot_owner_address, owner_email_from_user
from .zulip_client import user_lookup_call

logger = logging.getLogger(__name__)


async def seed_bot_owner_dm_allowlist(adapter: Any, profile: dict) -> None:
    """Seed the DM allowlist with the bot's Zulip owner, best-effort (#214).

    The recommended profile sets ``ZULIP_DM_POLICY=allowlist``, but a fresh
    install has no address to allow-list, so the owner is read from Zulip:
    the ``GET /users/me`` payload reports ``bot_owner_id``, which resolves to
    an address through ``user_lookup_call`` (the SDK exposes no single
    consistent single-user method -- issue #196).

    Best-effort by design: a lookup that fails must never stop the adapter
    connecting. Streams still work, and a DM-only problem is not worth a dead
    bot. Every failure path ends in the loud, actionable warning that names
    the setting which fixes it, so an operator is never left guessing why
    nobody can DM the bot.

    The resolved address is also remembered as *the* owner identity
    (``_resolved_bot_owner_email``), because the approval authority (#228)
    must ask the same question of the same resolver -- a second owner concept
    is the drift the epic forbids.
    """
    if not adapter._policy.needs_bot_owner_lookup():
        return

    target = bot_owner_address(profile)
    if "@" in target:
        # The payload already named the owner, so no round-trip is needed.
        email = target.lower()
    else:
        lookup, args = (
            user_lookup_call(adapter.client, target) if target else (None, ())
        )
        if lookup is None:
            adapter._policy.report_unresolved_bot_owner()
            return

        try:
            result = await adapter._sdk_call(
                lookup, *args, timeout=adapter._connect_timeout
            )
        except Exception as exc:
            logger.warning(
                "zulip bot-owner lookup failed [error=%s]", mask_pii(str(exc))
            )
            adapter._policy.report_unresolved_bot_owner()
            return

        email = owner_email_from_user(result)

    if not email:
        adapter._policy.report_unresolved_bot_owner()
        return

    if adapter._policy.seed_dm_allowlist(email):
        logger.info(
            "zulip DM allowlist seeded with the bot owner [owner=%s]",
            mask_pii(email),
        )
    adapter._resolved_bot_owner_email = email


async def quoted_topic_history(
    adapter: Any,
    stream_name: str,
    stream_id: Any,
    topic: str,
    *,
    content: str,
    addressed: bool,
    report_out: list | None = None,
    require_fresh: bool = False,
) -> str:
    """Quoted context prepended to the agent-facing body for one turn.

    Two independent sources: the observed-topic buffer (#153), which costs
    nothing and only exists for a turn the bot was addressed in, and an
    optional harvested slice of real topic history (#148). A normal harvest
    is best-effort. A coordinated turn requires a fresh slice and checks
    its result before admission. Neither block reaches a slash command
    or a policy/rate-limit gate.

    ``report_out`` is an optional one-slot collector: when given, exactly one
    :class:`zulip.history.ContextReport` describing this turn is appended to
    it, whether or not anything was injected. That is how the activity trace
    learns what the model was asked to carry (issue #225) without this method
    having to return two values.
    """
    # Bookkeeping first (#217): a turn the bot was addressed in makes this topic
    # part of the conversation, which is what later lets chatter here be
    # observed at all. Deliberately independent of whether anything is quoted,
    # and before the command guard, because a command still addressed the bot.
    if addressed:
        adapter._addressed_topics.mark(stream_id, topic)

    blocks: list[str] = []
    history_chars = history_messages = 0
    observed_chars = observed_messages = 0
    harvest = history.HARVEST_NOT_ATTEMPTED

    # Slash commands belong to the gateway — never spend a harvest on them
    # and never modify their body (#148, #190).
    if not is_command(content):
        if adapter._observe_group and addressed:
            observed = adapter._observed_context.render(stream_id, topic)
            if observed:
                blocks.append(f"{history.OBSERVED_HISTORY_LABEL}\n{observed}")
                observed_chars, observed_messages = history.measure_block(observed)

        if require_fresh:
            harvested, harvest = await harvest_history_block(
                adapter, stream_name, topic, require_fresh=True
            )
        elif adapter._history_mode != "off" and (
            adapter._history_mode == "always"
            or history.history_intent_matches(content)
        ):
            harvested, harvest = await harvest_history_block(
                adapter, stream_name, topic
            )
        else:
            harvested = ""
        if harvested:
            blocks.append(f"{history.FETCHED_HISTORY_LABEL}\n{harvested}")
            history_chars, history_messages = history.measure_block(harvested)

    if report_out is not None:
        report_out.append(
            history.ContextReport(
                history_chars=history_chars,
                history_messages=history_messages,
                observed_chars=observed_chars,
                observed_messages=observed_messages,
                harvest=harvest,
            )
        )

    if not blocks:
        return ""
    return "\n\n".join(blocks) + "\n\n"


async def fetch_stream_history(
    adapter: Any, stream_name: str, topic: str, *, require_fresh: bool = False
) -> list[dict]:
    """Narrow ``[stream, topic]`` fetch of the newest topic messages (#148).

    The synchronous SDK call runs through ``_sdk_call`` so it is bounded
    and cannot block the event loop. A non-success response yields an empty
    list rather than an error.
    """
    narrow = [{"operator": "stream", "operand": stream_name}]
    if topic or require_fresh:
        narrow.append({"operator": "topic", "operand": topic})
    result = await adapter._sdk_call(
        adapter.client.get_messages,
        {
            "anchor": "newest",
            "num_before": adapter._history_max_messages,
            "num_after": 0,
            "narrow": narrow,
        },
        timeout=history.HISTORY_FETCH_TIMEOUT,
    )
    if isinstance(result, dict) and result.get("result") == "success":
        messages = result.get("messages")
        if isinstance(messages, list):
            return messages
    if require_fresh:
        raise ValueError("Zulip did not return a topic history response")
    return []


async def harvest_history_block(
    adapter: Any, stream_name: str, topic: str, *, require_fresh: bool = False
) -> tuple[str, str]:
    """Best-effort quoted slice of the real topic history (#148).

    Returns ``(text, outcome)``. The outcome is what the status board needs
    (issue #225): a harvest that timed out, one that failed and one that
    simply found nothing all yield no text, and conflating them makes a slow
    realm look like an empty one.

    Streams/topics only — DMs have their own per-user sessions and are
    never harvested across. Any error response or timeout is logged and
    dropped, so a slow or failing Zulip API can never fail or unboundedly
    delay a dispatch.

    The fetch is reached through ``adapter._fetch_stream_history`` so an
    instance patch of that seam still takes effect (tests/test_context_measure.py
    drives the timeout and failure paths that way).
    """
    try:
        fetch = (
            adapter._fetch_stream_history(stream_name, topic, require_fresh=True)
            if require_fresh
            else adapter._fetch_stream_history(stream_name, topic)
        )
        messages = await asyncio.wait_for(
            fetch, timeout=history.HISTORY_FETCH_TIMEOUT
        )
    except asyncio.TimeoutError:
        logger.warning(
            "zulip history harvest timed out (dropped) [stream=%s topic=%s]",
            mask_pii(stream_name),
            mask_pii(topic),
        )
        return "", history.HARVEST_TIMEOUT
    except Exception as e:
        logger.warning(
            "zulip history harvest failed (dropped): %s", mask_pii(str(e))
        )
        return "", history.HARVEST_FAILED
    if not messages:
        return "", history.HARVEST_EMPTY
    # Group policy decides who may send stream messages to the bot. Quoted
    # history is fed into an allowed user's turn, so a sender the policy
    # refuses must not enter it -- otherwise an excluded account can inject
    # instructions into someone else's run. A set lookup per message, bounded
    # by ZULIP_HISTORY_MAX_MESSAGES, with no network cost.
    messages = [
        message
        for message in messages
        if adapter._policy.can_group_message(
            str(message.get("sender_email") or "")
        )
    ]
    if not messages:
        return "", history.HARVEST_EMPTY
    text = history.render_history_block(
        messages,
        max_messages=adapter._history_max_messages,
        window_hours=adapter._history_window_hours,
        max_chars=adapter._history_max_chars,
    )
    return text, (history.HARVEST_INJECTED if text else history.HARVEST_EMPTY)
