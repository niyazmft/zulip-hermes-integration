"""Sticky-engagement I/O for the Zulip adapter (#165, #166).

``zulip.engagement`` (L0, pure) owns ``EngagementConfig``, the
``TopicEngagementStore`` and its entries, the stop/end-session matchers and
the expiry-notice wording. This module is the I/O half: the expiry scanner
task, the in-topic stop acknowledgement, and the send payload for both.

Layering: this module imports ``engagement`` (L0), ``logger`` (L0) and
``zulip_client`` (L0), so it sits at L1. It never imports ``zulip.adapter``;
the adapter is an opaque collaborator whose ``client``, ``_sdk_call``,
``_send_timeout``, ``_engagement_cfg``, ``_engagement_store``,
``_queue_controller`` and ``_listening`` are read at call time.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from .engagement import EngagementEntry, format_expiry_notice_text
from .logger import mask_pii
from .zulip_client import parse_target

logger = logging.getLogger(__name__)


def engagement_notice_payload(
    stream_id: object, topic: str, content: str
) -> Optional[dict]:
    """In-topic send payload for an engagement notice.

    Resolved through ``parse_target`` — the same routing the reply uses — so a
    notice can never land in a different stream than the one it describes.
    """
    try:
        target = parse_target(str(stream_id))
    except (TypeError, ValueError):
        return None
    if target.get("type") != "stream":
        return None
    return {
        "type": "stream",
        "to": target["stream_id"],
        "topic": topic,
        "content": content,
    }


async def ack_engagement_stop(adapter: Any, message: dict, *, cleared: bool) -> None:
    """Acknowledge an explicit stop of sticky listening, in-topic."""
    if cleared:
        text_out = (
            "Okay — I'll stop listening on this topic. "
            "@mention me again when you want to continue."
        )
    else:
        text_out = (
            "I wasn't actively listening on this topic. "
            "@mention me to start a conversation."
        )
    payload = engagement_notice_payload(
        message.get("stream_id"), message.get("subject", ""), text_out
    )
    if payload is None:
        return
    try:
        await adapter._sdk_call(
            adapter.client.send_message, payload, timeout=adapter._send_timeout
        )
    except Exception as e:
        logger.warning("zulip engagement stop ack failed: %s", mask_pii(str(e)))


async def engagement_expiry_loop(adapter: Any) -> None:
    """Expire idle engagements and post an in-topic notice (#166).

    Only natural idle TTL expiry notifies; an explicit stop or session end
    clears silently. Runs only while the adapter is listening and only when
    engagement is enabled — the task is simply never started for mode=off.
    """
    interval = adapter._engagement_cfg.expiry_scan_seconds
    ttl_min = max(1, int(round(adapter._engagement_cfg.ttl_seconds / 60.0)))
    logger.info(
        "zulip engagement expiry scanner started [interval=%.0fs ttl=%sm]",
        interval,
        ttl_min,
    )
    while adapter._listening:
        try:
            await asyncio.sleep(interval)
            if not adapter._listening:
                break
            await adapter._queue_controller.sweep_stale_sessions()
            expired = adapter._engagement_store.pop_expired()
            if not expired:
                continue

            # Coalesce: one notice per (stream_id, topic).
            by_topic: dict[tuple[str, str], list[EngagementEntry]] = {}
            for entry in expired:
                by_topic.setdefault((entry.stream_id, entry.topic), []).append(
                    entry
                )

            if not adapter._engagement_cfg.expiry_notice:
                continue
            for (stream_id, topic), entries in by_topic.items():
                payload = engagement_notice_payload(
                    stream_id,
                    topic,
                    format_expiry_notice_text(ttl_minutes=ttl_min),
                )
                if payload is None:
                    continue
                try:
                    await adapter._sdk_call(
                        adapter.client.send_message,
                        payload,
                        timeout=adapter._send_timeout,
                    )
                    logger.info(
                        "zulip engagement expired notice [stream=%s topic=%s users=%d]",
                        stream_id,
                        topic,
                        len(entries),
                    )
                except Exception as e:
                    logger.warning(
                        "zulip engagement expired notice failed [stream=%s topic=%s]: %s",
                        stream_id,
                        topic,
                        mask_pii(str(e)),
                    )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning("zulip engagement expiry loop error: %s", str(e))
