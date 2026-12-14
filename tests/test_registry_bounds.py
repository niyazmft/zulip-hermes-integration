"""Bounds and hot-path guards for the stable-topic registry (issue #331).

Three properties are pinned here:

* the registry cannot grow without bound on traffic a realm member controls;
* pre-resolution runs only for messages that can reach a turn (the F1 rename
  ordering still holds for those);
* the per-message relabel touches the affected lane, not the whole index.
"""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

import zulip.zulip_client as zulip_client_module
from tests.conftest import MockZulipClient
from tests.test_origin_label_refresh import _Source, _Store, _stream_entry
import zulip.conversations as conversations
import zulip.inbound as inbound
from zulip.engagement import MODE_STICKY_TOPIC


@pytest.fixture
def adapter(mock_platform_config, monkeypatch, tmp_path):
    monkeypatch.setenv("ZULIP_CHATMODE", "oncall")
    monkeypatch.setenv("ZULIP_TOPIC_SESSIONS", "true")
    monkeypatch.setenv("HERMES_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(zulip_client_module, "ZULIP_AVAILABLE", True)

    class MockZulipModule:
        class Client:
            def __init__(self, **kwargs):
                self._client = MockZulipClient(**kwargs)

            def __getattr__(self, name):
                return getattr(self._client, name)

    monkeypatch.setattr(zulip_client_module, "zulip", MockZulipModule())

    from zulip.adapter import ZulipAdapter

    a = ZulipAdapter(mock_platform_config)
    a.email = "bot@zulip.com"
    a.bot_full_name = "Bot"
    a.handle_message = AsyncMock()
    return a


def _stream(
    content="hello",
    *,
    sender="user@zulip.com",
    stream="general",
    topic="topic",
    flags=None,
    msg_id=1,
    stream_id=7,
):
    return {
        "id": msg_id,
        "type": "stream",
        "stream_id": stream_id,
        "display_recipient": stream,
        "subject": topic,
        "content": content,
        "sender_email": sender,
        "sender_full_name": sender.split("@")[0],
        "sender_id": 42,
        "flags": flags or [],
    }


class TestPreResolvePreview:
    def test_unaddressed_new_topic_is_skipped(self, adapter):
        msg = _stream("just chatting")
        assert inbound.should_pre_resolve_conversation(adapter, msg) is False
        assert adapter._routing._pending_conversations == {}
        assert adapter._conversations.lookup(7, "topic") is None

    def test_mention_is_resolved(self, adapter):
        msg = _stream("hi", flags=["mentioned"])
        assert adapter._should_pre_resolve_conversation(msg) is True
        adapter._pre_resolve_conversation(msg, "2")
        assert "2" in adapter._routing._pending_conversations
        assert adapter._conversations.lookup(7, "topic") is not None

    def test_onchar_prefix_is_resolved(self, adapter, monkeypatch):
        monkeypatch.setenv("ZULIP_CHATMODE", "onchar")
        monkeypatch.setenv("ZULIP_ONCHAR_PREFIXES", "!ask")
        msg = _stream("!ask what is up")
        assert adapter._should_pre_resolve_conversation(msg) is True

    def test_slash_command_is_resolved(self, adapter):
        assert adapter._should_pre_resolve_conversation(_stream("/status")) is True

    def test_soft_gate_resolves_everything(self, adapter):
        adapter._soft_gate = True
        assert adapter._should_pre_resolve_conversation(_stream("chatter")) is True

    def test_onmessage_resolves_everything(self, adapter, monkeypatch):
        monkeypatch.setenv("ZULIP_CHATMODE", "onmessage")
        assert adapter._should_pre_resolve_conversation(_stream("chatter")) is True

    def test_reaction_trigger_is_resolved(self, adapter):
        msg = _stream("reaction")
        msg["_reaction_trigger"] = True
        assert adapter._should_pre_resolve_conversation(msg) is True

    def test_self_message_is_skipped(self, adapter):
        msg = _stream("self", sender=adapter.email, flags=["mentioned"])
        assert adapter._should_pre_resolve_conversation(msg) is False

    def test_unmonitored_stream_is_skipped(self, adapter):
        adapter._streams_filter = {"general"}
        msg = _stream("chatter", stream="other")
        assert adapter._should_pre_resolve_conversation(msg) is False

    def test_group_policy_block_is_skipped(self, adapter, monkeypatch):
        monkeypatch.setattr(adapter._policy, "can_group_message", lambda _email: False)
        msg = _stream("chatter", flags=["mentioned"])
        assert adapter._should_pre_resolve_conversation(msg) is False

    def test_engaged_followup_is_resolved(self, adapter, monkeypatch):
        adapter._engagement_cfg = replace(
            adapter._engagement_cfg, mode=MODE_STICKY_TOPIC
        )
        monkeypatch.setattr(
            adapter._engagement_store, "is_engaged", lambda *args: True
        )
        assert adapter._should_pre_resolve_conversation(_stream("follow-up")) is True

    def test_non_stream_is_skipped(self, adapter):
        msg = _stream("hi")
        msg["type"] = "private"
        assert adapter._should_pre_resolve_conversation(msg) is False


class TestRegistryBounds:
    def test_untouched_topics_are_capped(self, tmp_path, monkeypatch):
        monkeypatch.setattr(conversations, "MAX_LIVE_HOLDERS", 20)
        registry = conversations.TopicConversationRegistry("acct", str(tmp_path))
        for i in range(80):
            registry.resolve(1, f"topic-{i}")

        count = registry._conn.execute(
            "SELECT COUNT(*) FROM live_holders"
        ).fetchone()[0]
        assert count <= 20
        # The newest topic survives; the oldest were evicted.
        assert registry.lookup(1, "topic-79") is not None
        assert registry.lookup(1, "topic-0") is None

    def test_a_topic_with_a_session_is_never_evicted(self, tmp_path, monkeypatch):
        monkeypatch.setattr(conversations, "MAX_LIVE_HOLDERS", 5)
        registry = conversations.TopicConversationRegistry("acct", str(tmp_path))
        kept = registry.resolve(1, "kept-topic")
        registry.record_session_start(1, kept, "20260101_000000_abc", "kept-topic")
        registry.record_session_start(1, kept, "20260102_000000_def", "kept-topic")

        for i in range(40):
            registry.resolve(1, f"flood-{i}")

        assert registry.current_name(1, kept) == "kept-topic"
        count = registry._conn.execute(
            "SELECT COUNT(*) FROM live_holders"
        ).fetchone()[0]
        assert count <= 5

    def test_a_row_without_a_session_is_evicted_first(self, tmp_path, monkeypatch):
        monkeypatch.setattr(conversations, "MAX_LIVE_HOLDERS", 2)
        registry = conversations.TopicConversationRegistry("acct", str(tmp_path))
        kept = registry.resolve(1, "kept")
        registry.record_session_start(1, kept, "20260101_000000_abc", "kept")
        registry.resolve(1, "sessionless")
        registry.resolve(1, "newest")
        assert registry.current_name(1, kept) == "kept"
        assert registry.lookup(1, "newest") is not None


class TestLaneIndex:
    def test_second_refresh_only_visits_the_lane(self, adapter):
        routing = adapter._routing
        lane_conv = "c0123456789ab"
        lane_keys = [
            f"agent:main:zulip:stream:645308:{lane_conv}",
            f"agent:main:zulip:stream:645308:{lane_conv}:user@example.com",
        ]
        entries = {
            key: _stream_entry(key, lane_conv, topic="Old")
            for key in lane_keys
        }
        for i in range(200):
            other = f"cffffffff{i:03d}"
            key = f"agent:main:zulip:stream:645308:{other}"
            entries[key] = _stream_entry(key, other, topic="Other")
        store = _Store(entries)
        entries = store._entries
        adapter._session_store = store

        source = _Source(
            chat_id="645308",
            chat_name="R241",
            chat_type="stream",
            chat_topic="New",
            user_id="user@example.com",
            user_name="Aung",
            thread_id=lane_conv,
        )

        calls = {"n": 0}
        original = type(routing)._same_lane

        def counted(origin, live):
            calls["n"] += 1
            return original(origin, live)

        routing._same_lane = counted
        try:
            # First call builds the lane index (one pass over the entries) and
            # relabels the lane.
            assert adapter._refresh_session_origin_labels(source) == 2
            calls["n"] = 0
            # Steady state: only the two entries in this lane are visited.
            assert adapter._refresh_session_origin_labels(source) == 0
            assert calls["n"] == 2
        finally:
            del routing._same_lane

    def test_index_rebuilds_when_the_routing_entry_count_changes(self, adapter):
        conv = "c0123456789ab"
        key = f"agent:main:zulip:stream:645308:{conv}"
        entries = {key: _stream_entry(key, conv, topic="Old")}
        store = _Store(entries)
        entries = store._entries
        adapter._session_store = store
        source = _Source(
            chat_id="645308",
            chat_name="R241",
            chat_type="stream",
            chat_topic="New",
            user_id="user@example.com",
            user_name="Aung",
            thread_id=conv,
        )

        assert adapter._refresh_session_origin_labels(source) == 1
        extra = "cffffffffffff"
        extra_key = f"agent:main:zulip:stream:645308:{extra}"
        entries[extra_key] = _stream_entry(extra_key, extra, topic="New")
        # The added entry is already on its label; the lane still refreshes and
        # the index sees the new size without dropping the original key.
        assert adapter._refresh_session_origin_labels(source) == 0
        assert entries[key].origin.chat_topic == "New"
