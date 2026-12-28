"""Image layouts use a common 1920 × 1080 coordinate system."""
import hashlib
import json
from pathlib import Path
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QPainter, QPixmap, QColor
from PySide6.QtWidgets import (QDialog, QWidget, QPushButton, QLabel, QFileDialog,
                               QCheckBox, QSpinBox, QGridLayout, QMessageBox)


def scene_key(path):
    return 'scene/layouts/' + hashlib.sha256(path.encode()).hexdigest()


def read_scene(settings, path):
    default = dict(game=[40, 60, 1400, 960], chat=[1480, 120, 400, 840],
                   front=False, stretch=False)
    try:
        data = json.loads(settings.value(scene_key(path), '{}'))
        for name in ('game', 'chat'):
            x, y, w, h = data[name]
            if not (0 <= x <= 1920-w and 0 <= y <= 1080-h and w >= 120 and h >= 80):
                return default
        return {**default, **data}
    except (KeyError, ValueError, TypeError):
        return default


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
        if not self.editor.path:
            p.setPen(Qt.GlobalColor.white)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, '기본 좌우 분할 · 배치할 이미지를 선택하세요')
            return
        p.drawPixmap(self.rect(), self.editor.image)
        for key, title, color in [('game','게임','#34e5de'), ('chat','채팅','#ff77bc')]:
            r = scaled_rect(self.editor.values()[key], self.size())
            tint = QColor(color)
            p.setPen(tint)
            p.drawRect(r.adjusted(0,0,-1,-1))
            tint.setAlpha(55)
            p.fillRect(r, tint)
            p.fillRect(r.right()-10, r.bottom()-10, 11, 11, QColor(color))
            p.fillRect(r.x(), r.y(), 40, 24, QColor('#121627'))
            p.drawText(r.x()+5, r.y()+17, title)

    def mousePressEvent(self, event):
        if not self.editor.path:
            return
        pos = event.position().toPoint()
        for key in ('chat', 'game'):
            values = self.editor.values()[key]
            r = scaled_rect(values, self.size())
            if r.contains(pos):
                resize = (r.bottomRight()-pos).manhattanLength() < 24
                self.drag = key, pos, values, resize
                break

    def mouseMoveEvent(self, event):
        if self.drag:
            key, pos, (x,y,w,h), resize = self.drag
            d = event.position().toPoint()-pos
            a,b = self.editor.fields[key][2 if resize else 0:][:2]
            a.setValue((w if resize else x)+3*d.x())
            b.setValue((h if resize else y)+3*d.y())

    def mouseReleaseEvent(self, event):
        self.drag = None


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
        for row, key, title in [(4,'game','게임'),(5,'chat','채팅')]:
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
        grid.addWidget(self.front,6,0,1,3)
        grid.addWidget(self.stretch,6,3,1,2)
        for col, title, action in [(3,'취소',self.reject),(4,'적용 및 저장',self.save)]:
            button = QPushButton(title)
            button.clicked.connect(action)
            grid.addWidget(button,7,col)
        self.load('')

    def open_editor(self):
        if not self.isVisible():
            self.load(self.output.path)
        self.show()
        self.raise_()
        self.activateWindow()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, '방송 이미지 선택', '', '이미지 (*.png *.jpg *.jpeg *.webp *.bmp)')
        if path:
            self.load(path)

    def load(self, path):
        image = QPixmap(path) if path else QPixmap()
        if path and image.isNull():
            QMessageBox.warning(self,'이미지 오류','이미지를 열 수 없습니다. 다른 파일을 선택하세요.')
            return
        self.path, self.image = path, image
        self.name.setText(Path(path).name[:30] if path else '기본 좌우 분할')
        self.name.setToolTip(path)
        scene = read_scene(self.output.settings,path)
        for key, boxes in self.fields.items():
            for box, value in zip(boxes,scene[key]):
                box.blockSignals(True)
                box.setEnabled(bool(path))
                box.setMaximum(1920)
                box.setValue(value)
                box.blockSignals(False)
        for box, key in [(self.front,'front'),(self.stretch,'stretch')]:
            box.setEnabled(bool(path))
            box.setChecked(scene[key])
        self.refresh()

    def refresh(self):
        for x,y,w,h in self.fields.values():
            x.setMaximum(1920-w.value())
            y.setMaximum(1080-h.value())
            w.setMaximum(1920-x.value())
            h.setMaximum(1080-y.value())
        self.canvas.update()

    def values(self):
        return {key:[box.value() for box in boxes] for key,boxes in self.fields.items()}

    def save(self):
        scene = dict(self.values(), front=self.front.isChecked(), stretch=self.stretch.isChecked())
        self.output.settings.setValue('scene/path', self.path)
        if self.path:
            self.output.settings.setValue(scene_key(self.path), json.dumps(scene))
        self.output.apply_scene(self.path,self.image,scene)
        self.accept()
