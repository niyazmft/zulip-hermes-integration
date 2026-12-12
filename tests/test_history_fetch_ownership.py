"""Ownership pins for the history-fetch extraction (#310, epic #307).

The bounded ``get_messages`` harvest, the bot-owner lookup and the per-turn
quoted-context assembly moved from ``zulip.adapter`` into
``zulip.history_fetch``. The per-turn entry point, the owner seeding and the
fetch seam stay as thin delegates because ``inbound``/``connect`` and the
tests call them by name — including an *instance* patch of
``_fetch_stream_history`` that drives the timeout and failure paths. The
deleted helper raises ``AttributeError`` instead of silently no-oping.
"""

from __future__ import annotations

import pytest

import zulip.adapter as adapter_module
import zulip.history_fetch as history_fetch

DELETED_METHODS = ("_harvest_history_block",)

KEPT_DELEGATES = (
    "_quoted_topic_history",
    "_fetch_stream_history",
    "seed_bot_owner_dm_allowlist",
)


class TestMovedHelpersAreGone:
    def test_private_helpers_are_not_on_the_class(self):
        for name in DELETED_METHODS:
            assert not hasattr(adapter_module.ZulipAdapter, name), name

    def test_stale_attribute_access_raises(self):
        """The negative control: this is what a missed migration looks like."""
        for name in DELETED_METHODS:
            with pytest.raises(AttributeError):
                getattr(adapter_module.ZulipAdapter, name)


class TestKeptSurfaceStillResolves:
    def test_delegates_are_defined_on_the_adapter(self):
        for name in KEPT_DELEGATES:
            assert name in adapter_module.ZulipAdapter.__dict__, name

    def test_delegates_reach_the_owning_module(self):
        assert callable(history_fetch.quoted_topic_history)
        assert callable(history_fetch.fetch_stream_history)
        assert callable(history_fetch.harvest_history_block)
        assert callable(history_fetch.seed_bot_owner_dm_allowlist)
