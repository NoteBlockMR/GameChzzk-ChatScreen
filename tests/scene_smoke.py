import sys
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QSettings, QTemporaryDir, QRect
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QPixmap, QColor
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from recording import RecordingWindow
from custom_chat import CustomChatPanel
from PySide6.QtCore import Signal

class Source(QWidget):
    loadStarted = Signal()
    loadFinished = Signal(bool)
    popups = []
    def setHtml(self,*args): pass

app = QApplication([])
app.setStyleSheet('QWidget {background:#14171c}')
temp = QTemporaryDir()
settings = QSettings(temp.filePath('test.ini'), QSettings.Format.IniFormat)
def factory(profile,parent):
    panel = CustomChatPanel(profile, lambda _,p:Source(p),parent)
    panel.timer.stop()
    return panel
out = RecordingWindow(None,factory,settings)
out.show()
out.edit_scene()
e = out.editor
for n in range(2):
    image = QPixmap(320,180)
    image.fill(QColor('#802030'))
    path = temp.filePath(str(n)+'.png')
    assert image.save(path)
    e.load(path)
    e.fields['chat'][1].setValue(150+n*30)
    e.fields['game'][0].setValue(90)
    e.save()
    app.processEvents()
    assert out.preview.x()==60 and out.panel.y()==100+n*20
    assert out.grab().toImage().pixelColor(1100,150).name()=='#802030'
e.load(temp.filePath('0.png'))
assert e.values()['chat'][1]==150
e.show()
app.processEvents()
def drag(start, end):
    QTest.mousePress(e.canvas, Qt.LeftButton, pos=start)
    QTest.mouseMove(e.canvas, end)
    QTest.mouseRelease(e.canvas, Qt.LeftButton, pos=end)
drag(QPoint(550,100), QPoint(540,90))
assert e.values()['chat']==[1450,120,400,840], e.values()
drag(QPoint(614,317), QPoint(604,307))
assert e.values()['chat']==[1450,120,370,810], e.values()
assert e.values()['game']==[90,60,1400,960]
e.front.setChecked(True)
e.save()
out.resize(1920,1080)
app.processEvents()
assert out.preview.geometry()==QRect(90,60,1400,960)
assert out.grab().toImage().pixelColor(150,150).name()=='#802030'
image.fill(QColor('transparent'))
out.apply_scene(path, image, out.scene)
assert out.grab().toImage().pixelColor(150,150).name()=='#080c12'
e.load('')
e.save()
assert out.panel.width()==340 and out.header.isVisible()
print('SCENE OK')
