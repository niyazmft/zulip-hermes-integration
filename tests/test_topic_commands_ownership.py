"""Ownership pins for the topic-session command extraction (#312, epic #307).

The ``/topic-sessions`` listing, the inheritance-checked ``/continue`` switch
and the session-enumeration helpers moved from ``zulip.adapter`` into
``zulip.topic_commands``. ``inbound`` calls the two command replies by name,
``RoutingState`` reads the three helpers through the adapter, and the tests
pin those spellings — so they stay as thin delegates. The internal switch
helper and the module constant are gone from the adapter.
"""

from __future__ import annotations

import pytest

import zulip.adapter as adapter_module
import zulip.topic_commands as topic_commands

DELETED_METHODS = ("_continue_to_gateway_session",)

DELETED_MODULE_NAMES = ("_GATEWAY_SESSION_ID_RE",)

KEPT_DELEGATES = (
    "_route_entries",
    "_entry_for_conversation",
    "_observe_session_start",
    "_topic_sessions_command_reply",
    "_continue_command_reply",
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

    def test_moved_constant_is_not_re_exported(self):
        for name in DELETED_MODULE_NAMES:
            assert not hasattr(adapter_module, name), name
        assert topic_commands.GATEWAY_SESSION_ID_RE.fullmatch(
            "20260928_180207_789321ca"
        )


class TestKeptSurfaceStillResolves:
    def test_delegates_are_defined_on_the_adapter(self):
        for name in KEPT_DELEGATES:
            assert name in adapter_module.ZulipAdapter.__dict__, name

    def test_delegates_reach_the_owning_module(self):
        assert callable(topic_commands.topic_sessions_command_reply)
        assert callable(topic_commands.continue_command_reply)
        assert callable(topic_commands.continue_to_gateway_session)
        assert callable(topic_commands.route_entries)
        assert callable(topic_commands.entry_for_conversation)
        assert callable(topic_commands.observe_session_start)
