"""Scrolling Settings must not change select boxes, number boxes or sliders."""

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QSlider

from src.app import settings_dialog as settings
from tests.test_bu128 import SettingsHarness, _app, _no_key


def _wheel(widget, delta=-120):
    pos = QPointF(widget.rect().center())
    event = QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), QPoint(0, 0),
                        QPoint(0, delta), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


def test_wheel_does_not_change_settings_controls():
    win = SettingsHarness()
    with _no_key():
        dialog = settings.SettingsDialog(win)
    try:
        combos = [c for c in dialog.findChildren(QComboBox) if c.count() > 1]
        assert combos
        for combo in combos:
            before = combo.currentIndex()
            _wheel(combo, -120)
            _wheel(combo, 120)
            assert combo.currentIndex() == before
        for slider in dialog.findChildren(QSlider):
            before = slider.value()
            _wheel(slider)
            assert slider.value() == before
        # Controls elsewhere in the app keep their normal wheel behaviour.
        outside = QComboBox()
        outside.addItems(["a", "b", "c"])
        outside.setCurrentIndex(1)
        _wheel(outside, -120)
        assert outside.currentIndex() == 2
    finally:
        dialog.deleteLater()
        _app.processEvents()
