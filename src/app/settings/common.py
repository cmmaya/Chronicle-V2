"""Shared Settings widgets and styles, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from ..theme import PALETTE as _C
from PySide6.QtCore import (
    QEasingCurve, QRectF, Qt, QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPen,
)
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget,
)
from .. import theme
from ..pixel_widgets import (
    PixelButton, PixelPanel, _label_qss, pixel_round_rect_path,
)


MUTED = theme.hex(_C.BLUE_300)


GOLD = theme.hex(_C.AMBER_150_B)


CREAM = theme.hex(_C.AMBER_150_C)


FOCUS = theme.hex(_C.SKY_300)


_settings_threads = set()


class PixelToggle(QWidget):
    """Chunky on/off switch: navy track and blue knob when off, gold track
    and navy knob when on. Click, Space or Enter flips it."""

    toggled = Signal(bool)

    W, H, KNOB = 60, 28, 18
    if not theme.is_pixel():
        W, H, KNOB = 40, 22, 16  # BU159: a slim pill switch

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = bool(checked)
        self._pos = 1.0 if self._checked else 0.0  # knob travel, 0..1
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(0 if theme.reduced_motion() else 120)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool):
        """Set the state without emitting ``toggled`` (mirrors external state)."""
        checked = bool(checked)
        if checked == self._checked:
            return
        self._checked = checked
        self._anim.stop()
        self._pos = 1.0 if checked else 0.0
        self.update()

    def toggle(self):
        self._checked = not self._checked
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if self._checked else 0.0)
        self._anim.start()
        self.toggled.emit(self._checked)

    def _on_anim(self, value):
        self._pos = float(value)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.toggle()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.toggle()
            event.accept()
            return
        super().keyPressEvent(event)

    def _paint_pill(self, p):
        """Boring Corporate: white track and black knob when on, grey track
        and light knob when off; no ON/OFF text."""
        on = self._checked
        if theme.active() in theme.SEMANTIC:
            # BU278: Apple-style switch - teal track when on, soft grey when off,
            # a light knob with a hairline so it reads on any card.
            t = theme.semantic
            track = QColor(t('workspace_primary') if on else t('pressed'))
            knob = QColor(t('workspace_on_primary') if on else t('canvas'))
            p.setPen(QPen(QColor(t('focus')), 2) if self.hasFocus() else Qt.NoPen)
            p.setBrush(track)
            p.drawPath(theme.rounded_rect_path(0, 0, self.W - 1, self.H - 1, self.H / 2))
            inset = (self.H - self.KNOB) / 2
            x = inset + (self.W - self.KNOB - 2 * inset) * self._pos
            p.setPen(QPen(QColor(t('control_border')), 1) if not on else Qt.NoPen)
            p.setBrush(knob)
            p.drawEllipse(QRectF(x, inset, self.KNOB, self.KNOB))
            return
        track = QColor(_C.GREY_000) if on else QColor(_C.GREY_750)
        knob = QColor(_C.GREY_950) if on else QColor(_C.GREY_150)
        p.setPen(QPen(QColor(_C.GREY_450), 1) if self.hasFocus() else Qt.NoPen)
        p.setBrush(track)
        p.drawPath(theme.rounded_rect_path(0, 0, self.W - 1, self.H - 1, self.H / 2))
        inset = (self.H - self.KNOB) / 2
        x = inset + (self.W - self.KNOB - 2 * inset) * self._pos
        p.setPen(Qt.NoPen)
        p.setBrush(knob)
        p.drawEllipse(QRectF(x, inset, self.KNOB, self.KNOB))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, theme.antialias())
        if not theme.is_pixel():
            self._paint_pill(p)
            p.end()
            return
        on = self._checked
        track = QColor(GOLD) if on else theme.qcolor(_C.BLUE_850_C)
        border = QColor(FOCUS) if self.hasFocus() else theme.qcolor(_C.AMBER_100 if on else _C.BLUE_500_A)
        knob = theme.qcolor(_C.BLUE_850_A) if on else QColor(MUTED)

        p.setPen(QPen(border, theme.pen_width(2)))
        p.setBrush(track)
        p.drawPath(pixel_round_rect_path(1, 1, self.W - 3, self.H - 3, 5))

        # Label on the side the knob is not covering.
        font = QFont("Courier New")
        font.setPixelSize(10)
        font.setBold(True)
        p.setFont(font)
        p.setPen(theme.qcolor(_C.BLUE_850_A) if on else QColor(MUTED))
        text_rect = QRectF(6, 0, self.W - 12 - self.KNOB, self.H) if on \
            else QRectF(8 + self.KNOB, 0, self.W - 14 - self.KNOB, self.H)
        p.drawText(text_rect, Qt.AlignCenter, "ON" if on else "OFF")

        travel = self.W - self.KNOB - 10
        x = 5 + round(travel * self._pos)
        y = (self.H - self.KNOB) // 2
        p.setPen(Qt.NoPen)
        p.setBrush(knob)
        p.drawPath(pixel_round_rect_path(x, y, self.KNOB, self.KNOB, 3))
        # A one-pixel highlight on the knob keeps it reading as a raised block.
        p.fillRect(x + 3, y + 3, self.KNOB - 6, 2, QColor(255, 255, 255, 60))
        p.end()


_SLIDER_QSS = f"""
QSlider {{ background: transparent; min-height: 26px; }}
QSlider::groove:horizontal {{
    height: 8px; background: {_C.BLUE_850_C}; border: 2px solid {_C.BLUE_500_A};
}}
QSlider::sub-page:horizontal {{
    background: {GOLD}; border: 2px solid {_C.BLUE_500_A};
}}
QSlider::handle:horizontal {{
    background: {_C.AMBER_200}; border: 2px solid {_C.BLUE_850_A};
    width: 14px; margin: -7px 0px;
}}
QSlider::handle:horizontal:hover {{ background: {_C.WHITE_A}; }}
"""


if not theme.is_pixel():
    _SLIDER_QSS = theme.NATIVE_QSS + f"""
    QSlider {{ background: transparent; min-height: 26px; }}
    QSlider::groove:horizontal {{ height: 4px; background: {theme.semantic('control_border')}; }}
    QSlider::sub-page:horizontal {{ background: {theme.semantic('text')}; }}
    QSlider::handle:horizontal {{ background: {theme.semantic('text')}; width: 14px;
        height: 14px; margin: -5px 0; border-radius: 7px; }}
    """


_NAV_QSS = f"""
QPushButton#SettingsNav {{
    color: {_C.BLUE_150_A}; background: transparent;
    border: 2px solid transparent; border-radius: 7px;
    padding: 8px 10px; text-align: left;
    font-family: 'Courier New'; font-size: 11pt; font-weight: 700;
}}
QPushButton#SettingsNav:hover {{ background: {_C.BLUE_750_C}; color: {CREAM}; }}
QPushButton#SettingsNav:checked {{
    background: {_C.AMBER_200}; color: {_C.BLUE_850_A}; border: 2px solid {_C.AMBER_100};
}}
"""


if not theme.is_pixel():
    _NAV_QSS = theme.NATIVE_QSS + f"""
    QPushButton#SettingsNav {{ color: {theme.semantic('text')}; background: transparent;
        border: 2px solid transparent; border-radius: 8px;
        padding: 3px 10px; text-align: left; font-size: 14px; font-weight: 400; }}
    QPushButton#SettingsNav:hover {{ background: {theme.semantic('hover')}; }}
    QPushButton#SettingsNav:checked {{ background: {theme.semantic('pressed')}; font-weight: 600; }}
    QPushButton#SettingsNav:focus {{ border: 2px solid {theme.semantic('focus')}; }}
    """


def _label(text: str, color: str = CREAM, pt: float = 11, bold: bool = False,
           wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(_label_qss(color, pt, bold=bold))
    label.setWordWrap(wrap)
    return label


def _centered_button(text: str, min_width: int) -> PixelButton:
    button = PixelButton(text)
    button.setMinimumWidth(min_width)
    if theme.is_pixel():  # Boring Corporate buttons are centred already
        button.setStyleSheet(button.styleSheet() + "QPushButton#PixelButton { text-align: center; }")
    return button


def _value_chip(text: str) -> QLabel:
    chip = QLabel(text)
    chip.setAlignment(Qt.AlignCenter)
    chip.setMinimumWidth(70)
    chip.setStyleSheet(
        f"QLabel {{ color: {_C.BLUE_850_A}; background: {_C.AMBER_200}; border: 2px solid {_C.AMBER_100};"
        " border-radius: 5px; padding: 2px 8px; font-family: 'Courier New';"
        " font-size: 10pt; font-weight: 700; }"
    )
    return chip


class _SettingCard(PixelPanel):
    """One row: title + muted description on the left, a control on the right.
    Anything placed under the row goes in ``body``."""

    def __init__(self, title: str, description: str = "", control: QWidget = None, *, essential=False):
        super().__init__(inner=True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, theme.px('md', 12), 16, theme.px('md', 12))
        outer.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(theme.px('md', 14))
        text = QVBoxLayout()
        text.setSpacing(theme.px('xs', 3))
        text.addWidget(_label(title, CREAM, 11.5, bold=True, wrap=True))
        if description:
            detail = _label(description, MUTED, 9.5, wrap=True)
            text.addWidget(detail)
        row.addLayout(text, 1)
        if control is not None:
            if not control.accessibleName():
                control.setAccessibleName(title)
            row.addWidget(control, 0, Qt.AlignVCenter | Qt.AlignRight)
            if description:
                control.setAccessibleDescription(description)
                if not control.toolTip():
                    control.setToolTip(description)
                if not essential and not isinstance(control, QLabel):
                    detail.hide()
                    help_button = QToolButton()
                    help_button.setText("?")
                    help_button.setAccessibleName(f"Help for {title}")
                    help_button.setAccessibleDescription(description)
                    help_button.setToolTip(description)
                    help_button.setFocusPolicy(Qt.StrongFocus)
                    help_button.setCheckable(True)
                    help_button.toggled.connect(detail.setVisible)
                    row.addWidget(help_button, 0, Qt.AlignTop)
        outer.addLayout(row)

        self.body = QVBoxLayout()
        self.body.setSpacing(theme.px('sm', 6))
        outer.addLayout(self.body)


class _Scrim(QWidget):
    """Navy veil over the main window while the pop-up is open."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setGeometry(parent.rect())

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(3, 10, 32, 150) if theme.is_pixel() else QColor(0, 0, 0, 170))
        p.end()
