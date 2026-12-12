"""Ownership pins for the picker I/O extraction (epic #307, child #308).

The sending, deleting and reply-routing half of the interactive picker moved
from ``zulip.adapter`` into ``zulip.picker_io``. Two things must stay true:

1. **The moved helpers are gone from the adapter.** A stale internal call
   raises ``AttributeError`` instead of reaching a half-moved body — the
   negative-control principle the wave tests established.
2. **The surface the host and ``inbound`` reach by name stays**, with each
   delegate resolving to the module that now owns the behaviour. The gateway
   enables the picker hooks exactly when ``ZulipAdapter`` defines them in its
   own ``__dict__``, and ``inbound.handle_message`` calls the reply handlers
   and ``note_picker_initiator`` by name.

The picker *state* (two registries and the initiator map) deliberately stays
on the adapter: the delegates and any instance patch read it there.
"""

from __future__ import annotations

import pytest

import zulip.adapter as adapter_module
import zulip.picker_io as picker_io

DELETED_METHODS = (
    "_picker_request",
    "_send_picker_form",
    "_picker_notice",
    "_picker_notice_for_chat",
    "_handle_choice_reply",
    "_picker_providers",
)

KEPT_DELEGATES = (
    "send_model_picker",
    "send_choice_picker",
    "handle_picker_reply",
    "handle_model_picker_reply",
    "note_picker_initiator",
    "handle_pick_model_command",
)

KEPT_STATE = ("_model_pickers", "_choice_pickers", "_picker_initiators")


class TestMovedHelpersAreGone:
    def test_private_helpers_are_not_on_the_class(self):
        for name in DELETED_METHODS:
            assert not hasattr(adapter_module.ZulipAdapter, name), name

    def test_stale_attribute_access_raises(self):
        """The negative control: this is what a missed migration looks like."""
        for name in DELETED_METHODS:
            with pytest.raises(AttributeError):
                getattr(adapter_module.ZulipAdapter, name)

    def test_host_capability_probe_is_not_re_exported(self):
        # Sole caller was ``handle_pick_model_command``, which now reads it
        # through the owning module. A second binding here would go stale.
        assert not hasattr(adapter_module, "providers_for_picker_available")
        assert callable(picker_io.providers_for_picker_available)


class TestKeptSurfaceStillResolves:
    def test_delegates_are_defined_on_the_adapter(self):
        # The host hook check is ``name in ZulipAdapter.__dict__``.
        for name in KEPT_DELEGATES:
            assert name in adapter_module.ZulipAdapter.__dict__, name

    def test_delegates_reach_the_owning_module(self):
        assert callable(picker_io.send_model_picker)
        assert callable(picker_io.send_choice_picker)
        assert callable(picker_io.handle_picker_reply)
        assert callable(picker_io.handle_model_picker_reply)
        assert callable(picker_io.note_picker_initiator)
        assert callable(picker_io.handle_pick_model_command)

    def test_state_attributes_are_still_created(
        self, mock_platform_config, monkeypatch
    ):
        import zulip.zulip_client as zulip_client_module

        monkeypatch.setattr(zulip_client_module, "ZULIP_AVAILABLE", True)

        class _NoNetworkClient:
            def __init__(self, **kwargs):
                pass

        class _ZulipModule:
            Client = _NoNetworkClient

        monkeypatch.setattr(zulip_client_module, "zulip", _ZulipModule())
        adapter = adapter_module.ZulipAdapter(mock_platform_config)
        for name in KEPT_STATE:
            assert hasattr(adapter, name), name
        assert hasattr(adapter._model_pickers, "open")
        assert hasattr(adapter._choice_pickers, "open")
