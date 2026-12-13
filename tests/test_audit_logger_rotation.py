"""Audit-log rotation must keep the name it prunes (audit 2026-12).

``Path.with_suffix(".audit.log.<ts>")`` replaced only the final ``.log``,
producing ``account.audit.audit.log.<ts>``; the prune filter looked for
``account.audit.log.`` and therefore never matched a rotated file. Rotation
also needs a unique suffix so two rotations in one second cannot overwrite the
same target.
"""

from pathlib import Path

from zulip.audit_logger import AuditLogger, MAX_FILE_SIZE, MAX_ROTATED_FILES


def test_rotation_keeps_one_shape_and_prunes(tmp_path):
    log = AuditLogger(str(tmp_path), "bot@example.com")
    log._log_path.parent.mkdir(parents=True, exist_ok=True)

    for _ in range(MAX_ROTATED_FILES + 3):
        log._log_path.write_bytes(b"x" * (MAX_FILE_SIZE + 1))
        log._rotate_if_needed()

    rotated = sorted(
        p.name
        for p in Path(tmp_path, "audit").glob("bot@example.com.audit.log.*")
    )
    assert rotated, "rotations happened"
    assert all(".audit.audit.log" not in name for name in rotated)
    assert len(rotated) <= MAX_ROTATED_FILES
