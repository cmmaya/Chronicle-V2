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

MUTED = theme.hex("#8EA7D8")
GOLD = theme.hex("#FFE9A8")
CREAM = theme.hex("#FFF0BF")
FOCUS = theme.hex("#6FD3FF")


# --- Settings > AI (BU186) ---------------------------------------------------

# Services in the order the AI page lists them.
AI_SERVICES = ("openrouter", "openai", "anthropic", "ollama", "lmstudio", "custom")
AI_SERVICE_LABELS = {
    "openrouter": "OpenRouter (recommended)",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "ollama": "Ollama (local, offline)",
    "lmstudio": "LM Studio (local, offline)",
    "custom": "Custom URL",
}
AI_SERVICE_HINTS = {
    "openrouter": "One key for hundreds of models. Get one at openrouter.ai/keys.",
    "openai": "Use your OpenAI account. Get a key at platform.openai.com/api-keys.",
    "anthropic": "Use your Anthropic account. Get a key at console.anthropic.com.",
    "ollama": "Runs models on this computer; nothing leaves it. Install Ollama, "
              "then run 'ollama pull llama3.2'.",
    "lmstudio": "Runs models on this computer; nothing leaves it. Start the server "
                "in LM Studio's Developer tab.",
    "custom": "Any OpenAI-compatible server (vLLM, llama.cpp, a company gateway...).",
}
LOCAL_AI_SERVICES = ("ollama", "lmstudio")
# The jobs a user can give their own model: (task, title, one-line explanation).
# "live_answer" covers both the live answers and the question detector.
# Summaries always use the main model.
AI_FEATURES = (
    ("assistant", "Answer chat",
     "Answers to questions you type. An answer mode with its own model uses that."),
    ("live_answer", "Live answers",
     "Spots questions during a session and answers them."),
    ("vision", "Image context", "Describes screenshots and attached images."),
)
# The task each feature choice drives (the detector follows live answers).
AI_FEATURE_OF_TASK = {"assistant": "assistant", "live_answer": "live_answer",
                      "live_detector": "live_answer", "vision": "vision"}
AI_FEATURE_MODEL_SERVICES = config.AI_TASK_MODEL_PROVIDERS
# "Default" is the main model (3. Model); image context keeps its built-in
# vision model, since the main model may not read images.
AI_TEMPERATURES = ((None, "Automatic (recommended)"), (0.0, "0.0 - precise"), (0.2, "0.2"),
                   (0.4, "0.4"), (0.7, "0.7"), (1.0, "1.0 - creative"))


def ai_uses_key(name: str) -> bool:
    """Does the service take an API key? (Custom URL: optional.)"""
    return name not in LOCAL_AI_SERVICES


def ai_uses_url(name: str) -> bool:
    return name in LOCAL_AI_SERVICES or name == "custom"


def is_local_url(url: str) -> bool:
    from urllib.parse import urlparse
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".localhost")


def ai_is_offline(name: str, url: str = "") -> bool:
    """True when every AI feature runs on this computer (the "Offline" badge)."""
    return ((name in LOCAL_AI_SERVICES and not url)
            or (name in (*LOCAL_AI_SERVICES, "custom") and is_local_url(url)))


def ai_allows_feature_models(name: str) -> bool:
    """Can each job get its own model on this service?"""
    return config.ai_allows_task_models(name)


def apply_ai_preferences(prefs: dict) -> None:
    """Put the Settings > AI choices from ``prefs`` in force (startup and
    every change). Missing keys mean the defaults, so a preferences.json from
    before BU186 keeps OpenRouter, its saved key and ``selected_model``."""
    provider = prefs.get("ai_provider") or config.DEFAULT_AI_PROVIDER
    if not config.set_ai_provider(provider):
        provider = config.DEFAULT_AI_PROVIDER
        config.set_ai_provider(provider)
    config.AI_BASE_URLS.clear()
    config.AI_BASE_URLS.update({k: v for k, v in (prefs.get("ai_base_urls") or {}).items()
                                if k in config.AI_PROVIDERS and isinstance(v, str) and v.strip()})
    # OpenRouter's main model is selected_model; other services keep their own.
    main = None if provider == "openrouter" else (prefs.get("ai_models") or {}).get(provider)
    chosen = ((prefs.get("ai_task_models") or {}).get(provider) or {}) \
        if ai_allows_feature_models(provider) else {}
    for task in config.AI_TASKS:
        feature = AI_FEATURE_OF_TASK.get(task)
        model = (chosen.get(feature) if feature else None) or main
        config.set_task_model(task, model or None)
    temperature = prefs.get("ai_temperature")
    config.AI_TEMPERATURE = float(temperature) if isinstance(temperature, (int, float)) else None
    config.ASSISTANT_CUSTOM_INSTRUCTIONS = str(prefs.get("assistant_custom_instructions") or "")


def _friendly_ai_error(name: str, url: str, error) -> str:
    """A provider error as a plain sentence with a next step."""
    from .. import secrets
    label = config.AI_PROVIDERS[name]["label"].replace(" (local)", "")
    text = secrets.redact(error)
    if text.startswith(("HTTP 401", "HTTP 403")):
        return "Key rejected. Check that it was copied completely."
    if text.startswith("HTTP 402"):
        return "The key works but the account has no credits left."
    if "timed out" in text:
        return f"{label} did not answer in time. Try again."
    if text.startswith("API request failed"):
        if name == "ollama":
            return "Ollama is not running - start it and try again."
        if name == "lmstudio":
            return "LM Studio's server is not running - start it in LM Studio and try again."
        if name == "custom":
            return f"Nothing answered at {url}. Check the address and that the server is running."
        return f"Could not reach {label}. Check your internet connection and try again."
    if text.startswith("HTTP 404"):
        return f"{url} does not look like an AI server. Check the address (it usually ends in /v1)."
    return f"{label} gave an unexpected answer ({text[:120]}). Try again later."


def check_ai_connection(name: str, key: str = "", url: str = ""):
    """Check that service ``name`` answers with this key / URL.

    Returns ``(ok, message, models)``; blocking, so run it on a thread.
    """
    from .. import secrets
    from ..ai import providers
    spec = config.AI_PROVIDERS[name]
    url = (url or "").strip() or config.get_ai_base_url(name)
    key = (key or "").strip() or (secrets.get_provider_key(name) or "")
    if spec.get("needs_key", True) and not key:
        return False, "Enter an API key first.", []
    if name == "openrouter":
        # OpenRouter lists models without a key, so check the key itself.
        ok, message = secrets.check_api_key(key)
        if ok:
            message = "Connected. The key works."
        return ok, message, list(ALLOWED_MODELS) if ok else []
    if spec["kind"] == "anthropic":
        provider = providers.AnthropicProvider(key or None, base_url=url, name=name)
    else:
        provider = providers.OpenAICompatibleProvider(url, key or None, name=name)
    try:
        models = sorted(provider.list_models())
    except providers.ProviderError as e:
        return False, _friendly_ai_error(name, url, e), []
    except Exception as e:  # noqa: BLE001 - never show a traceback
        return False, _friendly_ai_error(name, url, f"unexpected error: {type(e).__name__}"), []
    if not models:
        if name == "ollama":
            return True, "Connected, but no models are installed. Run 'ollama pull llama3.2'.", []
        return True, "Connected, but the server lists no models. Load one, then test again.", []
    return True, f"Connected. {len(models)} models available.", models


_settings_threads = set()


class AiConnectionThread(QThread):
    """Runs check_ai_connection off the UI thread (BU186)."""

    result_signal = Signal(str, bool, str, list)  # (service, ok, message, models)

    def __init__(self, name: str, key: str = "", url: str = ""):
        super().__init__()
        self._args = (name, key, url)

    def run(self):
        from .. import secrets
        key = self._args[1]
        try:
            ok, message, models = check_ai_connection(*self._args)
        except Exception as e:  # noqa: BLE001
            ok, message, models = False, f"Could not test the connection: {secrets.redact(e, key)}", []
        self.result_signal.emit(self._args[0], ok, message, models)


def _calendar_choice_qss() -> str:
    """BU200: calendar choices look like rows you can tick: an outlined row
    with a visible box, filled with the accent colour when chosen."""
    from . import theme
    c = theme.semantic
    return (
        f"QCheckBox#CalendarChoice {{ padding: 8px 10px; border: 1px solid {c('control_border')};"
        f" border-radius: 8px; background: {c('surface')}; color: {c('text')}; spacing: 10px; }}"
        f"QCheckBox#CalendarChoice:hover {{ background: {c('hover')}; border-color: {c('focus')}; }}"
        f"QCheckBox#CalendarChoice:checked {{ border: 2px solid {c('action')}; }}"
        f"QCheckBox#CalendarChoice::indicator {{ width: 16px; height: 16px; border-radius: 4px;"
        f" border: 2px solid {c('control_border')}; background: {c('canvas')}; }}"
        f"QCheckBox#CalendarChoice::indicator:checked {{ background: {c('action')};"
        f" border-color: {c('action')}; }}"
    )


class GoogleCallThread(QThread):
    """Runs a Google auth call (sign-in, disconnect) off the UI thread (BU131)."""

    result_signal = Signal(bool, str)  # (ok, result or error message)

    def __init__(self, call):
        super().__init__()
        self._call = call

    def run(self):
        from ..calendar_sync.google_auth import GoogleAuthError
        try:
            ok, text = True, str(self._call() or "")
        except GoogleAuthError as e:
            ok, text = False, str(e)
        except Exception as e:  # noqa: BLE001 - network, keyring, ...
            ok, text = False, f"Something went wrong ({type(e).__name__}). Try again."
        self.result_signal.emit(ok, text)


# =========================
# Controls
# =========================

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
        track = QColor("#F9F9F9") if on else QColor("#3A3A3A")
        knob = QColor("#0D0D0D") if on else QColor("#D4D4D4")
        p.setPen(QPen(QColor("#8F8F8F"), 1) if self.hasFocus() else Qt.NoPen)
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
        track = QColor(GOLD) if on else theme.qcolor("#071D52")
        border = QColor(FOCUS) if self.hasFocus() else theme.qcolor("#FFEFC1" if on else "#3A67C7")
        knob = theme.qcolor("#071846") if on else QColor(MUTED)

        p.setPen(QPen(border, theme.pen_width(2)))
        p.setBrush(track)
        p.drawPath(pixel_round_rect_path(1, 1, self.W - 3, self.H - 3, 5))

        # Label on the side the knob is not covering.
        font = QFont("Courier New")
        font.setPixelSize(10)
        font.setBold(True)
        p.setFont(font)
        p.setPen(theme.qcolor("#071846") if on else QColor(MUTED))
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
    height: 8px; background: #071D52; border: 2px solid #3A67C7;
}}
QSlider::sub-page:horizontal {{
    background: {GOLD}; border: 2px solid #3A67C7;
}}
QSlider::handle:horizontal {{
    background: #F6E0A6; border: 2px solid #071846;
    width: 14px; margin: -7px 0px;
}}
QSlider::handle:horizontal:hover {{ background: #FFFFFF; }}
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
    color: #C9D6F5; background: transparent;
    border: 2px solid transparent; border-radius: 7px;
    padding: 8px 10px; text-align: left;
    font-family: 'Courier New'; font-size: 11pt; font-weight: 700;
}}
QPushButton#SettingsNav:hover {{ background: #10306F; color: {CREAM}; }}
QPushButton#SettingsNav:checked {{
    background: #F6E0A6; color: #071846; border: 2px solid #FFEFC1;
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
        "QLabel { color: #071846; background: #F6E0A6; border: 2px solid #FFEFC1;"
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
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(14)
        text = QVBoxLayout()
        text.setSpacing(3)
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
        self.body.setSpacing(6)
        outer.addLayout(self.body)


# Models and approximate USD per audio hour. Providers can change their rates.
TRANSCRIPTION_SERVICES = {
    "groq": ("Groq", (("whisper-large-v3-turbo", "$0.04"), ("whisper-large-v3", "$0.11"))),
    "openai": ("OpenAI", (("gpt-4o-transcribe", "$0.36"), ("gpt-4o-mini-transcribe", "$0.18"),
                         ("whisper-1", "$0.36"))),
    "deepgram": ("Deepgram", (("nova-3", "$0.26–$0.35"),)),
}


def on_battery():
    """True on battery, False on mains, or None if battery status is unavailable."""
    if sys.platform == "win32":
        import ctypes

        # SYSTEM_POWER_STATUS is four bytes followed by two DWORDs.
        status = (ctypes.c_ubyte * 12)()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            ac, flags = status[:2]
            if ac in (0, 1) and flags != 255 and not flags & 128:
                return ac == 0
    elif sys.platform.startswith("linux"):
        try:
            supplies = Path("/sys/class/power_supply")
            batteries = [s for s in supplies.iterdir()
                         if (s / "type").read_text().strip() == "Battery"
                         and (not (s / "present").exists()
                              or (s / "present").read_text().strip() == "1")]
            states = {(battery / "status").read_text().strip() for battery in batteries}
        except OSError:
            return None
        if "Charging" in states:
            return False
        if "Discharging" in states:
            return True
        if states and states <= {"Full", "Not charging"}:
            # A full battery may be powering the machine. Check external power.
            try:
                online = [p.read_text().strip() for p in supplies.glob("*/online")]
            except OSError:
                return None
            if online and all(value in ("0", "1") for value in online):
                return "1" not in online
    return None


def interface_text(source):
    return QCoreApplication.translate("Chronicle", source)


def fill_language_combo(combo, first, default=None, *, names=False):
    combo.addItem(interface_text(first), default)
    for code, name in LANGUAGES.items():
        combo.addItem(interface_text(name), name if names else code)


class _TranscriptionCard(_SettingCard):
    _operation_done = Signal(str)

    def __init__(self, window, *, draft=None):
        self._draft = draft if draft is not None else window
        super().__init__("Transcription engine",
                         "Choose where live transcription runs. Changes apply the next time you start recording a session.")
        self._window = window
        saved = self._draft._get_preference("transcription_engine", "parakeet")
        self.local = QRadioButton("On this computer (private, uses more memory)")
        self.cloud = QRadioButton("Cloud service (uses less memory)")
        group = QButtonGroup(self)
        group.addButton(self.local)
        group.addButton(self.cloud)
        self.body.addWidget(self.local)
        self.body.addWidget(self.cloud)

        self.details = QWidget(self)
        details = QVBoxLayout(self.details)
        details.setContentsMargins(0, 0, 0, 0)
        self.provider = QComboBox()
        for name, (label, _models) in TRANSCRIPTION_SERVICES.items():
            self.provider.addItem(label, name)
        provider = saved if saved in TRANSCRIPTION_SERVICES else self._draft._get_preference(
            "transcription_cloud_provider", "groq")
        self.provider.setCurrentIndex(max(self.provider.findData(provider), 0))
        self.model = QComboBox()
        self.language = QComboBox()
        fill_language_combo(self.language, "Auto-detect")
        self.language.setMinimumContentsLength(10)
        self.language.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.language.setCurrentIndex(max(self.language.findData(
            self._draft._get_preference("transcription_language")), 0))
        for label, widget in (("Provider", self.provider), ("Speech recognition model", self.model)):
            caption = _label(label, CREAM, 9.5)
            widget.setAccessibleName(label)
            details.addWidget(caption)
            details.addWidget(widget)
        self.notice = _label("", MUTED, 9.5, wrap=True)
        details.addWidget(self.notice)

        self.key = QLineEdit(placeholderText="Enter a transcription API key")
        self.key.setAccessibleName("Transcription API key")
        self.key.setEchoMode(QLineEdit.Password)
        details.addWidget(_label("API keys are stored in your system credential store.", MUTED, 9.5, wrap=True))
        details.addWidget(self.key)
        actions = QHBoxLayout()
        self.save_key = _centered_button("Save key", 96)
        self.remove_key = _centered_button("Remove key", 107)
        actions.addWidget(self.save_key)
        actions.addWidget(self.remove_key)
        actions.addStretch(1)
        details.addLayout(actions)

        self.battery = QCheckBox("Use cloud only when on battery")
        self.battery.setToolTip("On external power, live transcription starts on this computer.")
        self.battery.setChecked(self._draft._get_preference("transcription_battery_only", False))
        self.battery.setVisible(on_battery() is not None)
        details.addWidget(self.battery)
        self.body.addWidget(self.details)
        self.body.addWidget(_SettingCard("Transcription language",
                                        "Hint for cloud transcription. Parakeet detects the spoken language.",
                                        self.language))
        self.test = _centered_button("Test", 84)
        self.body.addWidget(self.test, alignment=Qt.AlignLeft)
        self.test_hint = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.test_hint)
        self.result = _label("", MUTED, 9.5, wrap=True)
        self.result.setTextFormat(Qt.PlainText)
        self.body.addWidget(self.result)

        self.cloud.setChecked(saved in TRANSCRIPTION_SERVICES)
        self.local.setChecked(not self.cloud.isChecked())
        self._load_models()
        self._refresh()
        self.cloud.toggled.connect(self._selection_changed)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        self.model.currentIndexChanged.connect(self._selection_changed)
        self.language.currentIndexChanged.connect(self._selection_changed)
        self.battery.toggled.connect(self._selection_changed)
        self.save_key.clicked.connect(lambda: self._run_operation("save"))
        self.remove_key.clicked.connect(lambda: self._run_operation("remove"))
        self.test.clicked.connect(lambda: self._run_operation("test"))
        self._operation_done.connect(self._show_result, Qt.QueuedConnection)

    def _load_models(self):
        provider = self.provider.currentData()
        saved = (self._draft._get_preference("transcription_models", {}) or {}).get(provider)
        if saved is None and provider == self._draft._get_preference("transcription_engine"):
            saved = self._draft._get_preference("transcription_model")
        self.model.blockSignals(True)
        self.model.clear()
        for model, cost in TRANSCRIPTION_SERVICES[provider][1]:
            self.model.addItem(model, cost)
        self.model.setCurrentIndex(max(self.model.findText(saved or ""), 0))
        self.model.blockSignals(False)

    def _provider_changed(self):
        self.key.clear()
        self._load_models()
        self._selection_changed()

    def _selection_changed(self):
        provider = self.provider.currentData()
        model = self.model.currentText()
        models = dict(self._draft._get_preference("transcription_models", {}) or {})
        models[provider] = model
        self._draft._update_preferences({
            "transcription_engine": provider if self.cloud.isChecked() else "parakeet",
            "transcription_cloud_provider": provider,
            "transcription_model": model if self.cloud.isChecked() else None,
            "transcription_models": models,
            "transcription_language": self.language.currentData(),
            "transcription_battery_only": self.battery.isChecked(),
        })
        self.result.clear()
        self._refresh()

    def _refresh(self):
        cloud = self.cloud.isChecked()
        label = self.provider.currentText()
        self.details.setVisible(cloud)
        self.notice.setText(
            f"Only audio is sent to {label} for live transcription. "
            f"Estimated cost: {self.model.currentData()} USD per hour of audio. "
            "Chronicle fills gaps on this computer after recording. Check your provider’s current rates."
        )
        self.test_hint.setText(
            f"Test sends a short built-in English sample to {label} using your saved key, even on external power."
            if cloud else "Test runs a short built-in sample on this computer with Parakeet. "
                          "Parakeet detects the language automatically."
        )

    def _run_operation(self, operation):
        provider = self.provider.currentData()
        cloud = self.cloud.isChecked()
        key = self.key.text().strip()
        if operation == "save" and not key:
            self.result.setText("Enter a transcription API key, then click Save key.")
            return
        if operation == "test" and cloud and key:
            self.result.setText("Save the entered key or clear the field to test the saved key.")
            return
        preferences = {
            "transcription_engine": provider if cloud else "parakeet",
            "transcription_model": self.model.currentText(),
        }
        for widget in (self.local, self.cloud, self.details, self.test):
            widget.setEnabled(False)
        self.result.setText("Transcribing sample…" if operation == "test" else "Updating API key…")

        def work():
            message = _transcription_operation(operation, preferences, provider, key)
            try:
                self._operation_done.emit(message)
            except RuntimeError:
                pass  # Settings was closed while the operation was running.

        threading.Thread(target=work, name="transcription-settings", daemon=True).start()

    def _show_result(self, message):
        for widget in (self.local, self.cloud, self.details, self.test):
            widget.setEnabled(True)
        if message in ("API key saved.", "API key removed."):
            self.key.clear()
        self.result.setText(message)


class _HardwareCard(_SettingCard):
    def __init__(self):
        self.check_button = _centered_button("Check my computer again", 210)
        super().__init__("Recommended setup", "Suggests a processing mode based on your computer.",
                         self.check_button)
        self.result = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.result)
        self.check_button.clicked.connect(self._check)

    def _check(self):
        from .setup_wizard import HardwareCheck

        self.check_button.setEnabled(False)
        self.result.setText("Checking your computer…")
        HardwareCheck.start(self._show_recommendation)

    @Slot(object)
    def _show_recommendation(self, recommendation):
        self.result.setText(f"{recommendation.reason} You can change your default under Processing mode.")
        self.check_button.setEnabled(True)


class _ProcessingModeCard(_SettingCard):
    """Default processing mode and when Light sessions are transcribed (BU180).

    Live and Live (cloud) follow the Transcription engine card, so the two
    never disagree: picking one here flips that card's choice and back.
    """

    def __init__(self, window, transcription_card=None, *, draft=None):
        self._draft = draft if draft is not None else window
        from . import session_manager as sm

        self.mode = QComboBox()
        super().__init__("Processing mode",
                         "The mode new sessions start in. You can change it for one session in the start pop-up.",
                         self.mode)
        self._window = window
        self._sm = sm
        self._engine_card = transcription_card
        self.mode.setAccessibleName("Default processing mode")
        for mode, (label, explanation) in sm.PROCESSING_MODES.items():
            self.mode.addItem(label, mode)
            self.mode.setItemData(self.mode.count() - 1, explanation, Qt.ToolTipRole)
        prefs = {key: self._draft._get_preference(key) for key in (
            sm.PROCESSING_MODE_PREFERENCE, "transcription_engine")}
        self.mode.setCurrentIndex(max(self.mode.findData(sm.default_processing_mode(prefs)), 0))
        self.explanation = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.explanation)

        self.trigger = QComboBox()
        self.trigger.setAccessibleName("Transcribe Light sessions")
        for key, label in sm.LIGHT_TRIGGERS.items():
            self.trigger.addItem(label, key)
        self.trigger.setCurrentIndex(max(self.trigger.findData(
            self._draft._get_preference(sm.LIGHT_TRIGGER_PREFERENCE, sm.LIGHT_AFTER_MEETING)), 0))
        self.body.addWidget(_label("Transcribe Light sessions", CREAM, 9.5))
        self.body.addWidget(self.trigger)
        self.idle_minutes = QSpinBox()
        self.idle_minutes.setAccessibleName("Idle minutes before transcribing")
        self.idle_minutes.setRange(1, 240)
        self.idle_minutes.setSuffix(" min idle")
        self.idle_minutes.setValue(int(self._draft._get_preference(
            sm.LIGHT_IDLE_MINUTES_PREFERENCE, sm.DEFAULT_LIGHT_IDLE_MINUTES) or sm.DEFAULT_LIGHT_IDLE_MINUTES))
        self.body.addWidget(self.idle_minutes)
        self.trigger_hint = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.trigger_hint)
        self._refresh()

        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.trigger.currentIndexChanged.connect(self._trigger_changed)
        self.idle_minutes.valueChanged.connect(
            lambda value: self._draft._set_preference(sm.LIGHT_IDLE_MINUTES_PREFERENCE, value))
        if transcription_card is not None:
            transcription_card.cloud.toggled.connect(self._engine_changed)

    def _mode_changed(self):
        sm, mode = self._sm, self.mode.currentData()
        self._draft._set_preference(
            sm.PROCESSING_MODE_PREFERENCE, sm.PROCESSING_LIGHT if mode == sm.PROCESSING_LIGHT else sm.PROCESSING_LIVE)
        if mode != sm.PROCESSING_LIGHT and self._engine_card is not None:
            cloud = mode == sm.PROCESSING_LIVE_CLOUD
            (self._engine_card.cloud if cloud else self._engine_card.local).setChecked(True)
        self._refresh()

    def _engine_changed(self, cloud):
        sm = self._sm
        if self.mode.currentData() == sm.PROCESSING_LIGHT:
            return
        with QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(self.mode.findData(sm.PROCESSING_LIVE_CLOUD if cloud else sm.PROCESSING_LIVE))
        self._refresh()

    def _trigger_changed(self):
        self._draft._set_preference(self._sm.LIGHT_TRIGGER_PREFERENCE, self.trigger.currentData())
        self._refresh()

    def _refresh(self):
        sm = self._sm
        self.explanation.setText(sm.PROCESSING_MODES[self.mode.currentData()][1])
        trigger = self.trigger.currentData()
        self.idle_minutes.setVisible(trigger == sm.LIGHT_IDLE)
        self.trigger_hint.setText({
            sm.LIGHT_AFTER_MEETING: "Transcription starts as soon as you stop recording.",
            sm.LIGHT_PLUGGED_IN: "Waits until the laptop runs on external power. Desktops start right away.",
            sm.LIGHT_IDLE: "Waits until you have not used the computer for this long (low CPU use on macOS and Linux).",
        }[trigger])


class _BackgroundWorkCard(_SettingCard):
    """CPU and memory limits while Chronicle works (BU182)."""

    def __init__(self, window, *, draft=None):
        self._draft = draft if draft is not None else window
        super().__init__("Background work",
                         "Keep Chronicle light so your meeting app and other programs stay smooth.")
        self._window = window
        cores = max(os.cpu_count() or 1, 1)
        self.threads = QComboBox()
        self.threads.addItem("Auto", "auto")
        for count in range(1, cores + 1):
            self.threads.addItem(str(count), count)
        self._row("CPU threads for transcription", self.threads,
                  "Auto leaves cores free for the meeting. Fewer threads are gentler but slower. Applies the next time the speech model loads.",
                  "transcription_threads", "auto")
        self.priority = PixelToggle(bool(self._draft._get_preference("lower_priority_during_meetings", True)))
        self.priority.setAccessibleName("Lower priority during meetings")
        self._toggle_row("Lower priority during meetings", self.priority,
                         "While recording, Chronicle asks the system to favour your meeting app.",
                         "lower_priority_during_meetings")
        self.idle = QComboBox()
        for key, label in (("1", "1 minute"), ("5", "5 minutes"), ("15", "15 minutes"), ("never", "Never")):
            self.idle.addItem(label, key)
        self._row("Unload speech model after idle", self.idle,
                  "Frees about 1-3 GB of memory when nothing is recording or transcribing. It reloads when needed.",
                  "model_idle_unload_minutes", "5")
        self.compact = QComboBox()
        self.compact.addItem("Auto", "auto")
        self.compact.addItem("Off", "off")
        self._row("Use compact model when accurate on this CPU", self.compact,
                  "Auto tests the smaller model on this computer once and uses it only if its transcripts match the full model.",
                  "compact_model", "auto")
        self._add_gpu_row(window)
        self.readout = PixelToggle(bool(self._draft._get_preference("show_performance_readout", False)))
        self.readout.setAccessibleName("Show performance readout")
        self._toggle_row("Show memory and CPU in the status bar", self.readout,
                         "A small readout of Chronicle's own memory and processor use.",
                         "show_performance_readout")

    def _add_gpu_row(self, window):
        """Use graphics card: Auto / Off, with what it means on this computer (BU183)."""
        from ..transcription import parakeet

        self.gpu = QComboBox()
        self.gpu.addItem("Auto", "auto")
        self.gpu.addItem("Off", "off")
        self._row("Use graphics card (faster)", self.gpu,
                  "Auto transcribes on a supported graphics card and leaves the CPU free. Applies the next time the speech model loads.",
                  "use_gpu", "auto")
        self.gpu_status = _label(parakeet.gpu_status(self.gpu.currentData()), MUTED, 9.5, wrap=True)
        self.body.addWidget(self.gpu_status)
        self.gpu.currentIndexChanged.connect(
            lambda _=None: self.gpu_status.setText(parakeet.gpu_status(self.gpu.currentData())))

    def _row(self, title, combo, hint, key, default):
        combo.setAccessibleName(title)
        combo.setToolTip(hint)
        value = self._draft._get_preference(key, default)
        combo.setCurrentIndex(max(combo.findData(value if combo.findData(value) >= 0 else str(value)), 0))
        self.body.addWidget(_label(title, CREAM, 9.5))
        self.body.addWidget(combo)
        self.body.addWidget(_label(hint, MUTED, 9.5, wrap=True))
        combo.currentIndexChanged.connect(lambda _=None: self._save(key, combo.currentData()))

    def _toggle_row(self, title, toggle, hint, key):
        row = QHBoxLayout()
        row.addWidget(_label(title, CREAM, 9.5), 1)
        row.addWidget(toggle, 0, Qt.AlignRight)
        self.body.addLayout(row)
        self.body.addWidget(_label(hint, MUTED, 9.5, wrap=True))
        toggle.toggled.connect(lambda enabled: self._save(key, bool(enabled)))

    def _save(self, key, value):
        self._draft._set_preference(key, value)
        if self._draft is self._window:
            self._window.apply_performance_settings()


def _transcription_operation(operation, prefs, provider, key):
    from .. import secrets
    from ..transcription.engines import get_engine

    try:
        if operation == "save":
            secrets.set_transcription_key(provider, key)
            return "API key saved."
        if operation == "remove":
            secrets.delete_transcription_key(provider)
            return "API key removed."

        engine = get_engine(prefs)
        if not engine.is_local and not secrets.get_transcription_key(provider):
            return "Save a transcription API key, then try the sample again."
        sample = paths.resource_dir() / "assets" / "samples" / "test_speech.opus"
        if not sample.exists():
            return "The test sample is not included in this build yet. Record a short session to try the engine."
        try:
            # Decode to PCM so providers that expect a WAV accept the same sample.
            import soundfile

            samples, rate = soundfile.read(sample, dtype="float32")
            transcript = engine.transcribe(samples, rate, language="en")
        finally:
            if not engine.is_local:
                engine.unload()
        return (f"Sample transcript: {secrets.redact(transcript)}" if transcript
                else "No speech was recognized. Try another model and test again.")
    except Exception:
        if operation != "test":
            return "Could not update the key. Unlock your system credential store and try again."
        if prefs.get("transcription_engine") == "parakeet":
            return "Could not transcribe the sample. Check the local speech model setup and try again."
        return "Could not transcribe the sample. Check your API key, model, and connection, then try again."


class _ThemePreview(QWidget):
    """A thumbnail of the main window painted in one theme's colours."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self._name = name
        self.setFixedHeight(92)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        mapping = theme.REMAP[name]
        self._c = {key: QColor(mapping.get(value, value)) for key, value in {
            "backdrop": "#0E2A6B", "panel": "#061946", "border": "#254D9C",
            "button": "#274F9B", "button_border": "#3A67C7", "cream": "#F6E0A6",
            "bubble": "#294F9D", "bubble_border": "#3765BD", "gold": "#FFE9A8",
        }.items()}
        self._c["brand"] = QColor(theme.ROLES[name]["brand"])
        self._c["primary"] = QColor("#6E0258") if name == theme.SYNTHWAVE else self._c["button"]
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
        p.fillRect(0, 0, w, h, QColor("#000000"))
        side = right = max(34, w // 5)
        hairline = QColor("#262626")
        p.fillRect(side, 0, 1, h, hairline)
        p.fillRect(w - right, 0, 1, h, hairline)
        # Sidebar: brand, three nav rows (the first hovered).
        pill(8, 9, side - 26, 4, 2, QColor("#ECECEC"))
        pill(6, 19, side - 12, 10, 3, QColor("#212121"))
        for i in range(3):
            pill(10, 22 + i * 13, 5, 4, 1, QColor("#B4B4B4"))
            pill(18, 22 + i * 13, side - 32, 4, 2, QColor("#8F8F8F"))
        # Centre: heading and input pill.
        mid_x, mid_w = side + 1, w - side - right - 1
        pill(mid_x + mid_w * 0.3, h * 0.36, mid_w * 0.4, 5, 2.5, QColor("#ECECEC"))
        pill(mid_x + 12, h * 0.5, mid_w - 24, 13, 6.5, QColor("#262626"),
             QPen(QColor("#333333"), 1))
        pill(mid_x + mid_w - 24, h * 0.5 + 2.5, 8, 8, 4, QColor("#F9F9F9"))
        # Transcripts: two grey bubbles.
        rx = w - right + 1
        pill(rx + 6, 12, right - 22, 3, 1.5, QColor("#8F8F8F"))
        pill(rx + 6, 22, right - 14, 24, 6, QColor("#1A1A1A"))
        pill(rx + 6, 52, right - 14, 18, 6, QColor("#262626"))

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
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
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
            border, width = theme.qcolor("#3A67C7"), 2
        p.setPen(QPen(border, theme.pen_width(width)))
        p.setBrush(NAVY)
        p.drawPath(pixel_round_rect_path(1, 1, self.width() - 3, self.height() - 3, 7))
        p.end()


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


# =========================
# Dialog
# =========================

class UsageThread(QThread):
    """Measures the data folder off the UI thread (BU171)."""
    measured = Signal(object)  # storage.usage.Usage, or None on failure

    details_measured = Signal(object, object)

    _running = set()  # keeps threads alive if the dialog closes first

    def __init__(self, folder, db=None):
        super().__init__()
        self._folder = folder
        self._db = db
        UsageThread._running.add(self)
        self.finished.connect(lambda: UsageThread._running.discard(self))

    def run(self):
        from ..storage.usage import total_usage
        try:
            self.measured.emit(total_usage(self._folder))
        except Exception:
            self.measured.emit(None)

        from ..model_manager import cached_models
        from ..storage.usage import per_session

        sessions = models = None
        try:
            sessions = per_session(self._db, self._folder) if self._db is not None else []
            models = cached_models()
        except Exception:
            logger.exception("Could not measure storage details")
        finally:
            if self._db is not None:
                self._db.release_thread_connection()
            self.details_measured.emit(sessions, models)


class _StorageItem(QTreeWidgetItem):
    def __lt__(self, other):
        column = self.treeWidget().sortColumn()
        return self.data(column, Qt.UserRole) < other.data(column, Qt.UserRole)


class PreferencesDraft:
    """Keep edits local to Settings and merge only changed keys when saving."""

    def __init__(self, window):
        self._original = window._read_preferences()
        self._defaults = {}
        self._edits = {}

    def original_value(self, key):
        return self._original.get(key, self._defaults.get(key))

    @property
    def changes(self):
        return {key: value for key, value in self._edits.items()
                if value != self.original_value(key)}

    def _read_preferences(self):
        return {**self._original, **self._edits}

    def _get_preference(self, key, default=None):
        if key not in self._original:
            self._defaults.setdefault(key, default)
        return self._edits.get(key, self._original.get(key, default))

    def _set_preference(self, key, value):
        self._edits[key] = deepcopy(value)

    def _update_preferences(self, values):
        for key, value in values.items():
            self._set_preference(key, value)


class SettingsDialog(WorkspaceModal):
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
        root.setContentsMargins(14, 12, 14, 14)
        root.setSpacing(12)

        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)

        # Left rail: a game-menu list with a ▶ cursor on the open page.
        rail = PixelPanel(inner=True)
        rail.setMinimumWidth(148)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(10, 14, 10, 12)
        rail_layout.setSpacing(4)
        if not theme.is_pixel():
            rail.set_flat(True)  # BU159: the nav sits flush, like the sidebar
            rail_layout.setContentsMargins(4, 8, 4, 4)
            rail_layout.setSpacing(2)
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
        footer.setSpacing(10)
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
        layout.setContentsMargins(6, 4, 10, 4)
        layout.setSpacing(10)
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

    def _build_general(self, layout) -> str:
        w = self._window
        for key, title, detail, default in (
            ("home_display_name", "Chat home name", "The name used in your home greeting. Leave empty for a neutral greeting.", ""),
            ("home_greeting", "Chat home greeting", "The greeting shown after Hi on your Chat home.", "how should we start exploring?"),
        ):
            field = QLineEdit(self.draft._get_preference(key, default))
            field.setAccessibleName(title)
            def save_greeting(_text, k=key, f=field):
                self.draft._set_preference(k, f.text().strip())

            field.textChanged.connect(save_greeting)
            layout.addWidget(_SettingCard(title, detail, field))
        self.logs_toggle = self._action_toggle(w.show_app_logs_action, "show_app_logs")
        layout.addWidget(_SettingCard(
            interface_text("Show log messages"),
            interface_text("Keep the one-line app log under the chat input."),
            self.logs_toggle))
        layout.addWidget(self._build_companion_card())  # BU223
        self._build_appearance(layout)
        motion = PixelToggle(bool(self.draft._get_preference("reduced_motion", False)))
        motion.setAccessibleName("Reduce motion")
        def apply_motion(enabled):
            self.draft._set_preference("reduced_motion", bool(enabled))
            for toggle in self.findChildren(PixelToggle):
                toggle._anim.setDuration(0 if enabled else 120)
        motion.toggled.connect(apply_motion)
        layout.addWidget(_SettingCard("Reduce motion",
            "Use immediate control changes and avoid temporary companion highlights.", motion))
        self._add_language_settings(layout)
        return interface_text("Personalise the interface and companion.")

    def _build_library(self, layout):
        layout.addWidget(self._build_export_card())
        layout.addWidget(self._build_action_items_card())
        return "Set defaults for finding, organising and exporting sessions."

    def _add_language_settings(self, layout):
        window = self._window
        output = QComboBox()
        fill_language_combo(output, "Same as the session")
        interface = QComboBox()
        for code in ("en", "es"):
            interface.addItem(interface_text(LANGUAGES[code]), code)

        controls = [
            (output, "output_language", None, "Write summaries and answers in",
             "Choose the language Chronicle uses for summaries and assistant answers."),
            (interface, "interface_language", "en", "Interface language",
             "Restart Chronicle to apply the interface language."),
        ]
        for control, key, default, title, detail in controls:
            control.setCurrentIndex(max(0, control.findData(self.draft._get_preference(key, default))))
            control.currentIndexChanged.connect(
                lambda _index, c=control, k=key: self.draft._set_preference(k, c.currentData()))
            control.setAccessibleName(interface_text(title))
            layout.addWidget(_SettingCard(interface_text(title), interface_text(detail), control))

    def _build_companion_card(self):
        """Controls for when and how the companion is shown."""
        from .companion.window import SESSION_START_WINDOW_PREF, STARTUP_WINDOW_PREF

        window = self._window
        on_top = PixelToggle(bool(self.draft._get_preference("companion_on_top", False)))
        on_top.setAccessibleName("Keep the companion window on top")

        on_top.toggled.connect(lambda enabled: self.draft._set_preference("companion_on_top", enabled))
        card = _SettingCard(interface_text("Companion window"),
                            interface_text("The small window with notes, transcript and chat "
                                           "for the live session."))
        card.body.addWidget(_SettingCard(
            interface_text("Keep on top"),
            interface_text("Keep the companion above other windows, such as your call."),
            on_top))
        for key, title, detail, companion_label, main_label in (
            (SESSION_START_WINDOW_PREF, "When a session starts",
             "Choose which window is in front when recording begins.",
             "Show only the companion", "Keep the main window in front"),
        ):
            control = QComboBox()
            control.addItem(interface_text(companion_label), "companion")
            control.addItem(interface_text(main_label), "main")
            control.setCurrentIndex(max(0, control.findData(self.draft._get_preference(key))))
            control.currentIndexChanged.connect(
                lambda _index, c=control, k=key: self.draft._set_preference(k, c.currentData()))
            control.setAccessibleName(interface_text(title))
            card.body.addWidget(_SettingCard(interface_text(title), interface_text(detail), control))
        return card

    def _build_companion_auto_answer_card(self):
        """BU225: the companion answers questions it hears, on by default."""
        window = self._window
        toggle = PixelToggle(bool(self.draft._get_preference("companion_auto_answer", True)))
        toggle.setAccessibleName("Companion auto-answers")
        toggle.toggled.connect(lambda on: self.draft._set_preference("companion_auto_answer", bool(on)))
        card = _SettingCard("Companion auto-answers",
                            "Questions heard in a meeting are answered in the companion's Chat. "
                            "Each detected question uses AI credits.", toggle)
        # BU237: was only in the old transcripts window's menu.
        directed = PixelToggle(bool(self.draft._get_preference("live_qa_directed_only", False)))
        directed.setAccessibleName("Only questions aimed at me")
        directed.toggled.connect(
            lambda on: self.draft._set_preference("live_qa_directed_only", bool(on)))
        self.directed_only_toggle = directed
        card.body.addWidget(_SettingCard(
            "Only questions aimed at me",
            "Answer only questions addressed to you, not every question said in the meeting.",
            directed))
        return card

    def _build_action_items_card(self):
        """BU198: automatic extraction, "assigned to me" name and default due time."""
        window = self._window
        card = _SettingCard("Action items",
                            "Tasks, owners and due dates Chronicle finds in your sessions.")
        auto = PixelToggle(bool(self.draft._get_preference("action_items_auto", True)))
        auto.toggled.connect(lambda on: self.draft._set_preference("action_items_auto", on))
        card.body.addWidget(_SettingCard(
            "Find action items after each summary",
            "Uses your AI service once per summary. Off means only when you ask.", auto))
        card.body.addWidget(_label("Your name, for “Assigned to me”", CREAM, 10))
        name = QLineEdit(self.draft._get_preference("action_items_my_name", "")
                         or self.draft._get_preference("speaker_display_name", ""))
        name.setPlaceholderText("Same as your speaker name")
        name.textChanged.connect(
            lambda: self.draft._set_preference("action_items_my_name", name.text().strip()))
        card.body.addWidget(name)
        card.body.addWidget(_label("Time used when you send an item with a date to your calendar",
                                   CREAM, 10))
        times = QComboBox()
        for label, value in (("All day", "all_day"), ("9:00", "09:00"), ("12:00", "12:00"),
                             ("17:00", "17:00")):
            times.addItem(label, value)
        times.setCurrentIndex(max(0, times.findData(
            self.draft._get_preference("action_items_due_time", "17:00"))))
        times.currentIndexChanged.connect(
            lambda: self.draft._set_preference("action_items_due_time", times.currentData()))
        card.body.addWidget(times)
        return card

    def _build_export_card(self):
        window = self._window
        card = _SettingCard("Export defaults", "Start each session export with these choices.")

        formats = QComboBox()
        for key, label in exporter.FORMATS.items():
            formats.addItem(label, key)
        formats.setCurrentIndex(max(0, formats.findData(self.draft._get_preference("export_format", "md"))))
        formats.currentIndexChanged.connect(
            lambda: self.draft._set_preference("export_format", formats.currentData()))
        card.body.addWidget(_label("Default format", CREAM, 10))
        card.body.addWidget(formats)

        card.body.addWidget(_label("Sections selected when the export dialog opens", CREAM, 10))
        checks = {}
        defaults = self.draft._get_preference("export_sections", exporter.DEFAULT_SECTIONS)

        def save_sections():
            self.draft._set_preference("export_sections",
                                   [key for key, check in checks.items() if check.isChecked()])

        for key, label in exporter.SECTIONS.items():
            check = QCheckBox(label)
            check.setChecked(key in defaults)
            check.toggled.connect(save_sections)
            checks[key] = check
            card.body.addWidget(check)

        pattern = QLineEdit(self.draft._get_preference("export_pattern", exporter.DEFAULT_PATTERN))
        card.body.addWidget(_label("Filename pattern. Use {date}, {title} or {id}.", CREAM, 10))
        card.body.addWidget(pattern)

        pattern.setAccessibleName("Filename pattern")

        def validate_pattern():
            try:
                exporter.filename_stem(pattern.text(), "Session", "2000-01-01", 1)
            except ValueError as error:
                return str(error)
            return None

        pattern.textChanged.connect(lambda value: self.draft._set_preference("export_pattern", value))
        self._validators.append(("export_pattern", "Library", pattern, validate_pattern))

        card.body.addWidget(_label("Export folder. Leave blank to use Downloads.", CREAM, 10))
        row = QHBoxLayout()
        folder = QLineEdit(self.draft._get_preference("export_folder", ""))
        browse = QPushButton("Browse…")
        row.addWidget(folder, 1)
        row.addWidget(browse)
        card.body.addLayout(row)
        folder.textChanged.connect(
            lambda: self.draft._set_preference("export_folder", folder.text().strip()))

        def browse_folder():
            path = QFileDialog.getExistingDirectory(self, "Export Folder", folder.text())
            if path:
                folder.setText(path)
                self.draft._set_preference("export_folder", path)

        browse.clicked.connect(browse_folder)
        return card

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

    def _build_audio(self, layout) -> str:
        self.live_toggle = self._action_toggle(self._window.live_transcription_action, "enable_live_transcription")
        layout.addWidget(_SettingCard(
            interface_text("Live transcription"),
            interface_text("Transcribe audio chunks while the session is recording."),
            self.live_toggle))
        engine_card = _TranscriptionCard(self._window, draft=self.draft)
        self.transcription_language = engine_card.language
        layout.addWidget(engine_card)
        layout.addWidget(_ProcessingModeCard(self._window, engine_card, draft=self.draft))

        w = self._window
        self.threshold_slider = QSlider(Qt.Horizontal)
        self.threshold_slider.setRange(5, 100)
        self.threshold_slider.setValue(w._vad_threshold)
        self.threshold_slider.setStyleSheet(_SLIDER_QSS)
        self.threshold_chip = _value_chip(f"{w._vad_threshold}%")
        card = _SettingCard(
            "Speech threshold",
            "Share of audio frames that must contain speech for a chunk to be "
            "kept. Lower values catch shorter utterances.",
            self.threshold_chip)
        card.body.addWidget(self.threshold_slider)
        card.body.addLayout(self._scale("5% sensitive", "100% strict"))
        layout.addWidget(card)

        self.agg_slider = QSlider(Qt.Horizontal)
        self.agg_slider.setRange(0, 3)
        self.agg_slider.setPageStep(1)
        self.agg_slider.setValue(w._vad_aggressiveness)
        self.agg_slider.setStyleSheet(_SLIDER_QSS)
        self.agg_chip = _value_chip(f"Mode {w._vad_aggressiveness}")
        card = _SettingCard(
            "Aggressiveness",
            "How hard the voice detector filters noise. Use higher modes in "
            "noisy rooms.",
            self.agg_chip)
        card.body.addWidget(self.agg_slider)
        card.body.addLayout(self._scale("0 least filtering", "3 most"))
        layout.addWidget(card)

        self.draft._get_preference("vad_threshold", self.threshold_slider.value())
        self.draft._get_preference("vad_aggressiveness", self.agg_slider.value())
        self.threshold_slider.valueChanged.connect(self._on_vad_changed)
        self.agg_slider.valueChanged.connect(self._on_vad_changed)
        from ..audio.playback import SPEED_HELP, SPEED_PREFERENCE
        from .workspace.playback import fill_speeds

        speed = QComboBox()
        fill_speeds(speed, self.draft._get_preference(SPEED_PREFERENCE, 1.0))
        speed.currentIndexChanged.connect(
            lambda: self.draft._set_preference(SPEED_PREFERENCE, speed.currentData()))
        layout.addWidget(_SettingCard("Playback speed", SPEED_HELP, speed))
        return "Choose how Chronicle records, transcribes and plays audio."

    @staticmethod
    def _scale(left: str, right: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(_label(left, MUTED, 8.5))
        row.addStretch(1)
        row.addWidget(_label(right, MUTED, 8.5))
        return row

    def _on_vad_changed(self, _value=None):
        self.threshold_chip.setText(f"{self.threshold_slider.value()}%")
        self.agg_chip.setText(f"Mode {self.agg_slider.value()}")
        self.draft._update_preferences({
            "vad_threshold": self.threshold_slider.value(),
            "vad_aggressiveness": self.agg_slider.value(),
        })

    def _build_storage(self, layout) -> str:
        folder = paths.data_dir()
        self.storage_total_label = _label("Measuring disk usage...", CREAM, 11.5, bold=True)
        self.storage_open_button = _centered_button("Open folder", 140)
        self.storage_open_button.setToolTip(str(folder))
        self.storage_open_button.clicked.connect(lambda: self._open_data_folder(folder))
        card = _SettingCard("Data folder", str(folder), self.storage_open_button, essential=True)
        card.body.addWidget(self.storage_total_label)
        self.storage_breakdown_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.storage_breakdown_label)
        layout.addWidget(card)
        self._build_storage_details(layout)
        self._build_audio_files_cards(layout)
        self._build_audio_retention_card(layout)
        self._build_screenshot_card(layout)
        layout.addWidget(_HardwareCard())
        layout.addWidget(_BackgroundWorkCard(self._window, draft=self.draft))
        self._refresh_storage_details()
        return "How much disk, memory and CPU Chronicle uses."

    _STORAGE_COLUMNS = ("Session", "Date", "Audio", "Screenshots", "Total")

    def _build_storage_details(self, layout):
        self._storage_sessions = {}
        self._storage_models = []
        self._storage_busy = False
        refresh = _centered_button("Refresh", 96)
        refresh.clicked.connect(lambda: self._refresh_storage_details())
        self._storage_refresh = refresh
        card = _SettingCard("Session storage", "Select one or more sessions to manage their audio.", refresh)
        self.session_storage_tree = tree = QTreeWidget()
        tree.setHeaderLabels(self._STORAGE_COLUMNS)
        tree.setRootIsDecorated(False)
        tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        tree.setMinimumHeight(172)
        tree.setAccessibleName("Session disk usage")
        card.body.addWidget(tree)

        columns = QPushButton("Columns")
        columns.setToolTip("Choose which storage columns to display. Chronicle remembers your choices.")
        hidden = self.draft._get_preference("storage_hidden_columns", [])
        if isinstance(hidden, list):
            for index in range(1, tree.columnCount()):
                tree.setColumnHidden(index, index in hidden)
        columns.clicked.connect(lambda: self._storage_column_menu(columns))

        sort = self.draft._get_preference("storage_session_sort", [4, True])
        if (not isinstance(sort, list) or len(sort) != 2 or type(sort[0]) is not int
                or not 0 <= sort[0] < len(self._STORAGE_COLUMNS) or type(sort[1]) is not bool):
            sort = [4, True]
        tree.setSortingEnabled(True)
        tree.sortItems(sort[0], Qt.DescendingOrder if sort[1] else Qt.AscendingOrder)
        tree.header().sortIndicatorChanged.connect(
            lambda col, order: self.draft._set_preference(
                "storage_session_sort", [col, order == Qt.DescendingOrder]))

        self.storage_compress = QPushButton("Compress audio")
        self.storage_remove = QPushButton("Remove audio, keep text")
        self.storage_open = QPushButton("Open folder")
        self.storage_compress.setToolTip("Replace original WAV chunks with smaller Opus audio.")
        self.storage_remove.setToolTip("Free audio space for fully transcribed, unpinned sessions.")
        self.storage_open.setToolTip("Open the folders of the selected sessions.")
        buttons = QGridLayout()
        for index, button in enumerate((self.storage_compress, self.storage_remove, self.storage_open, columns)):
            buttons.addWidget(button, index // 2, index % 2)
        card.body.addLayout(buttons)
        self.storage_compress.clicked.connect(
            lambda: self._request_audio_cleanup(self._selected_storage_sessions(), remove=False))
        self.storage_remove.clicked.connect(
            lambda: self._request_audio_cleanup(self._selected_storage_sessions(), remove=True))
        self.storage_open.clicked.connect(self._open_selected_session_folders)
        tree.itemSelectionChanged.connect(self._update_storage_actions)
        tree.setContextMenuPolicy(Qt.CustomContextMenu)
        tree.customContextMenuRequested.connect(self._session_storage_menu)
        self.storage_progress = QProgressBar()
        self.storage_progress.hide()
        card.body.addWidget(self.storage_progress)
        self.storage_action_status = _label("", MUTED, 9.5, wrap=True)
        self.storage_scan_status = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.storage_scan_status)
        card.body.addWidget(self.storage_action_status)
        layout.addWidget(card)

        card = _SettingCard("Downloaded models", "Use Model Manager to download removed models again.")
        self.model_storage_tree = QTreeWidget()
        self.model_storage_tree.setHeaderLabels(("Model", "Disk usage"))
        self.model_storage_tree.setRootIsDecorated(False)
        self.model_storage_tree.setMaximumHeight(144)
        self.model_storage_tree.setAccessibleName("Downloaded models")
        card.body.addWidget(self.model_storage_tree)
        self.model_storage_status = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.model_storage_status)
        self.model_remove = QPushButton("Remove")
        self.model_remove.setToolTip("Remove the selected model's local cache when it is idle.")
        card.body.addWidget(self.model_remove)
        self.model_remove.clicked.connect(self._remove_selected_model)
        self.model_storage_tree.itemSelectionChanged.connect(self._update_storage_actions)
        layout.addWidget(card)
        self._update_storage_actions()

    def _session_storage_menu(self, pos):
        tree = self.session_storage_tree
        row = tree.itemAt(pos)
        if row is None:
            return
        if not row.isSelected():
            tree.setCurrentItem(row, 0)
        menu = QMenu(tree)
        for button in (self.storage_compress, self.storage_remove, self.storage_open):
            action = menu.addAction(button.text(), button.click)
            action.setEnabled(button.isEnabled())
        menu.exec(tree.viewport().mapToGlobal(pos))

    def _storage_column_menu(self, button):
        tree = self.session_storage_tree
        menu = QMenu()
        for index, title in enumerate(self._STORAGE_COLUMNS[1:], start=1):
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(not tree.isColumnHidden(index))
            action.toggled.connect(lambda checked, col=index: self._set_storage_column(col, checked))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _set_storage_column(self, column, visible):
        tree = self.session_storage_tree
        tree.setColumnHidden(column, not visible)
        hidden = [index for index in range(1, tree.columnCount()) if tree.isColumnHidden(index)]
        self.draft._set_preference("storage_hidden_columns", hidden)

    def _selected_storage_sessions(self):
        return [self._storage_sessions[row.data(0, Qt.UserRole + 1)]
                for row in self.session_storage_tree.selectedItems()]

    def _update_storage_actions(self):
        selected = self._selected_storage_sessions()
        has_audio = not self._storage_busy and any(item.usage.audio for item in selected)
        self.storage_compress.setEnabled(has_audio)
        self.storage_remove.setEnabled(has_audio)
        self.storage_open.setEnabled(bool(selected))
        self.model_remove.setEnabled(not self._storage_busy and
                                     bool(self.model_storage_tree.selectedItems()))
        self._storage_refresh.setEnabled(not self._storage_busy)
        if hasattr(self, "compact_button"):
            self.compact_button.setEnabled(not self._storage_busy or
                                           getattr(self._window, "session_manager", None) is None)

    def _refresh_storage_details(self, *, model_message=""):
        manager = getattr(self._window, "session_manager", None)
        self._storage_busy = True
        self._update_storage_actions()
        self.storage_scan_status.setText("Measuring session storage…")
        self._model_scan_message = model_message
        self._usage_thread = UsageThread(paths.data_dir(), manager.db if manager is not None else None)
        self._usage_thread.measured.connect(self._on_usage_measured)
        self._usage_thread.details_measured.connect(self._populate_storage_details)
        self._usage_thread.start()

    def _populate_storage_details(self, sessions, models):
        from ..storage.usage import format_bytes

        tree = self.session_storage_tree
        selected = {item.id for item in self._selected_storage_sessions()}
        tree.clear()
        self._storage_sessions = {item.id: item for item in sessions or []}
        for item in sessions or []:
            sizes = item.usage
            row = _StorageItem([item.name, datetime.fromtimestamp(item.start_time).strftime("%Y-%m-%d"),
                                format_bytes(sizes.audio), format_bytes(sizes.screenshots),
                                format_bytes(sizes.total)])
            keys = (item.name.casefold(), item.start_time, sizes.audio, sizes.screenshots, sizes.total)
            for col, key in enumerate(keys):
                row.setData(col, Qt.UserRole, key)
            row.setData(0, Qt.UserRole + 1, item.id)
            row.setToolTip(0, item.name)
            tree.addTopLevelItem(row)
            row.setSelected(item.id in selected)
        self.storage_scan_status.setText(
            "Could not measure sessions. Check the data folder and click Refresh."
            if sessions is None else "" if sessions else "No sessions to show.")

        self.model_storage_tree.clear()
        self._storage_models = models or []
        for model in self._storage_models:
            row = QTreeWidgetItem([model.label, format_bytes(model.size)])
            self.model_storage_tree.addTopLevelItem(row)
        self.model_storage_status.setText(
            "Could not measure models. Check the model folder and click Refresh."
            if models is None else self._model_scan_message or ("" if models else "No downloaded models found."))
        self._storage_busy = False
        self._update_storage_actions()

    def _open_selected_session_folders(self):
        missing = False
        for item in self._selected_storage_sessions():
            if item.folder.is_dir():
                self._open_data_folder(item.folder)
            else:
                missing = True
        self.storage_action_status.setText("Some session folders are missing. Click Refresh." if missing else "")

    def _confirm_storage_cleanup(self, title, message, names=()):
        box = QMessageBox(QMessageBox.Warning, title, message, parent=self)
        box.setTextFormat(Qt.PlainText)
        if names:
            box.setDetailedText("\n".join(names))
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        return box.exec() == QMessageBox.Yes

    def _storage_job(self, label, work, done):
        manager = self._window.session_manager
        window = self._window
        self._storage_busy = True
        self._update_storage_actions()

        def completed(result, error):
            def apply():
                try:
                    self._storage_busy = False
                    self._update_storage_actions()
                    done(result, error)
                except RuntimeError:  # the dialog closed while the job was running
                    pass
            window._post_to_ui(apply)

        manager.submit_job(label, work, completed)

    def _request_audio_cleanup(self, items, remove, status=None):
        from ..storage.usage import cleanup_candidates, format_bytes

        if self._storage_busy:
            return
        if status is None:
            status = self.storage_action_status
        manager = self._window.session_manager
        title = "Remove audio, keep text" if remove else "Compress audio"
        status.setText("Checking session audio…")

        def preview_done(candidates, error):
            if error is not None:
                status.setText("Could not check audio. Check the data folder and try again.")
                return
            if not candidates:
                status.setText("No eligible audio. Removal requires a fully transcribed, unpinned session."
                               if remove else "No finished sessions with WAV audio to compress.")
                return
            total = format_bytes(sum(item.usage.audio for item in candidates))
            message = (f"Delete local audio from {len(candidates)} session(s) ({total})? "
                       "Transcripts, summaries, screenshots and notes will stay available."
                       if remove else
                       f"Compress audio in {len(candidates)} session(s) ({total} currently)? "
                       "The original WAV chunks will be deleted after the compressed copies are verified.")
            if len(candidates) == 1:
                message += f"\n\nSession: {candidates[0].name}"
            if len(candidates) < len(items):
                message += f"\n\n{len(items) - len(candidates)} session(s) will be skipped."
            status.clear()
            if self._confirm_storage_cleanup(title, message, [item.name for item in candidates]):
                self._run_audio_cleanup(candidates, remove, status)

        self._storage_job(title, lambda: cleanup_candidates(manager, items, remove), preview_done)

    def _run_audio_cleanup(self, items, remove, status):
        from ..storage.usage import clean_session_audio

        manager = self._window.session_manager
        progress = self.compact_progress if status is self.compact_status_label else self.storage_progress
        progress.setRange(0, len(items))
        progress.setValue(0)
        progress.show()
        status.setText("Removing audio…" if remove else "Compressing audio…")

        def update_progress(value):
            try:
                progress.setValue(value)
            except RuntimeError:
                pass

        post_to_ui = self._window._post_to_ui

        def work():
            changed = failed = 0
            for count, item in enumerate(items, start=1):
                try:
                    changed += clean_session_audio(manager, item, remove)
                except Exception:
                    logger.exception("Audio cleanup failed for session %s", item.id)
                    failed += 1
                post_to_ui(lambda value=count: update_progress(value))
            return changed, failed

        def done(result, error):
            progress.hide()
            if error is not None:
                status.setText("Could not finish audio cleanup. Click Refresh and try again.")
            else:
                changed, failed = result
                skipped = len(items) - changed - failed
                verb = "Removed audio from" if remove else "Compressed audio in"
                status.setText(f"{verb} {changed} session(s). {skipped} skipped, {failed} failed."
                               + (" Check the data folder and try again." if failed else ""))
            self._refresh_storage_details()

        self._storage_job("clean session audio", work, done)

    def _remove_selected_model(self):
        from ..model_manager import ModelManagerError, remove_cached_model
        from ..storage.usage import format_bytes

        manager = getattr(self._window, "session_manager", None)
        if manager is None:
            self.model_storage_status.setText("Chronicle is still starting. Try again in a moment.")
            return
        [row] = self.model_storage_tree.selectedItems()
        model = self._storage_models[self.model_storage_tree.indexOfTopLevelItem(row)]
        if not self._confirm_storage_cleanup(
                "Remove downloaded model",
                f"Delete the local cache for {model.label} ({format_bytes(model.size)})? "
                "You can download it again through Model Manager."):
            return
        self.model_storage_status.setText("Removing model…")

        def done(removed, error):
            if isinstance(error, ModelManagerError):
                self.model_storage_status.setText(str(error))
            elif error is not None:
                self.model_storage_status.setText("Could not remove the model. Check the model folder and try again.")
            else:
                message = "Model removed." if removed else "The model has already been removed."
                self.model_storage_status.setText(message)
                self._refresh_storage_details(model_message=message)

        self._storage_job("remove downloaded model",
                          lambda: remove_cached_model(model.name, session_manager=manager), done)

    def _build_audio_files_cards(self, layout) -> None:
        """Audio compression choices (BU172)."""
        from ..audio import compactor
        w = self._window
        self.compress_toggle = PixelToggle(bool(self.draft._get_preference("compress_audio_after_session", True)))
        self.compress_toggle.toggled.connect(
            lambda value: self.draft._set_preference("compress_audio_after_session", bool(value)))
        layout.addWidget(_SettingCard(
            "Compress audio after each session",
            "Shrinks a finished session's audio to about a tenth of its size. "
            "Playback and transcripts are not affected.",
            self.compress_toggle))

        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(220)
        for key, text in (("small", "Small (16 kbps)"), ("balanced", "Balanced (24 kbps)"),
                          ("high", "High (32 kbps)")):
            self.quality_combo.addItem(text, key)
        saved = self.draft._get_preference("audio_compression_quality", compactor.DEFAULT_QUALITY)
        self.quality_combo.setCurrentIndex(max(0, self.quality_combo.findData(saved)))
        self.quality_combo.currentIndexChanged.connect(
            lambda _i: self.draft._set_preference("audio_compression_quality", self.quality_combo.currentData()))
        layout.addWidget(_SettingCard(
            "Audio quality",
            "Higher quality keeps more detail but takes more disk space. "
            "Balanced is good for speech.",
            self.quality_combo))

        self.compact_button = _centered_button("Compact now", 140)
        self.compact_button.clicked.connect(self._compact_existing_sessions)
        card = _SettingCard(
            "Compact audio of existing sessions",
            "Compress sessions recorded before this setting existed. Runs in the "
            "background; you can keep using Chronicle.",
            self.compact_button)
        self.compact_status_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.compact_status_label)
        self.compact_progress = QProgressBar()
        self.compact_progress.hide()
        card.body.addWidget(self.compact_progress)
        layout.addWidget(card)

    def _build_audio_retention_card(self, layout):
        self.retention_combo = QComboBox()
        for key, (label, _) in retention.POLICIES.items():
            self.retention_combo.addItem(label, key)
        self._reset_retention_choice()
        self.retention_combo.currentIndexChanged.connect(self._change_audio_retention)
        card = _SettingCard(
            "Keep audio",
            "Automatically removes eligible audio after transcription. "
            "Transcripts, summaries, screenshots and notes are kept.",
            self.retention_combo, essential=True)
        self.retention_status = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.retention_status)
        layout.addWidget(card)

    def _reset_retention_choice(self):
        saved = retention.normalize(self.draft._get_preference(retention.PREFERENCE, retention.DEFAULT))
        with QSignalBlocker(self.retention_combo):
            self.retention_combo.setCurrentIndex(self.retention_combo.findData(saved))
        return saved

    def _change_audio_retention(self, _index):
        from ..storage.usage import format_bytes

        window = self._window
        manager = getattr(window, "session_manager", None)
        policy = self.retention_combo.currentData()
        old = self._reset_retention_choice()
        self.retention_status.clear()
        if policy == old:
            return

        def stage():
            self.draft._set_preference(retention.PREFERENCE, policy)
            self._reset_retention_choice()

        if not retention.is_stricter(policy, retention.normalize(self.draft.original_value(retention.PREFERENCE))):
            stage()
            return
        if manager is None:
            self.retention_status.setText("Chronicle is still starting. Try again in a moment.")
            return
        self.retention_combo.setEnabled(False)
        self._retention_pending = True
        self.retention_status.setText("Estimating how much space can be freed…")

        def done(size, error):
            def confirm():
                if not self.isVisible() or self.result():
                    return
                self.retention_combo.setEnabled(True)
                self._retention_pending = False
                if error is not None:
                    self.retention_status.setText("Could not measure audio. Check the data folder and try again.")
                    return
                self.retention_status.clear()
                label = retention.POLICIES[policy][0]
                answer = QMessageBox.question(
                    self, "Change audio retention",
                    f"Switch to “{label}”? This can free about {format_bytes(size)} now. "
                    "Chronicle will also remove future audio that meets this rule. "
                    "Removed audio cannot be restored from Chronicle.",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if answer == QMessageBox.Yes:
                    stage()

            def apply():
                try:
                    confirm()
                except RuntimeError:  # Settings was closed during the preview.
                    pass

            window._post_to_ui(apply)

        manager.submit_job("preview audio retention", lambda: manager.preview_audio_retention(policy), done)

    def _compact_existing_sessions(self):
        if getattr(self._window, "session_manager", None) is None:
            self.compact_status_label.setText("Chronicle is still starting. Try again in a moment.")
            return
        self._request_audio_cleanup(list(self._storage_sessions.values()), remove=False,
                                    status=self.compact_status_label)

    def _build_screenshot_card(self, layout):
        from ..screenshots.capture import DEFAULT_FORMAT, DEFAULT_QUALITY, screenshot_format

        window = self._window
        card = _SettingCard("Screenshots", "Choose how Chronicle saves new screenshots.")
        self.screenshot_format_combo = QComboBox()
        webp_label = "WebP (default)" if screenshot_format("webp") == "WEBP" else "WebP (uses JPEG on this device)"
        for key, label in (("webp", webp_label), ("png", "PNG (lossless)"), ("jpeg", "JPEG")):
            self.screenshot_format_combo.addItem(label, key)
        combo = self.screenshot_format_combo
        combo.setAccessibleName("Screenshot format")
        combo.setToolTip("WebP and JPEG save disk space. PNG keeps every pixel.")
        saved_format = self.draft._get_preference("screenshot_format", DEFAULT_FORMAT)
        combo.setCurrentIndex(max(0, combo.findData(saved_format)))
        card.body.addWidget(combo)

        quality = QSlider(Qt.Horizontal)
        quality.setAccessibleName("Screenshot quality")
        quality.setToolTip("Higher WebP and JPEG quality keeps more detail and uses more space.")
        quality.setRange(1, 100)
        quality.setStyleSheet(_SLIDER_QSS)
        try:
            quality.setValue(int(self.draft._get_preference("screenshot_quality", DEFAULT_QUALITY)))
        except (TypeError, ValueError, OverflowError):
            quality.setValue(DEFAULT_QUALITY)
        self.screenshot_quality_slider = quality
        quality_label = _label(f"Quality · {quality.value()}%", MUTED, 9.5)
        card.body.addWidget(quality_label)
        card.body.addWidget(quality)

        self.convert_screenshots_button = _centered_button("Convert existing screenshots", 270)
        self.convert_screenshots_button.setToolTip("Replace existing PNGs when conversion saves space.")
        card.body.addWidget(self.convert_screenshots_button)
        self.screenshot_conversion_status = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.screenshot_conversion_status)
        layout.addWidget(card)
        self._converting_screenshots = False

        def sync():
            compressed = combo.currentData() != "png"
            quality.setEnabled(compressed)
            self.convert_screenshots_button.setEnabled(compressed and not self._converting_screenshots)

        def select_format(_index):
            self.draft._set_preference("screenshot_format", combo.currentData())
            sync()

        def select_quality(value):
            quality_label.setText(f"Quality · {value}%")
            self.draft._set_preference("screenshot_quality", value)

        combo.currentIndexChanged.connect(select_format)
        quality.valueChanged.connect(select_quality)
        self.convert_screenshots_button.clicked.connect(self._convert_existing_screenshots)
        sync()

    def _convert_existing_screenshots(self):
        from ..screenshots.capture import convert_existing_screenshots
        from ..storage.usage import format_bytes

        window = self._window
        manager = getattr(window, "session_manager", None)
        if manager is None:
            self.screenshot_conversion_status.setText("Chronicle is still starting. Try again in a moment.")
            return

        preference = self.screenshot_format_combo.currentData()
        quality = self.screenshot_quality_slider.value()
        reply = QMessageBox.question(
            self, "Convert existing screenshots",
            "Replace existing PNGs with smaller files using the selected format and quality? "
            "This can reduce image detail. Conversion runs in the background.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._converting_screenshots = True
        self.convert_screenshots_button.setEnabled(False)
        self.screenshot_conversion_status.setText("Converting screenshots…")

        def done(result, error):
            def apply():
                if result and result["converted"]:
                    for viewer in list(getattr(window, "_screenshot_viewers", {}).values()):
                        viewer.reload()
                try:
                    self._converting_screenshots = False
                    self.convert_screenshots_button.setEnabled(
                        self.screenshot_format_combo.currentData() != "png")
                    if error is not None or result is None:
                        message = "Could not finish converting screenshots. Check folder access and try again."
                    else:
                        message = (f"Converted {result['converted']} · "
                                   f"{format_bytes(result['bytes_saved'])} saved in image files.")
                        if result["skipped"]:
                            message += f" {result['skipped']} PNGs were already smaller."
                        if result["failed"]:
                            message += (f" {result['failed']} files could not be converted or removed. "
                                        "Check folder access and try again.")
                    self.screenshot_conversion_status.setText(message)
                except RuntimeError:  # Settings may have closed during the job.
                    pass
            window._post_to_ui(apply)

        manager.submit_job(
            "convert existing screenshots",
            lambda: convert_existing_screenshots(manager.db, preference, quality),
            done,
        )

    def _on_usage_measured(self, usage):
        from ..storage.usage import format_bytes
        if usage is None:
            self.storage_total_label.setText(
                "Could not measure disk usage. Check that the data folder is readable.")
            return
        self.storage_total_label.setText(f"Chronicle is using {format_bytes(usage.total)} on disk")
        self.storage_breakdown_label.setText(
            f"Audio {format_bytes(usage.audio)} · Screenshots {format_bytes(usage.screenshots)}"
            f" · Documents {format_bytes(usage.documents)} · Database {format_bytes(usage.database)}"
            f" · Models {format_bytes(usage.models)}")

    @staticmethod
    def _open_data_folder(folder):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # -- AI (BU186): service, connection, models ------------------------------

    def _build_ai(self, layout) -> str:
        from .. import secrets
        self._secrets = secrets
        self._ai = {
            "ai_provider": self.draft._get_preference("ai_provider", config.get_ai_provider()),
            "ai_base_urls": dict(self.draft._get_preference("ai_base_urls", {}) or {}),
            "ai_models": dict(self.draft._get_preference("ai_models", {}) or {}),
            "ai_task_models": {k: dict(v) for k, v in (self.draft._get_preference("ai_task_models", {}) or {}).items()},
            "ai_temperature": self.draft._get_preference("ai_temperature", None),
            "assistant_custom_instructions": self.draft._get_preference("assistant_custom_instructions", "") or "",
        }
        self._ai_model_lists = {"openrouter": list(ALLOWED_MODELS)}
        self._ai_thread = None
        self._ai_request = None
        self._ai_filling = False

        # Step 1: the service.
        self.ai_offline_badge = _value_chip("OFFLINE")
        self.ai_offline_badge.setToolTip("Every AI feature runs on this computer; nothing is sent online.")
        card = _SettingCard("AI service",
                            "Which service writes summaries and answers questions.",
                            self.ai_offline_badge)
        self.ai_service_combo = self._combo()
        for name in AI_SERVICES:
            self.ai_service_combo.addItem(AI_SERVICE_LABELS[name], name)
        self.ai_service_combo.setCurrentIndex(
            max(0, self.ai_service_combo.findData(self._ai["ai_provider"])))
        card.body.addWidget(self.ai_service_combo)
        self.ai_hint_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.ai_hint_label)
        layout.addWidget(card)

        # Step 2: key or URL, and a connection test.
        card = _SettingCard("Connection",
                            "Keys are stored in the system credential store, never in a "
                            "file. Save key and Remove key take effect immediately.")
        self.ai_url_label = _label("Server address", CREAM, 10)
        self.ai_url_input = QLineEdit()
        self.ai_url_input.setToolTip("Where the model server listens. Leave empty for the usual address.")
        card.body.addWidget(self.ai_url_label)
        card.body.addWidget(self.ai_url_input)
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.Password)
        card.body.addWidget(self.key_input)
        self.key_current_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.key_current_label)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.key_test_button = _centered_button("Test connection", 150)
        self.key_save_button = _centered_button("Save key", 110)
        self.key_remove_button = _centered_button("Remove key", 120)
        for button in (self.key_test_button, self.key_save_button, self.key_remove_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        card.body.addLayout(buttons)
        self.key_result_label = _label("", GOLD, 10, wrap=True)
        card.body.addWidget(self.key_result_label)
        layout.addWidget(card)

        # Step 3: the model.
        self.model_combo = self._combo()
        self.ai_refresh_button = _centered_button("Refresh list", 120)
        self.ai_refresh_button.setToolTip("Ask the service which models it offers.")
        card = _SettingCard("Model",
                            "Used by every AI feature unless you choose one per feature "
                            "under Advanced. Kept across restarts.",
                            self.ai_refresh_button)
        card.body.addWidget(self.model_combo)
        layout.addWidget(card)

        # Step 4: a model per job (services with a model list only).
        card = _SettingCard("4. Model per job",
                            "Give a job its own model, e.g. a cheaper one for images.")
        self.ai_feature_lock_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.ai_feature_lock_label)
        self.ai_feature_combos = {}
        for task, title, detail in AI_FEATURES:
            line = QHBoxLayout()
            text = QVBoxLayout()
            text.setSpacing(2)
            text.addWidget(_label(title, CREAM, 10))
            text.addWidget(_label(detail, MUTED, 9, wrap=True))
            line.addLayout(text, 1)
            combo = self._combo(240)
            combo.currentIndexChanged.connect(lambda _i, t=task: self._on_ai_feature_model_changed(t))
            self.ai_feature_combos[task] = combo
            line.addWidget(combo)
            card.body.addLayout(line)
        layout.addWidget(card)
        layout.addWidget(self._build_companion_auto_answer_card())  # BU225

        self.answer_modes_card = _AnswerModesCard(self._window, draft=self.draft)  # BU228
        layout.addWidget(self.answer_modes_card)

        # Advanced, folded away.
        self.ai_advanced_button = _centered_button("Show advanced", 150)
        self.ai_advanced_button.setCheckable(True)
        row = QHBoxLayout()
        row.addWidget(self.ai_advanced_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.ai_advanced = QWidget()
        advanced = QVBoxLayout(self.ai_advanced)
        advanced.setContentsMargins(0, 0, 0, 0)
        advanced.setSpacing(10)
        self.ai_temperature_combo = self._combo(200)
        for value, text in AI_TEMPERATURES:
            self.ai_temperature_combo.addItem(text, value)
        saved = self._ai["ai_temperature"]
        index = next((i for i, (v, _t) in enumerate(AI_TEMPERATURES)
                      if v is not None and isinstance(saved, (int, float)) and abs(v - saved) < 1e-6), 0)
        self.ai_temperature_combo.setCurrentIndex(index)
        self.ai_temperature_combo.currentIndexChanged.connect(self._on_ai_temperature_changed)
        advanced.addWidget(_SettingCard(
            "Temperature",
            "How free the assistant and live answers are to improvise. Lower stays "
            "closer to what was said.",
            self.ai_temperature_combo))
        card = _SettingCard("Assistant instructions",
                            "Added to every assistant question, e.g. 'Answer in Spanish' "
                            "or 'Keep answers short'.")
        self.ai_instructions_input = QPlainTextEdit()
        self.ai_instructions_input.setPlaceholderText("Optional")
        self.ai_instructions_input.setFixedHeight(80)
        self.ai_instructions_input.setPlainText(self._ai["assistant_custom_instructions"])
        card.body.addWidget(self.ai_instructions_input)
        advanced.addWidget(card)
        self.ai_advanced.setVisible(False)
        layout.addWidget(self.ai_advanced)

        self.ai_instructions_input.textChanged.connect(self._save_ai_instructions)
        self.ai_advanced_button.toggled.connect(self._on_ai_advanced_toggled)
        self.ai_service_combo.currentIndexChanged.connect(self._on_ai_service_changed)
        self.ai_url_input.textEdited.connect(self._on_ai_url_edited)
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        self.key_test_button.clicked.connect(self._on_key_test)
        self.key_save_button.clicked.connect(self._on_key_save)
        self.key_remove_button.clicked.connect(self._on_key_remove)
        self.ai_refresh_button.clicked.connect(self._on_key_test)
        self._refresh_ai()
        return "Choose the AI service and models. Local services keep everything offline."

    @staticmethod
    def _combo(min_width: int = 280) -> QComboBox:
        combo = QComboBox()
        combo.setMinimumWidth(min_width)
        chevron = asset_path("icon_chevron_down_dark.svg").replace(chr(92), "/")
        combo.setStyleSheet(
            f"QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 8px;"
            " border: none; margin-right: 10px; }")
        return combo

    def _ai_service(self) -> str:
        return self.ai_service_combo.currentData() or config.DEFAULT_AI_PROVIDER

    def _save_ai(self, key: str):
        """Stage one AI preference without changing the active service."""
        self.draft._update_preferences({key: self._ai[key]})

    def _refresh_ai(self):
        """Show the fields, key, URL, models and badge for the chosen service."""
        name = self._ai_service()
        spec = config.AI_PROVIDERS[name]
        self.ai_hint_label.setText(AI_SERVICE_HINTS[name])
        uses_url = ai_uses_url(name)
        self.ai_url_label.setVisible(uses_url)
        self.ai_url_input.setVisible(uses_url)
        self.ai_url_input.setText(self._ai["ai_base_urls"].get(name, ""))
        self.ai_url_input.setPlaceholderText(spec["base_url"])
        uses_key = ai_uses_key(name)
        for widget in (self.key_input, self.key_current_label, self.key_save_button,
                       self.key_remove_button):
            widget.setVisible(uses_key)
        self.key_input.clear()
        self.key_input.setPlaceholderText(
            {"openrouter": "sk-or-...", "openai": "sk-...", "anthropic": "sk-ant-..."}.get(
                name, "API key (optional)"))
        self.key_result_label.setText("")
        self._refresh_key()
        self._fill_ai_models()
        self._refresh_ai_badge()
        if name in LOCAL_AI_SERVICES and name not in self._ai_model_lists and ai_is_offline(name, self._draft_ai_url(name)):
            self._start_ai_test(quiet=True)

    def _draft_ai_url(self, name):
        spec = config.AI_PROVIDERS[name]
        address = self._ai["ai_base_urls"].get(name, "") if ai_uses_url(name) else ""
        return address or os.getenv(spec.get("url_env", ""), "").strip() or spec["base_url"]

    def _refresh_ai_badge(self):
        name = self._ai_service()
        self.ai_offline_badge.setVisible(ai_is_offline(name, self._draft_ai_url(name)))

    def _refresh_key(self):
        secrets, name = self._secrets, self._ai_service()
        if not ai_uses_key(name):
            return
        source = secrets.provider_key_source(name)
        current = secrets.get_provider_key(name)
        if source == "environment":
            self.key_current_label.setText(
                f"In use: {secrets.mask(current)} (from {secrets.provider_env_var(name)} / .env, "
                "which takes priority over a saved key).")
        elif source == "keyring":
            self.key_current_label.setText(f"Saved: {secrets.mask(current)}")
        elif name == "custom":
            self.key_current_label.setText("No key saved (fine for servers that need none).")
        else:
            self.key_current_label.setText("No API key is set.")
        self.key_remove_button.setEnabled(secrets.has_saved_provider_key(name))

    def _fill_ai_models(self):
        """Fill the main and per-feature model lists for the chosen service."""
        name = self._ai_service()
        models = list(self._ai_model_lists.get(name) or [])
        if name == "openrouter":
            current = self.draft._get_preference("selected_model", get_selected_model())
        else:
            current = self._ai["ai_models"].get(name) or ""
        allowed = ai_allows_feature_models(name)
        chosen = (self._ai["ai_task_models"].get(name) or {}) if allowed else {}
        for model in [current, *chosen.values()]:
            if model and model not in models:
                models.append(model)  # keep a saved model visible before the list loads
        self._ai_filling = True
        try:
            self.model_combo.clear()
            if not current:
                self.model_combo.addItem("Choose a model" if models else "Test the connection to load models", "")
            for model in models:
                self.model_combo.addItem(model, model)
            self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(current)))
            for task, combo in self.ai_feature_combos.items():
                combo.clear()
                combo.addItem("Default", "")
                if allowed:
                    for model in models:
                        combo.addItem(model, model)
                combo.setCurrentIndex(max(0, combo.findData(chosen.get(task, ""))))
                combo.setEnabled(allowed)
        finally:
            self._ai_filling = False
        label = config.AI_PROVIDERS[name]["label"]
        self.ai_feature_lock_label.setText(
            "" if allowed else f"{label} uses the main model for every job. "
            "Choose it under Model.")
        self.ai_feature_lock_label.setVisible(not allowed)
        self.answer_modes_card.set_model_choices(
            models if name != "openrouter" else list(ALLOWED_MODELS), allowed)

    def _on_ai_service_changed(self, _index):
        name = self._ai_service()
        self._ai["ai_provider"] = name
        self._save_ai("ai_provider")
        self._refresh_ai()

    def _on_ai_url_edited(self):
        name, url = self._ai_service(), self.ai_url_input.text().strip()
        if not ai_uses_url(name) or url == self._ai["ai_base_urls"].get(name, ""):
            return
        if url:
            self._ai["ai_base_urls"][name] = url
        else:
            self._ai["ai_base_urls"].pop(name, None)
        self._save_ai("ai_base_urls")
        self._ai_model_lists.pop(name, None)
        self._refresh_ai_badge()

    def _on_model_changed(self, _index):
        if self._ai_filling:
            return
        model_id = self.model_combo.currentData()
        if not model_id:
            return
        name = self._ai_service()
        if name == "openrouter":
            self.draft._set_preference("selected_model", model_id)
            return
        self._ai["ai_models"][name] = model_id
        self._save_ai("ai_models")

    def _on_ai_feature_model_changed(self, task: str):
        if self._ai_filling:
            return
        name = self._ai_service()
        if not ai_allows_feature_models(name):
            return
        model_id = self.ai_feature_combos[task].currentData()
        chosen = self._ai["ai_task_models"].setdefault(name, {})
        if model_id:
            chosen[task] = model_id
        else:
            chosen.pop(task, None)
        self._save_ai("ai_task_models")

    def _on_ai_temperature_changed(self, _index):
        self._ai["ai_temperature"] = self.ai_temperature_combo.currentData()
        self._save_ai("ai_temperature")

    def _save_ai_instructions(self):
        text = self.ai_instructions_input.toPlainText().strip()
        if text != self._ai["assistant_custom_instructions"]:
            self._ai["assistant_custom_instructions"] = text
            self._save_ai("assistant_custom_instructions")

    def _on_ai_advanced_toggled(self, shown: bool):
        self.ai_advanced.setVisible(shown)
        self.ai_advanced_button.setText("Hide advanced" if shown else "Show advanced")

    def _start_ai_test(self, quiet: bool = False):
        """Test the connection or load models from a local server in the background."""
        if self._ai_thread is not None:
            return
        self._on_ai_url_edited()  # a typed-but-unconfirmed URL counts
        name = self._ai_service()
        self.key_test_button.setEnabled(False)
        self.ai_refresh_button.setEnabled(False)
        self.key_result_label.setText("Loading models..." if quiet else "Testing...")
        address = self._draft_ai_url(name)
        self._ai_request = (address, quiet)
        thread = AiConnectionThread(name, self.key_input.text().strip(), address)
        thread.result_signal.connect(self._on_ai_tested)
        _settings_threads.add(thread)
        thread.finished.connect(lambda: _settings_threads.discard(thread))
        thread.finished.connect(thread.deleteLater)
        self._ai_thread = thread  # keep alive while running
        thread.start()

    def _on_key_test(self):
        self._start_ai_test(quiet=False)

    def _on_ai_tested(self, name: str, ok: bool, message: str, models: list):
        request, self._ai_request = self._ai_request, None
        self._ai_thread = None
        self.key_test_button.setEnabled(True)
        self.ai_refresh_button.setEnabled(True)
        if name != self._ai_service() or (request and request[0] != self._draft_ai_url(name)):
            self.key_result_label.clear()
            return
        quiet = request is not None and request[1]
        self.key_result_label.setText(("✓ " if ok else "✗ ") + message)
        if not ok or not models:
            return
        self._ai_model_lists[name] = list(models)
        if (name != "openrouter" and not self._ai["ai_models"].get(name)
                and (not quiet or "ai_provider" in self.draft.changes)):
            # Friendly default: the first model, so the service works at once.
            self._ai["ai_models"][name] = models[0]
            self._save_ai("ai_models")
        self._fill_ai_models()

    def _on_key_save(self):
        secrets, name = self._secrets, self._ai_service()
        key = self.key_input.text().strip()
        if not key:
            self.key_result_label.setText("Type the new key in the field above, then Save key.")
            return
        try:
            secrets.set_provider_key(name, key)
        except Exception as e:  # noqa: BLE001
            self.key_result_label.setText(f"✗ Could not save the key: {secrets.redact(e, key)}")
            return
        self.key_input.clear()
        self.key_result_label.setText("Saved.")
        self._window._on_status_update("API key saved")
        self._refresh_key()

    def _on_key_remove(self):
        name = self._ai_service()
        try:
            self._secrets.clear_provider_key(name)
        except Exception as e:  # noqa: BLE001
            self.key_result_label.setText(f"✗ Could not remove the key: {type(e).__name__}")
            return
        self.key_result_label.setText("Removed.")
        self._window._on_status_update("API key removed")
        self._refresh_key()

    def _build_calendar(self, layout) -> str:
        from ..calendar_sync import google_auth

        self._google = google_auth
        self._google_thread = None
        self._google_flow = None  # the SignInFlow while the browser step runs

        self.google_connect_button = _centered_button("Connect", 150)
        self.google_cancel_button = _centered_button("Cancel", 96)
        self.google_cancel_button.hide()
        buttons = QWidget()
        row = QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.google_cancel_button)
        row.addWidget(self.google_connect_button)
        card = _SettingCard(
            "Google account",
            "Lets Chronicle add due dates to your Google Calendar and read "
            "upcoming events. The sign-in is kept in your system's credential store.",
            buttons)
        self.google_status_label = _label("", GOLD, 10, bold=True, wrap=True)
        self.google_error_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.google_status_label)
        card.body.addWidget(self.google_error_label)
        layout.addWidget(card)

        card = _SettingCard("Calendar", "Where new events go.")
        self.google_calendar_label = _label("", CREAM, 10, wrap=True)
        card.body.addWidget(self.google_calendar_label)
        layout.addWidget(card)
        self._build_calendar_reading(layout)
        self._build_calendar_brief(layout)
        self._build_meeting_detection(layout)

        self.google_source_combo = QComboBox()
        self.google_source_combo.setMinimumWidth(280)
        chevron = asset_path("icon_chevron_down_dark.svg").replace("\\", "/")
        self.google_source_combo.setStyleSheet(
            f"QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 8px;"
            " border: none; margin-right: 10px; }")
        self.google_source_combo.addItem("Chronicle (recommended)", google_auth.SOURCE_CHRONICLE)
        self.google_source_combo.addItem("Custom", google_auth.SOURCE_CUSTOM)
        card = _SettingCard(
            "OAuth client",
            "The Google Cloud app Chronicle signs in through. Use Custom to "
            "import a \"Desktop app\" client from your own Google Cloud project.")
        card.body.addWidget(self.google_source_combo)
        self.google_source_hint = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.google_source_hint)
        custom_row = QHBoxLayout()
        custom_row.setSpacing(10)
        self.google_import_button = _centered_button("Import client_secret.json...", 260)
        custom_row.addWidget(self.google_import_button)
        self.google_client_label = _label("", MUTED, 9.5, wrap=True)
        custom_row.addWidget(self.google_client_label, 1)
        card.body.addLayout(custom_row)
        layout.addWidget(card)

        connected, _email, source = self._google_state()
        if connected and source in (google_auth.SOURCE_CHRONICLE, google_auth.SOURCE_CUSTOM):
            self._google_source = source
        elif self._google_client(google_auth.SOURCE_CHRONICLE) is not None:
            self._google_source = google_auth.SOURCE_CHRONICLE
        else:
            self._google_source = google_auth.SOURCE_CUSTOM

        self.google_connect_button.clicked.connect(self._on_google_connect)
        self.google_cancel_button.clicked.connect(self._on_google_cancel)
        self.google_source_combo.currentIndexChanged.connect(self._on_google_source_changed)
        self.google_import_button.clicked.connect(self._on_google_import)
        self._refresh_calendar()
        return "Send due dates to your Google Calendar and name sessions from it."

    def _build_calendar_reading(self, layout):
        """BU200: read upcoming events to name and file new sessions."""
        from ..calendar_sync import events as calendar_events

        self._calendar_events = calendar_events
        settings = calendar_events.read_settings({
            key: self.draft._get_preference(key) for key in (
                calendar_events.PREF_READ, calendar_events.PREF_CALENDARS,
                calendar_events.PREF_AUTOFILL, calendar_events.PREF_RULES)
            if self.draft._get_preference(key) is not None})
        self._calendar_ids = list(settings["calendars"])
        self._calendar_checks = {}

        card = _SettingCard(
            "Prepare sessions from your calendar",
            "When you start a session during an event, Chronicle can name it and "
            "file it from that event. Events are read in the background and kept "
            "on this computer, so this also works offline.")
        self.calendar_read_check = QCheckBox("Read my calendar")
        self.calendar_read_check.setToolTip(
            "Shows the current and next event when you start a session.")
        self.calendar_read_check.setChecked(settings["read"])
        self.calendar_read_check.toggled.connect(
            lambda on: self.draft._set_preference(calendar_events.PREF_READ, bool(on)))
        card.body.addWidget(self.calendar_read_check)
        self.calendar_autofill_check = QCheckBox(
            "Fill in the session name and folder from the current event")
        self.calendar_autofill_check.setChecked(settings["autofill"])
        self.calendar_autofill_check.toggled.connect(
            lambda on: self.draft._set_preference(calendar_events.PREF_AUTOFILL, bool(on)))
        card.body.addWidget(self.calendar_autofill_check)
        self.calendar_access_label = _label("", GOLD, 9.5, wrap=True)
        card.body.addWidget(self.calendar_access_label)

        card.body.addWidget(_label("Calendars to read", CREAM, 10))
        self.calendar_list_button = _centered_button("Load my calendars", 200)
        self.calendar_list_button.setToolTip("Lists your Google calendars so you can pick which to read.")
        self.calendar_list_button.clicked.connect(self._on_load_calendars)
        card.body.addWidget(self.calendar_list_button)
        self.calendar_list_box = QVBoxLayout()
        self.calendar_list_box.setSpacing(6)
        card.body.addLayout(self.calendar_list_box)
        self.calendar_list_label = _label(
            "Reading: " + ", ".join("Primary calendar" if c == "primary" else c
                                    for c in self._calendar_ids), MUTED, 9.5, wrap=True)
        card.body.addWidget(self.calendar_list_label)

        card.body.addWidget(_label(
            "Folder rules: one per line, like  Calculus -> Calculus II. An event "
            "whose title contains the text goes to that folder.", CREAM, 10, wrap=True))
        self.calendar_rules_input = QPlainTextEdit(calendar_events.format_rules(settings["rules"]))
        self.calendar_rules_input.setAccessibleName("Folder rules")
        self.calendar_rules_input.setPlaceholderText("Calculus -> Calculus II\nDesign review -> Work")
        self.calendar_rules_input.setFixedHeight(84)
        self.calendar_rules_input.textChanged.connect(
            lambda: self.draft._set_preference(
                calendar_events.PREF_RULES,
                calendar_events.parse_rules(self.calendar_rules_input.toPlainText())))
        card.body.addWidget(self.calendar_rules_input)
        layout.addWidget(card)

    def _build_calendar_brief(self, layout):
        """BU201: pre-meeting briefs from past related sessions."""
        from ..assistant import brief

        settings = brief.read_settings({
            key: self.draft._get_preference(key)
            for key in (brief.PREF_ENABLED, brief.PREF_LEAD, brief.PREF_SESSIONS)
            if self.draft._get_preference(key) is not None})
        card = _SettingCard(
            "Pre-meeting briefs",
            "Before an event, shows what happened last time with the same people, "
            "in the same folder or with a similar title: open action items and "
            "unanswered questions. Read from this computer only.")
        self.brief_enabled_check = QCheckBox("Show a brief before meetings and classes")
        self.brief_enabled_check.setToolTip(
            "Shown in the New Session pop-up and in the reminder before the event.")
        self.brief_enabled_check.setChecked(settings["enabled"])
        self.brief_enabled_check.toggled.connect(
            lambda on: self.draft._set_preference(brief.PREF_ENABLED, bool(on)))
        card.body.addWidget(self.brief_enabled_check)
        card.body.addWidget(_label(
            "Remind me this many minutes before an event, with its brief.", CREAM, 10, wrap=True))
        self.brief_lead_spin = QSpinBox()
        self.brief_lead_spin.setAccessibleName("Brief reminder minutes")
        self.brief_lead_spin.setRange(*brief.LEAD_RANGE)
        self.brief_lead_spin.setSuffix(" min before")
        self.brief_lead_spin.setValue(settings["lead_minutes"])
        self.brief_lead_spin.valueChanged.connect(
            lambda v: self.draft._set_preference(brief.PREF_LEAD, int(v)))
        card.body.addWidget(self.brief_lead_spin)
        card.body.addWidget(_label(
            "How many past sessions the brief looks at.", CREAM, 10, wrap=True))
        self.brief_sessions_spin = QSpinBox()
        self.brief_sessions_spin.setAccessibleName("Past sessions in a brief")
        self.brief_sessions_spin.setRange(*brief.SESSIONS_RANGE)
        self.brief_sessions_spin.setSuffix(" sessions")
        self.brief_sessions_spin.setValue(settings["sessions"])
        self.brief_sessions_spin.valueChanged.connect(
            lambda v: self.draft._set_preference(brief.PREF_SESSIONS, int(v)))
        card.body.addWidget(self.brief_sessions_spin)
        layout.addWidget(card)

    def _build_meeting_detection(self, layout):
        """BU202: offer to record when a call app starts using the microphone."""
        from . import meeting_detector as md

        card = _SettingCard(
            "Meeting detection",
            "When Zoom, Teams, a browser call (Meet) or a similar app starts using the "
            "microphone, Chronicle offers to record. Checked on this computer only.")
        rows = (
            (md.PREF_ENABLED, True, "Offer to record when a call starts",
             "Shows “Meeting detected — Start recording?”. Windows for now."),
            (md.PREF_AUTO_START, False, "Start recording without asking",
             "Records as soon as a call starts. Off by default."),
            (md.PREF_AUTO_STOP, False, "Stop recording when the call ends",
             "Otherwise Chronicle asks before stopping."),
        )
        self.meeting_checks = {}
        for key, default, text, tip in rows:
            check = QCheckBox(text)
            check.setToolTip(tip)
            check.setChecked(bool(self.draft._get_preference(key, default)))
            check.toggled.connect(lambda on, key=key: self.draft._set_preference(key, bool(on)))
            card.body.addWidget(check)
            card.body.addWidget(_label(tip, CREAM, 10, wrap=True))
            self.meeting_checks[key] = check
        ignored = list(self.draft._get_preference(md.PREF_IGNORED, []) or [])
        self.meeting_ignored_label = _label("", CREAM, 10, wrap=True)
        self.meeting_reset_button = QPushButton("Ask for every app again")
        self.meeting_reset_button.setToolTip("Clears the apps you chose “Never for this app” for.")

        def show_ignored(apps):
            names = ", ".join(md.APP_NAMES.get(a, a) for a in apps)
            self.meeting_ignored_label.setText(
                f"Never asked for: {names}." if names else "Chronicle asks for every call app.")
            self.meeting_reset_button.setVisible(bool(apps))

        def reset():
            self.draft._set_preference(md.PREF_IGNORED, [])
            show_ignored([])

        self.meeting_reset_button.clicked.connect(reset)
        show_ignored(ignored)
        card.body.addWidget(self.meeting_ignored_label)
        card.body.addWidget(self.meeting_reset_button)
        layout.addWidget(card)

    def _refresh_calendar_reading(self, connected: bool):
        if not hasattr(self, "calendar_access_label"):
            return
        try:
            can_read = connected and self._google.can_read_events()
        except Exception:  # noqa: BLE001
            can_read = False
        if not connected:
            text = "Connect a Google account above to read your events."
        elif not can_read:
            text = ("Chronicle needs permission to read your calendar. Disconnect, "
                    "then Connect again and allow calendar access.")
        else:
            text = ""
        self.calendar_access_label.setText(text)
        self.calendar_access_label.setVisible(bool(text))
        self.calendar_list_button.setEnabled(can_read and self._google_thread is None)

    def _on_load_calendars(self):
        if self._google_thread is not None:
            return
        import json as _json

        def call():
            return _json.dumps([[c.id, c.name, c.primary]
                                for c in self._calendar_events.list_calendars()])
        self.calendar_list_label.setText("Loading your calendars...")
        self._start_google_call(call, self._on_calendars_loaded)

    def _on_calendars_loaded(self, ok: bool, text: str):
        import json as _json

        self._google_thread = None
        if not ok:
            self.calendar_list_label.setText(text)
            self._refresh_calendar()
            return
        while self.calendar_list_box.count():
            widget = self.calendar_list_box.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        self._calendar_checks = {}
        for cal_id, name, primary in _json.loads(text or "[]"):
            check = QCheckBox(name + (" (primary)" if primary else ""))
            check.setObjectName("CalendarChoice")
            check.setCursor(Qt.PointingHandCursor)
            check.setStyleSheet(_calendar_choice_qss())
            check.setMinimumHeight(40)
            key = "primary" if primary else cal_id
            check.setChecked(key in self._calendar_ids or cal_id in self._calendar_ids)
            check.toggled.connect(self._save_calendar_ids)
            self._calendar_checks[key] = check
            self.calendar_list_box.addWidget(check)
        self.calendar_list_label.setText(
            "Tick the calendars Chronicle reads. Changes apply within a few minutes.")
        # The page was laid out before these rows existed: grow it up to its scroll area.
        widget = self.calendar_list_button.parentWidget()
        while widget is not None and not isinstance(widget, QScrollArea):
            if widget.layout() is not None:
                widget.layout().activate()
            widget.adjustSize()
            widget = widget.parentWidget()
        self._refresh_calendar()

    def _save_calendar_ids(self, *_args):
        chosen = [key for key, check in self._calendar_checks.items() if check.isChecked()]
        self._calendar_ids = chosen or ["primary"]
        self.draft._set_preference(self._calendar_events.PREF_CALENDARS, self._calendar_ids)

    def _google_state(self):
        try:
            return self._google.connection_state()
        except Exception:  # noqa: BLE001 - unreadable prefs/keyring reads as "not connected"
            return False, None, None

    def _google_client(self, source):
        """The OAuth client for ``source``, or None (an invalid file counts as none)."""
        try:
            return self._google.load_client(source)
        except self._google.GoogleAuthError:
            return None

    def _refresh_calendar(self):
        google = self._google
        connected, email, _source = self._google_state()
        busy = self._google_thread is not None
        waiting = self._google_flow is not None

        if connected:
            self.google_status_label.setText(f"Connected as {email or 'your Google account'}")
            self.google_calendar_label.setText(f"Primary calendar ({email or 'Google account'})")
        else:
            self.google_status_label.setText("Not connected")
            self.google_calendar_label.setText("Connect a Google account first.")

        chronicle_client = self._google_client(google.SOURCE_CHRONICLE)
        custom_client = self._google_client(google.SOURCE_CUSTOM)
        combo = self.google_source_combo
        combo.blockSignals(True)
        combo.model().item(0).setEnabled(chronicle_client is not None)
        combo.setCurrentIndex(combo.findData(self._google_source))
        combo.blockSignals(False)
        combo.setEnabled(not connected and not busy)
        if connected:
            hint = "Disconnect first to change the client."
        elif chronicle_client is None:
            hint = "Chronicle client: Not available in this build."
        else:
            hint = ""
        self.google_source_hint.setText(hint)
        self.google_source_hint.setVisible(bool(hint))

        custom = self._google_source == google.SOURCE_CUSTOM
        self.google_import_button.setVisible(custom)
        self.google_client_label.setVisible(custom)
        self.google_import_button.setEnabled(not connected and not busy)
        if custom_client is not None:
            client_id = custom_client.client_id
            shown = client_id if len(client_id) <= 28 else client_id[:25] + "..."
            self.google_client_label.setText(f"Client ID: {shown}")
        else:
            self.google_client_label.setText("No client imported.")

        if waiting:
            self.google_connect_button.setText("Waiting for browser...")
            self.google_connect_button.setEnabled(False)
        elif busy:
            self.google_connect_button.setText("Disconnecting...")
            self.google_connect_button.setEnabled(False)
        else:
            self.google_connect_button.setText("Disconnect" if connected else "Connect")
            selected = custom_client if custom else chronicle_client
            self.google_connect_button.setEnabled(connected or selected is not None)
        self.google_cancel_button.setVisible(waiting)
        self._refresh_calendar_reading(connected)

    def _on_google_source_changed(self, _index):
        source = self.google_source_combo.currentData()
        if source:
            self._google_source = source
            self.google_error_label.setText("")
            self._refresh_calendar()

    def _on_google_import(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import client_secret.json", "", "JSON files (*.json);;All files (*)")
        if not path:
            return
        try:
            self._google.import_custom_client(path)
        except self._google.GoogleAuthError as e:
            self.google_error_label.setText(str(e))
            return
        except OSError as e:
            self.google_error_label.setText(f"Could not import the client file: {type(e).__name__}.")
            return
        self.google_error_label.setText("Client imported.")
        self._refresh_calendar()

    def _on_google_connect(self):
        if self._google_thread is not None:
            return
        if self._google_state()[0]:
            self._confirm_google_disconnect()
            return
        try:
            client = self._google.load_client(self._google_source)
        except self._google.GoogleAuthError as e:
            self.google_error_label.setText(str(e))
            return
        if client is None:
            self.google_error_label.setText("Choose an OAuth client first.")
            return
        self.google_error_label.setText("")
        self._google_flow = self._google.SignInFlow(client)
        self._start_google_call(self._google_flow.run, self._on_google_signed_in)

    def _confirm_google_disconnect(self):
        reply = QMessageBox.question(
            self, "Disconnect Google account",
            "Chronicle will no longer be able to add or read events. Events already "
            "created stay in your calendar.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        self.google_error_label.setText("")
        self._start_google_call(self._google.disconnect, self._on_google_disconnected)

    def _start_google_call(self, call, on_result):
        thread = GoogleCallThread(call)
        thread.result_signal.connect(on_result)
        _settings_threads.add(thread)
        thread.finished.connect(lambda: _settings_threads.discard(thread))
        thread.finished.connect(thread.deleteLater)
        self._google_thread = thread  # keep alive while running
        self._refresh_calendar()
        thread.start()

    def _on_google_cancel(self):
        if self._google_flow is not None:
            self._google_flow.cancel()

    def _on_google_signed_in(self, ok: bool, text: str):
        self._google_thread = None
        self._google_flow = None
        self.google_error_label.setText("" if ok else text)
        if ok:
            self._window._on_status_update("Google account connected")
        self._refresh_calendar()

    def _on_google_disconnected(self, ok: bool, text: str):
        self._google_thread = None
        self.google_error_label.setText("" if ok else text)
        if ok:
            self._calendar_events.shared_cache().clear()  # BU200: forget read events
            self._window._on_status_update("Google account disconnected")
        self._refresh_calendar()

    def _build_summary(self, layout) -> str:
        """Settings → Summary (BU233): templates, defaults and auto-summary."""
        from .templates_dialog import TemplatesPage

        manager = getattr(self._window, "session_manager", None)
        if getattr(manager, "db", None) is None:
            self.summary_toggle = self._action_toggle(self._window.auto_summary_action, "auto_summary_after_stop")
            layout.addWidget(_SettingCard("Summarize after a session ends",
                                          "Make a summary as soon as transcription finishes.",
                                          self.summary_toggle))
            return "Open your local session library to manage summary templates."
        page = TemplatesPage(self._window, draft=self.draft)
        self.summary_toggle = page.auto_summary
        layout.addWidget(page)
        return ("What summaries contain (templates made of sections) and when they are made. "
                "A folder's own template comes before the default.")

    def _build_integrations(self, layout) -> str:
        from ..mcp_server.server import ALL_TOOLS, PREF_ENABLED, PREF_TOOLS, PREF_TRANSCRIPTS
        from ..mcp_server.setup_snippets import setup_snippets

        prefs = self.draft._read_preferences()
        enabled = prefs.get(PREF_ENABLED) is True
        saved_tools = prefs.get(PREF_TOOLS)
        if not isinstance(saved_tools, list):
            saved_tools = ALL_TOOLS
        categories = prefs.get("mcp_data_access", {})
        if not isinstance(categories, dict):
            categories = {}
        selected_tools = prefs.get("mcp_selected_tools", saved_tools)
        if not isinstance(selected_tools, (list, tuple)):
            selected_tools = saved_tools

        card = _SettingCard("AI coding tools", "Give connected tools read-only access to your local sessions.")
        toggle = PixelToggle(enabled)
        toggle.setAccessibleName("Enable AI coding tools")
        card.body.addWidget(_SettingCard(
            "Enable AI coding tools", "Allow configured clients to connect to Chronicle.", toggle))

        permissions = (
            ("summaries", "Summaries", "Read session summaries and generated action items.",
             any(tool in saved_tools for tool in ("get_summary", "ask_session", "search_sessions", "get_action_items"))),
            ("transcripts", "Transcripts", "Read spoken text from sessions.",
             prefs.get(PREF_TRANSCRIPTS, not enabled) is True),
            ("screenshots", "Screenshot descriptions", "Read screenshot descriptions and metadata.",
             any(tool in saved_tools for tool in ("list_screenshots", "ask_session"))),
        )
        checks = {}
        card.body.addWidget(_label("What agents may read", CREAM, 10, bold=True))
        for key, label, hint, default in permissions:
            check = QCheckBox(label)
            check.setChecked(categories.get(key, default) is True)
            check.setToolTip(hint)
            checks[key] = check
            card.body.addWidget(check)
        documents = QCheckBox("Documents (unavailable)")
        documents.setEnabled(False)
        documents.setToolTip("The Chronicle integration cannot read attached documents.")
        card.body.addWidget(documents)

        # Some tools return multiple data types. Search also matches transcript
        # text and session Q&A uses it to select related screenshots.
        requirements = {
            "get_summary": ("summaries",),
            "get_action_items": ("summaries",),
            "search_sessions": ("summaries", "transcripts"),
            "get_transcript": ("transcripts",),
            "list_screenshots": ("screenshots",),
            "ask_session": ("summaries", "transcripts", "screenshots"),
            "list_sessions": (),
        }
        card.body.addWidget(_label("Tools exposed", CREAM, 10, bold=True))
        card.body.addWidget(_label("A tool is available when all its required data is allowed.", MUTED, 9))
        tool_checks = {}
        for name in ALL_TOOLS:
            check = QCheckBox(name)
            check.setChecked(name in selected_tools)
            tool_checks[name] = check
            card.body.addWidget(check)

        notice = _label("", MUTED, 9, wrap=True)
        snippets = setup_snippets()

        def copy_setup(key):
            QApplication.clipboard().setText(snippets[key])
            notice.setText("Copied. Paste the JSON into your client's MCP configuration."
                           if key == "JSON" else
                           "Copied. Run the command in PowerShell on Windows or your terminal on macOS/Linux, then restart your client.")

        buttons = []
        for key, label in (("Claude Code", "Copy setup for Claude Code"),
                           ("Codex", "Copy setup for Codex"),
                           ("JSON", "Copy JSON for other tools")):
            button = _centered_button(label, 240)
            button.clicked.connect(lambda _checked=False, target=key: copy_setup(target))
            card.body.addWidget(button)
            buttons.append(button)
        card.body.addWidget(notice)

        def refresh():
            for name, check in tool_checks.items():
                required = requirements[name]
                check.setEnabled(all(checks[key].isChecked() for key in required))
                titles = [checks[key].text() for key in required]
                check.setToolTip("Requires " + ", ".join(titles) if titles else "Lists session names and dates.")
            for button in buttons:
                button.setEnabled(toggle.isChecked())

        def save():
            refresh()
            access = {key: check.isChecked() for key, check in checks.items()}
            self.draft._update_preferences({
                PREF_ENABLED: toggle.isChecked(),
                PREF_TRANSCRIPTS: access["transcripts"],
                PREF_TOOLS: [name for name, check in tool_checks.items() if check.isEnabled() and check.isChecked()],
                "mcp_data_access": access,
                "mcp_selected_tools": [name for name, check in tool_checks.items() if check.isChecked()],
            })
            notice.setText("Restart any connected clients to apply these changes.")

        for check in (*checks.values(), *tool_checks.values()):
            check.toggled.connect(save)
        toggle.toggled.connect(save)
        refresh()
        layout.addWidget(card)
        return "Choose what clients can read. Restart them after changing access."

    def _build_privacy(self, layout) -> str:
        """BU197: remembered voices. Off by default; everything stays on this computer."""
        from ..diarization import voiceprints

        w = self._window
        self._voice_store = voiceprints.VoiceStore()
        toggle = PixelToggle(self.draft._get_preference(voiceprints.ENABLED_PREF, False))
        toggle.toggled.connect(lambda on: self.draft._set_preference(voiceprints.ENABLED_PREF, on))
        layout.addWidget(_SettingCard(
            "Remember voices",
            "Recognise people you have named before and suggest their name in new sessions "
            "(you confirm each one). Voice data stays on this computer and is never uploaded. "
            "Turning this off keeps what is stored until you forget it below.",
            toggle))

        self.voice_strictness_combo = self._combo(180)
        self.voice_strictness_combo.addItem("Normal", "normal")
        self.voice_strictness_combo.addItem("Strict", "strict")
        saved = self.draft._get_preference(voiceprints.STRICTNESS_PREF, voiceprints.DEFAULT_STRICTNESS)
        self.voice_strictness_combo.setCurrentIndex(max(0, self.voice_strictness_combo.findData(saved)))
        self.voice_strictness_combo.currentIndexChanged.connect(
            lambda _i: self.draft._set_preference(voiceprints.STRICTNESS_PREF,
                                         self.voice_strictness_combo.currentData()))
        layout.addWidget(_SettingCard(
            "Match strictness",
            "Normal suggests names more often. Strict suggests only when the voice is a very "
            "close match, so you see fewer wrong suggestions.",
            self.voice_strictness_combo))

        self.voices_card = _SettingCard(
            "Remembered voices",
            "People Chronicle can recognise. Forget a person to remove their voice data.")
        self.forget_all_voices_button = _centered_button("Forget all voices", 160)
        self.forget_all_voices_button.clicked.connect(self._forget_all_voices)
        self.voices_card.body.addWidget(self.forget_all_voices_button)
        self.voices_rows = QVBoxLayout()
        self.voices_rows.setSpacing(6)
        self.voices_card.body.addLayout(self.voices_rows)
        layout.addWidget(self.voices_card)
        self._refresh_voices()
        return "Control the voice data Chronicle keeps about the people you name."

    def _refresh_voices(self) -> None:
        while self.voices_rows.count():
            item = self.voices_rows.takeAt(0)
            if item.layout():
                while item.layout().count():
                    child = item.layout().takeAt(0).widget()
                    if child:
                        child.deleteLater()
            elif item.widget():
                item.widget().deleteLater()
        people = self._voice_store.people()
        self.forget_all_voices_button.setEnabled(bool(people))
        if not people:
            self.voices_rows.addWidget(_label("No voices are remembered yet. Name a speaker "
                                              "while this is on and it will appear here.", MUTED, 9.5, wrap=True))
        for name, count in people:
            row = QHBoxLayout()
            row.addWidget(_label(name, CREAM, 10.5), 1)
            row.addWidget(_label(f"{count} session{'s' if count != 1 else ''}", MUTED, 9.5))
            button = _centered_button("Forget", 90)
            button.setAccessibleName(f"Forget the voice of {name}")
            button.clicked.connect(lambda _=False, n=name: self._forget_voice(n))
            row.addWidget(button)
            self.voices_rows.addLayout(row)

    def _forget_voice(self, name: str) -> None:
        answer = QMessageBox.question(
            self, "Forget voice", f"Forget the voice of {name}? Chronicle will stop suggesting "
            "this name. Names already saved in your sessions stay. This cannot be undone.")
        if answer == QMessageBox.Yes:
            self._voice_store.forget(name)
            self._refresh_voices()

    def _forget_all_voices(self) -> None:
        answer = QMessageBox.question(
            self, "Forget all voices", "Forget every remembered voice? Chronicle will stop "
            "suggesting names. Names already saved in your sessions stay. This cannot be undone.")
        if answer == QMessageBox.Yes:
            self._voice_store.forget_all()
            self._refresh_voices()

    def _build_maintenance(self, layout) -> str:
        action = self._window._reindex_action
        self.reindex_button = _centered_button("Reindex...", 140)
        self.reindex_button.setEnabled(action.isEnabled())
        self.reindex_button.clicked.connect(self._window._on_reindex_all_clicked)
        action.changed.connect(self._sync_reindex)
        layout.addWidget(_SettingCard(
            "Reindex all (RAG)",
            "Rebuild chunks, embeddings and session profiles for every session. "
            "Runs in the background; use it if search results look stale.",
            self.reindex_button))
        self.log_folder_button = _centered_button("Open...", 140)
        self.log_folder_button.clicked.connect(self._window._open_log_folder_action.trigger)
        layout.addWidget(_SettingCard(
            "Log folder",
            "Chronicle writes chronicle.log here. Attach it when reporting a problem.",
            self.log_folder_button))
        return "Recovery tools."

    def _sync_reindex(self):
        self.reindex_button.setEnabled(self._window._reindex_action.isEnabled())

    def _build_about(self, layout) -> str:
        card = _SettingCard(f"CHRONICLE {APP_VERSION}")
        card.body.addWidget(_label(
            "Meeting capture and transcription tool. Captures audio and "
            "screenshots, transcribes locally and writes summaries.",
            CREAM, 10.5, wrap=True))
        layout.addWidget(card)
        return "What this is."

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


class _AnswerModesCard(_SettingCard):
    """BU228: Settings > AI > Answer modes. Add, edit, duplicate, delete,
    drag to reorder, pick the auto-answer mode and try a mode out."""

    def __init__(self, window, *, draft=None):
        self._draft = draft if draft is not None else window
        super().__init__("Answer modes",
                         "The assistants in the answer box's list, in the main window and the "
                         "companion. Edit their instructions, add your own, delete or drag to reorder.")
        from PySide6.QtWidgets import QListWidget

        from ..assistant import answer_modes as am
        self._am = am
        self._window = window
        self._try_thread = None
        prefs = self._draft._read_preferences()
        self.modes = am.load_modes(prefs)
        self.default_id = am.default_mode_id(prefs)
        self.auto_id = am.auto_mode_id(prefs)

        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setFixedHeight(130)
        self.list.setToolTip("Drag a mode to change its place in the answer box's list.")
        self.list.model().rowsMoved.connect(self._on_reordered)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.body.addWidget(self.list)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.add_button = _centered_button("Add", 70)
        self.duplicate_button = _centered_button("Duplicate", 110)
        self.delete_button = _centered_button("Delete", 90)
        self.reset_button = _centered_button("Reset", 80)
        self.reset_button.setToolTip("Put a built-in assistant back to how it shipped.")
        self.auto_button = _centered_button("Use for auto-answers", 175)
        self.auto_button.setToolTip("Questions heard in the meeting are answered with this mode.")
        for button, slot in ((self.add_button, self.add_mode), (self.duplicate_button, self.duplicate_mode),
                             (self.delete_button, self.delete_mode), (self.reset_button, self.reset_mode)):
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.body.addLayout(buttons)
        self.auto_button.clicked.connect(self.use_for_auto)
        self.body.addWidget(self.auto_button, alignment=Qt.AlignLeft)

        self.body.addWidget(_label("Name - shown in the answer box's list, keep it short", MUTED, 9.5))
        self.name_input = QLineEdit()
        self.name_input.setMaxLength(am.MAX_NAME)
        self.body.addWidget(self.name_input)
        self.body.addWidget(_label("Instructions - how to answer, in your own words", MUTED, 9.5))
        self.instructions_input = QPlainTextEdit()
        self.instructions_input.setFixedHeight(140)
        self.body.addWidget(self.instructions_input)
        self.body.addWidget(_label("Sources - what the answer may use", MUTED, 9.5))
        self.source_boxes = {}
        for key in am.SOURCES:
            box = QCheckBox(am.SOURCE_LABELS[key].replace("&", "&&"))
            self.source_boxes[key] = box
            self.body.addWidget(box)
        self.body.addWidget(_label("Model - for this mode only; another choice overrides the "
                                   "default model for its answers", MUTED, 9.5, wrap=True))
        row = QHBoxLayout()
        self.model_combo = SettingsDialog._combo(240)
        self.model_combo.setToolTip("Leave on the default model unless this mode needs another.")
        self.model_combo.addItem("Default model", None)
        row.addWidget(self.model_combo)
        row.addStretch(1)
        self.body.addLayout(row)
        self.save_button = _centered_button("Save mode" if draft is None else "Apply to draft", 140)
        self.save_button.clicked.connect(self.save_current)
        self.status_label = _label("", GOLD, 10, wrap=True)
        row = QHBoxLayout()
        row.addWidget(self.save_button)
        row.addWidget(self.status_label, 1)
        self.body.addLayout(row)

        self.body.addWidget(_label("Try it - asks about your last session", MUTED, 9.5))
        row = QHBoxLayout()
        self.try_input = QLineEdit()
        self.try_input.setPlaceholderText("e.g. What were the main points?")
        self.try_button = _centered_button("Try it", 90)
        self.try_button.clicked.connect(self.try_mode)
        row.addWidget(self.try_input, 1)
        row.addWidget(self.try_button)
        self.body.addLayout(row)
        self.try_result = _label("", CREAM, 10, wrap=True)
        self.try_result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.body.addWidget(self.try_result)
        self._fill_list(0)

    # -- list ---------------------------------------------------------------

    def _fill_list(self, row: int) -> None:
        from PySide6.QtWidgets import QListWidgetItem
        with QSignalBlocker(self.list):
            self.list.clear()
            for mode in self.modes:
                text = mode.name + ("   (auto-answers)" if mode.id == self.auto_id else "")
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, mode.id)
                item.setToolTip(mode.tooltip)
                self.list.addItem(item)
            self.list.setCurrentRow(max(0, min(row, len(self.modes) - 1)))
        self._show_current()

    def set_model_choices(self, models, allowed: bool) -> None:
        """The AI page's service decides the list. A single-vendor key (OpenAI,
        Anthropic) keeps every mode on the AI page's model."""
        self.model_combo.setEnabled(allowed)
        self.model_combo.setToolTip(
            "Leave on the default model unless this mode needs another." if allowed
            else "This AI service uses the default model for every answer.")
        with QSignalBlocker(self.model_combo):
            self.model_combo.clear()
            self.model_combo.addItem("Default model", None)
            if allowed:
                for model in models:
                    model_id = model.get("id") if isinstance(model, dict) else model
                    self.model_combo.addItem(str(model_id), model_id)
            mode = self.current()
            saved = mode.model if mode is not None and allowed else None
            index = self.model_combo.findData(saved) if saved else 0
            if index < 0:
                self.model_combo.addItem(saved, saved)
                index = self.model_combo.count() - 1
            self.model_combo.setCurrentIndex(index)

    def current(self):
        row = self.list.currentRow()
        return self.modes[row] if 0 <= row < len(self.modes) else None

    def _on_current_changed(self, item, previous):
        if self._draft is not self._window and previous is not None and item is not None:
            previous_id = previous.data(Qt.UserRole)
            row = next((i for i, mode in enumerate(self.modes) if mode.id == previous_id), None)
            if row is not None and self._fields_changed(self.modes[row]):
                if not self._save_fields(row):
                    with QSignalBlocker(self.list):
                        self.list.setCurrentItem(previous)
                    return
                mode = self.modes[row]
                previous.setText(mode.name + ("   (auto-answers)" if mode.id == self.auto_id else ""))
                previous.setToolTip(mode.tooltip)
        self._show_current()

    def _show_current(self, _row=None) -> None:
        mode = self.current()
        if mode is None:
            return
        self.name_input.setText(mode.name)
        self.instructions_input.setPlainText(mode.instructions)
        for key, box in self.source_boxes.items():
            box.setChecked(key in mode.sources)
        index = self.model_combo.findData(mode.model) if mode.model else 0
        if index < 0 and self.model_combo.isEnabled():
            self.model_combo.addItem(mode.model, mode.model)
            index = self.model_combo.count() - 1
        self.model_combo.setCurrentIndex(max(0, index))
        self.reset_button.setEnabled(self._am.builtin(mode.id) is not None)
        self.delete_button.setEnabled(self._am.can_delete(self.modes))

    def _on_reordered(self, *_args) -> None:
        order = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        by_id = {m.id: m for m in self.modes}
        self.modes = [by_id[i] for i in order if i in by_id]
        self._persist("Order saved.")

    def move(self, row: int, to: int) -> None:
        """Move a mode (what drag-and-drop does)."""
        self.modes.insert(to, self.modes.pop(row))
        self._persist("Order saved.")
        self._fill_list(to)

    # -- actions ------------------------------------------------------------

    def _persist(self, message: str) -> bool:
        try:
            values = self._am.save_values(self.modes, self.default_id, self.auto_id)
        except ValueError as e:
            self.status_label.setText(str(e))
            return False
        self.default_id, self.auto_id = values[self._am.DEFAULT_PREF], values[self._am.AUTO_PREF]
        self._draft._update_preferences(values)
        reload = getattr(self._window, "_reload_answer_mode_chips", None)
        if reload is not None and self._draft is self._window:
            reload()
        self.status_label.setText(message)
        return True

    def add_mode(self) -> None:
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        mode = self._am.AnswerMode(self._am.new_id("New mode", {m.id for m in self.modes}),
                                   "New mode", "Answer the question clearly.")
        self.modes.append(mode)
        self._persist("Added. Enter a name and instructions.")
        self._fill_list(len(self.modes) - 1)

    def duplicate_mode(self) -> None:
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        source = self.current()
        if source is None:
            return
        copy = self._am.AnswerMode(**dict(source.to_dict(), builtin=False))
        copy.name = (source.name + " copy")[: self._am.MAX_NAME]
        copy.id = self._am.new_id(copy.name, {m.id for m in self.modes})
        row = self.list.currentRow() + 1
        self.modes.insert(row, copy)
        self._persist("Duplicated.")
        self._fill_list(row)

    def delete_mode(self) -> None:
        mode = self.current()
        if mode is None:
            return
        if not self._am.can_delete(self.modes):
            self.status_label.setText("Keep at least one answer mode.")
            return
        row = self.list.currentRow()
        self.modes.pop(row)
        self._persist(f'Deleted "{mode.name}".')
        self._fill_list(row)

    def reset_mode(self) -> None:
        mode = self.current()
        preset = self._am.builtin(mode.id) if mode else None
        if preset is None:
            return
        row = self.list.currentRow()
        self.modes[row] = preset
        self._persist("Back to default.")
        self._fill_list(row)

    def use_for_auto(self) -> None:
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        mode = self.current()
        if mode is None:
            return
        self.auto_id = mode.id
        row = self.list.currentRow()
        self._persist(f'Auto-answers now use "{mode.name}".')
        self._fill_list(row)

    def has_unsaved_fields(self):
        mode = self.current()
        return mode is not None and self._fields_changed(mode)

    def _fields_changed(self, mode):
        return (
            self.name_input.text().strip() != mode.name
            or self.instructions_input.toPlainText().strip() != mode.instructions
            or [key for key, box in self.source_boxes.items() if box.isChecked()] !=
            [key for key in self.source_boxes if key in mode.sources]
            or (self.model_combo.isEnabled() and self.model_combo.currentData() != mode.model)
        )

    def save_current(self) -> bool:
        row = self.list.currentRow()
        if self.current() is None or not self._save_fields(row):
            return False
        self._fill_list(row)
        return True

    def _save_fields(self, row) -> bool:
        mode = self.modes[row]
        name = self.name_input.text().strip()
        if not name:
            self.status_label.setText("Give the mode a name; it is shown in the answer box's list.")
            return False
        sources = [k for k in self._am.SOURCES if self.source_boxes[k].isChecked()]
        if not sources:
            self.status_label.setText("Pick at least one source.")
            return False
        model = self.model_combo.currentData() if self.model_combo.isEnabled() else mode.model
        self.modes[row] = replace(mode, name=name, sources=sources, model=model,
                                  instructions=self.instructions_input.toPlainText().strip())
        if not self._persist("Saved." if self._draft is self._window else "Ready to save with Settings."):
            self.modes[row] = mode
            return False
        return True

    def try_mode(self) -> None:
        """Ask a sample question about the last session, in the background."""
        question = self.try_input.text().strip()
        if (self._draft is not self._window and self._draft.changes.keys() &
                {"ai_provider", "ai_base_urls", "ai_models", "ai_task_models", "selected_model"}):
            self.try_result.setText("Save Settings before trying a mode with the new AI connection.")
            return
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        mode = self.current()
        service = getattr(self._window, "assistant_service", None)
        if not question or mode is None:
            self.try_result.setText("Type a question to try this mode.")
            return
        if service is None:
            self.try_result.setText("The assistant isn't ready. Check the AI service above first.")
            return
        session_id = None
        try:
            sessions = self._window.session_manager.db.list_sessions()
            session_id = sessions[0]["id"] if sessions else None
        except Exception:  # noqa: BLE001 - general knowledge still works
            logger.debug("No session for Try it", exc_info=True)
        from .window import AssistantQueryThread
        kwargs = self._am.build_instructions(mode)
        thread = AssistantQueryThread(
            assistant_service=service, question=question,
            agent_id=config.ASSISTANT_AGENTS.get("default"), explicit_scope="current_session",
            active_session_id=session_id, selected_session_id=session_id, conversation_id=None,
            persist=False, task="assistant", **kwargs)
        thread.finished_signal.connect(lambda r: self.try_result.setText(
            getattr(r, "answer", None) or getattr(r, "error", None) or "No answer."))
        thread.error_signal.connect(lambda _m: self.try_result.setText(
            "The answer could not be made. Check your AI connection on this page."))
        self.try_result.setText("Thinking...")
        self._try_thread = thread
        thread.start()
