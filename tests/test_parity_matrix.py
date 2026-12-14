"""Guards for the machine-checked parity matrix (issue #326).

The matrix is the single source of truth for the Hermes/sibling comparison. Two
kinds of silent drift are worse than a stale row: a review that never expires,
and a capability disappearing (or appearing) without anyone deciding it should.
"""

from __future__ import annotations

import calendar
from datetime import date
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
MATRIX = REPO_ROOT / "docs" / "parity-matrix.yaml"

#: Every capability id the matrix is allowed to contain. Changing this set is a
#: deliberate review decision: update it in the same change that adds/removes a
#: capability, so a silent edit fails here instead.
EXPECTED_CAPABILITY_IDS = frozenset(
    {
        "message-length-cap",
        "relative-upload-resolution",
        "secret-guard",
        "https-policy",
        "upload-denylist",
        "activity-trace",
        "dedupe-store",
        "audit-logger",
        "traffic-policy",
        "reactions",
        "rate-limiting",
        "group-dm-recipients",
        "delivery-outcome-audit",
        "host-compat-ci-gates",
        "security-md",
        "history-aware-context",
        "reaction-triggers",
        "actionable-refs",
        "per-session-queue",
        "inbound-hygiene",
        "soft-gate-observe",
        "sticky-topic-engagement",
        "profile-scoped-state",
        "session-archive-repair",
        "exec-approval-buttons",
        "approval-outcome-audit",
        "owner-only-exec-approvals",
        "admin-actions",
        "per-topic-sessions",
        "stream-overrides",
        "standalone-cron-delivery",
        "self-updater-checksums",
    }
)

VALID_STATUSES = frozenset({"both", "sister-only", "hermes-only"})
REVIEW_WINDOW_MONTHS = 6


def _load() -> dict:
    assert MATRIX.is_file(), "docs/parity-matrix.yaml must exist"
    return yaml.safe_load(MATRIX.read_text(encoding="utf-8"))


def _add_months(value: date, months: int) -> date:
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def test_last_reviewed_is_a_date_and_within_the_window():
    matrix = _load()
    raw = matrix.get("last_reviewed")
    assert isinstance(raw, str) and raw.strip(), "last_reviewed must be a date"
    reviewed = date.fromisoformat(raw)
    deadline = _add_months(reviewed, REVIEW_WINDOW_MONTHS)
    assert date.today() <= deadline, (
        "docs/parity-matrix.yaml is older than six months "
        f"(last_reviewed={reviewed}, deadline={deadline}); re-verify both repos "
        "and bump it"
    )


def test_capability_set_changes_are_deliberate():
    matrix = _load()
    ids = [cap.get("id") for cap in matrix.get("capabilities", [])]
    assert all(isinstance(cap_id, str) and cap_id for cap_id in ids)
    assert len(ids) == len(set(ids)), "capability ids must be unique"
    assert set(ids) == EXPECTED_CAPABILITY_IDS, (
        "the parity capability set changed; update EXPECTED_CAPABILITY_IDS in "
        "tests/test_parity_matrix.py in the same change"
    )


def test_every_capability_has_a_valid_status():
    matrix = _load()
    for cap in matrix.get("capabilities", []):
        assert cap.get("status") in VALID_STATUSES, (
            f"{cap.get('id')} has status {cap.get('status')!r}; "
            f"expected one of {sorted(VALID_STATUSES)}"
        )
        assert cap.get("title"), f"{cap.get('id')} must have a title"


def test_status_counts_match_the_documented_summary():
    """The prose drift summary is the human copy; keep it honest."""
    matrix = _load()
    capabilities = matrix.get("capabilities", [])
    counts = {
        status: sum(1 for cap in capabilities if cap.get("status") == status)
        for status in VALID_STATUSES
    }
    prose = (REPO_ROOT / "docs" / "PARITY.md").read_text(encoding="utf-8")
    assert f"Both ({counts['both']} items)" in prose
    assert f"Sister-only ({counts['sister-only']} items)" in prose
    assert f"Hermes-only ({counts['hermes-only']} items)" in prose
    assert f"last_reviewed: {matrix['last_reviewed']}" in prose
