"""Task-based desktop Settings with an explicit preferences draft."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import logging
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication, QEasingCurve, QEvent, QRectF,
    QSignalBlocker, Qt, QThread, QTimer, QVariantAnimation, Signal, Slot,
)
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QRadioButton, QScrollArea, QSlider, QSpinBox, QStackedWidget, QTreeWidget,
    QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import config, paths
from ..storage import retention
from ..export import exporter
from ..transcription.engines import LANGUAGES
from ..config import ALLOWED_MODELS, APP_VERSION, get_selected_model
from . import theme
from .workspace.modal import WorkspaceModal
from .pixel_theme import asset_path
from .pixel_widgets import (
    PANEL_BORDER_INNER, NAVY, PixelButton, PixelPanel,
    _label_qss, pixel_round_rect_path, set_accent,
)

logger = logging.getLogger(__name__)

from .settings.common import (  # noqa: F401  (BU273)
    MUTED, GOLD, CREAM, FOCUS, _settings_threads, PixelToggle, _SLIDER_QSS, _NAV_QSS, _label, _centered_button, _value_chip, _SettingCard, _Scrim,
)


# --- Settings > AI (BU186) ---------------------------------------------------

from .settings.ai_service import (  # noqa: F401  (BU273)
    AI_SERVICES, AI_SERVICE_LABELS, AI_SERVICE_HINTS, LOCAL_AI_SERVICES, AI_FEATURES, AI_FEATURE_OF_TASK, AI_FEATURE_MODEL_SERVICES, AI_TEMPERATURES, ai_uses_key, ai_uses_url, is_local_url, ai_is_offline, ai_allows_feature_models, apply_ai_preferences, _friendly_ai_error, check_ai_connection, AiConnectionThread,
)


from .settings.calendar import (  # noqa: F401  (BU273)
    _calendar_choice_qss, GoogleCallThread,
)


# =========================
# Controls
# =========================


from .settings.transcription import (  # noqa: F401  (BU273)
    TRANSCRIPTION_SERVICES, interface_text, fill_language_combo, _TranscriptionCard, _HardwareCard, _ProcessingModeCard, _BackgroundWorkCard, _transcription_operation,
)


from .settings.power import (  # noqa: F401  (BU273)
    on_battery,
)


from .settings.appearance import (  # noqa: F401  (BU273)
    _ThemePreview, _ThemeOption,
)


# =========================
# Dialog
# =========================

from .settings.storage import (  # noqa: F401  (BU273)
    UsageThread, _StorageItem,
)


from .settings.draft import (  # noqa: F401  (BU273)
    PreferencesDraft,
)
from .settings.appearance import AppearancePageMixin  # noqa: F401  (BU273)
from .settings.storage import StoragePageMixin  # noqa: F401  (BU273)
from .settings.ai_page import AiPageMixin  # noqa: F401  (BU273)
from .settings.calendar import CalendarPageMixin  # noqa: F401  (BU273)
from .settings.general import GeneralPageMixin  # noqa: F401  (BU273)
from .settings.audio import AudioPageMixin  # noqa: F401  (BU273)
from .settings.integrations import IntegrationsPageMixin  # noqa: F401  (BU273)
from .settings.privacy import PrivacyPageMixin  # noqa: F401  (BU273)
from .settings.about import AboutPageMixin  # noqa: F401  (BU273)


class SettingsDialog(AboutPageMixin, PrivacyPageMixin, IntegrationsPageMixin, AudioPageMixin, GeneralPageMixin, CalendarPageMixin, AiPageMixin, StoragePageMixin, AppearancePageMixin, WorkspaceModal):
    """The Settings pop-up. ``window`` is the ``MainWindow`` whose state it edits."""

    PAGES = ("General", "Audio", "AI", "Summary", "Library", "Calendar",
             "Storage & Performance", "Privacy", "Integrations", "Maintenance", "About")
    PAGE_LABELS = {"Audio": "Recording", "Storage & Performance": "Storage",
                   "AI": "AI & assistants", "Summary": "Summaries"}

    def __init__(self, window):
        super().__init__(window, (1020, 760), resizable=True)
        self._window = window
        self.draft = PreferencesDraft(window)
        self._validators = []
        self.setObjectName("SettingsDialog")
        self.setWindowTitle(interface_text("Settings"))
        root = QVBoxLayout(self.surface)
        root.setContentsMargins(theme.px('md', 14), theme.px('md', 12), theme.px('md', 14), theme.px('md', 14))
        root.setSpacing(theme.px('md', 12))

        body = QHBoxLayout()
        body.setSpacing(theme.px('md', 12))
        root.addLayout(body, 1)

        # Left rail: a game-menu list with a ▶ cursor on the open page.
        rail = PixelPanel(inner=True)
        rail.setMinimumWidth(148)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(theme.px('sm', 10), theme.px('md', 14), theme.px('sm', 10), theme.px('md', 12))
        rail_layout.setSpacing(4)
        if not theme.is_pixel():
            rail.set_flat(True)  # BU159: the nav sits flush, like the sidebar
            rail_layout.setContentsMargins(4, 8, 4, 4)
            rail_layout.setSpacing(theme.px('xs', 2))
        rail_layout.addWidget(_label(interface_text("Settings"), CREAM, 15, bold=True))
        rail_layout.addSpacing(8)

        self.stack = QStackedWidget()
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = []
        builders = (self._build_general, self._build_audio, self._build_ai,
                    self._build_summary, self._build_library, self._build_calendar,
                    self._build_storage, self._build_privacy, self._build_integrations,
                    self._build_maintenance, self._build_about)
        for index, (name, build) in enumerate(zip(self.PAGES, builders)):
            button = QPushButton()
            button.setObjectName("SettingsNav")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.StrongFocus)
            button.setStyleSheet(_NAV_QSS)
            button.setProperty("pageName", name)
            self.nav_group.addButton(button, index)
            self.nav_buttons.append(button)
            rail_layout.addWidget(button)
            label = interface_text(self.PAGE_LABELS.get(name, name))
            button.setAccessibleName(label)
            button.setText(label.replace("&", "&&"))
            self.stack.addWidget(self._page(name, build))
        rail_layout.addStretch(1)
        self.nav_group.idToggled.connect(self._on_nav_toggled)
        rail_scroll = QScrollArea()
        rail_scroll.setFrameShape(QFrame.NoFrame)
        rail_scroll.setFixedWidth(160)
        rail_scroll.setWidgetResizable(True)
        rail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rail_scroll.setWidget(rail)
        body.addWidget(rail_scroll)
        if not theme.is_pixel():
            divider = QFrame()
            divider.setFixedWidth(1)
            divider.setStyleSheet(theme.NATIVE_QSS + f"QFrame {{ background: {theme.semantic('border')}; border: none; }}")
            body.addWidget(divider)
        body.addWidget(self.stack, 1)

        # Footer.
        footer = QHBoxLayout()
        footer.setSpacing(theme.px('sm', 10))
        self.save_error = _label("", MUTED, 9.5, wrap=True)
        self.save_error.setAccessibleName("Save error")
        self.save_error.hide()
        footer.addWidget(self.save_error, 1)
        footer.addStretch(1)
        self.close_button = _centered_button(interface_text("Close"), 92)
        self.close_button.clicked.connect(self.reject)
        footer.addWidget(self.close_button)
        self.done_button = _centered_button(interface_text("Save"), 100)
        if not theme.is_pixel():
            set_accent(self.done_button, "primary")
        self.done_button.clicked.connect(self.save)
        footer.addWidget(self.done_button)
        root.addLayout(footer)

        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        QShortcut(QKeySequence.Save, self).activated.connect(self.save)
        self.select_page("General")
        # Scrolling the page must not change a select box, number box or slider under the
        # pointer. Wheel events on them scroll the page instead.
        QApplication.instance().installEventFilter(self)


    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Wheel
                and isinstance(obj, (QComboBox, QAbstractSpinBox, QSlider))
                and self.isAncestorOf(obj) and obj.window() is self):
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QAbstractScrollArea):
                area = area.parentWidget()
            if area is not None and self.isAncestorOf(area):
                QApplication.sendEvent(area.verticalScrollBar(), event)
            return True
        return super().eventFilter(obj, event)

    # -- structure ------------------------------------------------------------

    def _page(self, name: str, build) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(theme.px('sm', 6), 4, theme.px('sm', 10), 4)
        layout.setSpacing(theme.px('sm', 10))
        layout.addWidget(_label(interface_text(self.PAGE_LABELS.get(name, name)), CREAM, 17, bold=True))
        subtitle = _label("", MUTED, 9.5, wrap=True)
        layout.addWidget(subtitle)
        rule = QFrame()
        rule.setFixedHeight(2 if theme.is_pixel() else 1)
        rule.setStyleSheet(f"QFrame {{ background: {PANEL_BORDER_INNER.name()}; border: none; }}")
        layout.addWidget(rule)
        subtitle.setText(build(layout))
        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(content)
        return scroll

    def select_page(self, name: str):
        self.nav_buttons[self.PAGES.index(name)].setChecked(True)

    def current_page(self) -> str:
        return self.PAGES[self.stack.currentIndex()]

    def _on_nav_toggled(self, index: int, checked: bool):
        button = self.nav_buttons[index]
        name = button.property("pageName")
        name = interface_text(self.PAGE_LABELS.get(name, name)).replace("&", "&&")
        if theme.is_pixel():
            button.setText(("▶ " if checked else "  ") + name)
        else:
            button.setText(name)
        if checked:
            self.stack.setCurrentIndex(index)

    # -- pages ----------------------------------------------------------------

    def _action_toggle(self, action, key) -> PixelToggle:
        toggle = PixelToggle(action.isChecked())
        self.draft._get_preference(key, action.isChecked())
        toggle.toggled.connect(lambda value: self.draft._set_preference(key, value))
        return toggle


    _STORAGE_COLUMNS = ("Session", "Date", "Audio", "Screenshots", "Total")


    # -- AI (BU186): service, connection, models ------------------------------


    # -- open / close ---------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)
        self.nav_buttons[self.stack.currentIndex()].setFocus()

    def has_unsaved_changes(self):
        return bool(self.draft.changes) or self.answer_modes_card.has_unsaved_fields()

    def accept(self):
        self.save()

    def save(self):
        self.save_error.hide()
        if getattr(self, "_retention_pending", False):
            self.save_error.setText("Wait for the audio retention estimate before saving.")
            self.save_error.show()
            return False
        for key, page, control, validate in self._validators:
            error = validate() if key in self.draft.changes else None
            if error:
                self.select_page(page)
                control.setFocus()
                self.save_error.setText(error)
                self.save_error.show()
                return False
        if self.answer_modes_card.has_unsaved_fields() and not self.answer_modes_card.save_current():
            self.select_page("AI")
            self.answer_modes_card.name_input.setFocus()
            self.save_error.setText(self.answer_modes_card.status_label.text())
            self.save_error.show()
            return False
        changes = self.draft.changes
        if changes:
            prefs = self._window._read_preferences()
            prefs.update(changes)
            if not self._window._write_preferences(prefs):
                self.save_error.setText("Could not save settings. Check the data folder and try again.")
                self.save_error.show()
                return False
            self._window._apply_saved_settings(prefs, changes)
        super().accept()
        return True

    def done(self, result):
        QApplication.instance().removeEventFilter(self)
        if self._google_flow is not None:
            self._google_flow.cancel()
        threads = (self._ai_thread, self._google_thread)
        self._ai_thread = self._google_thread = self._google_flow = None
        for thread in threads:
            if thread is not None:
                try:
                    thread.result_signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
        super().done(result)


from .settings.answer_modes import (  # noqa: F401  (BU273)
    _AnswerModesCard,
)
