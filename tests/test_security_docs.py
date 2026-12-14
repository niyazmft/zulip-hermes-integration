"""Drift guards for SECURITY.md.

SECURITY.md makes claims about this codebase. These tests keep the
code-checkable ones honest, so the file cannot silently diverge from the
implementation it describes (the concern raised in issue #142).
"""

import re
from pathlib import Path

from zulip.version import __version__, __min_hermes__

REPO_ROOT = Path(__file__).resolve().parents[1]
SECURITY_MD = REPO_ROOT / "SECURITY.md"
ZULIP_DIR = REPO_ROOT / "zulip"


def _read_security_md() -> str:
    assert SECURITY_MD.is_file(), "SECURITY.md must exist at the repo root"
    return SECURITY_MD.read_text(encoding="utf-8")


def test_security_md_exists():
    assert SECURITY_MD.is_file()


def test_documented_versions_match_version_module():
    """The supported-versions table must quote the real constants."""
    text = _read_security_md()
    assert __version__ in text, "SECURITY.md must state the current plugin version"
    assert __min_hermes__ in text, "SECURITY.md must state __min_hermes__"


def test_exec_approval_version_gate_documented():
    """The 0.21.3 gate and plain-text fallback are a documented invariant."""
    text = _read_security_md()
    assert "0.21.3" in text
    assert "plain-text" in text


def test_documented_audited_events_are_actually_emitted():
    """Every event the doc lists as emitted must appear at a real call site."""
    text = _read_security_md()
    emitted = [
        "rate_limit_exceeded",
        "policy_block",
        "secret_leak_blocked",
        "media_upload_blocked",
        "activity_trace_recovered",
    ]
    source = "\n".join(p.read_text(encoding="utf-8") for p in ZULIP_DIR.glob("*.py"))
    for event in emitted:
        assert f'"{event}"' in source, f"{event} is not emitted anywhere in zulip/"
        assert event in text, f"{event} is not documented in SECURITY.md"


def test_documented_unemitted_helpers_have_no_call_site():
    """SECURITY.md names these as defined-but-never-emitted gaps.

    If one is wired up, this test fails on purpose: the doc must be corrected
    in the same change rather than left overstating coverage.
    """
    defined = {"log_monitor_start", "log_monitor_stop", "log_auth_failure"}
    callers: list[str] = []
    for path in ZULIP_DIR.glob("*.py"):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "def " in line:
                continue
            for name in defined:
                if re.search(rf"\b{name}\b", line):
                    callers.append(f"{path.name}:{lineno}: {line.strip()}")
    assert callers == [], (
        "SECURITY.md says these audit helpers are never emitted; a call site "
        f"now exists, so update the doc: {callers}"
    )


def test_redact_secrets_documented_as_wired():
    """SECURITY.md now promises known-value redaction on the trace path.

    The promise is code-checkable: the trace must call the redactor, and the
    doc must describe it as live rather than as an unwired helper.
    """
    tracing = (ZULIP_DIR / "tracing.py").read_text(encoding="utf-8")
    assert "redact_trace_content" in tracing
    assert "redact_secrets" in tracing

    text = _read_security_md()
    assert "not currently called" not in text
    assert "redact_trace_content" in text


def test_history_visibility_amplification_documented():
    """History is fetched with the bot's access, not the requester's (#333)."""
    text = _read_security_md()
    assert "History harvest is limited by the bot's stream access" in text
    assert "ZULIP_HISTORY_MODE=off" in text
    assert "ZULIP_GROUP_ALLOW_FROM" in text

    history_fetch = (ZULIP_DIR / "history_fetch.py").read_text(encoding="utf-8")
    # The doc's premise: the harvest really does use the adapter's SDK client.
    assert "adapter.client.get_messages" in history_fetch
    assert "def harvest_history_block" in history_fetch


def test_confused_deputy_amplification_documented():
    """The platform helpers run as the bot and are not requester-bound (#334)."""
    text = _read_security_md()
    lowered = text.lower()
    assert "confused deputy" in lowered
    assert "ZULIP_GROUP_POLICY=allowlist" in text
    assert "ZULIP_GROUP_ALLOW_FROM" in text

    platform_api = (ZULIP_DIR / "platform_api.py").read_text(encoding="utf-8")
    for name in (
        "fetch_messages",
        "search_messages",
        "list_streams",
        "get_user_info",
        "delete_message",
    ):
        assert name in platform_api, f"SECURITY.md names {name}, which is not in platform_api.py"
    assert "confused deputy" in lowered
