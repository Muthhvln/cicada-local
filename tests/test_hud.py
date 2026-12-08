import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6", reason="PySide6 not installed")

try:
    from PySide6.QtWidgets import QApplication

    from cicada.ui.hud import HudWindow, _blend
    from cicada.ui.subtitles import Caption
except ImportError as exc:  # pragma: no cover - platform without Qt libs
    pytest.skip(f"Qt cannot load on this host: {exc}", allow_module_level=True)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _caption(text="hello", speaker="Speaker 1"):
    return Caption(
        text=text, speaker=speaker, start_s=0.0, created_at=0.0, expires_at=1e9
    )


def test_blend_returns_true_hex_not_argb():
    # Blue at full alpha must stay blue, not become Qt's #AARRGGBB teal.
    assert _blend("#8ab4ff", 1.0) == "#8ab4ff"
    dim = _blend("#ffffff", 0.5)
    assert dim == "#858688"
    # 8 hex digits must never be produced (Qt would read them as ARGB).
    assert len(dim) == 7


def test_window_renders_captions(app, tmp_path):
    window = HudWindow()
    window.set_captions([_caption("first"), _caption("second", "Speaker 2")])
    assert [c.text for c in window.captions()] == ["first", "second"]
    window.show()
    app.processEvents()
    out = tmp_path / "hud.png"
    assert window.grab().save(str(out))
    assert out.stat().st_size > 0
    window.close()


def test_empty_state_does_not_crash(app):
    window = HudWindow()
    window.set_captions([])
    window.show()
    app.processEvents()
    assert window.captions() == []
    window.close()


def test_click_through_toggles(app):
    window = HudWindow(click_through=False)
    assert window.click_through is False
    window.set_click_through(True)
    assert window.click_through is True
    window.close()
