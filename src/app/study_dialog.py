"""Study mode window (BU199): generate and use study material for a lecture or course folder."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape
import logging

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTabWidget, QTextBrowser,
    QVBoxLayout, QWidget,
)

from ..study import generator

logger = logging.getLogger(__name__)

_TAB_INDEX = {kind: index for index, (kind, _label) in enumerate(generator.OUTPUTS)}


def _source_html(item):
    """'Lecture · 10:14:05 · Slide' links for one study item."""
    links = [f'<a href="moment:{item["session_id"]}:{item["timestamp"]}">'
             f'{escape(item.get("session_name") or "Lecture")} · {escape(item["time"])}</a>']
    if item.get("screenshot_id") is not None:
        links.append(f'<a href="shot:{item["screenshot_id"]}">Slide</a>')
    return " · ".join(links)


class FlashcardReview(QWidget):
    """Flip through flashcards and mark each one "Knew it" or "Didn't know"."""

    def __init__(self, on_link, on_review, parent=None):
        super().__init__(parent)
        self.cards, self.reviews, self.index, self.flipped = [], {}, 0, False
        self._on_review = on_review
        layout = QVBoxLayout(self)
        self.progress = QLabel()
        self.card = QLabel()
        self.card.setWordWrap(True)
        self.card.setAlignment(Qt.AlignCenter)
        self.card.setMinimumHeight(140)
        self.card.setFrameShape(QFrame.Box)
        self.card.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.source = QLabel()
        self.source.setTextFormat(Qt.RichText)
        self.source.linkActivated.connect(on_link)
        layout.addWidget(self.progress)
        layout.addWidget(self.card, 1)
        layout.addWidget(self.source)
        row = QHBoxLayout()
        self.previous_button = QPushButton("◀ Previous")
        self.flip_button = QPushButton("Flip")
        self.flip_button.setToolTip("Show the other side of the card.")
        self.knew_button = QPushButton("Knew it")
        self.missed_button = QPushButton("Didn't know")
        self.next_button = QPushButton("Next ▶")
        for button in (self.previous_button, self.flip_button, self.knew_button,
                       self.missed_button, self.next_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.previous_button.clicked.connect(lambda: self.show_card(self.index - 1))
        self.next_button.clicked.connect(lambda: self.show_card(self.index + 1))
        self.flip_button.clicked.connect(self.flip)
        self.knew_button.clicked.connect(lambda: self.mark(True))
        self.missed_button.clicked.connect(lambda: self.mark(False))
        self.set_cards([], {})

    def set_cards(self, cards, reviews):
        self.cards, self.reviews = list(cards), dict(reviews)
        self.show_card(0)

    def show_card(self, index):
        has = bool(self.cards)
        self.index = max(0, min(index, len(self.cards) - 1)) if has else 0
        self.flipped = False
        for button in (self.flip_button, self.knew_button, self.missed_button):
            button.setEnabled(has)
        self.previous_button.setEnabled(has and self.index > 0)
        self.next_button.setEnabled(has and self.index < len(self.cards) - 1)
        self._render()

    def flip(self):
        self.flipped = not self.flipped
        self._render()

    def mark(self, knew):
        if not self.cards:
            return
        card = self.cards[self.index]
        self.reviews[card["id"]] = {"knew": knew}
        self._on_review(card["id"], knew)
        if self.index < len(self.cards) - 1:
            self.show_card(self.index + 1)
        else:
            self._render()

    def _render(self):
        if not self.cards:
            self.progress.setText("No flashcards yet. Tick Flashcards and click Generate.")
            self.card.setText("")
            self.source.setText("")
            return
        card = self.cards[self.index]
        knew = sum(1 for c in self.cards if self.reviews.get(c["id"], {}).get("knew") is True)
        missed = sum(1 for c in self.cards if self.reviews.get(c["id"], {}).get("knew") is False)
        self.progress.setText(f"Card {self.index + 1} of {len(self.cards)} · "
                              f"Knew {knew} · Didn't know {missed}")
        self.card.setText(card["back"] if self.flipped else card["front"])
        self.flip_button.setText("Show question" if self.flipped else "Flip")
        self.source.setText(_source_html(card))


class StudyDialog(QDialog):
    """Generate a study guide, flashcards, practice questions and key terms
    for one lecture or a folder, and use them with links back to the lectures."""

    def __init__(self, db, *, session_id=None, folder_id=None, prefs=None, store=None,
                 call=None, on_open_session=None, on_open_screenshot=None, parent=None):
        super().__init__(parent)
        self.db, self.session_id, self.folder_id = db, session_id, folder_id
        self.settings = generator.preferences(prefs)
        self.store = store or generator.StudyStore()
        self.key = generator.StudyStore.key(session_id, folder_id)
        self._call = call
        self._on_open_session = on_open_session
        self._on_open_screenshot = on_open_screenshot
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="study")
        self._job = None
        self._poll = QTimer(self, interval=100)
        self._poll.timeout.connect(self._collect)
        self.resize(760, 640)

        if folder_id is not None:
            folder = db.get_folder(folder_id) or {}
            name = folder.get("name") or "Folder"
        else:
            name = (db.get_session(session_id) or {}).get("name") or "Lecture"
        self.setWindowTitle(f"Study — {name}")
        layout = QVBoxLayout(self)
        intro = QLabel("Turn this " + ("course folder" if folder_id is not None else "lecture")
                       + " into study material. Uses the AI service from Settings → AI. "
                       "Every item links to the lecture moment and slide it came from.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.lectures = None
        if folder_id is not None:
            layout.addWidget(QLabel("Lectures to include:"))
            self.lectures = QListWidget()
            self.lectures.setMaximumHeight(130)
            self.lectures.setToolTip("Untick lectures to leave them out.")
            sessions, chosen = generator.folder_sessions(db, folder_id,
                                                         self.settings["folder_sessions"])
            saved = set(self.store.load(self.key).get("session_ids") or chosen)
            for session in sessions:
                item = QListWidgetItem(session.get("name") or f"Session {session['id']}")
                item.setData(Qt.UserRole, session["id"])
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if session["id"] in saved else Qt.Unchecked)
                self.lectures.addItem(item)
            layout.addWidget(self.lectures)

        options = QHBoxLayout()
        self.output_checks = {}
        for kind, label in generator.OUTPUTS:
            check = QCheckBox(label)
            check.setChecked(True)
            self.output_checks[kind] = check
            options.addWidget(check)
        options.addStretch(1)
        self.generate_button = QPushButton("Generate")
        self.generate_button.setToolTip("Ask the AI to write the ticked study material.")
        self.generate_button.clicked.connect(self.generate)
        options.addWidget(self.generate_button)
        layout.addLayout(options)
        difficulty = dict((v, k) for k, v in generator.DIFFICULTIES)[self.settings["difficulty"]]
        settings_line = QLabel(
            f"{difficulty} · {self.settings['count']} questions/cards · "
            f"{self.settings['language'] or 'language of the lectures'} — "
            "change these in Settings → General (Study cards).")
        settings_line.setWordWrap(True)
        layout.addWidget(settings_line)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.tabs = QTabWidget()
        self.guide_view = self._browser()
        self.flashcards = FlashcardReview(self._open_link, self._record_review)
        self.export_button = QPushButton("Export to Anki (CSV)…")
        self.export_button.setToolTip("Save the flashcards as a CSV file that Anki can import.")
        self.export_button.clicked.connect(self.export_anki)
        cards_page = QWidget()
        cards_layout = QVBoxLayout(cards_page)
        cards_layout.addWidget(self.flashcards, 1)
        cards_layout.addWidget(self.export_button, 0, Qt.AlignRight)
        self.questions_area = QScrollArea()
        self.questions_area.setWidgetResizable(True)
        self.glossary_view = self._browser()
        for kind, label in generator.OUTPUTS:
            page = {"guide": self.guide_view, "flashcards": cards_page,
                    "questions": self.questions_area, "glossary": self.glossary_view}[kind]
            self.tabs.addTab(page, label)
        layout.addWidget(self.tabs, 1)

        self.data = self.store.load(self.key)
        self._show_data()
        if not any(self.data["items"].values()):
            self.status.setText("Nothing generated yet. Pick what you want and click Generate.")

    def _browser(self):
        view = QTextBrowser()
        view.setOpenLinks(False)
        view.anchorClicked.connect(lambda url: self._open_link(url.toString()))
        return view

    # -- Generation ---------------------------------------------------------------

    def selected_session_ids(self):
        if self.lectures is None:
            return [self.session_id]
        return [self.lectures.item(i).data(Qt.UserRole) for i in range(self.lectures.count())
                if self.lectures.item(i).checkState() == Qt.Checked]

    def generate(self):
        if self._job is not None:
            return False
        kinds = [kind for kind, check in self.output_checks.items() if check.isChecked()]
        session_ids = self.selected_session_ids()
        if not kinds:
            self.status.setText("Tick at least one kind of study material.")
            return False
        if not session_ids:
            self.status.setText("Tick at least one transcribed lecture. "
                                "Lectures appear here once they are transcribed.")
            return False
        settings, db, store, key, call = self.settings, self.db, self.store, self.key, self._call

        def run():
            try:
                result = generator.generate(db, session_ids, kinds, settings["difficulty"],
                                            settings["count"], settings["language"], call=call)
                return store.store_generated(key, result, session_ids, settings), result["errors"]
            finally:
                release = getattr(db, "release_thread_connection", None)
                if release is not None:
                    release()

        self.generate_button.setEnabled(False)
        self.status.setText("Writing study material… you can keep using Chronicle.")
        self._job = self._worker.submit(run)
        self._poll.start()
        return True

    def _collect(self):
        if self._job is None or not self._job.done():
            return
        future, self._job = self._job, None
        self._poll.stop()
        self.generate_button.setEnabled(True)
        error = future.exception()
        if error is not None:
            if not isinstance(error, generator.StudyError):
                logger.warning("Study material failed: %s", error)
                error = "Could not make study material. Check Settings → AI and try again."
            self.status.setText(str(error))
            return
        self.data, errors = future.result()
        self._show_data()
        names = dict(generator.OUTPUTS)
        self.status.setText("Done." if not errors else "Done, except: " + "; ".join(
            f"{names[kind]}: {message}" for kind, message in errors.items()))

    def is_busy(self):
        return self._job is not None

    # -- Display ------------------------------------------------------------------

    def _show_data(self):
        items = self.data["items"]
        self.guide_view.setHtml(self._list_html(items.get("guide", []), "heading", "text",
                                                "No study guide yet."))
        self.glossary_view.setHtml(self._list_html(items.get("glossary", []), "term",
                                                   "definition", "No key terms yet."))
        self.flashcards.set_cards(items.get("flashcards", []), self.data.get("reviews", {}))
        self.export_button.setEnabled(bool(items.get("flashcards")))
        self._show_questions(items.get("questions", []))

    @staticmethod
    def _list_html(items, title, body, empty):
        if not items:
            return f"<p>{escape(empty)}</p>"
        parts = []
        for item in items:
            text = escape(item[body]).replace("\n", "<br>")
            parts.append(f"<h3>{escape(item[title])}</h3><p>{text}</p>"
                         f"<p><small>{_source_html(item)}</small></p>")
        return "".join(parts)

    def _show_questions(self, questions):
        page = QWidget()
        layout = QVBoxLayout(page)
        if not questions:
            layout.addWidget(QLabel("No practice questions yet."))
        self.answer_buttons = []
        for number, item in enumerate(questions, 1):
            box = QFrame()
            box.setFrameShape(QFrame.StyledPanel)
            inner = QVBoxLayout(box)
            question = QLabel(f"{number}. {item['question']}")
            question.setWordWrap(True)
            answer = QLabel(item["answer"])
            answer.setWordWrap(True)
            answer.setTextInteractionFlags(Qt.TextSelectableByMouse)
            answer.hide()
            show = QPushButton("Show answer")
            show.setToolTip("Try answering first, then check.")

            def toggle(_=False, label=answer, button=show):
                label.setVisible(not label.isVisible())
                button.setText("Hide answer" if label.isVisible() else "Show answer")

            show.clicked.connect(toggle)
            source = QLabel(_source_html(item))
            source.setTextFormat(Qt.RichText)
            source.linkActivated.connect(self._open_link)
            inner.addWidget(question)
            inner.addWidget(show, 0, Qt.AlignLeft)
            inner.addWidget(answer)
            inner.addWidget(source)
            layout.addWidget(box)
            self.answer_buttons.append((show, answer))
        layout.addStretch(1)
        self.questions_area.setWidget(page)

    # -- Links, reviews, export -----------------------------------------------------

    def _open_link(self, href):
        kind, _, rest = str(href).partition(":")
        try:
            if kind == "shot":
                if self._on_open_screenshot is not None:
                    self._on_open_screenshot(int(rest))
            elif kind == "moment":
                session_id, _, timestamp = rest.partition(":")
                self.show_moment(int(session_id), int(timestamp))
        except ValueError:
            logger.warning("Unknown study link: %s", href)

    def show_moment(self, session_id, timestamp):
        """Show what was said at a lecture moment, with a way to open that session."""
        try:
            excerpt = " ".join(self.db.get_transcript_near_note(session_id, timestamp))[:900]
            name = (self.db.get_session(session_id) or {}).get("name") or "Lecture"
        except Exception:
            excerpt, name = "", "Lecture"
        box = QMessageBox(self)
        box.setWindowTitle("Lecture moment")
        box.setText(f"{name} · {datetime.fromtimestamp(timestamp).strftime('%H:%M:%S')}")
        box.setInformativeText(excerpt or "This part of the transcript is no longer available.")
        open_button = None
        if self._on_open_session is not None:
            open_button = box.addButton("Open session", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if open_button is not None and box.clickedButton() is open_button:
            self._on_open_session(session_id)

    def _record_review(self, card_id, knew):
        try:
            self.data = self.store.record_review(self.key, card_id, knew)
        except OSError:
            self.status.setText("Could not save your flashcard progress. Check the data folder.")

    def export_anki(self, path=None):
        cards = self.data["items"].get("flashcards", [])
        if not cards:
            return None
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Export flashcards to Anki",
                                                  "flashcards.csv", "CSV files (*.csv)")
            if not path:
                return None
        try:
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(generator.anki_csv(cards))
        except OSError as error:
            self.status.setText(f"Could not save the CSV file ({error}). Pick another folder.")
            return None
        self.status.setText(f"Saved {len(cards)} flashcards. In Anki: File → Import, pick the file.")
        return path

    def closeEvent(self, event):
        self._worker.shutdown(wait=False)
        super().closeEvent(event)


def add_study_settings(layout, window, card_class):
    """Settings → General cards for Study mode (BU199)."""
    prefs = generator.preferences(window._read_preferences())
    difficulty = QComboBox()
    for label, value in generator.DIFFICULTIES:
        difficulty.addItem(label, value)
    count = QSpinBox()
    count.setRange(3, 30)
    count.setValue(prefs["count"])
    count.valueChanged.connect(lambda value: window._set_preference("study_count", value))
    language = QComboBox()
    for value in generator.LANGUAGES:
        language.addItem(value or "Same as the lectures", value)
    sessions = QComboBox()
    for label, value in generator.FOLDER_SESSIONS:
        sessions.addItem(label, value)
    for control, key, current in ((difficulty, "study_difficulty", prefs["difficulty"]),
                                  (language, "study_language", prefs["language"]),
                                  (sessions, "study_folder_sessions", prefs["folder_sessions"])):
        control.setCurrentIndex(max(0, control.findData(current)))
        control.currentIndexChanged.connect(
            lambda _i, c=control, k=key: window._set_preference(k, c.currentData()))
    for title, detail, control in (
        ("Study difficulty", "How hard flashcards and practice questions are.", difficulty),
        ("Study questions", "How many flashcards and practice questions to write.", count),
        ("Study language", "The language of study material.", language),
        ("Study: lectures in a folder",
         "Which lectures of a course folder are ticked when you open Study; you can change them there.",
         sessions),
    ):
        control.setAccessibleName(title)
        layout.addWidget(card_class(title, detail, control))
