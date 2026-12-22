"""Action items list (BU198).

:class:`ActionItemsDialog` shows the action items of one session or, without a
session, the open items of every session with filters for folder, owner and due
date. Items can be ticked, edited, deleted (after a confirmation), added by
hand and sent to Google Calendar. "Find action items" asks the AI service on
``run_job(fn, on_done)`` so the window never freezes; ``on_done(result, error)``
runs on the UI thread.
"""
from __future__ import annotations

from .theme import PALETTE as _C
import logging
from datetime import date, datetime, timedelta
from typing import Callable, Optional

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from ..summarization import action_items as logic

logger = logging.getLogger(__name__)

DUE_FILTERS = (("all", "Any due date"), ("overdue", "Overdue"), ("week", "Due in 7 days"),
               ("none", "No due date"))
EMPTY_SESSION = ("No action items yet. Choose “Find action items” to read the transcript, "
                 "or add one by hand.")
EMPTY_ALL = "Nothing open. Action items from your sessions will appear here."


class ItemEditDialog(QDialog):
    """Task, owner and due date of one item."""

    def __init__(self, item: Optional[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit action item" if item else "Add action item")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        self.text_edit = QLineEdit((item or {}).get("text", ""))
        self.text_edit.setPlaceholderText("What needs to be done")
        self.owner_edit = QLineEdit((item or {}).get("owner") or "")
        self.owner_edit.setPlaceholderText("Who does it (optional)")
        self.has_date = QCheckBox("Due date")
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        current = QDate.fromString((item or {}).get("due_date") or "", "yyyy-MM-dd")
        self.has_date.setChecked(current.isValid())
        self.date_edit.setDate(current if current.isValid() else QDate.currentDate())
        self.date_edit.setEnabled(self.has_date.isChecked())
        self.has_date.toggled.connect(self.date_edit.setEnabled)
        form.addRow("Task", self.text_edit)
        form.addRow("Owner", self.owner_edit)
        form.addRow(self.has_date, self.date_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _accept(self):
        if not self.text_edit.text().strip():
            QMessageBox.information(self, "Action item", "Enter what needs to be done.")
            return
        self.accept()

    def values(self) -> dict:
        return {"text": self.text_edit.text().strip(),
                "owner": self.owner_edit.text().strip() or None,
                "due_date": (self.date_edit.date().toString("yyyy-MM-dd")
                             if self.has_date.isChecked() else None)}


class ActionItemsDialog(QDialog):
    """Checklist for one session (``session_id``) or the open items of all."""

    changed = Signal()

    def __init__(self, db, window, run_job: Callable, session_id: Optional[int] = None,
                 session_name: str = "", parent=None):
        super().__init__(parent)
        self._db = db
        self._window = window
        self._run_job = run_job
        self._session_id = session_id
        self._session_name = session_name
        self._items: list = []
        self._busy = False
        self.setObjectName("ActionItemsDialog")
        self.setWindowTitle(f"Action items — {session_name}" if session_id
                            else "Open action items")
        self.resize(820, 520)

        root = QVBoxLayout(self)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.hide()

        self.folder_combo = self.owner_edit = self.due_combo = self.me_check = None
        self.show_done = QCheckBox("Show completed")
        self.show_done.setToolTip("Include items you have ticked off.")
        self.show_done.setChecked(session_id is not None)
        if session_id is None:
            row = QHBoxLayout()
            self.folder_combo = QComboBox()
            self.folder_combo.setToolTip("Only items from sessions in this folder.")
            self.folder_combo.addItem("All folders", None)
            try:
                for folder in db.list_folders():
                    self.folder_combo.addItem(folder["name"], folder["id"])
            except Exception:  # noqa: BLE001 - the filter just stays on "All folders"
                logger.debug("Could not list folders", exc_info=True)
            self.owner_edit = QLineEdit()
            self.owner_edit.setPlaceholderText("Owner contains…")
            self.owner_edit.setClearButtonEnabled(True)
            self.me_check = QCheckBox("Assigned to me")
            self.me_check.setToolTip(
                "Uses the name set in Settings → General → Action items.")
            self.due_combo = QComboBox()
            for key, label in DUE_FILTERS:
                self.due_combo.addItem(label, key)
            for widget in (self.folder_combo, self.owner_edit, self.me_check, self.due_combo,
                           self.show_done):
                row.addWidget(widget, 1 if widget is self.owner_edit else 0)
            root.addLayout(row)
            self.folder_combo.currentIndexChanged.connect(self.reload)
            self.owner_edit.textChanged.connect(self.reload)
            self.me_check.toggled.connect(self.reload)
            self.due_combo.currentIndexChanged.connect(self.reload)
        else:
            root.addWidget(self.show_done)
        self.show_done.toggled.connect(self.reload)

        headers = ["Done", "Task", "Owner", "Due", "Said at"]
        if session_id is None:
            headers.append("Session")
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        self.table.itemDoubleClicked.connect(lambda _item: self.edit_selected())
        root.addWidget(self.table, 1)
        self.empty_label = QLabel(EMPTY_SESSION if session_id else EMPTY_ALL)
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setWordWrap(True)
        root.addWidget(self.empty_label)
        root.addWidget(self.status)

        buttons = QHBoxLayout()
        self.find_button = QPushButton("Find action items")
        self.find_button.setToolTip(
            "Read the transcript with your AI service and replace the items it found "
            "earlier. Items you added by hand stay.")
        self.add_button = QPushButton("Add…")
        self.add_button.setToolTip("Add an action item by hand.")
        self.edit_button = QPushButton("Edit…")
        self.delete_button = QPushButton("Delete…")
        self.moment_button = QPushButton("Show where it was said")
        self.moment_button.setToolTip("Show the transcript around the moment this was said.")
        self.calendar_button = QPushButton("Send to calendar…")
        self.calendar_button.setToolTip("Create a Google Calendar event for this item.")
        self.close_button = QPushButton("Close")
        if session_id is not None:
            buttons.addWidget(self.find_button)
            buttons.addWidget(self.add_button)
        for button in (self.edit_button, self.delete_button, self.moment_button,
                       self.calendar_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        root.addLayout(buttons)

        self.find_button.clicked.connect(self.find_items)
        self.add_button.clicked.connect(self.add_item)
        self.edit_button.clicked.connect(self.edit_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.moment_button.clicked.connect(self.show_moment)
        self.calendar_button.clicked.connect(self.send_to_calendar)
        self.close_button.clicked.connect(self.accept)
        self.reload()

    # -- list -----------------------------------------------------------------

    def _my_name(self) -> str:
        get = getattr(self._window, "_get_preference", None)
        if get is None:
            return ""
        return (get("action_items_my_name", "") or get("speaker_display_name", "") or "").strip()

    def _query(self) -> list:
        kwargs = {}
        if self._session_id is not None:
            kwargs["session_id"] = self._session_id
        kwargs["include_done"] = self.show_done.isChecked()
        if self.folder_combo is not None:
            kwargs["folder_id"] = self.folder_combo.currentData()
            owner = self.owner_edit.text().strip()
            if self.me_check.isChecked():
                owner = self._my_name() or owner
            if owner:
                kwargs["owner"] = owner
        items = self._db.list_action_items(**kwargs)
        if self.due_combo is not None:
            mode = self.due_combo.currentData()
            today = date.today().isoformat()
            week = (date.today() + timedelta(days=7)).isoformat()
            items = [i for i in items if (
                mode == "all"
                or (mode == "none" and not i["due_date"])
                or (mode == "overdue" and i["due_date"] and i["due_date"] < today and not i["done"])
                or (mode == "week" and i["due_date"] and today <= i["due_date"] <= week))]
        return items

    def reload(self, *_args):
        try:
            self._items = self._query()
        except Exception as error:  # noqa: BLE001 - shown in plain words
            logger.error("Could not load action items: %s", error)
            self._items = []
            self._say("Could not load the action items. Close this window and try again.", True)
        table = self.table
        table.blockSignals(True)
        table.setRowCount(len(self._items))
        today = date.today().isoformat()
        for row, item in enumerate(self._items):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            check.setCheckState(Qt.Checked if item["done"] else Qt.Unchecked)
            check.setToolTip("Tick when this is done.")
            check.setData(Qt.UserRole, item["id"])
            table.setItem(row, 0, check)
            text = QTableWidgetItem(item["text"])
            if item["done"]:
                font = text.font()
                font.setStrikeOut(True)
                text.setFont(font)
            table.setItem(row, 1, text)
            table.setItem(row, 2, QTableWidgetItem(item["owner"] or ""))
            due = QTableWidgetItem(item["due_date"] or "")
            if item["due_date"] and item["due_date"] < today and not item["done"]:
                due.setToolTip("Overdue")
                due.setForeground(Qt.red)
            table.setItem(row, 3, due)
            table.setItem(row, 4, QTableWidgetItem(
                logic.format_timestamp(item["source_timestamp"], item["session_start"])))
            if self._session_id is None:
                table.setItem(row, 5, QTableWidgetItem(item["session_name"] or ""))
        table.blockSignals(False)
        table.setVisible(bool(self._items))
        self.empty_label.setVisible(not self._items)
        self._sync_buttons()

    def _selected(self) -> Optional[dict]:
        row = self.table.currentRow()
        return self._items[row] if 0 <= row < len(self._items) else None

    def _sync_buttons(self):
        has = self._selected() is not None
        for button in (self.edit_button, self.delete_button, self.calendar_button):
            button.setEnabled(has and not self._busy)
        self.moment_button.setEnabled(
            has and self._selected()["source_timestamp"] is not None)
        self.find_button.setEnabled(not self._busy)
        self.add_button.setEnabled(not self._busy)

    def _say(self, text: str, error: bool = False):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {_C.RED_250};" if error else "")
        self.status.setVisible(bool(text))

    # -- actions --------------------------------------------------------------

    def _on_item_changed(self, cell):
        if cell.column() != 0:
            return
        try:
            self._db.update_action_item(cell.data(Qt.UserRole),
                                        done=cell.checkState() == Qt.Checked)
        except Exception as error:  # noqa: BLE001
            logger.error("Could not save the tick: %s", error)
            self._say("Could not save that change. Try again.", True)
        self.reload()
        self.changed.emit()

    def add_item(self):
        if self._session_id is None:
            return
        dialog = ItemEditDialog(None, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self._db.add_action_item(self._session_id, **dialog.values())
        except Exception as error:  # noqa: BLE001
            self._say(f"Could not add the item: {error}", True)
            return
        self.reload()
        self.changed.emit()

    def edit_selected(self):
        item = self._selected()
        if item is None:
            return
        dialog = ItemEditDialog(item, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self._db.update_action_item(item["id"], **dialog.values())
        except Exception as error:  # noqa: BLE001
            self._say(f"Could not save the item: {error}", True)
            return
        self.reload()
        self.changed.emit()

    def delete_selected(self):
        item = self._selected()
        if item is None:
            return
        reply = QMessageBox.question(
            self, "Delete action item",
            f"Delete “{item['text']}”?\n\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        try:
            self._db.delete_action_item(item["id"])
        except Exception as error:  # noqa: BLE001
            self._say(f"Could not delete the item: {error}", True)
            return
        self.reload()
        self.changed.emit()

    def show_moment(self):
        item = self._selected()
        if item is None or item["source_timestamp"] is None:
            return
        try:
            rows = self._db.get_transcripts(item["session_id"])
        except Exception:  # noqa: BLE001
            rows = []
        stamp = item["source_timestamp"]
        near = [r for r in rows if abs(r["timestamp"] - stamp) <= 60]
        lines = [f"[{logic.format_timestamp(r['timestamp'], item['session_start'])}] {r['text']}"
                 for r in near]
        QMessageBox.information(
            self, "Where it was said",
            "\n".join(lines) or "The transcript no longer has text around that moment.")

    def send_to_calendar(self):
        item = self._selected()
        if item is None:
            return
        from ..calendar_sync.due_dates import DueDateEntry
        from .calendar_dialog import CalendarEventDialog

        day = None
        if item["due_date"]:
            try:
                day = date.fromisoformat(item["due_date"])
            except ValueError:
                day = None
        start = None
        default = self._window._get_preference("action_items_due_time", "17:00") \
            if hasattr(self._window, "_get_preference") else "17:00"
        if day and default and default != "all_day":
            try:
                start = datetime.strptime(default, "%H:%M").time()
            except ValueError:
                start = None
        description = f"Owner: {item['owner']}" if item["owner"] else ""
        entry = DueDateEntry(item["text"], item["due_date"] or "", description, day, start,
                             None, 0)
        recorded = datetime.fromtimestamp(item["session_start"]).date() \
            if item["session_start"] else None
        dialog = CalendarEventDialog(entry, item["session_id"], item["session_name"] or "",
                                     recorded, self._db, self._window, self)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        dialog.open()

    def find_items(self):
        if self._busy or self._session_id is None:
            return
        self._busy = True
        self.find_button.setText("Reading transcript…")
        self._say("")
        self._sync_buttons()
        session_id = self._session_id
        db = self._db

        def done(result, error):
            self._busy = False
            self.find_button.setText("Find action items")
            if error is not None:
                message = str(error) if isinstance(error, logic.ActionItemError) else \
                    "Chronicle could not find action items. Check Settings → AI and try again."
                self._say(message, True)
            else:
                count = len(result or [])
                self._say(f"Found {count} action item{'s' if count != 1 else ''}."
                          if count else "No action items were mentioned in this session.")
            self.reload()
            self.changed.emit()

        try:
            self._run_job(lambda: logic.extract_action_items(db, session_id), done)
        except Exception as error:  # noqa: BLE001
            done(None, error)
