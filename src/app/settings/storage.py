"""Settings > Storage page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from datetime import datetime
from PySide6.QtCore import (
    QSignalBlocker, Qt, QThread, Signal,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QGridLayout, QMenu, QMessageBox, QProgressBar, QPushButton, QSlider, QTreeWidget, QTreeWidgetItem,
)
from ... import paths
from ...storage import retention
from .common import (
    MUTED, CREAM, PixelToggle, _SLIDER_QSS, _label, _centered_button, _SettingCard,
)
from .transcription import _HardwareCard, _BackgroundWorkCard
import logging
logger = logging.getLogger("src.app.settings_dialog")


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
        from ...storage.usage import total_usage
        try:
            self.measured.emit(total_usage(self._folder))
        except Exception:
            self.measured.emit(None)

        from ...model_manager import cached_models
        from ...storage.usage import per_session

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


class StoragePageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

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
        from ...storage.usage import format_bytes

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
        from ...storage.usage import cleanup_candidates, format_bytes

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
        from ...storage.usage import clean_session_audio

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
        from ...model_manager import ModelManagerError, remove_cached_model
        from ...storage.usage import format_bytes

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
        from ...audio import compactor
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
        from ...storage.usage import format_bytes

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
        from ...screenshots.capture import DEFAULT_FORMAT, DEFAULT_QUALITY, screenshot_format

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
        from ...screenshots.capture import convert_existing_screenshots
        from ...storage.usage import format_bytes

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
        from ...storage.usage import format_bytes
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
