"""Capture two distinct Windows targets across scene transitions."""
import sys
from pathlib import Path
import time
import subprocess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import shiboken6
from PySide6.QtCore import QSettings,QTemporaryDir
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QWidget
from PySide6.QtWebEngineCore import QWebEngineProfile
from main import Controller,STYLE

app = QApplication([])
if '--targets' in sys.argv:
    windows = []
    for i,color in enumerate(('#008800','#bb0044')):
        window = QWidget()
        window.setWindowTitle('테스트 게임 '+('A' if not i else 'B'))
        window.setGeometry(60+i*420,60,400,260)
        window.setStyleSheet('background:'+color)
        window.show()
        windows.append(window)
    Path(sys.argv[-1]).write_text(' '.join(str(int(w.winId())) for w in windows))
    sys.exit(app.exec())

def wait(check):
    deadline = time.monotonic()+12
    while not check():
        assert time.monotonic()<deadline
        QTest.qWait(30)

app.setStyleSheet(STYLE)
temp = QTemporaryDir()
file = Path(temp.filePath('handles'))
fixture = subprocess.Popen([sys.executable,__file__,'--targets',str(file)])
profile = QWebEngineProfile(app)
settings = QSettings(temp.filePath('test.ini'),QSettings.IniFormat)
c = None
try:
    wait(lambda:file.exists() and file.stat().st_size)
    targets = list(map(int,file.read_text().split()))
    c = Controller(profile,settings,False)
    c.overlay.hide()
    c.tabs.setCurrentWidget(c.workspace)
    c.show()
    s = c.scenes
    out = c.recording
    def matches(i):
        if out.preview.image is None or out.capture_hwnd!=targets[i]:
            return False
        color = out.preview.image.pixelColor(100,100)
        return (color.green()>color.red()+40 if not i else color.red()>color.green()+40)
    for i in (0,1):
        s.list.setCurrentRow(i)
        wait(s.isEnabled)
        assert out.capture is None and out.preview.image is None
        c.game_windows.setCurrentIndex(c.game_windows.findData(targets[i]))
        c.capture_mode.setCurrentIndex(1)
        c.open_recording()
        wait(lambda:matches(i))
    s.list.setCurrentRow(0)
    wait(lambda:s.isEnabled() and matches(0))
    Path('artifacts').mkdir(exist_ok=True)
    c.grab().save('artifacts/switch130.png')
    s.mode.setCurrentIndex(1)
    s.list.setCurrentRow(1)
    wait(lambda:matches(1))
    s.list.setCurrentRow(0)
    wait(lambda:matches(0))
    fixture.terminate()
    fixture.wait(timeout=5)
    s.list.setCurrentRow(1)
    assert out.preview.image is None and out.capture is None
    assert c.game_windows.currentData() is None
    c.stop_recording()
    s.list.setCurrentRow(0)
    assert out.capture is None
    print('SWITCH OK')
finally:
    if fixture.poll() is None:
        fixture.terminate()
        fixture.wait(timeout=5)
    if c:
        c.close()
        for obj in (c.overlay,c.recording,c):
            shiboken6.delete(obj)
    shiboken6.delete(profile)
