import json
import re
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (QLabel,QCheckBox,QWidget,QVBoxLayout,QPushButton,QComboBox)

VERSION = '1.2.0'
REPO = 'NoteBlockMR/GameChzzk-ChatScreen'


def latest_app(items):
    versions = []
    for item in items:
        tag = item.get('tag_name','')
        if not item.get('prerelease') and not item.get('draft') and re.fullmatch(r'v\d+\.\d+\.\d+',tag):
            if any(a['name'].startswith('ChzzkChatLounge-') and a['name'].endswith('.zip') for a in item.get('assets',[])):
                versions.append(tuple(map(int,tag[1:].split('.'))))
    return max(versions,default=None)


class Preferences(QWidget):
    def __init__(self,output):
        super().__init__()
        layout = QVBoxLayout(self)
        s = output.settings
        layout.addWidget(QLabel('캡처 목표 프레임 · 다음 게임 연결부터 적용'))
        self.fps = QComboBox()
        self.fps.addItems(['30 FPS','60 FPS'])
        self.fps.setCurrentIndex(int(s.value('fps',30,type=int)==60))
        self.fps.currentIndexChanged.connect(lambda i:s.setValue('fps',60 if i else 30))
        layout.addWidget(self.fps)
        self.retry = QCheckBox('게임 재실행 시 자동 복구 (게임 창 캡처)')
        self.retry.setChecked(s.value('retry',False,type=bool))
        self.retry.toggled.connect(output.set_retry)
        layout.addWidget(self.retry)
        layout.addWidget(QLabel('같은 실행 파일과 창 제목이 일치하는 창이 하나일 때만 다시 연결합니다.'))
        self.network = QNetworkAccessManager(self)
        self.check = QPushButton('GitHub 업데이트 확인')
        self.check.clicked.connect(self.query)
        layout.addWidget(self.check)
        self.result = QLabel('현재 버전  v'+VERSION)
        layout.addWidget(self.result)
        self.link = QPushButton('GitHub에서 다운로드')
        self.link.clicked.connect(lambda:QDesktopServices.openUrl(self.url))
        self.link.hide()
        layout.addWidget(self.link)
        layout.addStretch()

    def query(self):
        self.check.setEnabled(False)
        self.link.hide()
        self.result.setText('릴리스 확인 중…')
        req = QNetworkRequest(QUrl(f'https://api.github.com/repos/{REPO}/releases?per_page=50'))
        req.setTransferTimeout(12000)
        reply = self.network.get(req)
        reply.finished.connect(lambda:self.finished(reply))

    def finished(self,reply):
        self.check.setEnabled(True)
        reply.deleteLater()
        try:
            version = latest_app(json.loads(bytes(reply.readAll())))
            if not version:
                raise ValueError()
        except (ValueError,TypeError,KeyError,AttributeError):
            self.result.setText('릴리스를 확인할 수 없습니다. 잠시 후 다시 시도하세요.')
            return
        tag = 'v'+'.'.join(map(str,version))
        self.url = QUrl(f'https://github.com/{REPO}/releases/tag/{tag}')
        self.result.setText('새 버전  '+tag if version>tuple(map(int,VERSION.split('.'))) else '현재 최신 버전입니다.')
        self.link.show()

