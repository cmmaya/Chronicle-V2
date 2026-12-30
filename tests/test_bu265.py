"""Agenda event cards under the Chat composer (BU265)."""
from datetime import datetime, timedelta

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from src.app.workspace.agenda import AgendaCard, visible_card_count
from src.calendar_sync import agenda as model
from test_bu224 import app, host  # noqa: F401
from test_bu247 import NOW, BOGOTA, FakeProvider, agenda_host, ev  # noqa: F401


def midnight(days):
    return datetime.combine(NOW.date() + timedelta(days=days), datetime.min.time(), BOGOTA)


def test_all_day_flag_and_next_items_order():
    events = [ev('past', NOW - timedelta(hours=3)), ev('later', NOW + timedelta(hours=2)),
              ev('allday', midnight(0), 24 * 60), ev('now', NOW - timedelta(minutes=5)),
              ev('tomorrow', NOW + timedelta(days=1))] + \
             [ev(f'x{i}', NOW + timedelta(days=2, hours=i)) for i in range(8)]
    agenda = model.build_agenda([FakeProvider(events)], NOW, days=7)
    items = model.next_items(agenda, 4)
    assert [i.event.id for i in items] == ['now', 'allday', 'later', 'tomorrow']
    flags = {i.event.id: i.all_day for d in agenda.days for i in d.items}
    assert flags['allday'] and not flags['now']
    assert len(model.next_items(agenda, 4)) == 4
    assert model.next_items(model.build_agenda([FakeProvider()], NOW, days=7)) == []


def test_responsive_count():
    assert [visible_card_count(w) for w in (900, 740, 600, 400)] == [4, 4, 3, 2]


def test_cards_capped_ordered_and_list_without_empty_days(agenda_host, app):  # noqa: F811
    host, provider, _ = agenda_host
    provider._events = [ev('next', NOW + timedelta(hours=3), title='Review'),
                        ev('now', NOW - timedelta(minutes=5), title='Standup'),
                        ev('cena', midnight(2), 24 * 60, title='Cena navideña')] + \
                       [ev(f'x{i}', NOW + timedelta(days=4, hours=i)) for i in range(10)]
    host._refresh_chat_agenda()
    panel = host.chat_agenda
    cards = panel.card_widgets()
    assert len(cards) == 4 and [c.item.event.id for c in cards[:3]] == ['now', 'next', 'cena']
    assert cards[0].state_mark() == 'Now' and not cards[0].start_button.isHidden()
    assert cards[2].when_label.text().startswith('All day ·')
    panel.resize(400, 200); panel._fit_cards()
    assert len(panel.visible_cards()) == 2
    panel.resize(620, 200); panel._fit_cards()
    assert len(panel.visible_cards()) == 3
    assert panel.list_box.isHidden()
    panel.toggle_button.click()
    assert panel.expanded and not panel.list_box.isHidden()
    assert panel.day_headers() == ['Today', model.day_label(midnight(2).date(), NOW.date()),
                                   model.day_label(midnight(4).date(), NOW.date())]
    cena = [r for r in panel.row_widgets() if r.item.event.id == 'cena'][0]
    assert cena.when_label.text() == 'All day'
    assert '00:00–00:00' not in ' '.join(r.when_label.text() for r in panel.row_widgets())
    buttons = [b.text() for b in panel.findChildren(QPushButton) if not b.isHidden()]
    assert not any(t.startswith('Prepare') or t.startswith('Open') for t in buttons)
    panel.toggle_button.click()
    assert panel.list_box.isHidden()


def test_click_prepares_once_and_opens(agenda_host, app):  # noqa: F811
    host, provider, manager = agenda_host
    provider._events = [ev('next', NOW + timedelta(hours=3), title='Review')]
    host._refresh_chat_agenda()
    card = host.chat_agenda.card_widgets()[0]
    QTest.mouseClick(card, Qt.LeftButton)
    linked = manager.db.get_calendar_session('google', 'me@example.com', 'primary:next')
    assert linked is not None and host.session_overview.sid == linked['id']
    host._refresh_chat_agenda(fetch=False)
    card = host.chat_agenda.card_widgets()[0]
    assert card.state_mark() == 'Prepared'
    card.setFocus()
    QTest.keyClick(card, Qt.Key_Return)
    QTest.keyClick(card, Qt.Key_Space)
    assert manager.db.get_calendar_session('google', 'me@example.com', 'primary:next')['id'] == linked['id']
    assert host.session_overview.sid == linked['id']


def test_start_and_already_recording(agenda_host, app):  # noqa: F811
    host, provider, manager = agenda_host
    provider._events = [ev('now', NOW - timedelta(minutes=5), title='Standup'),
                        ev('overlap', NOW - timedelta(minutes=1), title='Overlap')]
    host._refresh_chat_agenda()
    cards = {c.item.event.id: c for c in host.chat_agenda.card_widgets()}
    cards['now'].start_button.click()
    assert manager.get_active_session().name == 'Standup'
    host._refresh_chat_agenda(fetch=False)
    cards = {c.item.event.id: c for c in host.chat_agenda.card_widgets()}
    assert cards['now'].state_mark() == 'Recorded' and cards['now'].start_button.isHidden()
    assert cards['overlap'].start_button.isHidden() and not cards['overlap'].recording_label.isHidden()
    assert isinstance(cards['now'], AgendaCard)


def test_agenda_waits_for_session_manager(agenda_host, monkeypatch):
    host, provider, _ = agenda_host
    provider._events = [ev('startup', NOW + timedelta(minutes=10))]
    manager = host.session_manager
    monkeypatch.setattr(host, 'session_manager', None)
    # This is the actual startup ordering: agenda widgets exist before the DB.
    host._refresh_chat_agenda()
    monkeypatch.setattr(host, 'session_manager', manager)
    host._refresh_chat_agenda()
    assert [c.item.event.id for c in host.chat_agenda.card_widgets()] == ['startup']
