"""Image layouts use a common 1920 × 1080 coordinate system."""
import hashlib
import json
from pathlib import Path
from PySide6.QtCore import Qt, QRect, QTimer
from PySide6.QtGui import QPainter, QPixmap, QColor, QShortcut, QKeySequence, QImage
from PySide6.QtWidgets import (QDialog, QWidget, QPushButton, QLabel, QFileDialog,
                               QCheckBox, QSpinBox, QGridLayout, QMessageBox)


AVATAR_RECT = [990,570,390,480]


def scene_key(path):
    return 'scene/layouts/' + hashlib.sha256(path.encode()).hexdigest()


def read_scene(settings, path):
    try:
        data = json.loads(settings.value(scene_key(path), '{}'))
    except (ValueError, TypeError):
        data = {}
    return valid_layout(data)


def valid_layout(data):
    result = dict(game=[40,60,1400,960],chat=[1480,120,400,840],avatar=AVATAR_RECT.copy(),
                  front=False,stretch=False)
    if isinstance(data,dict):
        for key in ('game','chat','avatar'):
            rect = data.get(key)
            if isinstance(rect,list) and len(rect)==4 and all(type(v) is int for v in rect):
                x,y,w,h = rect
                if 0<=x<=1920-w and 0<=y<=1080-h and w>=120 and h>=80:
                    result[key] = rect
        for key in ('front','stretch','ratio','game_locked','chat_locked','avatar_locked'):
            result[key] = data.get(key) is True
    return result


def scaled_rect(values, size):
    return QRect(*(round(n * scale) for n, scale in zip(
        values, (size.width()/1920, size.height()/1080)*2)))


class Map(QWidget):
    drag = None

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setFixedSize(640, 360)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#121627'))
        ed = self.editor
        if ed.path and not ed.front.isChecked():
            p.drawPixmap(self.rect(), ed.image)
        game = scaled_rect(ed.values()['game'], self.size()) if ed.path else scaled_rect(
            [0,0,1920*(1-ed.output.chat_width/ed.output.width()),1080],self.size())
        p.fillRect(game,QColor('#080c12'))
        frame = ed.output.preview.image
        if frame is not None:
            target = QRect(game)
            if not ed.stretch.isChecked():
                target.setSize(frame.size().scaled(game.size(),Qt.KeepAspectRatio))
                target.moveCenter(game.center())
            p.drawImage(target,frame)
        else:
            p.setPen(QColor('#adb7d5'))
            p.drawText(game,Qt.AlignCenter,'게임 연결 대기 중')
        if ed.path and ed.front.isChecked():
            p.drawPixmap(self.rect(), ed.image)
        if ed.chat_preview:
            area = (scaled_rect(ed.values()['chat'], self.size()) if ed.path
                    else QRect(game.width(),0,self.width()-game.width(),self.height()))
            size = ed.chat_preview.size().scaled(area.size(),Qt.KeepAspectRatioByExpanding)
            p.save()
            p.setClipRect(area)
            p.drawPixmap(area.left(),area.bottom()-size.height()+1,
                         ed.chat_preview.scaled(size,Qt.IgnoreAspectRatio,Qt.SmoothTransformation))
            p.restore()
        layers = [('game','게임','#34e5de'), ('chat','채팅','#ff77bc')] if ed.path else []
        if ed.output.avatar_configured:
            frame = ed.output.avatar.image
            if frame is not None:
                area = scaled_rect(ed.values()['avatar'],self.size())
                target = QRect(area)
                target.setSize(frame.size().scaled(area.size(),Qt.KeepAspectRatio))
                target.moveCenter(area.center())
                p.drawImage(target,frame)
            layers.append(('avatar','버추얼','#ffcc66'))
        for key, title, color in layers:
            r = scaled_rect(self.editor.values()[key], self.size())
            tint = QColor(color)
            p.setPen(tint)
            p.drawRect(r.adjusted(0,0,-1,-1))
            tint.setAlpha(55)
            p.fillRect(r, tint)
            p.fillRect(r.right()-10, r.bottom()-10, 11, 11, QColor(color))
            p.fillRect(r.x(), r.y(), 52, 24, QColor('#121627'))
            p.drawText(r.x()+5, r.y()+17, title)

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        for key in ('avatar','chat', 'game'):
            if not self.editor.fields[key][0].isEnabled():
                continue
            values = self.editor.values()[key]
            r = scaled_rect(values, self.size())
            if r.contains(pos) and not self.editor.locks[key].isChecked():
                self.editor.remember()
                resize = (r.bottomRight()-pos).manhattanLength() < 24
                self.drag = key, pos, values, resize
                break

    def mouseMoveEvent(self, event):
        if self.drag:
            key, pos, (x,y,w,h), resize = self.drag
            d = event.position().toPoint()-pos
            if resize and key=='game' and self.editor.ratio.isChecked():
                self.editor.fit_ratio(w+3*d.x() if abs(d.x())>=abs(d.y()) else (h+3*d.y())*16/9)
                return
            a,b = self.editor.fields[key][2 if resize else 0:][:2]
            a.setValue((w if resize else x)+3*d.x())
            b.setValue((h if resize else y)+3*d.y())

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.editor.last = self.editor.values()


class SceneEditor(QDialog):
    def __init__(self, output):
        super().__init__(output, Qt.WindowType.Dialog)
        self.output = output
        self.setWindowTitle('녹화용 창 · 이미지와 화면 배치')
        grid = QGridLayout(self)
        self.name = QLabel()
        grid.addWidget(self.name, 0, 0, 1, 3)
        for col, label, action in [(3,'이미지 선택',self.choose),(4,'기본 분할',lambda: self.load(''))]:
            button = QPushButton(label)
            button.clicked.connect(action)
            grid.addWidget(button,0,col)
        self.canvas = Map(self)
        grid.addWidget(self.canvas,1,0,1,5,Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(QLabel('영역을 끌어 이동하고 오른쪽 아래 모서리로 크기를 조절하세요.  (1920 × 1080 기준)'),2,0,1,5)
        for col, title in enumerate(['X','Y','너비','높이'],1):
            grid.addWidget(QLabel(title),3,col)
        self.fields = {}
        for row, key, title in [(4,'game','게임'),(5,'chat','채팅'),(6,'avatar','버추얼')]:
            grid.addWidget(QLabel(title),row,0)
            self.fields[key] = []
            for col, low in enumerate([0,0,120,80],1):
                box = QSpinBox()
                box.setRange(low,1920)
                box.valueChanged.connect(self.refresh)
                grid.addWidget(box,row,col)
                self.fields[key].append(box)
        self.front = QCheckBox('이미지를 게임 위에 표시 (투명 PNG)')
        self.stretch = QCheckBox('게임을 영역에 맞게 늘리기')
        grid.addWidget(self.front,7,0,1,3)
        grid.addWidget(self.stretch,7,3,1,2)
        for col, title, action in [(3,'취소',self.reject),(4,'적용 및 저장',self.save)]:
            button = QPushButton(title)
            button.clicked.connect(action)
            grid.addWidget(button,8,col)
        self.chat_preview = None
        self.history = []
        self.busy = False
        self.locks = {}
        for key,row in [('game',4),('chat',5),('avatar',6)]:
            lock = QCheckBox('잠금')
            self.locks[key] = lock
            lock.toggled.connect(self.enable_fields)
            grid.addWidget(lock,row,5)
        self.ratio = QCheckBox('게임 16:9 고정')
        self.ratio.toggled.connect(self.toggle_ratio)
        grid.addWidget(self.ratio,8,0,1,2)
        self.detect = QPushButton('투명 영역 찾기')
        self.detect.clicked.connect(self.auto_fit)
        grid.addWidget(self.detect,8,2)
        self.undo_btn = QPushButton('실행 취소')
        self.undo_btn.clicked.connect(self.undo)
        grid.addWidget(self.undo_btn,8,5)
        self.undo_key = QShortcut(QKeySequence.StandardKey.Undo,self)
        self.undo_key.activated.connect(self.undo)
        self.timer = QTimer(self)
        self.timer.setInterval(125)
        self.timer.timeout.connect(self.preview)
        self.load('')

    def open_editor(self):
        if not self.isVisible():
            self.load(self.output.path,self.output.scene)
        self.show()
        self.raise_()
        self.activateWindow()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, '방송 이미지 선택', '', '이미지 (*.png *.jpg *.jpeg *.webp *.bmp)')
        if path:
            self.load(path)

    def showEvent(self,event):
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)

    def preview(self):
        if self.path:
            chat = self.output.chat
            self.chat_preview = chat.grab() if chat.messages else None
        else:
            self.chat_preview = self.output.panel.grab()
        self.canvas.update()

    def enable_fields(self):
        for key,boxes in self.fields.items():
            available = self.output.avatar_configured if key=='avatar' else bool(self.path)
            self.locks[key].setEnabled(available)
            enabled = available and not self.locks[key].isChecked()
            for box in boxes:
                box.setEnabled(enabled)
        game = self.fields['game'][0].isEnabled()
        self.ratio.setEnabled(game)
        self.detect.setEnabled(game)
        self.fields['game'][3].setEnabled(game and not self.ratio.isChecked())

    def toggle_ratio(self,on):
        if on and not self.busy:
            self.remember()
            self.fit_ratio(self.fields['game'][2].value())
        self.enable_fields()

    def fit_ratio(self,width):
        x,y,w,h = self.values()['game']
        x,y = min(x,1776),min(y,999)
        units = max(9,min(round(width/16),(1920-x)//16,(1080-y)//9))
        self.assign({'game':[x,y,units*16,units*9]})

    def remember(self):
        self.history = (self.history+[self.values()])[-50:]

    def undo(self):
        if self.history:
            values = self.history.pop()
            if not self.locks['game'].isChecked() and values['game'][2]*9!=values['game'][3]*16:
                self.ratio.setChecked(False)
            self.assign({k:v for k,v in values.items() if not self.locks[k].isChecked()})

    def assign(self,values):
        self.busy = True
        for key,coords in values.items():
            for box,value in zip(self.fields[key],coords):
                box.setMaximum(1920)
                box.setValue(value)
        self.busy = False
        self.bounds()
        self.last = self.values()

    def auto_fit(self):
        import cv2
        import numpy as np
        image = self.image.toImage().scaled(960,540,Qt.IgnoreAspectRatio).convertToFormat(QImage.Format_RGBA8888)
        alpha = np.frombuffer(image.constBits(),dtype=np.uint8).reshape(540,960,4)[:,:,3]
        count,_,stats,_ = cv2.connectedComponentsWithStats((alpha<96).astype(np.uint8))
        holes = [r for r in stats[1:] if r[2]>=60 and r[3]>=40 and r[4]<960*540*.98]
        if not holes:
            QMessageBox.information(self,'투명 영역','충분히 큰 투명 영역이 없습니다. 직접 배치해 주세요.')
            return
        self.remember()
        x,y,w,h = [int(n)*2 for n in max(holes,key=lambda r:r[4])[:4]]
        self.assign({'game':[x,y,w,h]})
        if self.ratio.isChecked():
            self.fit_ratio(min(w,h*16/9))
        self.front.setChecked(True)

    def load(self, path, scene=None):
        image = QPixmap(path) if path else QPixmap()
        if path and image.isNull():
            QMessageBox.warning(self,'이미지 오류','이미지를 열 수 없습니다. 다른 파일을 선택하세요.')
            return
        self.path, self.image = path, image
        self.name.setText(Path(path).name[:30] if path else '기본 좌우 분할')
        self.name.setToolTip(path)
        scene = scene or read_scene(self.output.settings,path)
        self.history.clear()
        self.chat_preview = None
        self.assign({k:scene.get(k,AVATAR_RECT) for k in self.fields})
        self.busy = True
        for key,box in self.locks.items():
            box.setChecked(scene.get(key+'_locked',False))
            box.setEnabled(bool(path))
        self.ratio.setChecked(scene.get('ratio',False))
        for box, key in [(self.front,'front'),(self.stretch,'stretch')]:
            box.setEnabled(bool(path))
            box.setChecked(scene[key])
        self.busy = False
        self.enable_fields()

    def refresh(self):
        if self.busy:
            return
        if not self.canvas.drag:
            self.history = (self.history+[self.last])[-50:]
        if self.ratio.isChecked() and self.sender() is self.fields['game'][2]:
            self.fit_ratio(self.sender().value())
        self.bounds()
        self.last = self.values()

    def bounds(self):
        for x,y,w,h in self.fields.values():
            x.setMaximum(1920-w.value())
            y.setMaximum(1080-h.value())
            w.setMaximum(1920-x.value())
            h.setMaximum(1080-y.value())
        self.canvas.update()

    def values(self):
        return {key:[box.value() for box in boxes] for key,boxes in self.fields.items()}

    def save(self):
        scene = dict(self.values(), front=self.front.isChecked(), stretch=self.stretch.isChecked(),
                     ratio=self.ratio.isChecked(),game_locked=self.locks['game'].isChecked(),
                     chat_locked=self.locks['chat'].isChecked(),avatar_locked=self.locks['avatar'].isChecked())
        self.output.settings.setValue('scene/path', self.path)
        if self.path:
            self.output.settings.setValue(scene_key(self.path), json.dumps(scene))
        self.output.apply_scene(self.path,self.image,scene)
        self.output.scene_saved.emit()
        self.accept()
