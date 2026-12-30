"""Selected A overview, retained source destinations and compact session history."""
from datetime import datetime
import re
from threading import Event
from ..session import Session
from PySide6.QtCore import Qt, QEvent, QTimer, QSize
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QBoxLayout,
    QLabel, QPushButton, QToolButton, QMenu, QTextEdit, QTextBrowser, QScrollArea,
    QStackedWidget, QFrame, QListWidget, QListWidgetItem, QDialog, QInputDialog, QSizePolicy,
    QApplication, QMessageBox)
from .. import theme
from ..settings_dialog import _Scrim
from ..ui_kit.editorial import editorial_action, editorial_font, outline_icon, quiet_action_qss
from .transcript import SavedTranscript, TranscriptLine


_NO_DOCUMENTS = 'No documents yet. Open Documents to manage this session’s files.'

def label(text, style=''):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    widget.setStyleSheet(theme.NATIVE_QSS + 'QLabel { background: transparent; ' + style + '}')
    return widget


def heading(text, scale=2.15):
    widget = label(text)
    editorial_font(widget, scale)
    return widget


def overview_surface(role):
    frame = QFrame()
    frame.setObjectName('OverviewCard')
    frame.setStyleSheet(
        f'QFrame#OverviewCard {{ background: {theme.semantic("overview_" + role)};'
        f' border: none; border-radius: {theme.RADIUS["sheet"]}px; }}'
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(24, theme.px('lg', 20), 24, theme.px('lg', 22))
    layout.setSpacing(theme.px('sm', 9))
    return frame, layout


def activity(row):
    value = row.get('updated_at') or row.get('created_at')
    try:
        return datetime.fromtimestamp(value).strftime('%b %d · %H:%M')
    except (ValueError, TypeError, OSError):
        return 'No activity yet'


def history_text(row):
    return f"{row.get('title') or 'Untitled conversation'}\n{activity(row)}   ·   {row.get('message_count', 0)} messages"


class HistoryDialog(QDialog):
    """Window-modal, fixed in its parent's centre; no title bar or backdrop action."""
    def __init__(self, overview):
        super().__init__(overview.host, Qt.Dialog | Qt.FramelessWindowHint)
        self.overview = overview
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('Previous conversations')
        rows = overview.conversations()
        available = overview.host.height() - 64
        self.setFixedSize(min(540, max(320, overview.host.width() - 64)),
                          min(max(220, available), 140 + max(1, min(len(rows), 7)) * 80))
        self.setStyleSheet(theme.NATIVE_QSS + f'QDialog {{ background: {theme.semantic("canvas")}; color: {theme.semantic("text")}; border: 1px solid {theme.semantic("border")}; }}')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px('lg', 20), theme.px('lg', 20), theme.px('lg', 20), 16)
        layout.addWidget(label('Previous conversations', f'font-size: 20px; font-weight: 700; padding: 8px; background: {theme.semantic("beige")};'))
        self.rows = QListWidget()
        self.rows.setAccessibleName('Saved session conversations; Enter to resume')
        self.rows.setWordWrap(True)
        self.rows.setStyleSheet(theme.NATIVE_QSS + f'QListWidget {{ background: {theme.semantic("canvas")}; color: {theme.semantic("text")}; border: none; }} QListWidget::item {{ padding: 12px; border-bottom: 1px solid {theme.semantic("border")}; }} QListWidget::item:selected {{ background: {theme.semantic("blue")}; color: {theme.semantic("text")}; }}')
        for row in rows:
            item = QListWidgetItem(history_text(row))
            item.setData(Qt.UserRole, row['id'])
            item.setSizeHint(QSize(450, 80))
            self.rows.addItem(item)
        if not rows:
            layout.addWidget(label('No conversations yet. Ask a question on this overview to start one.'))
        layout.addWidget(self.rows, 1)
        self.close_button = QPushButton('Close')
        self.close_button.setStyleSheet(quiet_action_qss("QPushButton"))
        self.close_button.clicked.connect(self.reject)
        layout.addWidget(self.close_button, 0, Qt.AlignRight)
        self.rows.itemClicked.connect(self.resume)
        self.rows.itemActivated.connect(self.resume)
        self.rows.installEventFilter(self)
        self.rows.setCurrentRow(0)
        self._scrim = _Scrim(overview.host)
        self._scrim.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self._scrim.show()
        self._scrim.raise_()
        overview.host.installEventFilter(self)
        self.finished.connect(self.cleanup)
        self._resumed = False

    def eventFilter(self, obj, event):
        if obj is self.overview.host and event.type() in (QEvent.Resize, QEvent.Move):
            self.position()
        if obj is self.rows and event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.resume(self.rows.currentItem())
            return True
        return super().eventFilter(obj, event)

    def position(self):
        self._scrim.setGeometry(self.overview.host.rect())
        self.move(self.overview.host.mapToGlobal(self.overview.host.rect().center()) - self.rect().center())

    def showEvent(self, event):
        super().showEvent(event)
        self.position()
        (self.rows if self.rows.count() else self.close_button).setFocus()

    def resume(self, item):
        if item is None or self._resumed:
            return
        self._resumed = True
        cid = item.data(Qt.UserRole)
        self.accept()
        self.overview.host._load_conversation(cid)

    def cleanup(self, _result):
        self.overview.host.removeEventFilter(self)
        self._scrim.deleteLater()
        if not self._resumed:
            self.overview.host.activateWindow()
            self.overview._restore_focus.start()


class SessionOverview(QWidget):
    def __init__(self, host, sid):
        super().__init__(host)
        self.host, self.db, self.sid = host, host.session_manager.db, sid
        self.row = self.db.get_session(sid)
        self._borrowed_notes = False
        self._summary_busy = False
        self._template_id = None
        self._opener = None
        self._restore_focus = QTimer(self, singleShot=True, interval=0)
        self._restore_focus.timeout.connect(self.restore_history_focus)
        self.setObjectName("SessionOverview")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(f"QWidget#SessionOverview {{ background: {theme.semantic('canvas')}; }}")
        root = QVBoxLayout(self)
        root.setContentsMargins(theme.px('xl', 36), theme.px('sm', 7), 24, theme.px('lg', 35))
        self.pages = QStackedWidget()
        root.addWidget(self.pages)
        self.overview = QWidget()
        self.pages.addWidget(self.overview)
        layout = QVBoxLayout(self.overview)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.date = label('')
        top.addWidget(self.date, 1)
        self.record_button = QPushButton('Resume session')
        self.record_button.clicked.connect(self.record_session)
        self.record_button.setIcon(outline_icon('mic', 16, 'workspace_on_primary'))
        self.record_button.setIconSize(QSize(16, 16))
        self.record_button.setMinimumHeight(36)
        self.record_button.setStyleSheet(quiet_action_qss("QPushButton", primary=True))
        library = QPushButton('Sessions')
        editorial_action(library, 'back')
        library.clicked.connect(lambda: self.host._show_workspace('sessions'))
        self.description = label(self.row.get('description') or 'Add a description for this session.',
                                 'font-size: 12pt; font-style: italic;')
        self.edit = QPushButton('Edit')
        editorial_action(self.edit, 'edit')
        self.edit.setAccessibleName('Edit meeting description')
        self.edit.clicked.connect(self.edit_description)
        top.addWidget(self.edit)
        top.addWidget(library)
        layout.addLayout(top)
        record_row = QHBoxLayout()
        record_row.setContentsMargins(0, theme.px('sm', 10), 0, 0)
        record_row.addStretch(1)
        record_row.addWidget(self.record_button)
        layout.addLayout(record_row)
        layout.addWidget(heading(self.row['name'], 4.2))
        layout.addWidget(self.description)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, theme.px('lg', 28), theme.px('sm', 6), theme.px('md', 12))
        grid.setSpacing(theme.px('md', 18))
        grid.setRowStretch(3, 1)
        grid.setColumnStretch(0, 8)
        grid.setColumnStretch(1, 5)
        self.openers, self.previews = {}, {}
        summary = self.card('Summary')
        grid.addWidget(summary, 0, 0, 1, 2 if host.width() < 1000 else 1)
        notes_transcript = QWidget()
        nt = QHBoxLayout(notes_transcript); nt.setContentsMargins(0, 0, 0, 0)
        nt.setSpacing(theme.px('md', 18))
        nt.addWidget(self.card('Notes'), 1)
        nt.addWidget(self.card('Transcript'), 1)
        grid.addWidget(notes_transcript, 1, 0)
        rail = QWidget()
        rail_layout = QVBoxLayout(rail); rail_layout.setContentsMargins(0, 0, 0, 0)
        rail_layout.setSpacing(theme.px('md', 18))
        properties, pl = overview_surface('details')
        pl.addWidget(heading('Session details'))
        self.session_details = label('', 'font-size: 12pt;')
        pl.addSpacing(theme.px('sm', 7))
        pl.setSpacing(theme.px('md', 12))
        pl.setContentsMargins(24, theme.px('lg', 20), 24, theme.px('lg', 33))
        pl.addWidget(self.session_details)
        rail_layout.addWidget(properties)
        rail_layout.addWidget(self.card('Documents'))
        history, hl = overview_surface('history')
        header = QHBoxLayout()
        header.addWidget(heading('Previous conversations'), 1)
        self.history_button = QPushButton('View all')
        self.history_button.setStyleSheet(quiet_action_qss("QPushButton"))
        self.history_button.clicked.connect(self.show_history)
        header.addWidget(self.history_button); hl.addLayout(header)
        self.history_rows = QVBoxLayout(); hl.addLayout(self.history_rows)
        hl.addStretch()
        rail_layout.addWidget(history)
        rail_layout.addStretch()
        grid.addWidget(rail, 0 if host.width() >= 1000 else 2, 1 if host.width() >= 1000 else 0, 2, 1)
        self._grid, self._summary_card, self._sources_row, self._rail = grid, summary, notes_transcript, rail
        self._narrow = None
        self.scroll.setWidget(content)
        layout.addWidget(self.scroll, 1)
        composer = QHBoxLayout()
        self.composer = QTextEdit()
        self.composer.setAccessibleName('New question about this session')
        self.composer.setPlaceholderText('Ask about this session…')
        self.composer.setFixedHeight(max(64, self.composer.fontMetrics().lineSpacing() * 2 + 24))
        self.composer.setStyleSheet(
            f"QTextEdit {{ background: {theme.semantic('surface')}; border-radius: 12px;"
            f" border: 1px solid {theme.semantic('border')}; padding: 14px; font-size: 12pt; }}"
            f" QTextEdit:focus {{ border-color: {theme.semantic('focus')}; }}"
        )
        composer.addWidget(self.composer, 1)
        self.send = QPushButton('Ask →'); self.send.clicked.connect(self.ask)
        self.send.setMinimumSize(92, 38)
        self.send.setStyleSheet(quiet_action_qss("QPushButton", primary=True))
        composer.addWidget(self.send)
        layout.addLayout(composer)
        layout.addWidget(label('New conversation · This session only', 'font-size: 12px;'))
        self.refresh()
        self._poll = QTimer(self, interval=1500)
        self._poll.timeout.connect(self.refresh_sources)
        self._poll.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, '_grid'): return
        self._sources_row.layout().setDirection(
            QBoxLayout.TopToBottom if self.width() < 630 else QBoxLayout.LeftToRight
        )
        narrow = self.width() < 850
        if narrow == self._narrow: return
        self._narrow = narrow
        for widget in (self._summary_card, self._sources_row, self._rail): self._grid.removeWidget(widget)
        self._grid.addWidget(self._summary_card, 0, 0, 1, 2 if narrow else 1)
        self._grid.addWidget(self._sources_row, 1, 0, 1, 2 if narrow else 1)
        self._grid.addWidget(self._rail, 2 if narrow else 0, 0 if narrow else 1, 1 if narrow else 2, 2 if narrow else 1)

    def refresh_sources(self):
        if not self.isVisible(): return
        self.refresh_recording()
        self.update_previews()
        if self.pages.currentWidget() is not self.overview and getattr(self, '_detail_missing', False):
            name = self._source_name
            available = self.db.current_summary(self.sid) if name == 'Summary' else self.db.has_transcripts(self.sid)
            if available:
                self.open_source(name)
            elif hasattr(self, '_empty_browser'):
                if name == 'Transcript':
                    self._empty_browser.setText(self.source_text(name, preview=True))
                else:
                    self._empty_browser.setPlainText(self.source_text(name, preview=True))

    def restore_history_focus(self):
        if self.host._workspace_name == 'overview':
            self.host.activateWindow()
            self.history_button.setFocus()

    def card(self, name):
        frame, layout = overview_surface(name.lower())
        header = QHBoxLayout()
        header.addWidget(heading(name), 1)
        button = QPushButton()
        editorial_action(button, 'expand')
        action = f'Expand {name.lower()}'
        button.setAccessibleName(action)
        button.setToolTip(action)
        button.clicked.connect(lambda: self.open_source(name))
        header.addWidget(button); self.openers[name] = button
        layout.addLayout(header)
        preview = label('', 'font-size: 13pt;'); self.previews[name] = preview
        preview.setAlignment(Qt.AlignTop)
        layout.addSpacing(8)
        if name == 'Documents':
            row = QHBoxLayout()
            self.document_icon = QLabel()
            self.document_icon.setPixmap(outline_icon('document', 16).pixmap(QSize(16, 16)))
            row.addWidget(self.document_icon, 0, Qt.AlignTop)
            row.setSpacing(theme.px('md', 12))
            row.addWidget(preview, 1)
            layout.addLayout(row)
            layout.addSpacing(theme.px('sm', 11))
        else:
            layout.addWidget(preview, 1)
        if self.row['status'] == 'completed' and name in ('Summary', 'Notes', 'Transcript'):
            # Reserve a short reading area for populated source previews. Empty
            # sources and prepared sessions keep their content-driven height.
            limit = 6 if name == 'Summary' else 8
            if len(self.preview_text(name)) > 95:
                preview.setMinimumHeight(limit * preview.fontMetrics().lineSpacing())
        if name == 'Summary':
            layout.addSpacing(theme.px('md', 12))
            self.summary_button = self._make_summary_action()
            layout.addWidget(self.summary_button, 0, Qt.AlignRight)
        return frame

    def conversations(self):
        # Aggregate counts without loading conversation bodies into the list.
        rows = self.db.list_conversations(self.sid)
        counts = dict(self.db.connection.execute('SELECT m.conversation_id, count(*) FROM assistant_messages m JOIN assistant_conversations c ON c.id = m.conversation_id WHERE c.session_id = ? GROUP BY m.conversation_id', (self.sid,)).fetchall())
        return [dict(row, message_count=counts.get(row['id'], 0)) for row in rows]

    def preview_text(self, name):
        text = self.source_text(name, preview=True)
        if name in ('Summary', 'Notes'):
            text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
            text = re.sub(r'^[-*]\s+', '• ', text, flags=re.MULTILINE)
            text = re.sub(r'\*\*(.*?)\*\*|__(.*?)__', lambda m: m.group(1) or m.group(2), text)
        return text

    def source_text(self, name, preview=False):
        row = self.db.get_session(self.sid) or self.row
        busy = getattr(getattr(self.host, 'sessions_explorer', None), 'busy', {}).get(self.sid)
        if name == 'Summary':
            summary = self.db.current_summary(self.sid)
            if summary:
                return ('Generating… current version retained.\n\n' if self._summary_busy or (busy and busy[0] == 'summary_chip') else '') + (summary.get('content') or 'This summary is empty.')
            if row.get('needs_finalize') and not self._summary_busy and not busy:
                return 'Session processing pending. No summary is available yet.'
            status = row.get('summary_status')
            return 'Generating summary…' if self._summary_busy or (busy and busy[0] == 'summary_chip') or status in ('processing', 'generating', 'pending') else ('Summary failed. Use Summary actions to try again.' if status == 'failed' else 'No summary yet. Use Summary actions to generate one when a transcript is available.')
        if name == 'Notes':
            notes = getattr(self.host, '_workspace_notes', None)
            if notes is not None and notes.session_id == self.sid and not notes._loading:
                return notes.editor.toPlainText() or 'No notes yet. Open Notes to start writing.'
            return '\n'.join(n['text'] for n in self.db.get_session_notes(self.sid)) or 'No notes yet. Open Notes to start writing.'
        if name == 'Transcript':
            if preview:
                diarized = row.get('diarization_enabled') and row.get('diarization_status') == 'ready'
                table = 'diarized_transcripts' if diarized else 'transcripts'
                lines = [dict(r) for r in self.db.connection.execute(f'SELECT * FROM {table} WHERE session_id = ? ORDER BY timestamp, id LIMIT 5', (self.sid,))]
            else:
                lines = self.db.get_transcripts(self.sid)
            if lines:
                return '\n\n'.join(f"{datetime.fromtimestamp(t['timestamp']):%H:%M:%S}  {t.get('speaker_name') or t.get('speaker') or ''}  {t.get('text', '')}" for t in lines)
            if row.get('needs_finalize') and not busy:
                return 'Session processing pending. No transcript is available yet.'
            return 'Transcribing…' if (busy and busy[0] == 'transcript_chip') or row.get('transcription_status') in ('processing', 'transcribing', 'pending', 'queued') else ('Transcription failed. Retry from the session actions in Sessions.' if row.get('transcription_status') == 'failed' else 'No transcript yet. Record or import audio or a transcript from Sessions.')
        docs = self.db.list_session_documents(self.sid)
        return '\n'.join(d.get('name') or d.get('filename') or 'Document' for d in docs) or _NO_DOCUMENTS

    def record_session(self):
        self.refresh_recording()
        if self.record_button.isHidden() or not self.record_button.isEnabled():
            return
        active = self.host.session_manager.get_active_session()
        if active is not None and active.id == self.sid and active.status == Session.STATUS_PAUSED:
            self.host._on_pause_resume_session()
        elif self.row['status'] == Session.STATUS_PREPARED:
            self.host._start_calendar_recording(self.sid)
        else:
            self.host._resume_existing_session(self.sid)

    def refresh_recording(self):
        row = self.db.get_session(self.sid)
        active = self.host.session_manager.get_active_session()
        busy = active is not None and active.status in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED)
        player = getattr(self, 'playback', None)
        if player is not None:
            manager, sid = self.host.session_manager, self.sid
            player.bind(sid, row, busy, lambda: manager._get_session_path(sid))
        if row is None:
            self.record_button.hide()
            return
        self.row = row
        prepared = row['status'] == Session.STATUS_PREPARED
        paused_here = busy and active.id == self.sid and active.status == Session.STATUS_PAUSED
        resumable = row.get('origin') != 'text' and row['status'] in (
            Session.STATUS_STOPPED, Session.STATUS_PAUSED,
            Session.STATUS_COMPLETED, Session.STATUS_PROCESSING,
        )
        self.record_button.setText('Record this session' if prepared else 'Resume session')
        self.record_button.setVisible(prepared or resumable)
        blocked = busy and not paused_here
        self.record_button.setEnabled(not blocked)
        self.record_button.setToolTip('Stop the current recording first.' if blocked else '')
        started = datetime.fromtimestamp(row['start_time'])
        self.date.setText(f'{started:%B %d, %Y · %H:%M}')
        duration = max(0, int(((row.get('end_time') or row['start_time']) - row['start_time']) / 60))
        folder = self.db.get_folder(row['folder_id']) if row.get('folder_id') else None
        timing = ('Ready to record' if row['status'] == Session.STATUS_PREPARED
                  else f"{duration} minutes · {row['status']}")
        speakers = row.get("speaker_count") or 0
        self.session_details.setText(
            f"{timing}\n{(folder or {}).get('name', 'No folder')}\n{speakers} speaker{"" if speakers == 1 else "s"}"
        )

    def update_previews(self):
        for name, preview in self.previews.items():
            text = self.preview_text(name)
            limit = 650 if name == 'Summary' else 230
            preview.setText(text[:limit] + ('…' if len(text) > limit else ''))
            if name == 'Documents':
                self.document_icon.setVisible(text != _NO_DOCUMENTS)

    def refresh(self):
        self.refresh_recording()
        self.update_previews()
        rows = self.conversations()
        signature = [(r['id'], r.get('title'), r.get('updated_at'), r['message_count']) for r in rows]
        if signature == getattr(self, '_history_signature', None): return
        self._history_signature = signature
        while self.history_rows.count():
            w = self.history_rows.takeAt(0).widget()
            if w: w.deleteLater()
        for row in rows[:3]:
            button = QPushButton(history_text(row))
            editorial_action(button, 'chat', size=16)
            button.setToolTip(history_text(row))
            button.setStyleSheet(button.styleSheet() + 'QPushButton { text-align: left; min-height: 44px; }')
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.setMinimumWidth(0)
            button.clicked.connect(lambda _=False, cid=row['id']: self.host._load_conversation(cid))
            self.history_rows.addWidget(button)
        if not rows: self.history_rows.addWidget(label('No conversations yet. Your first question starts one.'))

    def edit_description(self):
        value, ok = QInputDialog.getMultiLineText(self, 'Meeting description', 'Description', self.row.get('description') or '')
        if ok:
            try:
                self.db.update_session(self.sid, description=value)
            except Exception:
                QMessageBox.warning(self, 'Description', 'Could not save the description. Try again.')
                return
            self.row['description'] = value
            self.description.setText(value or 'Add a description for this session.')

    def show_history(self):
        self.history_dialog = HistoryDialog(self)
        self.history_dialog.setAttribute(Qt.WA_DeleteOnClose)
        self.history_dialog.open()

    def ask(self):
        text = self.composer.toPlainText().strip()
        if not text: return
        self.host._on_new_chat_clicked()
        self.host._switch_scope_to_specific(self.sid)
        self.host.question_input.setPlainText(text)
        self.composer.clear()
        self.host._on_ask_clicked()

    def release_notes(self):
        if self._borrowed_notes:
            self.host._workspace_notes.flush()
            self.host.dock_workspace.restore(self._dock_state)
            self._borrowed_notes = False

    def _cancel_source_read(self):
        request = getattr(self, '_source_read', None)
        if request is not None:
            request.set()
            self._source_read = None

    def back(self):
        self._cancel_source_read()
        self.release_notes()
        self.pages.setCurrentWidget(self.overview)
        self.refresh()
        if self._opener: self._opener.setFocus()
        self.scroll.verticalScrollBar().setValue(self._overview_scroll)

    def open_source(self, name):
        self._source_name = name
        self._detail_missing = (name == 'Summary' and self.db.current_summary(self.sid) is None) or (name == 'Transcript' and not self.db.has_transcripts(self.sid))
        if self.pages.currentWidget() is self.overview:
            self._overview_scroll = self.scroll.verticalScrollBar().value()
        self._opener = self.openers[name]
        self.release_notes()
        self._cancel_source_read()
        old = getattr(self, 'detail', None)
        player = getattr(self, 'playback', None)
        if player is not None:
            player.hide()
            player.setParent(self)
        if old:
            self.pages.removeWidget(old); old.deleteLater()
        self.detail = QWidget()
        self.detail.setStyleSheet(quiet_action_qss("QPushButton", "QToolButton"))
        layout = QVBoxLayout(self.detail)
        layout.setContentsMargins(0, 0, 0, 0)
        back = QPushButton('← Back to overview'); back.clicked.connect(self.back)
        layout.addWidget(back, 0, Qt.AlignLeft)
        layout.addWidget(label(self.row['name'], 'font-size: 24px; font-weight: 700;'))
        heading = QHBoxLayout(); heading.addWidget(label(name, 'font-size: 20px; font-weight: 700;'), 1)
        if name == 'Summary':
            heading.addWidget(self._make_summary_action())
        layout.addLayout(heading)
        if name == 'Notes':
            self._dock_state = self.host.dock_workspace.state()
            notes = self.host._workspace_notes
            notes.set_session(self.sid)
            layout.addWidget(notes, 1); notes.show()
            self._borrowed_notes = True
        elif name == 'Documents':
            from ..documents_dialog import SessionDocumentsDialog
            documents = SessionDocumentsDialog(self.db, self.sid, self.row['name'], self.host._run_document_job, self.detail)
            documents._embedded = True
            documents.setWindowFlags(Qt.Widget)
            documents.setWindowModality(Qt.NonModal)
            documents.setMinimumSize(0, 0)
            documents.close_button.hide()
            documents.documents_changed.connect(self.host.documents_changed)
            layout.addWidget(documents, 1)
        elif name == 'Summary' and self.db.current_summary(self.sid):
            self.build_summary(layout)
        elif name == 'Transcript':
            if player is None:
                player = self.playback = self.host._create_session_playback()
            layout.addWidget(player)
            self.refresh_recording()
            player.show()
            reader = SavedTranscript(player, self.detail)
            message = QLabel('Loading transcript…')
            message.setWordWrap(True)
            self._empty_browser = message
            layout.addWidget(message)
            layout.addWidget(reader, 1)
            self._load_transcript_source(reader, message)
        else:
            browser = QTextBrowser()
            browser.setOpenExternalLinks(False)
            if self._detail_missing:
                self._empty_browser = browser
            browser.setStyleSheet(theme.NATIVE_QSS + f'QTextBrowser {{ background: {theme.semantic("canvas")}; color: {theme.semantic("text")}; border: none; padding: 22px; font-size: 15px; }}')
            browser.setMarkdown(self.source_text(name))
            layout.addWidget(browser, 1)
        self.pages.addWidget(self.detail); self.pages.setCurrentWidget(self.detail)
        back.setFocus()

    def _load_transcript_source(self, reader, message):
        is_audio_transcript = self.row.get('origin') != 'text'
        has_recording = is_audio_transcript and not self.row.get('audio_removed_at')
        request = self._source_read = Event()
        sid, db = self.sid, self.db

        def load():
            if request.is_set():
                return []
            lines = []
            for row in db.get_transcripts(sid):
                if request.is_set():
                    return []
                timestamp = row.get('timestamp') if is_audio_transcript else None
                stamp = datetime.fromtimestamp(timestamp).strftime('%H:%M:%S') if timestamp else ''
                speaker = row.get('speaker')
                lines.append(TranscriptLine(
                    row.get('text') or '', stamp, timestamp, row.get('end_timestamp'),
                    row.get('audio_file') or '', str(row.get('speaker_name') or
                                                    (f'Speaker {speaker}' if speaker else '')),
                    speaker))
            return lines

        def loaded(lines, error):
            from shiboken6 import isValid
            if request.is_set() or not isValid(reader):
                return
            self._source_read = None
            if error:
                message.setText('Could not load transcript. Return to overview and try again.')
            elif lines:
                reader.set_lines(sid, lines, playback_links=has_recording)
                message.hide()
            else:
                message.setText(self.source_text('Transcript', preview=True))

        self.host._run_document_job(load, loaded)

    def build_summary(self, layout):
        from ..window import build_summary_section, DueDateSender
        summary = self.db.current_summary(self.sid)
        made_with, _template, sections = self.host._summary_view_data(self.db, summary)
        layout.addWidget(label(('Generating… current version retained. · ' if self._summary_busy else '') + 'Template: ' + made_with))
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget(); content = QVBoxLayout(body)
        self._due_senders = []
        self._summary_sections = []
        status = label(''); layout.addWidget(status)
        def created(link):
            status.setText('Event created in Google Calendar.')
        for title, text, kind in sections:
            section, cards = build_summary_section(title, text, lambda fingerprint: self.db.get_calendar_link(self.sid, fingerprint), kind)
            if cards:
                sender = DueDateSender(self.host, self.db, self.sid, self.row['name'], datetime.fromtimestamp(self.row['start_time']).date(), self.host)
                sender.event_created.connect(created)
                for card in cards: sender.attach(card)
                self._due_senders.append(sender)
            section.set_scale(self.host.SUMMARY_SCALES[getattr(self.host, '_summary_scale_index', 1)])
            self._summary_sections.append(section)
            content.addWidget(section)
        content.addStretch(); scroll.setWidget(body); layout.addWidget(scroll, 1)

    def _make_summary_action(self):
        button = QToolButton()
        button.setText('Summary actions ▾')
        button.setPopupMode(QToolButton.InstantPopup)
        button.setStyleSheet(quiet_action_qss("QToolButton") +
                             "QToolButton::menu-indicator { image: none; width: 0px; }")
        button.setMenu(self.summary_menu(button))
        return button

    def summary_menu(self, parent):
        menu = QMenu(parent)
        templates = menu.addMenu('Template')
        resolved = self.db.resolve_summary_template(self.sid)
        if self._template_id is None: self._template_id = resolved['id']
        for row in self.db.list_templates():
            action = templates.addAction(row['name']); action.setCheckable(True); action.setChecked(row['id'] == self._template_id)
            action.triggered.connect(lambda _=False, tid=row['id']: self.select_template(tid, templates))
            action.setData(row['id'])
        regenerate = menu.addAction('Regenerate…', self.regenerate)
        regenerate.setToolTip('Uses your configured AI provider and the selected template.')
        previous = menu.addAction('Previous version', self.previous_summary)
        def prepare():
            regenerate.setEnabled(not self._summary_busy)
            previous.setEnabled(self.db.get_previous_summary(self.sid) is not None)
            for action in templates.actions(): action.setChecked(action.data() == self._template_id)
        menu.aboutToShow.connect(prepare)
        reading = menu.addMenu('Reading')
        reading.addAction('Expand all', lambda: self.summary_reading('expand'))
        reading.addAction('Collapse all', lambda: self.summary_reading('collapse'))
        reading.addAction('Larger text', lambda: self.summary_reading('larger'))
        reading.addAction('Smaller text', lambda: self.summary_reading('smaller'))
        menu.addSeparator()
        menu.addAction('Export…', lambda: self.host._export_session(self.row, self.host))
        menu.addAction('Action items', lambda: self.host._open_action_items(self.sid, self.row['name'], self.host))
        return menu

    def summary_reading(self, action):
        if self.pages.currentWidget() is self.overview:
            self.open_source('Summary')
        sections = getattr(self, '_summary_sections', [])
        if action in ('expand', 'collapse'):
            for section in sections: section.set_expanded(action == 'expand')
        else:
            index = max(0, min(len(self.host.SUMMARY_SCALES) - 1, getattr(self.host, '_summary_scale_index', 1) + (1 if action == 'larger' else -1)))
            self.host._summary_scale_index = index
            for section in sections: section.set_scale(self.host.SUMMARY_SCALES[index])

    def select_template(self, tid, menu):
        self._template_id = tid
        for action in menu.actions(): action.setChecked(action.data() == tid)

    def regenerate(self):
        if self._summary_busy: return
        host, sid = self.host, self.sid
        host.sessions_explorer._mark_busy(sid, 'summary_chip', 'Summarizing')
        self._summary_busy = True; self.refresh()
        if self.pages.currentWidget() is not self.overview: self.open_source('Summary')
        def done(_result, error):
            def apply():
                from shiboken6 import isValid
                host.sessions_explorer._clear_busy(sid)
                if not isValid(self): return
                self._summary_busy = False
                if error: QMessageBox.warning(self.host, 'Summary', f'Could not generate summary: {error}')
                self.refresh()
                if self.pages.currentWidget() is not self.overview: self.open_source('Summary')
            self.host._post_to_ui(apply)
        try:
            tid = self._template_id
            self.host.session_manager.submit_job(f'regenerate summary for session {self.sid}', lambda: self.host.session_manager.summarize_with_template(self.sid, tid), done)
        except Exception as error: done(None, error)

    def previous_summary(self):
        try:
            self.db.swap_previous_summary(self.sid)
            from ...rag.indexer import index_session_content
            self.host.session_manager.submit_job(f'index summary for session {self.sid}', lambda: index_session_content(self.db, self.sid), lambda *_: None)
        except Exception as error:
            QMessageBox.warning(self.host, 'Summary', f'Could not switch or re-index the summary: {error}')
        self.refresh()
        if self.pages.currentWidget() is not self.overview: self.open_source('Summary')
