"""Settings > Appearance, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from ..theme import PALETTE as _C
from PySide6.QtCore import (
    QRectF, Qt, QTimer, Signal,
)
from PySide6.QtGui import (
    QColor, QPainter, QPen, QPixmap,
)
from PySide6.QtWidgets import QComboBox, QVBoxLayout, QWidget
from ... import paths
from .. import theme
from ..pixel_widgets import NAVY, pixel_round_rect_path
from .common import (
    MUTED, GOLD, CREAM, FOCUS, _label, _centered_button, _SettingCard,
)


class _ThemePreview(QWidget):
    """A thumbnail of the main window painted in one theme's colours."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self._name = name
        self.setFixedHeight(92)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        mapping = theme.REMAP[name]
        self._c = {key: QColor(mapping.get(value, value)) for key, value in {
            "backdrop": _C.BLUE_750_A, "panel": _C.BLUE_850, "border": _C.BLUE_600,
            "button": _C.BLUE_600_A, "button_border": _C.BLUE_500_A, "cream": _C.AMBER_200,
            "bubble": _C.BLUE_600_B, "bubble_border": _C.BLUE_500, "gold": _C.AMBER_150_B,
        }.items()}
        self._c["brand"] = QColor(theme.ROLES[name]["brand"])
        self._c["primary"] = QColor(_C.PURPLE_800_A) if name == theme.SYNTHWAVE else self._c["button"]
        self._background = None
        image = theme._BACKGROUNDS.get(name)
        if image:
            pixmap = QPixmap(str(paths.asset_path("themes", image)))
            if not pixmap.isNull():
                self._background = pixmap

    def _paint_corporate(self, p):
        """Boring Corporate thumbnail (BU159): black canvas, a flush sidebar
        behind a hairline, a centred heading over a grey input pill, line
        rows for the sidebar and rounded grey bubbles for the transcripts."""
        from PySide6.QtGui import QPainterPath

        def pill(x, y, w, h, r, fill, pen=None):
            path = QPainterPath()
            path.addRoundedRect(QRectF(x, y, w, h), r, r)
            p.setPen(pen or Qt.NoPen)
            p.setBrush(fill)
            p.drawPath(path)

        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(_C.BLACK))
        side = right = max(34, w // 5)
        hairline = QColor(_C.GREY_850_A)
        p.fillRect(side, 0, 1, h, hairline)
        p.fillRect(w - right, 0, 1, h, hairline)
        # Sidebar: brand, three nav rows (the first hovered).
        pill(8, 9, side - 26, 4, 2, QColor(_C.GREY_050))
        pill(6, 19, side - 12, 10, 3, QColor(_C.GREY_850))
        for i in range(3):
            pill(10, 22 + i * 13, 5, 4, 1, QColor(_C.GREY_300))
            pill(18, 22 + i * 13, side - 32, 4, 2, QColor(_C.GREY_450))
        # Centre: heading and input pill.
        mid_x, mid_w = side + 1, w - side - right - 1
        pill(mid_x + mid_w * 0.3, h * 0.36, mid_w * 0.4, 5, 2.5, QColor(_C.GREY_050))
        pill(mid_x + 12, h * 0.5, mid_w - 24, 13, 6.5, QColor(_C.GREY_850_A),
             QPen(QColor(_C.GREY_800), 1))
        pill(mid_x + mid_w - 24, h * 0.5 + 2.5, 8, 8, 4, QColor(_C.GREY_000))
        # Transcripts: two grey bubbles.
        rx = w - right + 1
        pill(rx + 6, 12, right - 22, 3, 1.5, QColor(_C.GREY_450))
        pill(rx + 6, 22, right - 14, 24, 6, QColor(_C.GREY_900_B))
        pill(rx + 6, 52, right - 14, 18, 6, QColor(_C.GREY_850_A))

    def paintEvent(self, event):
        c = self._c
        p = QPainter(self)
        if self._name == theme.BORING_CORPORATE:
            self._paint_corporate(p)
            p.end()
            return
        p.setRenderHint(QPainter.Antialiasing, theme.antialias())
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, c["backdrop"])

        side = right = max(34, w // 5)
        mid_x, mid_w = side + 8, w - side - right - 16
        for x, pw in ((4, side - 1), (mid_x, mid_w), (w - right - 4, right - 1)):
            p.setPen(QPen(c["border"], 1))
            p.setBrush(c["panel"])
            p.drawPath(pixel_round_rect_path(x, 4, pw, h - 9, 3))

        if self._background is not None:
            scaled = self._background.scaledToWidth(mid_w, Qt.SmoothTransformation)
            p.save()
            p.setClipPath(pixel_round_rect_path(mid_x + 1, 5, mid_w - 2, h - 11, 3))
            p.fillRect(mid_x, 4, mid_w, h - 9,
                       scaled.toImage().pixelColor(scaled.width() // 2, 0))
            p.drawPixmap(mid_x, h - 5 - scaled.height(), scaled)
            p.restore()
            p.setPen(QPen(c["border"], 1))
            p.setBrush(Qt.NoBrush)
            p.drawPath(pixel_round_rect_path(mid_x, 4, mid_w, h - 9, 3))

        # Sidebar: brand, the New Chat button and two plain ones.
        p.fillRect(10, 10, side - 22, 4, c["brand"])
        for i, fill in enumerate((c["primary"], c["button"], c["button"])):
            p.setPen(QPen(c["button_border"] if i else c["border"], 1))
            p.setBrush(fill)
            p.drawRect(9, 20 + i * 13, side - 12, 9)
        # Centre: search bar and chat input.
        p.setPen(QPen(c["border"], 1))
        p.setBrush(c["cream"])
        p.drawRect(mid_x + 12, 12, mid_w - 24, 9)
        p.drawRect(mid_x + 12, h - 22, mid_w - 24, 10)
        # Transcripts: title and two bubbles.
        rx = w - right
        p.fillRect(rx + 6, 10, right - 16, 3, c["gold"])
        p.setPen(QPen(c["bubble_border"], 1))
        p.setBrush(c["bubble"])
        p.drawRect(rx + 4, 20, right - 14, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(c["cream"])
        p.drawRect(rx + 8, 48, right - 16, 18)
        p.end()


class _ThemeOption(QWidget):
    """One selectable theme: preview, name, description and its state."""

    clicked = Signal(str)

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self._selected = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        # Three themes share one row of the page (BU159).
        self.setMinimumWidth(140)
        label, description = theme.THEMES[name]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px('md', 12), theme.px('md', 12), theme.px('md', 12), theme.px('md', 12))
        layout.setSpacing(theme.px('sm', 6))
        layout.addWidget(_ThemePreview(name))
        self.title = _label(label, CREAM, 11.5, bold=True, wrap=True)
        self.description = _label(description, MUTED, 9, wrap=True)
        self.state = _label("", GOLD, 9, bold=True)
        for child in (self.title, self.description, self.state):
            child.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            layout.addWidget(child)

    def is_selected(self) -> bool:
        return self._selected

    def set_state(self, selected: bool, text: str):
        self._selected = bool(selected)
        self.state.setText(text)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.name)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit(self.name)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, theme.antialias())
        if self._selected:
            border, width = QColor(GOLD), 3
        elif self.hasFocus():
            border, width = QColor(FOCUS), 2
        else:
            border, width = theme.qcolor(_C.BLUE_500_A), 2
        p.setPen(QPen(border, theme.pen_width(width)))
        p.setBrush(NAVY)
        p.drawPath(pixel_round_rect_path(1, 1, self.width() - 3, self.height() - 3, 7))
        p.end()


class AppearancePageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_appearance(self, layout) -> str:
        self.theme_combo = QComboBox()
        self.theme_combo.setAccessibleName("Colour mode")
        for name, (label, description) in theme.THEMES.items():
            self.theme_combo.addItem(label, name)
            self.theme_combo.setItemData(self.theme_combo.count() - 1, description, Qt.ToolTipRole)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(theme.normalize(self.draft._get_preference(theme.PREF_KEY, theme.SYSTEM)))))
        card = _SettingCard("Colour mode",
            "Light, Dark or Follow system at startup. Restart Chronicle to apply a change.", self.theme_combo, essential=True)
        self.theme_restart_label = _label("Restart Chronicle to apply the colour mode.", GOLD, 9.5, wrap=True)
        self.theme_restart_button = _centered_button("Restart now", 140)
        self.theme_restart_button.clicked.connect(self._on_theme_restart)
        card.body.addWidget(self.theme_restart_label)
        card.body.addWidget(self.theme_restart_button)
        layout.addWidget(card)
        self.theme_combo.currentIndexChanged.connect(
            lambda _index: self._on_theme_clicked(self.theme_combo.currentData()))
        self._refresh_theme()
        return "Colour mode."

    def _refresh_theme(self):
        pending = theme.normalize(self.draft._get_preference(theme.PREF_KEY, theme.SYSTEM)) != theme.selected()
        self.theme_restart_label.setVisible(pending)
        self.theme_restart_button.setVisible(pending)

    def _on_theme_clicked(self, name: str):
        if name != theme.normalize(self.draft._get_preference(theme.PREF_KEY, theme.SYSTEM)):
            self.draft._set_preference(theme.PREF_KEY, name)
        self._refresh_theme()

    def _on_theme_restart(self):
        # Close the pop-up first: the restart may still ask about an active
        # session, and that question must not sit behind a modal dialog.
        window = self._window
        if self.save():
            QTimer.singleShot(0, window._restart_app)
