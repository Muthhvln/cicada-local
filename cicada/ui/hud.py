"""Floating, always-on-top subtitle HUD rendered with PySide6."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .subtitles import Caption

SPEAKER_COLORS = ["#8ab4ff", "#ffcf7a", "#8ce99a", "#ff9db1", "#c5a3ff", "#7ee4e0"]


BACKGROUND = (12, 14, 18)


def _speaker_color(speaker: str | None) -> str:
    if not speaker:
        return "#f2f4f8"
    try:
        idx = int(speaker.rsplit(" ", 1)[-1]) - 1
    except ValueError:
        idx = 0
    return SPEAKER_COLORS[idx % len(SPEAKER_COLORS)]


def _blend(color: str, alpha: float, background: tuple[int, int, int] = BACKGROUND) -> str:
    """Composite a hex colour over the HUD background.

    Qt parses 8-digit hex as ``#AARRGGBB`` (alpha first), so ``#RRGGBBAA``
    would silently produce the wrong hue. Blending in Python avoids that
    trap entirely and works in every Qt rich-text context.
    """
    color = color.lstrip("#")
    r, g, b = (int(color[i : i + 2], 16) for i in (0, 2, 4))
    mix = tuple(
        int(c * alpha + bg * (1 - alpha))
        for c, bg in zip((r, g, b), background, strict=True)
    )
    return "#{:02x}{:02x}{:02x}".format(*mix)


class HudWindow(QWidget):
    """Frameless translucent overlay showing the last few captions."""

    def __init__(
        self,
        max_lines: int = 3,
        opacity: float = 0.82,
        font_size: int = 22,
        click_through: bool = False,
        position: str = "bottom",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._opacity = max(0.2, min(1.0, opacity))
        self._position = position
        self._drag_offset: QPoint | None = None
        self._click_through = click_through

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("Cicada — live captions")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 18, 26, 18)
        self._label = QLabel(self)
        self._label.setTextFormat(Qt.TextFormat.RichText)
        self._label.setWordWrap(True)
        self._label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        font = QFont()
        font.setPointSize(font_size)
        font.setStyleHint(QFont.StyleHint.SansSerif)
        self._label.setFont(font)
        self._label.setStyleSheet("color: #f2f4f8;")
        layout.addWidget(self._label)

        self._captions: list[Caption] = []
        self._user_moved = False
        self.resize(980, 110)
        self.set_click_through(click_through)

    # -- content ------------------------------------------------------------
    def set_captions(self, captions: list[Caption]) -> None:
        self._captions = captions
        if not captions:
            self._label.setText('<span style="color:#8b93a7;">Listening…</span>')
            self._adjust_height()
            return
        parts = []
        for i, caption in enumerate(captions):
            newest = i == len(captions) - 1
            alpha = 1.0 if newest else 0.72
            font_weight = "700" if newest else "600"
            source = (caption.source or "").strip()
            rendered: list[tuple[str, str]] = []
            if source and source != caption.text.strip():
                rendered.append((source, "400"))
            rendered.append((caption.text, font_weight))
            first = True
            for text, weight in rendered:
                escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                prefix = (
                    f'<span style="color:{_blend(_speaker_color(caption.speaker), alpha)};">'
                    f"{caption.speaker}: </span>"
                    if first and caption.speaker
                    else ""
                )
                parts.append(
                    f'<div style="margin-top:2px; font-weight:{weight};">{prefix}'
                    f'<span style="color:{_blend("#f2f4f8", alpha)};">{escaped}</span></div>'
                )
                first = False
        self._label.setText("".join(parts))
        self._adjust_height()

    def _adjust_height(self) -> None:
        """Grow/shrink to fit wrapped text without clipping."""
        screen = self.screen()
        if screen is not None:
            max_width = screen.availableGeometry().width() - 80
            if max_width > 200 and self.width() > max_width:
                self.resize(max_width, self.height())
        margins = self.layout().contentsMargins()
        available = self.width() - margins.left() - margins.right()
        if available <= 0:
            return
        self.layout().activate()
        needed = self._label.heightForWidth(available)
        height = max(90, needed + margins.top() + margins.bottom())
        if abs(height - self.height()) > 2:
            self.resize(self.width(), height)
            if not self._user_moved:
                self.reposition()

    def captions(self) -> list[Caption]:
        return list(self._captions)

    # -- chrome -------------------------------------------------------------
    def set_click_through(self, enabled: bool) -> None:
        self._click_through = enabled
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, enabled)
        self.show()
        self._label.setCursor(
            Qt.CursorShape.ArrowCursor if enabled else Qt.CursorShape.SizeAllCursor
        )

    @property
    def click_through(self) -> bool:
        return self._click_through

    def reposition(self, screen=None) -> None:
        screen = screen or self.screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        if self.width() > area.width() - 80:
            self.resize(area.width() - 80, self.height())
        x = area.x() + (area.width() - self.width()) // 2
        if self._position == "top":
            y = area.y() + 48
        elif self._position == "center":
            y = area.y() + (area.height() - self.height()) // 2
        else:
            y = area.y() + area.height() - self.height() - 72
        self.move(max(area.x(), x), max(area.y(), y))

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        painter.fillPath(path, QColor(12, 14, 18, int(self._opacity * 255)))
        painter.setPen(QColor(255, 255, 255, 38))
        painter.drawPath(path)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._click_through and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._user_moved = True
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.set_click_through(not self._click_through)
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)
