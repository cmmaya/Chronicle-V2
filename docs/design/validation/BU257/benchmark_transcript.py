from datetime import timedelta
from time import perf_counter
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from src.app import theme
theme.activate("light")
from test_bu250 import START, app, host, setup_overview, chunk, tone, wait_for

def test_bench(app, host, monkeypatch, tmp_path):
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    for i in range(120):
        chunk(path, "mic", i * 350, tone(240 + i))
    for i in range(1200):
        overview.db.add_transcript(overview.sid, START + timedelta(seconds=i * 35),
                                  ('A speaker explains a detail from the meeting. ' * 5).strip(),
                                  'mic' if i % 2 else 'system')
    host.resize(1100, 730)
    host._show_workspace('chat')
    app.processEvents()
    previous = perf_counter()
    gaps = []
    def tick():
        nonlocal previous
        now = perf_counter()
        gaps.append((now - previous) * 1000)
        previous = now
    timer = QTimer(interval=10)
    timer.timeout.connect(tick)
    timer.start()
    start = perf_counter()
    host._select_session_by_id(overview.sid)
    host.dock_workspace.apply(['Transcript'])
    app.processEvents()
    opened = perf_counter()
    QTest.qWait(30)
    open_stall = max(gaps)
    gaps.clear()
    wait_for(host._dock_playback.seek.isEnabled)
    ready = perf_counter()
    start_resize = perf_counter()
    widths = range(840, 1040, 20)
    resize_times = []
    for width in widths:
        t = perf_counter()
        host.resize(width, 670)
        app.processEvents()
        resize_times.append((perf_counter()-t)*1000)
        QTest.qWait(12)
    print('open_ms', round((opened-start)*1000,1), 'open_heartbeat_ms', round(open_stall,1),
          'waveform_ready_ms', round((ready-start)*1000,1), 'post_open_heartbeat_ms', round(max(gaps),1),
          'max_resize_ms',round(max(resize_times),1), 'mean_resize_ms',round(sum(resize_times)/len(resize_times),1),
          'rows', host._transcription_layout.count()-1)
