"""Ownership pins for the sticky-engagement I/O extraction (#311, epic #307).

The expiry scanner, the stop acknowledgement and the in-topic notice payload
moved from ``zulip.adapter`` into ``zulip.engagement_io``. The connection
lifecycle starts/cancels the scanner by name, ``inbound`` sends the stop ack
by name, and the tests pin both spellings, so they stay as thin delegates.
The deleted payload helper raises ``AttributeError`` rather than silently
no-oping.
"""

from __future__ import annotations

import pytest

import zulip.adapter as adapter_module
import zulip.engagement_io as engagement_io

DELETED_METHODS = ("_engagement_notice_payload",)

KEPT_DELEGATES = ("_ack_engagement_stop", "_engagement_expiry_loop")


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
        assert callable(engagement_io.engagement_expiry_loop)
        assert callable(engagement_io.ack_engagement_stop)
        assert callable(engagement_io.engagement_notice_payload)
