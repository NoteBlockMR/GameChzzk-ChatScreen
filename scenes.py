"""Named layouts with a fade inside the captured client area."""
import json
from pathlib import Path
from PySide6.QtCore import Qt, QVariantAnimation, QEasingCurve, Signal, QTimer
from PySide6.QtGui import QPainter, QColor, QPixmap
from PySide6.QtWidgets import (QWidget, QListWidget, QVBoxLayout, QPushButton, QHBoxLayout,
                               QSpinBox, QLabel, QInputDialog, QMessageBox, QComboBox)
from scene import read_scene, valid_layout


def restore_items(raw):
    try:
        items = json.loads(raw)
    except (ValueError,TypeError):
        return []
    if not isinstance(items,list):
        return []
    for index,item in enumerate(items):
        if not isinstance(item,dict):
            item = items[index] = {}
        if not isinstance(item.get('name'),str) or not item['name'].strip():
            item['name'] = f'{index+1}번 화면'
        if not isinstance(item.get('path'),str):
            item['path'] = ''
        item['scene'] = valid_layout(item.get('scene'))
        for key in ('source','avatar_source'):
            source = item.get(key)
            if (not isinstance(source,dict) or
                    not all(isinstance(source.get(k),str) for k in ('title','exe','id')) or
                    (key=='source' and source.get('mode') not in ('auto','window','desktop'))):
                item.pop(key,None)
        item['avatar_enabled'] = bool(item.get('avatar_source')) and item.get('avatar_enabled') is True
    return items


class Curtain(QWidget):
    alpha = 0
    def paintEvent(self,event):
        p = QPainter(self)
        p.fillRect(self.rect(),QColor(0,0,0,self.alpha))


class Scenes(QWidget):
    switched = Signal()
    transitioning = Signal(bool)

    def __init__(self, output):
        super().__init__()
        self.output = output
        self.settings = s = output.settings
        self.curtain = Curtain(output)
        self.curtain.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.curtain.setAutoFillBackground(False)
        self.curtain.setStyleSheet('background:transparent')
        self.curtain.hide()
        output.curtain = self.curtain
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.)
        self.animation.setEndValue(1.)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self.animation.valueChanged.connect(self.paint_fade)
        self.animation.finished.connect(self.midpoint)
        self.pending = None
        self.active = 0
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('화면 목록    ·    선택하면 녹화용 창에 바로 적용됩니다'))
        self.list = QListWidget()
        layout.addWidget(self.list)
        row = QHBoxLayout()
        for title,action in [('＋ 추가',self.add),('복제',self.duplicate),('이름 변경',self.rename),('삭제',self.remove)]:
            button = QPushButton(title)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(['페이드','즉시 전환'])
        self.mode.setCurrentIndex(s.value('transition/mode',0,type=int))
        self.duration = QSpinBox()
        self.duration.setRange(200,5000)
        self.duration.setSingleStep(100)
        self.duration.setSuffix(' ms')
        self.duration.setValue(s.value('transition/ms',800,type=int))
        self.duration.valueChanged.connect(lambda v:s.setValue('transition/ms',v))
        self.mode.currentIndexChanged.connect(lambda v:s.setValue('transition/mode',v))
        self.mode.currentIndexChanged.connect(self.duration.setDisabled)
        self.duration.setDisabled(bool(self.mode.currentIndex()))
        row.addWidget(QLabel('화면 전환'))
        row.addWidget(self.mode)
        row.addWidget(self.duration)
        self.edit = QPushButton('선택한 화면 편집')
        self.edit.clicked.connect(output.edit_scene)
        row.addWidget(self.edit)
        layout.addLayout(row)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        raw = s.value('scenes/items','[]')
        self.items = restore_items(raw)
        if not self.items and raw and raw!='[]':
            s.setValue('scenes/unreadable',raw)
        if not self.items:
            self.items = [dict(name='1번 화면',path=output.path,scene=output.scene), self.blank('2번 화면')]
        self.active = min(len(self.items)-1,max(0,s.value('scenes/index',0,type=int)))
        self.sync()
        self.list.currentRowChanged.connect(self.select)
        output.scene_saved.connect(self.record)
        self.select(self.active,True)

    def blank(self,name):
        return dict(name=name,path='',scene=read_scene(self.settings,''))

    def sync(self):
        self.list.blockSignals(True)
        self.list.clear()
        for item in self.items:
            title = item.get('source',{}).get('title','게임 미지정')
            self.list.addItem(item['name']+'    ·    '+title)
            self.list.item(self.list.count()-1).setToolTip(title)
        self.list.setCurrentRow(self.active)
        self.list.blockSignals(False)
        self.describe()
        self.persist()

    def describe(self):
        item = self.items[self.active]
        path = item['path']
        self.note.setText('현재 화면  ·  '+item['name']+'     '+(Path(path).name if path else '기본 좌우 분할'))

    def persist(self):
        self.settings.setValue('scenes/items',json.dumps(self.items,ensure_ascii=False))
        self.settings.setValue('scenes/index',self.active)
        self.settings.setValue('scene/path',self.items[self.active]['path'])

    def record(self):
        self.items[self.active].update(path=self.output.path,scene=self.output.scene)
        self.persist()
        self.note.setText(self.items[self.active]['name']+' 저장 완료')

    def new_name(self):
        n = 1
        while any(i['name']==f'{n}번 화면' for i in self.items):
            n += 1
        return f'{n}번 화면'

    def add(self):
        self.items.append(self.blank(self.new_name()))
        self.sync()
        self.list.setCurrentRow(len(self.items)-1)

    def duplicate(self):
        self.items.append(dict(self.items[self.active],name=self.new_name()))
        self.sync()
        self.list.setCurrentRow(len(self.items)-1)

    def rename(self):
        item = self.items[self.active]
        name,ok = QInputDialog.getText(self,'화면 이름 변경','새 이름',text=item['name'])
        if ok and name.strip() and not any(i['name']==name.strip() for i in self.items):
            item['name'] = name.strip()
            self.sync()

    def remove(self):
        if len(self.items)==1:
            self.note.setText('화면이 하나 이상 필요합니다.')
            return
        if QMessageBox.question(self,'화면 삭제','선택한 화면의 배치를 삭제할까요? 원본 이미지는 유지됩니다.')==QMessageBox.Yes:
            self.items.pop(self.active)
            self.active = min(self.active,len(self.items)-1)
            self.sync()
            self.select(self.active,True)

    def select(self,index,instant=False):
        if index < 0:
            return
        item = self.items[index]
        path = item['path']
        art = QPixmap(path) if path else QPixmap()
        if self.output.editor and self.output.editor.isVisible():
            self.output.editor.reject()
        self.pending = (index,path if not art.isNull() else '',art,item['scene'])
        if instant or self.mode.currentIndex() or not self.output.isVisible():
            self.commit()
            return
        self.setEnabled(False)
        self.transitioning.emit(True)
        self.curtain.setGeometry(self.output.rect())
        self.curtain.raise_()
        self.curtain.show()
        self.animation.setDuration(self.duration.value()//2)
        self.animation.setDirection(QVariantAnimation.Direction.Forward)
        self.animation.start()

    def paint_fade(self,value):
        self.curtain.alpha = round(value*255)
        self.curtain.update()

    def commit(self):
        self.active,path,image,scene = self.pending
        self.pending = None
        self.output.apply_scene(path,image,scene)
        self.switched.emit()
        self.describe()
        if not path and self.items[self.active]['path']:
            self.note.setText('이미지를 찾을 수 없어 기본 분할로 표시합니다. 화면 편집에서 다시 선택하세요.')
        self.persist()

    def midpoint(self):
        if self.pending:
            self.curtain.alpha = 255
            self.curtain.repaint()
            self.commit()
            self.reveal(40)
        else:
            self.curtain.hide()
            self.setEnabled(True)
            self.transitioning.emit(False)

    def reveal(self, remaining):
        # Keep the client black until the new capture can paint its first frame.
        if remaining and self.output.capture and not self.output.frame_count:
            QTimer.singleShot(25,self,lambda:self.reveal(remaining-1))
            return
        self.animation.setDirection(QVariantAnimation.Direction.Backward)
        self.animation.start()

