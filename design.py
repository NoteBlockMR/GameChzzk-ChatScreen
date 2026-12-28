"""Chat presentation shared by the receivers and local-only previews."""
import hashlib
import json
from PySide6.QtCore import Qt, QPropertyAnimation, QTimer
from PySide6.QtGui import QColor, QPainter, QTextDocument, QTextCursor, QTextCharFormat, QTextOption
from PySide6.QtWidgets import (QFrame, QLabel, QVBoxLayout, QGraphicsDropShadowEffect,
                               QGraphicsOpacityEffect, QWidget, QGridLayout, QComboBox,
                               QCheckBox, QPushButton, QColorDialog, QSpinBox)

STYLES = ['기본 카드형','투명형','말풍선형','미니멀형','네온형','사용자 지정']
DEFAULT = dict(style=0, opacity=100, nick='#86dbff', text='#eef1ff', bg='#1c2033',
               auto=True, outline=False, shadow=False, animate=False, lifetime=0)
SAMPLE = [dict(key=str(i),user=str(i),nickname=n,content=c) for i,(n,c) in enumerate([
    ('달빛산책','오늘도 출석했어요!'),('민트초코','이번 스테이지도 가보자!'),('새벽별','방금 진짜 멋있었어요')])]


class ChatLabel(QLabel):
    nickname = None

    def document(self,width):
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setDefaultFont(self.font())
        opt = doc.defaultTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(opt)
        cursor = QTextCursor(doc)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(self.nick_color))
        cursor.insertText(self.nickname,fmt)
        fmt.setForeground(self.palette().windowText())
        cursor.insertText(self.text()[len(self.nickname):],fmt)
        doc.setTextWidth(max(1,width))
        return doc

    def heightForWidth(self,width):
        if self.nickname is None:
            return super().heightForWidth(width)
        return int(self.document(width).size().height()+0.99)+2

    def paintEvent(self, event):
        if self.nickname is not None:
            doc = self.document(self.width())
            painter = QPainter(self)
            painter.translate(0,max(0,(self.height()-doc.size().height())/2))
            if self.outline:
                shadow = doc.clone()
                cursor = QTextCursor(shadow)
                cursor.select(QTextCursor.Document)
                fmt = QTextCharFormat()
                fmt.setForeground(QColor('#070815'))
                cursor.mergeCharFormat(fmt)
                for dx,dy in ((-1,0),(1,0),(0,1),(0,-1)):
                    painter.save()
                    painter.translate(dx,dy)
                    shadow.drawContents(painter)
                    painter.restore()
            doc.drawContents(painter)
            return
        if not self.outline:
            return super().paintEvent(event)
        painter = QPainter(self)
        flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignVCenter
        painter.setPen(QColor('#070815'))
        for dx,dy in ((-1,0),(1,0),(0,1),(0,-1)):
            painter.drawText(self.contentsRect().translated(dx,dy), flags, self.text())
        painter.setPen(self.palette().windowText().color())
        painter.drawText(self.contentsRect(), flags, self.text())


def card_for(message, design, family, size, animate=False):
    style = design['style']
    palette = ('#b9a2ff','#6ee7cb','#f4b6d7','#85c9ff','#f5cf8f')
    color = design['nick']
    if design['auto']:
        color = palette[hashlib.sha256(message['user'].encode()).digest()[0] % len(palette)]
    rgb = QColor(design['bg']).getRgb()[:3]
    alpha = round(2.55*design['opacity'])
    background = f'rgba({rgb[0]},{rgb[1]},{rgb[2]},{alpha})'
    border = f'border:1px solid #30374e;border-left:3px solid {color};border-radius:12px;'
    if style in (1,3) or alpha == 0:
        background, border = 'transparent', 'border:none;'
    elif style == 2:
        border = 'border-radius:18px;border-bottom-left-radius:2px;'
    elif style == 4:
        border = f'border:1px solid {color};border-radius:9px;'
    elif style == 5:
        border = 'border-radius:8px;'
    card = QFrame()
    card.setObjectName('messageCard')
    card.setStyleSheet(f'QFrame#messageCard {{background:{background};{border}}}')
    box = QVBoxLayout(card)
    box.setContentsMargins(*((3,3,3,3) if style in (1,3) else (14,12,14,14)))
    box.setSpacing(6)
    lines = [(message['nickname'], max(12,size-3),color),(message['content'],size,design['text'])]
    if style == 3:
        lines = [(message['nickname']+'  ·  '+message['content'],size,design['text'])]
    for text, pixels, ink in lines:
        label = ChatLabel()
        if style == 3:
            label.nickname = message['nickname']
            label.nick_color = color
        label.outline = design['outline']
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setText(text)
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setStyleSheet(f'background:transparent;border:none;color:{ink};font-size:{pixels}px;font-family:{json.dumps(family,ensure_ascii=False)};')
        if design['shadow'] or style == 4:
            effect = QGraphicsDropShadowEffect(label)
            effect.setColor(QColor(color if style==4 else '#000000'))
            effect.setOffset(0 if style==4 else 2)
            effect.setBlurRadius(12 if style==4 else 4)
            label.setGraphicsEffect(effect)
        box.addWidget(label)
    if animate and design['animate']:
        effect = QGraphicsOpacityEffect(card)
        card.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect,b'opacity',card)
        fade.setDuration(240)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.finished.connect(lambda: card.setGraphicsEffect(None))
        fade.start()
    return card


class DesignPanel(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        try:
            self.options = {**DEFAULT, **json.loads(controller.settings.value('design','{}'))}
        except (ValueError,TypeError):
            self.options = DEFAULT.copy()
        for key,default in DEFAULT.items():
            if type(self.options[key]) is not type(default):
                self.options[key] = default
        for key,maximum in [('style',len(STYLES)-1),('opacity',100),('lifetime',3600)]:
            if not 0<=self.options[key]<=maximum:
                self.options[key] = DEFAULT[key]
        for key in ('nick','text','bg'):
            color = QColor(self.options[key])
            self.options[key] = color.name() if color.isValid() else DEFAULT[key]
        grid = QGridLayout(self)
        self.style_box = QComboBox()
        self.style_box.addItems(STYLES)
        self.style_box.setCurrentIndex(self.options['style'])
        self.style_box.currentIndexChanged.connect(lambda v:self.change('style',v))
        grid.addWidget(QLabel('채팅 스타일'),0,0)
        grid.addWidget(self.style_box,0,1,1,2)
        for row,key,title,maximum,suffix in [(1,'opacity','카드 불투명도',100,'%'),(2,'lifetime','유지 시간',3600,'초')]:
            spin = QSpinBox()
            spin.setRange(0,maximum)
            spin.setSuffix(suffix)
            if key=='lifetime':
                spin.setSpecialValueText('계속 표시')
            spin.setValue(self.options[key])
            spin.valueChanged.connect(lambda value,k=key:self.change(k,value))
            grid.addWidget(QLabel(title),row,0)
            grid.addWidget(spin,row,1,1,2)
        for col,(key,title) in enumerate([('nick','닉네임'),('text','본문'),('bg','배경')]):
            button = QPushButton(title)
            button.clicked.connect(lambda _,k=key,b=button:self.pick(k,b))
            self.swatch(button,key)
            grid.addWidget(button,3,col)
        for i,(key,title) in enumerate([('auto','닉네임 자동 색상'),('outline','글자 외곽선'),('shadow','그림자'),('animate','등장 효과')]):
            check = QCheckBox(title)
            check.setChecked(self.options[key])
            check.toggled.connect(lambda v,k=key:self.change(k,v))
            if key=='auto':
                self.auto = check
            grid.addWidget(check,4+i//2,i%2,1,1 if i%2==0 else 2)
        self.sample = QWidget()
        self.sample.setFixedWidth(300)
        self.sample.setStyleSheet('background:#101321;border-radius:10px')
        self.samples = QVBoxLayout(self.sample)
        self.samples.setAlignment(Qt.AlignVCenter)
        grid.addWidget(self.sample,0,3,7,1)
        test = QPushButton('가상 채팅 테스트')
        test.clicked.connect(self.example)
        grid.addWidget(test,6,0,1,3)
        self.clear_timer = QTimer(self, singleShot=True)
        self.clear_timer.timeout.connect(self.clear)
        self.change('style',self.options['style'])

    def swatch(self,button,key):
        button.setStyleSheet('border-bottom:4px solid '+self.options[key])

    def pick(self,key,button):
        value = QColorDialog.getColor(QColor(self.options[key]),self)
        if value.isValid():
            if key=='nick':
                self.auto.setChecked(False)
            self.change(key,value.name())
            self.swatch(button,key)

    def change(self,key,value):
        self.options[key] = value
        c = self.controller
        c.settings.setValue('design',json.dumps(self.options))
        for view in (c.overlay.chat,c.recording.chat):
            view.design = self.options.copy()
            view._render()
        self.example()

    def clear(self):
        while self.samples.count():
            card = self.samples.takeAt(0).widget()
            card.hide()
            card.deleteLater()

    def example(self):
        self.clear_timer.stop()
        self.clear()
        chat = self.controller.recording.chat
        for message in SAMPLE[:2]:
            self.samples.addWidget(card_for(message,self.options,chat.font_family,chat.font_size,True))
        if self.options['lifetime']:
            self.clear_timer.start(self.options['lifetime']*1000)

