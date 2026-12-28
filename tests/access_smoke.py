"""Offline access prompt, sign-in, WebSocket recovery and moderation tests."""
import sys
import time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import shiboken6
from PySide6.QtCore import QSettings,QTemporaryDir,QUrl
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWidgets import QApplication,QCheckBox,QPushButton
from PySide6.QtGui import QColor
from channel import chat_url
from main import Controller,OfficialChatView,STYLE

app = QApplication([])
app.setStyleSheet(STYLE)
temp = QTemporaryDir()
profile = QWebEngineProfile(app)
c = Controller(profile,QSettings(temp.filePath('access.ini'),QSettings.IniFormat),False)
c.show()
c.overlay.hide()
a,b = c.receivers
target = QUrl(chat_url('a'*32))

def wait(check):
    end = time.monotonic()+8
    while not check():
        assert time.monotonic()<end,(a.health,b.health,c.chat_health.text())
        QTest.qWait(30)

def js(view,code):
    results = []
    view.page().runJavaScript(code,results.append)
    wait(lambda:results)
    return results[0]

try:
    QTest.qWait(500)
    c.channel.setText('a'*32)
    c.recording.channel = 'a'*32
    for v in c.receivers:
        v.target_url = target
        v.source.setHtml('<body><h2>19세 이상만 시청할 수 있습니다</h2><button>성인 인증</button></body>',target)
    wait(lambda:all(v.health=='auth' for v in c.receivers))
    assert '인증' in c.chat_health.text()
    Path('artifacts').mkdir(exist_ok=True)
    QTest.qWait(100)
    c.grab().save('artifacts/access121.png')
    with patch.object(OfficialChatView,'load',autospec=True) as load:
        c.verify_access()
        assert c.auth_window.isVisible()
        assert c.auth_window.findChild(OfficialChatView).page().profile()==profile
        assert c.auth_window.findChild(OfficialChatView).page().isAudioMuted()
        assert load.call_args.args[-1].path()=='/live/'+'a'*32
        for v in c.receivers:
            v._health('closed')
            v.changed_at-=60
            v._recover()
        assert load.call_count==1
        c.auth_window.accept()
        assert load.call_count==3
        assert all(call.args[-1]==target for call in load.call_args_list[1:])
        assert all(not v.auth_busy for v in c.receivers)
    for v in c.receivers:
        v._loaded(True)
        js(v,'window.__gvModeration=false;window.WebSocket = class extends EventTarget {};\n'+Path('moderation.js').read_text(encoding='utf8'))
        js(v,"""document.body.innerHTML='<div class="chatting_message_test"><p>성인 인증</p></div>';
        window.sock=new WebSocket('wss://kr-ss1.nchat.naver.com/chat');
        sock.dispatchEvent(new Event('open'));
        document.querySelector('div').__reactFiber$fixture={memoizedProps:{chatMessage:{
            user:'ok',time:1,profile:{nickname:'테스트'},content:'성인 인증',status:'NORMAL'
        }}};""")
    wait(lambda:all(v.health=='open' and len(v.messages)==1 for v in c.receivers))
    for v in c.receivers:
        js(v,"sock.dispatchEvent(new MessageEvent('message',{data:JSON.stringify({cmd:94015,bdy:{penaltyType:'BAN',userId:'ok'}})}))")
    wait(lambda:all(not v.messages for v in c.receivers))
    js(a,"sock.dispatchEvent(new Event('close'))")
    wait(lambda:a.health=='closed')
    with patch.object(a.source,'load') as retry:
        for delay in [5,15,45]:
            a._health('closed')
            a.changed_at-=delay+1
            a._recover()
        a._health('closed')
        a.changed_at-=100
        a._recover()
        assert retry.call_count==3
        assert b.health=='open'
    c.tabs.setCurrentIndex(2)
    d = c.design_panel
    d.style_box.setCurrentIndex(3)
    for check in d.findChildren(QCheckBox):
        check.setChecked(True)
    with patch('design.QColorDialog.getColor',return_value=QColor('#00ff00')):
        next(btn for btn in d.findChildren(QPushButton) if btn.text()=='본문').click()
    def finished():
        return d.samples.count()==2 and all(d.samples.itemAt(i).widget().graphicsEffect() is None for i in range(2))
    wait(finished)
    c.grab().save('artifacts/minimal121.png')
    image = d.sample.grab().toImage()
    colors = {image.pixelColor(x,y).name() for x in range(image.width()) for y in range(image.height())}
    assert '#00ff00' in colors and any(col in colors for col in ['#b9a2ff','#6ee7cb','#f4b6d7','#85c9ff','#f5cf8f'])
    with patch('design.QColorDialog.getColor',return_value=QColor('#ffffff')):
        next(btn for btn in d.findChildren(QPushButton) if btn.text()=='닉네임').click()
    wait(finished)
    assert not d.auto.isChecked()
    image = d.sample.grab().toImage()
    colors = {image.pixelColor(x,y).name() for x in range(image.width()) for y in range(image.height())}
    assert {'#ffffff','#00ff00'} <= colors
    print('ACCESS AND COLORS OK')
finally:
    c.close()
    for obj in [c.overlay,c.recording,c,profile]:
        shiboken6.delete(obj)
