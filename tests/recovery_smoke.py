"""Isolated regression checks for capture state and stalled chat receivers."""
import sys
import unittest
import time
import json
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import shiboken6
from PySide6.QtCore import QSettings,QTemporaryDir,QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile
from main import Controller,STYLE
from channel import chat_url
from scenes import restore_items
from scene import scene_key,read_scene

app = QApplication([])
app.setStyleSheet(STYLE)
app.setQuitOnLastWindowClosed(False)

class Recovery(unittest.TestCase):
    def setUp(self):
        self.temp = QTemporaryDir()
        self.profile = QWebEngineProfile(app)
        settings = QSettings(self.temp.filePath('test.ini'),QSettings.IniFormat)
        self.c = Controller(self.profile,settings,False)
        self.c.overlay.hide()
        self.out = self.c.recording
        self.c.scenes.mode.setCurrentIndex(1)
        self.chat = self.c.overlay.chat
        self.chat.timer.stop()
        self.chat.target_url = QUrl(chat_url('a'*32))

    def tearDown(self):
        self.c.close()
        for obj in (self.c.overlay,self.out,self.c,self.profile):
            shiboken6.delete(obj)

    def test_missing_art(self):
        s = self.c.scenes
        s.items[1]['path'] = self.temp.filePath('missing.png')
        s.list.setCurrentRow(1)
        self.assertEqual(s.active,1)
        self.assertFalse(self.out.path)
        self.assertTrue(s.items[1]['path'])
        self.c.tabs.setCurrentWidget(self.c.workspace)
        self.c.show()
        QTest.qWait(100)
        Path('artifacts').mkdir(exist_ok=True)
        self.c.grab().save('artifacts/recovery141.png')
        self.out.edit_scene()
        self.assertTrue(self.out.editor.isVisible())
        self.out.editor.reject()

    def test_bad_settings(self):
        self.out.settings.setValue(scene_key('test'),'null')
        self.assertEqual(read_scene(self.out.settings,'test')['game'],[40,60,1400,960])
        data = [None,dict(name='게임',scene=dict(game=[-8,0,100,50],chat=[50,20,300,800]),
                          source={'title':'wrong'},avatar_enabled=True)]
        items = restore_items(json.dumps(data))
        self.assertEqual(len(items),2)
        self.assertEqual(items[1]['scene']['chat'],[50,20,300,800])
        self.assertEqual(items[1]['scene']['game'],[40,60,1400,960])
        self.assertNotIn('source',items[1])
        self.assertFalse(items[1]['avatar_enabled'])
        self.assertFalse(restore_items('{"invalid":true}'))

    def test_stop_then_avatar(self):
        c = self.c
        self.out.show()
        c.stop_recording()
        c.scenes.items[0]['avatar_source'] = dict(id='one',title='avatar',exe='avatar.exe')
        with patch.object(c,'sync_avatar'),patch.object(c,'refresh_game_windows'),patch.object(self.out,'start_capture') as start:
            c.toggle_avatar(True)
            c.game_windows.setItemData(0,123)
            c.scenes.list.setCurrentRow(1)
            start.assert_not_called()

    def test_close(self):
        self.out.show()
        self.c.live = True
        self.out.close()
        self.assertFalse(self.c.live)

    def test_pending(self):
        v = self.chat
        v._health('open')
        page = Mock()
        with patch.object(v,'page',return_value=page):
            v._poll()
            cb = page.runJavaScript.call_args.args[-1]
            with patch('custom_chat.time.monotonic',return_value=time.monotonic()+20):
                v._poll()
            self.assertFalse(v.pending)
            self.assertEqual(v.health,'failed')
            cb(json.dumps(dict(status='open',rows=[])))
            self.assertEqual(v.health,'failed')

    def test_load_timeout_and_auth(self):
        v = self.chat
        v._starting()
        v.changed_at-=60
        v.auth_busy=True
        v._poll()
        self.assertEqual(v.health,'loading')
        v.auth_busy=False
        v._poll()
        self.assertEqual(v.health,'failed')
        v._health('auth')
        v.changed_at-=90
        with patch.object(v.source,'load') as load:
            v._recover()
            load.assert_not_called()

    def test_error_reset(self):
        v = self.chat
        v._starting()
        v._loaded(False)
        v._starting()
        v._loaded(True)
        self.assertNotIn('못했어요',v.empty.text())

if __name__=='__main__':
    unittest.main()
