"""BU190: folders in the interface and folder-wide questions."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton, QWidget

from src.app import window as window_module
from src.app.start_session_popover import StartSessionPopover
from src.app.window import (
    SESSION_MIME, AssistantQueryThread, FolderSidebar, MainWindow, fill_folder_sidebar,
    folder_label, parse_tag_names, scope_folder_id, session_in_folder,
)
from src.assistant.service import AssistantAnswerService
from src.rag import router
from src.storage.database import Database


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db():
    database = Database(':memory:')
    database.connect()
    yield database
    database.disconnect()


class _NoEmbeddings:
    is_available = False
    model_id = None
    dim = 384


def _lecture(db, name, folder_id=None, days=0):
    sid = db.create_session(name, datetime(2026, 11, 1) + timedelta(days=days))
    db.upsert_session_profile(sid, f"{name}: integrals and integration by parts",
                              keywords="integrals, integration")
    if folder_id is not None:
        db.set_session_folder(sid, folder_id)
    return sid


@pytest.fixture
def lexical_router(monkeypatch):
    monkeypatch.setattr(router, 'get_embedding_service', lambda: _NoEmbeddings())
    router.invalidate_profile_cache()
    yield
    router.invalidate_profile_cache()


# --- router -------------------------------------------------------------------

def test_router_respects_folder_restriction(db, lexical_router):
    calculus = db.create_folder('Calculus II', kind='course')
    other = db.create_folder('Physics', kind='course')
    inside = _lecture(db, 'Calculus lecture', calculus)
    elsewhere = _lecture(db, 'Physics lecture', other, days=1)
    unfiled = _lecture(db, 'Unfiled lecture', days=2)

    everywhere = {r.session_id for r in router.route_sessions(db, 'integrals', k=5)}
    assert {inside, elsewhere, unfiled} <= everywhere

    scoped = router.route_sessions(db, 'integrals', k=5, folder_id=calculus)
    assert [r.session_id for r in scoped] == [inside]


def test_router_empty_folder_routes_nothing(db, lexical_router):
    empty = db.create_folder('Empty')
    _lecture(db, 'Calculus lecture')
    assert router.route_sessions(db, 'integrals', folder_id=empty) == []


# --- assistant service ----------------------------------------------------------

def _service(db):
    service = AssistantAnswerService.__new__(AssistantAnswerService)
    service._db = db
    service._tools = SimpleNamespace(search_everything=lambda *a, **k: [])
    return service


def test_folder_scope_never_cites_sessions_outside_the_folder(db, monkeypatch):
    folder = db.create_folder('Calculus II')
    inside = _lecture(db, 'Inside', folder)
    outside = _lecture(db, 'Outside', days=1)
    seen = {}

    def fake_route(_db, query, k=5, folder_id=None):
        seen['folder'] = folder_id
        return []

    def fake_build(_db, query, routed, archive=(), terms=()):
        seen['archive'] = {c['session_id'] for c in archive}
        return "(No relevant context"

    # Patch the globals the method really uses: another test module can leave a
    # second copy of src.assistant.service in sys.modules.
    scope = AssistantAnswerService._get_all_sessions_context.__globals__
    monkeypatch.setitem(scope, 'route_sessions', fake_route)
    monkeypatch.setitem(scope, 'build_routed_session_context', fake_build)
    monkeypatch.setitem(scope, 'find_archive_chunks', lambda _db, terms: [
        {'session_id': inside, 'content': 'a'}, {'session_id': outside, 'content': 'b'}])
    monkeypatch.setitem(scope, 'archive_session',
                        lambda _db, sid: {'session_id': sid, 'session_name': str(sid), 'start_time': 0})
    legacy = []
    service = _service(db)
    service._get_all_sessions_context_legacy = lambda q: legacy.append(q) or "legacy"
    service._previous_turns = lambda _cid: []
    service._folder_id = folder

    context = service._get_all_sessions_context('integrals')
    assert seen == {'folder': folder, 'archive': {inside}}
    assert {s['session_id'] for s in service._last_routed_sessions} == {inside}
    assert legacy == [] and 'folder' in context


def test_ask_async_resets_folder_scope(db):
    service = _service(db)
    service._folder_id = 7
    service._resolver = SimpleNamespace(resolve=lambda **_k: (_ for _ in ()).throw(RuntimeError))
    import asyncio
    with pytest.raises(RuntimeError):
        asyncio.run(service.ask_async('q'))
    assert service._folder_id is None


def test_query_thread_passes_folder_only_when_set(qapp):
    calls = []

    class Service:
        async def ask_async(self, **kwargs):
            calls.append(kwargs)
            return "ok"

    for folder_id in (None, 3):
        thread = AssistantQueryThread(Service(), 'q', 'agent', 'any_session', None, None, None,
                                      folder_id=folder_id)
        thread.run()
    assert 'folder_id' not in calls[0]
    assert calls[1]['folder_id'] == 3


# --- helpers ------------------------------------------------------------------

def test_helpers():
    assert parse_tag_names(' exam, #Integrals ,, Exam ,') == ['exam', 'Integrals']
    assert scope_folder_id('folder:12') == 12
    assert scope_folder_id('any') is None and scope_folder_id(None) is None
    assert session_in_folder({'folder_id': None}, 'unfiled')
    assert session_in_folder({'folder_id': 4}, 'all')
    assert session_in_folder({'folder_id': 4}, 4) and not session_in_folder({'folder_id': 4}, 5)
    assert folder_label({'name': 'Calc', 'icon': '📚'}) == '📚 Calc'
    assert folder_label({'name': 'Calc', 'icon': None}).endswith(' Calc')


# --- window behaviour ---------------------------------------------------------

def _host(db, prefs=None):
    prefs = {} if prefs is None else prefs
    host = SimpleNamespace(
        session_manager=SimpleNamespace(db=db, get_active_session=lambda: None),
        _get_preference=lambda key, default=None: prefs.get(key, default),
        _set_preference=prefs.__setitem__,
        _all_sessions_dialog=None,
        _on_status_update=lambda *a, **k: None,
        prefs=prefs,
    )
    for name in ('_list_folders', '_new_session_folder_id', '_session_tag_map',
                 '_apply_session_tags', '_refresh_folder_scope_items',
                 '_on_folders_changed', '_file_new_session', '_delete_folder'):
        setattr(host, name, getattr(MainWindow, name).__get__(host))
    return host


def test_tags_are_applied_and_mapped(db):
    host = _host(db)
    sid = db.create_session('Lecture', datetime.now())
    db.create_tag('Exam')
    host._apply_session_tags(sid, ['exam', 'integrals'])
    assert sorted(t['name'] for t in db.list_tags(sid)) == ['Exam', 'integrals']
    host._apply_session_tags(sid, ['integrals'])
    assert [t['name'] for t in host._session_tag_map()[sid]] == ['integrals']
    assert len(db.list_tags()) == 2  # removing from a session keeps the tag


def test_folder_sidebar_counts_and_drop(db, qapp):
    host = _host(db)
    folder = db.create_folder('Calculus II', color='#cc8866', icon='📚', kind='course')
    filed = db.create_session('A', datetime.now())
    db.set_session_folder(filed, folder)
    db.create_session('B', datetime.now())
    sidebar = FolderSidebar()
    sessions = db.list_sessions()
    assert fill_folder_sidebar(sidebar, db.list_folders(), sessions, folder) == folder
    labels = [sidebar.item(i).text() for i in range(sidebar.count())]
    assert labels == ['All sessions  (2)', 'Unfiled  (1)', '📚 Calculus II  (1)']
    assert fill_folder_sidebar(sidebar, db.list_folders(), sessions, 999) == 'all'

    dropped = []
    sidebar.session_dropped.connect(lambda sid, fid: dropped.append((sid, fid)))
    sidebar.resize(190, 200)
    mime = QMimeData()
    mime.setData(SESSION_MIME, b'5')
    for row, expected in ((1, None), (2, folder)):
        pos = QPointF(sidebar.visualItemRect(sidebar.item(row)).center())
        sidebar.dropEvent(QDropEvent(pos, Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier))
        assert dropped[-1] == (5, expected)
    pos = QPointF(sidebar.visualItemRect(sidebar.item(0)).center())
    sidebar.dropEvent(QDropEvent(pos, Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier))
    assert len(dropped) == 2  # dropping on "All sessions" does nothing


def test_delete_folder_keeps_sessions_after_confirmation(db, qapp, monkeypatch):
    host = _host(db)
    host._on_folders_changed = lambda: None
    folder = db.create_folder('Calculus II')
    sid = db.create_session('Lecture', datetime.now())
    db.set_session_folder(sid, folder)
    answers = iter([window_module.QMessageBox.Cancel, window_module.QMessageBox.Yes])
    monkeypatch.setattr(window_module.QMessageBox, 'question', lambda *a, **k: next(answers))
    assert host._delete_folder(None, db.get_folder(folder)) is False
    assert db.get_folder(folder) is not None
    assert host._delete_folder(None, db.get_folder(folder)) is True
    assert db.get_folder(folder) is None
    assert db.get_session(sid)['folder_id'] is None


def test_new_session_is_filed_and_folder_remembered(db):
    prefs = {}
    host = _host(db, prefs)
    folder = db.create_folder('Calculus II')
    sid = db.create_session('Lecture', datetime.now())
    host.session_manager.get_active_session = lambda: SimpleNamespace(id=sid)
    host._file_new_session(folder)
    assert db.get_session(sid)['folder_id'] == folder
    assert host._new_session_folder_id() == folder
    db.delete_folder(folder)
    assert host._new_session_folder_id() is None  # a deleted default falls back to Unfiled


def test_scope_combo_gains_folder_items(db, qapp):
    host = _host(db)
    changed = []
    host._on_scope_changed = changed.append
    combo = QComboBox()
    combo.addItem("Specific Session", "current")
    combo.addItem("Any Session", "any")
    combo.setCurrentIndex(1)
    host.scope_combo = combo
    host._refresh_folder_scope_items()
    assert combo.count() == 3 and not combo.model().item(2).isEnabled()

    folder = db.create_folder('Calculus II', icon='📚')
    host._refresh_folder_scope_items()
    assert combo.itemText(2) == 'Folder: 📚 Calculus II'
    combo.setCurrentIndex(2)
    assert scope_folder_id(combo.currentData()) == folder

    db.delete_folder(folder)
    host._refresh_folder_scope_items()
    assert combo.currentData() == 'any' and changed == [1]


# --- start pop-up -------------------------------------------------------------

def _popover(folders, folder_id=None):
    parent = QWidget()
    anchor = QPushButton(parent)
    popover = StartSessionPopover(parent, anchor, lambda fn, done: None,
                                  folders=folders, folder_id=folder_id)
    return parent, popover


def test_start_popover_folder_picker(qapp):
    parent, popover = _popover([])
    assert popover._folder_row.isHidden()
    assert popover.selected_folder_id() is None

    parent, popover = _popover([(4, '📚 Calculus II'), (7, '💼 Acme')], folder_id=7)
    assert not popover._folder_row.isHidden()
    assert popover.selected_folder_id() == 7
    popover.folder_combo.setCurrentIndex(0)
    assert popover.selected_folder_id() is None

    _parent, popover = _popover([(4, 'x')], folder_id=99)  # gone: Unfiled
    assert popover.selected_folder_id() is None


# --- Settings -----------------------------------------------------------------

def test_settings_general_has_folder_choices(db, qapp):
    from PySide6.QtWidgets import QLabel
    from tests.test_bu128 import SettingsHarness, _no_key

    folder = db.create_folder('Calculus II', icon='📚')
    prefs = {'new_session_folder_id': folder}
    win = SettingsHarness()
    win._get_preference = lambda key, default=None: prefs.get(key, default)
    win._set_preference = prefs.__setitem__
    win.session_manager = SimpleNamespace(db=db)
    with _no_key():
        dialog = window_module.SpeakerSettingsDialog(win)
    texts = {label.text() for label in dialog.findChildren(QLabel)}
    assert {"Default folder for new sessions", "Show tags on session cards", "Folders"} <= texts
    combo = next(c for c in dialog.findChildren(QComboBox)
                 if c.accessibleName() == "Default folder for new sessions")
    assert combo.currentData() == folder
    combo.setCurrentIndex(0)
    assert prefs['new_session_folder_id'] is None
    dialog.deleteLater()
    win.deleteLater()


# --- All Sessions window ------------------------------------------------------

def test_all_sessions_folder_sidebar_and_tag_chips_filter_cards(qapp, monkeypatch):
    from unittest.mock import MagicMock
    from PySide6.QtWidgets import QDialog, QToolButton

    def session(sid, folder_id):
        return {'id': sid, 'name': f's{sid}', 'status': 'stopped', 'origin': 'text',
                'transcription_status': 'transcribed', 'summary_status': 'none',
                'start_time': 1700000000, 'end_time': 1700000000, 'folder_id': folder_id}

    host = MagicMock()
    host._ALL_SESSIONS_DIALOG_QSS = ''
    host._all_sessions_window_size = None
    host._all_sessions_folder = 'all'
    host._ALL_SESSIONS_FILTERS = MainWindow._ALL_SESSIONS_FILTERS
    host._live_session_state.return_value = None
    host._load_sessions_for_browser.return_value = [session(1, 4), session(2, None), session(3, 4)]
    host._list_folders.return_value = [{'id': 4, 'name': 'Calculus II', 'icon': '📚',
                                        'color': '#cc8866', 'kind': 'course'}]
    host._session_tag_map.return_value = {3: [{'id': 9, 'name': 'exam'}]}
    host._get_preference.side_effect = lambda key, default=None: default
    host._add_tag_chips = MainWindow._add_tag_chips.__get__(host)
    host._session_card_meta.return_value = ''
    host._session_day_label.return_value = 'Today'
    host._build_session_actions_menu.return_value = None
    captured = []

    class FakeDialog(QDialog):
        def __init__(self, parent=None):
            super().__init__()

        def exec(self):
            captured.append(self)
            return 0

    monkeypatch.setattr(window_module, 'QDialog', FakeDialog)
    MainWindow._show_all_sessions_window(host)
    dialog = captured[0]
    sidebar = dialog.findChild(FolderSidebar)
    listed = lambda: {sid for sid in (1, 2, 3) if dialog._card_for(sid) is not None}

    assert sidebar.count() == 3 and listed() == {1, 2, 3}
    sidebar.setCurrentRow(2)  # Calculus II
    assert listed() == {1, 3}
    assert host._all_sessions_folder == 4

    chip = next(b for b in dialog._card_for(3).findChildren(QToolButton) if b.text() == '#exam')
    chip.click()
    assert listed() == {3}
    sidebar.setCurrentRow(1)  # Unfiled and #exam: nothing
    assert listed() == set()
    sidebar.setCurrentRow(0)
    assert listed() == {3}
