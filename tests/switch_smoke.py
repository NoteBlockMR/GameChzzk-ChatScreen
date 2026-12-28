"""Capture two distinct Windows targets across scene transitions."""
import sys
from pathlib import Path
from unittest.mock import patch
import time
import subprocess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import shiboken6
from PySide6.QtCore import QSettings,QTemporaryDir,QPoint,Qt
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
    assert not c.avatar_enabled.isChecked()
    with patch('main.QInputDialog.getItem',return_value=('',False)):
        c.avatar_enabled.click()
    assert not c.avatar_enabled.isChecked() and out.avatar.capture is None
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
        if i==0:
            def pick(parent,title,label,choices,*args):
                return next(item for item in choices if '테스트 게임 B' in item),True
            with patch('main.QInputDialog.getItem',side_effect=pick):
                c.pick_avatar()
            wait(lambda:out.avatar.image is not None)
            assert out.avatar.hwnd==targets[1] and matches(0)
            out.edit_scene()
            editor = out.editor
            assert editor.fields['avatar'][0].isEnabled()
            QTest.qWait(150)
            QTest.mousePress(editor.canvas,Qt.LeftButton,pos=QPoint(360,220))
            QTest.mouseMove(editor.canvas,QPoint(210,130))
            QTest.mouseRelease(editor.canvas,Qt.LeftButton,pos=QPoint(210,130))
            assert editor.values()['avatar']==[540,300,390,480]
            QTest.qWait(450)
            Path('artifacts').mkdir(exist_ok=True)
            editor.grab().save('artifacts/avatar-editor.png')
            editor.save()
            assert out.avatar.x()==360
            QTest.qWait(200)
            video = out.grab().toImage()
            pixel = video.pixelColor(out.avatar.geometry().center())
            assert pixel.red()>pixel.green()+50, pixel.name()
            c.grab().save('artifacts/avatar-picker.png')
            video.save('artifacts/avatar-output.png')
            game = out.capture
            c.avatar_enabled.click()
            assert out.avatar.capture is None and out.capture is game and matches(0)
            assert s.items[0]['avatar_source'] and not s.items[0]['avatar_enabled']
            c.grab().save('artifacts/avatar-disabled.png')
            c.avatar_enabled.click()
            wait(lambda:out.avatar.image is not None)
            assert out.avatar.x()==360 and out.capture is game
        else:
            assert out.avatar.capture is None and not c.avatar_enabled.isChecked()
    s.list.setCurrentRow(0)
    wait(lambda:s.isEnabled() and matches(0))
    wait(lambda:out.avatar.image is not None)
    assert c.avatar_enabled.isChecked()
    assert out.avatar.x()==360
    c.avatar_enabled.click()
    s.mode.setCurrentIndex(1)
    s.list.setCurrentRow(1)
    wait(lambda:matches(1))
    s.list.setCurrentRow(0)
    wait(lambda:matches(0))
    assert not c.avatar_enabled.isChecked() and out.avatar.capture is None
    assert c.avatar_clear.isEnabled()
    # Enabling just the avatar after a full stop must never restart the game.
    c.stop_recording()
    c.avatar_enabled.click()
    wait(lambda:out.avatar.image is not None)
    assert out.capture is None
    s.list.setCurrentRow(1)
    assert out.capture is None and out.avatar.capture is None
    s.list.setCurrentRow(0)
    wait(lambda:out.avatar.image is not None)
    assert out.capture is None
    c.open_recording()
    wait(lambda:matches(0))
    c.clear_avatar()
    assert out.avatar.capture is None and matches(0) and not c.avatar_clear.isEnabled()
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
