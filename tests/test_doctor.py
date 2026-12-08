from cicada.config import Config
from cicada.doctor import Check, has_critical_failure, render, run_checks


def test_render_marks_states():
    text = render(
        [
            Check("ok", True, "fine"),
            Check("bad", False, "broken"),
            Check("warn", False, "optional", critical=False),
        ]
    )
    assert "✓ ok — fine" in text
    assert "✗ bad — broken" in text
    assert "! warn — optional" in text


def test_only_critical_failures_are_fatal():
    assert has_critical_failure([Check("x", False, critical=False)]) is False
    assert has_critical_failure([Check("x", False, critical=True)]) is True
    assert has_critical_failure([Check("x", True)]) is False


def test_run_checks_covers_expected_layers():
    checks = run_checks(Config())
    labels = {c.label for c in checks}
    assert {"Python", "SQLite FTS5", "onnxruntime (VAD)", "faster-whisper (STT)"} <= labels
    assert all(isinstance(c.ok, bool) for c in checks)
