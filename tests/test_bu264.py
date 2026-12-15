"""Presentation survives service persistence, schema upgrade and actual chat reload."""
import asyncio

import pytest

from src.assistant.answer_modes import TRANSCRIPT_EVIDENCE, agent_registry
from src.assistant.service import AssistantAnswerService
from src.assistant.session_resolver import ResolutionResult, ScopeResolution
from src.storage.database import Database, SCHEMA_VERSION
from src.app.pixel_widgets import bubble_of_row
from test_bu260 import app, base_app, host, EXAMPLE, gui_for_inline_pills


@pytest.mark.parametrize('asynchronous', [False, True])
@pytest.mark.parametrize('builtin', [False, True])
def test_dispatch_persists_style_and_reloads(host, app, monkeypatch, asynchronous, builtin):
    db = host.session_manager.db
    service = AssistantAnswerService(db)
    registry = agent_registry({})
    registry['custom'] = dict(registry['concise_helper'], presentation=None)
    service.set_answer_modes(registry)
    monkeypatch.setattr(service._resolver, 'resolve', lambda **kw: ResolutionResult(ScopeResolution.CURRENT_SESSION))
    monkeypatch.setattr(service, '_needs_session_context', lambda *args: False)
    monkeypatch.setattr(service, '_retrieve_context', lambda *args: ('', '', False))
    monkeypatch.setattr(service, '_build_messages', lambda *args, **kw: [])
    monkeypatch.setattr(service, '_call_openrouter', lambda *args, **kw: EXAMPLE)

    async def reply(*args, **kwargs):
        return EXAMPLE

    monkeypatch.setattr(service, '_call_openrouter_async', reply)
    options = dict(question='Keep the evidence style', agent_id='concise_helper' if builtin else 'custom')
    response = asyncio.run(service.ask_async(**options)) if asynchronous else service.ask(**options)
    assert response.success, response.error
    saved = db.get_messages(response.conversation_id)
    assert saved[0]['presentation'] is None
    assert saved[1]['content'] == EXAMPLE
    assert saved[1]['presentation'] == (TRANSCRIPT_EVIDENCE if builtin else None)
    for _ in range(2):
        host._load_conversation(response.conversation_id)
        rows = [host._answer_layout.itemAt(i).widget() for i in range(host._answer_layout.count())]
        answer = next(row for row in rows if row and row.property('role') == 'assistant')
        html = bubble_of_row(answer).label.text()
        assert html.count('data:image/png;base64,') == (3 if builtin else 0)
        assert ('<i>“We’ll' in html) == builtin
        # Leave the conversation before loading again.
        host._clear_conversation_view()


def test_upgrade_retains_old_rows_and_new_style_after_connection_reopen(tmp_path):
    path = tmp_path / 'messages.db'
    db = Database(str(path)); db.connect()
    cid = db.create_conversation(None, 'Old conversation')
    mid = db.add_message(cid, 'assistant', 'Legacy wording')
    old = db.get_messages(cid)[0]
    # Recreate the pre-BU264 messages table in an otherwise real version-18 DB.
    db.connection.execute('ALTER TABLE assistant_messages DROP COLUMN presentation')
    db.connection.execute('PRAGMA user_version = 18')
    db.connection.commit(); db.disconnect()
    db = Database(str(path)); db.connect()
    restored = db.get_messages(cid)[0]
    assert restored['id'] == mid and restored['content'] == old['content']
    assert restored['timestamp'] == old['timestamp'] and restored['presentation'] is None
    assert db.connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
    db.add_message(cid, 'assistant', EXAMPLE, presentation=TRANSCRIPT_EVIDENCE)
    db.add_message(cid, 'user', 'Question', presentation=TRANSCRIPT_EVIDENCE)
    db.disconnect()
    db = Database(str(path)); db.connect()
    rows = db.get_messages(cid)
    assert rows[1]['presentation'] == TRANSCRIPT_EVIDENCE
    assert rows[2]['presentation'] is None
    db.disconnect()
