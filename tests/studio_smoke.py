"""Local-only studio scenarios with an isolated profile."""
import sys, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
import shiboken6
from PySide6.QtWidgets import QApplication,QCheckBox
from PySide6.QtCore import QSettings,QTemporaryDir,Qt
from PySide6.QtGui import QImage,QPainter,QColor
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtTest import QTest
from main import STYLE,Controller
from design import SAMPLE
from preferences import latest_app

app = QApplication([])
app.setStyleSheet(STYLE)
temp = QTemporaryDir()
settings = QSettings(temp.filePath('studio.ini'),QSettings.IniFormat)
profile = QWebEngineProfile(app)
c = Controller(profile,settings,False)
out = c.recording
artifacts = Path('artifacts')
artifacts.mkdir(exist_ok=True)
def snap(widget,name):
    QTest.qWait(150)
    widget.grab().save(str(artifacts/(name+'.png')))
try:
    c.show()
    c.overlay.hide()
    c.tabs.setCurrentIndex(2)
    d = c.design_panel
    next(box for box in d.findChildren(QCheckBox) if box.text()=='등장 효과').setChecked(True)
    for i in range(6):
        d.style_box.setCurrentIndex(i)
        QTest.qWait(45)
    d.style_box.setCurrentIndex(2)
    QTest.qWait(300)
    snap(c,'design120')
    out.chat.timer.stop()
    out.show()
    QTest.qWait(350)
    out.chat.messages = SAMPLE
    out.chat._render()
    QTest.qWait(300)
    d.change('lifetime',1)
    QTest.qWait(1050)
    out.chat._render()
    assert not out.chat.cards
    d.change('lifetime',0)
    assert len(out.chat.cards)==3
    c.tabs.setCurrentWidget(c.workspace)
    scenes = c.scenes
    out.edit_scene()
    e = out.editor
    art = QImage(960,540,QImage.Format_ARGB32)
    art.fill(QColor('#172943'))
    painter = QPainter(art)
    painter.setCompositionMode(QPainter.CompositionMode_Source)
    painter.fillRect(20,50,720,405,Qt.transparent)
    painter.end()
    path = temp.filePath('frame.png')
    assert art.save(path)
    e.load(path)
    e.auto_fit()
    assert e.values()['game']==[40,100,1440,810]
    e.ratio.setChecked(True)
    e.fields['game'][2].setValue(1100)
    x,y,w,h = e.values()['game']
    assert w*9==h*16
    e.undo()
    assert e.values()['game']==[40,100,1440,810]
    e.locks['game'].setChecked(True)
    assert not e.fields['game'][0].isEnabled()
    e.save()
    out.preview.image = QImage(640,360,QImage.Format_RGB32)
    out.preview.image.fill(QColor('#187680'))
    out.edit_scene()
    snap(e,'editor120')
    e.reject()
    scenes.duration.setValue(800)
    transitions = []
    scenes.transitioning.connect(transitions.append)
    scenes.list.setCurrentRow(1)
    QTest.qWait(180)
    assert 0<scenes.curtain.alpha<255 and scenes.curtain.isVisible()
    assert out.grab().toImage().pixelColor(240,240).green()<118
    deadline = time.monotonic()+4
    while transitions!=[True,False] and time.monotonic()<deadline:
        QTest.qWait(20)
    assert transitions==[True,False],transitions
    assert not scenes.curtain.isVisible() and scenes.active==1 and not out.path
    scenes.mode.setCurrentIndex(1)
    scenes.list.setCurrentRow(0)
    assert out.path==path and out.scene['game_locked']
    scenes.duplicate()
    assert scenes.active==2 and len(scenes.items)==3
    scenes.items[2]['name']='보스전'
    scenes.sync()
    scenes.mode.setCurrentIndex(0)
    snap(c,'scenes120')
    c.preferences.fps.setCurrentIndex(1)
    c.preferences.retry.setChecked(True)
    with patch('recording.GameCapture') as capture, patch('recording.window_state',return_value=''), patch('recording.executable',return_value='game.exe'), patch('recording.list_windows',return_value=[(5,'Game')]) as windows:
        assert out.start_capture(5)
        assert out.timer.interval()==16
        capture.return_value.closed = True
        capture.return_value.error = ''
        out.update_frame()
        assert out.retry_timer.isActive()
        windows.return_value=[(6,'Game'),(7,'Game')]
        out.reconnect()
        assert out.capture is None
        windows.return_value=[(7,'Game')]
        out.reconnect()
        assert out.capture_hwnd==7 and not out.retry_timer.isActive()
        out.stop_capture()
    assert latest_app([dict(tag_name='v1.3.0',assets=[{'name':'ChzzkChatLounge-test.zip'}]),dict(tag_name='v9.0.0')])==(1,3,0)
    print('STUDIO OK')
finally:
    c.close()
    for obj in [c.overlay,out,c,profile]:
        shiboken6.delete(obj)

