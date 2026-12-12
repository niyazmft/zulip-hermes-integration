"""Ownership pins for the reaction-trigger I/O extraction (#309, epic #307).

The fetch/resolve/audit half of the reaction trigger moved from
``zulip.adapter`` into ``zulip.reaction_io``. The connection loop and
``connect`` call the two entry points on the adapter by name, and the tests
pin the same spelling, so those stay as thin delegates. The private helpers
are gone, so a stale call raises ``AttributeError`` rather than reaching a
half-moved body.
"""

from __future__ import annotations

import pytest

import zulip.adapter as adapter_module
import zulip.reaction_io as reaction_io

DELETED_METHODS = (
    "_resolve_reaction_user",
    "_fetch_message",
)

KEPT_DELEGATES = (
    "_handle_reaction_event",
    "_check_reaction_trigger_subscriptions",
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
        assert callable(reaction_io.handle_reaction_event)
        assert callable(reaction_io.check_reaction_trigger_subscriptions)
        assert callable(reaction_io.fetch_message)
        assert callable(reaction_io.resolve_reaction_user)
