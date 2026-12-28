"""Restart a real test window while capturing at the 60 FPS target."""
import sys
import subprocess
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QSettings,QTemporaryDir,Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtTest import QTest
import shiboken6
from main import Controller,STYLE

def wait(check):
    end = time.monotonic()+15
    while not check():
        assert time.monotonic()<end, out.preview.message
        QTest.qWait(40)

app = QApplication([])
app.setStyleSheet(STYLE)
folder = QTemporaryDir()
profile = QWebEngineProfile(app)
c = Controller(profile,QSettings(folder.filePath('run.ini'),QSettings.IniFormat),False)
c.overlay.hide()
out = c.recording
c.preferences.fps.setCurrentIndex(1)
c.preferences.retry.setChecked(True)
out.show()
try:
    for i in range(2):
        counter = Path(folder.filePath(str(i)+'.txt'))
        fixture = subprocess.Popen([sys.executable,'tests/smoke.py','--fixture',str(counter)])
        try:
            handle = counter.with_suffix('.hwnd')
            wait(lambda:handle.exists() and handle.stat().st_size)
            hwnd = int(handle.read_text())
            if not i:
                assert out.start_capture(hwnd,'window')
            wait(lambda:out.capture_hwnd==hwnd and out.preview.image is not None)
            assert out.timer.interval()==16
        finally:
            fixture.terminate()
            fixture.wait(timeout=5)
        wait(lambda:out.retry_timer.isActive())
    out.stop_capture()
    assert not out.retry_timer.isActive()
    print('RESTART OK')
finally:
    c.close()
    for obj in (c.overlay,out,c,profile):
        shiboken6.delete(obj)
