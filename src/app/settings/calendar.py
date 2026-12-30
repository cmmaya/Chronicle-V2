"""Settings > Calendar page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)
from .. import theme
from ..pixel_theme import asset_path
from .common import (
    MUTED, GOLD, CREAM, _settings_threads, _label, _centered_button, _SettingCard,
)


def _calendar_choice_qss() -> str:
    """BU200: calendar choices look like rows you can tick: an outlined row
    with a visible box, filled with the accent colour when chosen."""
    from .. import theme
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
        from ...calendar_sync.google_auth import GoogleAuthError
        try:
            ok, text = True, str(self._call() or "")
        except GoogleAuthError as e:
            ok, text = False, str(e)
        except Exception as e:  # noqa: BLE001 - network, keyring, ...
            ok, text = False, f"Something went wrong ({type(e).__name__}). Try again."
        self.result_signal.emit(ok, text)


class CalendarPageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_calendar(self, layout) -> str:
        from ...calendar_sync import google_auth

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
        custom_row.setSpacing(theme.px('sm', 10))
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
        from ...calendar_sync import events as calendar_events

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
        from ...calendar_sync.agenda import PREF_REMINDER_NOTIFY
        notify = self.draft._get_preference(PREF_REMINDER_NOTIFY)
        self.calendar_notify_check = QCheckBox("Show event reminders as desktop notifications")
        self.calendar_notify_check.setToolTip(
            "The reminder before an event pops up from your system; click it to prepare "
            "the session. Off: it shows as a banner inside Chronicle.")
        self.calendar_notify_check.setChecked(True if notify is None else bool(notify))
        self.calendar_notify_check.toggled.connect(
            lambda on: self.draft._set_preference(PREF_REMINDER_NOTIFY, bool(on)))
        card.body.addWidget(self.calendar_notify_check)
        self.calendar_access_label = _label("", GOLD, 9.5, wrap=True)
        card.body.addWidget(self.calendar_access_label)

        card.body.addWidget(_label("Calendars to read", CREAM, 10))
        self.calendar_list_button = _centered_button("Load my calendars", 200)
        self.calendar_list_button.setToolTip("Lists your Google calendars so you can pick which to read.")
        self.calendar_list_button.clicked.connect(self._on_load_calendars)
        card.body.addWidget(self.calendar_list_button)
        self.calendar_list_box = QVBoxLayout()
        self.calendar_list_box.setSpacing(theme.px('sm', 6))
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
        from ...calendar_sync.agenda import PREF_SUGGEST_FOLDER

        self.calendar_suggest_folder_check = QCheckBox("Suggest a folder in the event reminder")
        self.calendar_suggest_folder_check.setToolTip(
            "Picks the folder from the event title, its repeating series, past sessions at the "
            "same weekday and hour, and the same calendar. Only suggested when one folder clearly "
            "wins; Undo puts the session back.")
        suggest = self.draft._get_preference(PREF_SUGGEST_FOLDER)
        self.calendar_suggest_folder_check.setChecked(True if suggest is None else bool(suggest))
        self.calendar_suggest_folder_check.toggled.connect(
            lambda on: self.draft._set_preference(PREF_SUGGEST_FOLDER, bool(on)))
        card.body.addWidget(self.calendar_suggest_folder_check)
        layout.addWidget(card)

    def _build_calendar_brief(self, layout):
        """BU201: pre-meeting briefs from past related sessions."""
        from ...assistant import brief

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
        from .. import meeting_detector as md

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
