"""게임 위 채팅 오버레이 + 게임/채팅을 합친 OBS 녹화용 창."""
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, QSettings, QStandardPaths, Signal, QTimer
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSlider, QSizeGrip, QComboBox, QGroupBox, QSpinBox,
    QTabWidget, QSystemTrayIcon, QMenu, QStyle, QFontComboBox, QDialog, QInputDialog, QCheckBox)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtGui import QColor, QFont, QFontDatabase

from channel import channel_id, chat_url
from hotkeys import GlobalHotkeys
from recording import RecordingWindow
from design import DesignPanel
from scenes import Scenes
from preferences import Preferences
from capture import list_windows, focus_game, executable
from chat_theme import apply_chat_theme
from moderation import install_moderation


class ChatPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main_frame):
        if not main_frame or url.scheme() in ('about', 'data'):
            return True
        host = url.host().lower()
        return url.scheme() == 'https' and (host == 'naver.com' or host.endswith('.naver.com'))


class OfficialChatView(QWebEngineView):
    def __init__(self, profile, parent=None, *, receiver=True):
        super().__init__(parent)
        self.profile = profile
        self.popups = []
        page = ChatPage(profile, self)
        page.setBackgroundColor(QColor('#14171c'))
        page.permissionRequested.connect(lambda permission: permission.deny())
        self.setPage(page)
        if receiver:
            install_moderation(self)
            apply_chat_theme(self)

    def createWindow(self, _kind):
        popup = OfficialChatView(self.profile, self, receiver=False)
        popup.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.setWindowTitle('치지직 / 네이버 로그인')
        popup.resize(520, 760)
        self.popups.append(popup)
        popup.page().windowCloseRequested.connect(popup.close)
        popup.destroyed.connect(lambda: self.popups.remove(popup) if popup in self.popups else None)
        popup.show()
        return popup


from custom_chat import CustomChatPanel


class ChatView(CustomChatPanel):
    def __init__(self, profile, parent=None):
        super().__init__(profile, OfficialChatView, parent)


class DragBar(QLabel):
    def __init__(self, parent):
        super().__init__('CHAT LOUNGE  ·  드래그하여 이동', parent)
        self.setStyleSheet('background:#29233f;color:#e8dfff;padding:12px;font-weight:bold;letter-spacing:1px;')
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.offset = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.offset = event.globalPosition().toPoint() - self.window().pos()

    def mouseMoveEvent(self, event):
        if self.offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self.offset)

    def mouseReleaseEvent(self, event):
        self.offset = None

    def mouseDoubleClickEvent(self, event):
        self.window().settings_requested.emit()


class ChatOverlay(QWidget):
    changed = Signal()
    settings_requested = Signal()

    def __init__(self, profile, settings):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle('치지직 게임 오버레이')
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.settings = settings
        self.locked = False
        self.resize(380, 600)
        self.setMinimumSize(280, 200)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.bar = DragBar(self)
        self.bar.setToolTip('드래그: 이동 · 더블클릭: 설정 창 열기')
        layout.addWidget(self.bar)
        self.chat = ChatView(profile, self)
        layout.addWidget(self.chat, 1)
        self.bottom = QWidget()
        row = QHBoxLayout(self.bottom)
        row.setContentsMargins(8, 0, 0, 0)
        row.addWidget(QLabel('오른쪽 아래 모서리로 크기 조절'), 1)
        row.addWidget(QSizeGrip(self))
        layout.addWidget(self.bottom)
        self.reset_position()
        saved = settings.value('geometry')
        if saved is not None:
            self.restoreGeometry(saved)
        # A disconnected monitor must not strand the overlay off-screen.
        if not any(screen.availableGeometry().intersects(self.geometry()) for screen in QApplication.screens()):
            self.reset_position()
        self.chat.setHtml('<html lang="ko"><body style="background:#14171c;color:#dce4ed;font:15px sans-serif;padding:25px;line-height:1.8">설정 창에서 치지직 채널 주소를 입력하세요.<br><br>채팅창을 게임 위 원하는 위치로 옮긴 뒤<br><b>게임 모드</b>를 켜세요.<br><br>Ctrl+Alt+F8: 클릭 통과 켜기/끄기<br>Ctrl+Alt+F9: 채팅 숨기기/표시</body></html>')

    def reset_position(self):
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(380, min(600, screen.height() - 40))
        self.move(screen.right() - self.width() - 20, screen.top() + 20)

    def set_locked(self, locked):
        was_visible = self.isVisible()
        geometry = self.geometry()
        self.locked = bool(locked)
        self.bar.setVisible(not self.locked)
        self.bottom.setVisible(not self.locked)
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, self.locked)
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, self.locked)
        self.setGeometry(geometry)
        if was_visible:
            self.show()
        self.changed.emit()

    def toggle_visible(self):
        self.setVisible(not self.isVisible())
        self.changed.emit()

    def save(self):
        self.settings.setValue('geometry', self.saveGeometry())
        self.settings.sync()


class Controller(QWidget):
    def __init__(self, profile, settings=None, register_hotkeys=True):
        super().__init__()
        self.settings = settings if settings is not None else QSettings('NoteBlockCode', 'ChzzkOverlayPython')
        self.setWindowTitle('치지직 게임 · 녹화 화면 설정')
        self.resize(1060, 600)
        self.overlay = ChatOverlay(profile, self.settings)
        self.recording = RecordingWindow(profile, ChatView, self.settings)
        self.auth_window = None
        self.closing = False
        self.receivers = (self.overlay.chat,self.recording.chat)
        self.hotkeys = None
        layout = QVBoxLayout(self)
        title = QLabel('게임 + 치지직 채팅')
        title.setStyleSheet('font-size:20px;color:#00e8a4;font-weight:bold;padding:8px 0;')
        layout.addWidget(title)
        root = layout
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        home = QWidget()
        layout = QVBoxLayout(home)
        self.tabs.addTab(home,'홈')
        self.channel = QLineEdit(str(self.settings.value('channel', '')))
        self.channel.setPlaceholderText('https://chzzk.naver.com/live/채널ID')
        self.channel.returnPressed.connect(self.connect_chat)
        layout.addWidget(self.channel)
        row = QHBoxLayout()
        self.add_button(row, '채팅 연결', self.connect_chat)
        self.add_button(row, '새로고침', self.reload_chats)
        self.add_button(row, '로그인 · 연결 확인', self.overlay.chat.show_login)
        self.add_button(row, '위치 초기화', self.reset_overlay)
        layout.addLayout(row)
        self.chat_health = QLabel()
        self.chat_health.setWordWrap(True)
        self.chat_health.setStyleSheet('color:#86dbff;padding:5px')
        root.addWidget(self.chat_health)
        self.auth_button = self.add_button(layout,'19세 이상 방송 · 공식 로그인 및 인증',self.verify_access)
        self.overlay.chat.dialog.finished.connect(self.after_login)
        for receiver in self.receivers:
            receiver.healthChanged.connect(self.show_health)
        self.show_health()
        group = QGroupBox('선택한 화면의 게임 캡처')
        self.capture_group = group
        output_layout = QVBoxLayout(group)
        row = QHBoxLayout()
        self.game_windows = QComboBox()
        self.game_windows.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.game_windows.setMinimumWidth(240)
        row.addWidget(self.game_windows, 1)
        self.add_button(row, '창 목록 새로고침', self.refresh_game_windows)
        output_layout.addLayout(row)
        row = QHBoxLayout()
        self.add_button(row,'버추얼 화면 선택',self.pick_avatar)
        self.avatar_name = QLabel('미지정')
        self.avatar_name.setMinimumWidth(0)
        row.addWidget(self.avatar_name,1)
        self.avatar_clear = self.add_button(row,'선택 지우기',self.clear_avatar)
        output_layout.addLayout(row)
        row = QHBoxLayout()
        self.avatar_enabled = QCheckBox('버추얼 사용')
        self.avatar_enabled.setToolTip('체크를 해제하면 프로그램과 배치를 기억하고 버추얼 캡처만 중지합니다.')
        self.avatar_enabled.clicked.connect(self.toggle_avatar)
        row.addWidget(self.avatar_enabled)
        self.avatar_status = QLabel()
        self.avatar_status.setWordWrap(True)
        row.addWidget(self.avatar_status,1)
        output_layout.addLayout(row)
        self.recording.avatar.notice.connect(self.avatar_status.setText)
        self.recording.avatar.stopped.connect(self.avatar_status.clear)
        row = QHBoxLayout()
        row.addWidget(QLabel('캡처 방식'))
        self.capture_mode = QComboBox()
        self.capture_mode.addItem('자동 (실패 시 화면 영역 캡처)', 'auto')
        self.capture_mode.addItem('게임 창 캡처만 사용', 'window')
        self.capture_mode.addItem('화면 영역 캡처 (호환 모드)', 'desktop')
        row.addWidget(self.capture_mode, 1)
        output_layout.addLayout(row)
        self.capture_method_label = QLabel('현재 캡처 방식: 연결 전')
        self.capture_method_label.setWordWrap(True)
        self.recording.capture_method_changed.connect(lambda method: self.capture_method_label.setText('현재 캡처 방식: ' + method))
        output_layout.addWidget(self.capture_method_label)
        capture_hint = QLabel('호환 모드는 화면에 보이는 게임 영역을 가져옵니다. 게임을 맨 앞으로 두고 녹화용 창은 뒤에 두세요. 다른 창이 겹치면 함께 찍힙니다.')
        capture_hint.setWordWrap(True)
        output_layout.addWidget(capture_hint)
        row = QHBoxLayout()
        self.add_button(row, '이 화면에 연결 · 녹화용 창 열기', self.open_recording)
        self.add_button(row, '캡처 중지', self.stop_recording)
        self.add_button(row, '원래 게임으로 돌아가기', self.return_to_game)
        output_layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel('출력 크기'))
        self.output_size = QComboBox()
        self.output_size.addItem('1280 × 720', (1280, 720))
        self.output_size.addItem('1920 × 1080', (1920, 1080))
        self.output_size.currentIndexChanged.connect(self.resize_recording)
        row.addWidget(self.output_size)
        row.addWidget(QLabel('채팅 폭'))
        self.chat_width = QSpinBox()
        self.chat_width.setRange(280, 500)
        self.chat_width.setValue(340)
        self.chat_width.setSuffix(' px')
        self.chat_width.valueChanged.connect(self.recording.set_chat_width)
        row.addWidget(self.chat_width)
        row.addWidget(QLabel('글자'))
        self.chat_font = QSpinBox()
        self.chat_font.setRange(12, 24)
        self.chat_font.setValue(16)
        self.chat_font.valueChanged.connect(self.set_chat_font)
        row.addWidget(self.chat_font)
        output_layout.addLayout(row)
        font_row = QHBoxLayout()
        font_row.addWidget(QLabel('채팅 폰트'))
        self.chat_font_family = QFontComboBox()
        self.chat_font_family.setToolTip('Windows에 설치된 폰트 · 새 폰트를 설치했다면 앱을 다시 실행하세요.')
        saved_family = str(self.settings.value('chat_font_family', 'Malgun Gothic'))
        if saved_family not in QFontDatabase.families():
            saved_family = 'Malgun Gothic'
        self.chat_font_family.setCurrentFont(QFont(saved_family))
        self.chat_font_family.currentFontChanged.connect(self.set_chat_font_family)
        font_row.addWidget(self.chat_font_family, 1)
        self.chat_width.setEnabled(not self.recording.path)
        self.recording.scene_changed.connect(self.chat_width.setDisabled)
        output_layout.addLayout(font_row)
        self.set_chat_font_family(self.chat_font_family.currentFont())
        hint = QLabel('OBS → 윈도우 캡처 → CHZZK 게임 + 채팅 — OBS 녹화용\n클라이언트 영역 캡처를 켜세요. 게임 소리는 OBS에서 별도로 추가합니다.')
        hint.setWordWrap(True)
        output_layout.addWidget(hint)
        self.workspace = QWidget()
        tools = QHBoxLayout(self.workspace)
        self.tabs.addTab(self.workspace,'게임 캡처 · 화면 편집')
        self.design_panel = DesignPanel(self)
        self.tabs.addTab(self.design_panel,'채팅 디자인')
        self.chat_font.valueChanged.connect(self.design_panel.example)
        self.chat_font_family.currentFontChanged.connect(self.design_panel.example)
        self.scenes = Scenes(self.recording)
        tools.addWidget(self.scenes,1)
        tools.addWidget(group,1)
        self.live = False
        self.avatar_live = False
        self.recording.output_closed.connect(self.capture_stopped)
        self.session_windows = {}
        self.scenes.switched.connect(self.switch_source)
        self.scenes.transitioning.connect(group.setDisabled)
        self.preferences = Preferences(self.recording)
        self.tabs.addTab(self.preferences,'환경설정')
        row = QHBoxLayout()
        self.lock_button = self.add_button(row, '', lambda: self.overlay.set_locked(not self.overlay.locked))
        self.visible_button = self.add_button(row, '', self.overlay.toggle_visible)
        layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel('채팅창 불투명도'))
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(30, 100)
        try:
            opacity = int(self.settings.value('opacity', 90))
        except (ValueError, TypeError):
            opacity = 90
        self.opacity.setValue(max(30, min(100, opacity)))
        row.addWidget(self.opacity, 1)
        self.opacity_label = QLabel()
        row.addWidget(self.opacity_label)
        self.opacity.valueChanged.connect(self.set_opacity)
        layout.addLayout(row)
        instructions = QLabel('① 게임을 창 모드/테두리 없는 창 모드로 실행\n② 채팅창 위치·크기 조절 → 게임 모드 켜기\n③ 게임으로 돌아가면 채팅 위에서도 게임 클릭 가능\n\nCtrl+Alt+F8: 게임 모드 전환 · Ctrl+Alt+F9: 숨김/표시\n설정 창은 최소화해도 됩니다. 닫으면 오버레이도 종료됩니다.')
        instructions.setWordWrap(True)
        layout.addWidget(instructions)
        self.status = QLabel('채널 주소를 입력하세요.')
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.hotkey_status = QLabel()
        self.hotkey_status.setWordWrap(True)
        layout.addWidget(self.hotkey_status)
        self.overlay.chat.loadFinished.connect(self.loaded)
        self.recording.status.connect(self.status.setText)
        self.overlay.changed.connect(self.sync_buttons)
        self.overlay.settings_requested.connect(self.show_settings)
        self.overlay.show()
        self.set_opacity(self.opacity.value())
        self.sync_buttons()
        self.switch_source()
        self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon), self)
        self.tray.setToolTip('CHZZK Chat Lounge · 클릭하면 설정 열기')
        self.tray_menu = QMenu(self)
        self.settings_action = self.tray_menu.addAction('설정 창 열기')
        self.settings_action.triggered.connect(self.show_settings)
        self.tray_menu.addAction('채팅 숨김 / 표시', self.overlay.toggle_visible)
        self.tray_menu.addAction('채팅 편집 모드', lambda: self.overlay.set_locked(False))
        self.tray_menu.addSeparator()
        self.tray_menu.addAction('종료', self.close)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()
        instructions.setText(instructions.text() + '\n설정 다시 열기: 트레이 아이콘 클릭 또는 채팅 상단 더블클릭')
        if register_hotkeys:
            self.hotkeys = GlobalHotkeys(QApplication.instance(), {
                0x5101: (0x77, lambda: self.overlay.set_locked(not self.overlay.locked)),
                0x5102: (0x78, self.overlay.toggle_visible),
            })
            if self.hotkeys.failed:
                self.hotkey_status.setText('일부 전역 단축키를 등록하지 못했습니다. 다른 앱의 단축키를 해제하거나 이 설정 창 버튼을 사용하세요.')
        if self.channel.text():
            self.connect_chat()

    @staticmethod
    def add_button(layout, text, callback):
        button = QPushButton(text)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def show_settings(self):
        if not any(screen.availableGeometry().intersects(self.frameGeometry()) for screen in QApplication.screens()):
            area = QApplication.primaryScreen().availableGeometry()
            self.move(area.topLeft() + (area.center() - area.topLeft()) / 2)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_settings()

    def set_opacity(self, value):
        self.overlay.setWindowOpacity(value / 100)
        self.opacity_label.setText(f'{value}%')
        self.settings.setValue('opacity', value)

    def refresh_game_windows(self):
        previous = self.game_windows.currentData()
        self.game_windows.clear()
        self.game_windows.addItem('이 화면에 연결할 게임 창 선택',None)
        for hwnd, title in list_windows():
            self.game_windows.addItem(title, hwnd)
        index = self.game_windows.findData(previous)
        if index >= 0:
            self.game_windows.setCurrentIndex(index)
        if not previous:
            self.restore_selection()

    def restore_selection(self):
        source = self.scenes.items[self.scenes.active].get('source')
        if not source:
            return
        combo = self.game_windows
        indexes = [i for i in range(1,combo.count()) if combo.itemText(i)==source['title']]
        remembered = self.session_windows.get(source['id'])
        for i in indexes:
            if combo.itemData(i)==remembered and executable(remembered)==source['exe']:
                combo.setCurrentIndex(i)
                return
        if source['exe']:
            matches = [i for i in indexes if executable(combo.itemData(i))==source['exe']]
            if len(matches)==1:
                combo.setCurrentIndex(matches[0])

    def stop_recording(self):
        self.recording.avatar.stop()
        self.recording.stop_capture()
        self.capture_stopped()

    def capture_stopped(self):
        self.live = self.avatar_live = False
        self.avatar_status.setText('연결 대기' if self.avatar_enabled.isChecked() else '사용 안 함')
        self.capture_method_label.setText('캡처 중지됨')

    def pick_avatar(self):
        from uuid import uuid4
        choices = {}
        for hwnd,title in list_windows():
            exe = executable(hwnd)
            program = Path(exe).name or '프로그램'
            label = f'{program}  ·  {title}'
            if label in choices:
                label += f'  ({hwnd})'
            choices[label] = (hwnd,title,exe)
        if not choices:
            self.avatar_status.setText('버추얼 프로그램을 먼저 실행하세요.')
            return
        label,ok = QInputDialog.getItem(self,'버추얼 화면 선택','실행 중인 프로그램 · 창 제목',
                                       sorted(choices,key=str.casefold),0,False)
        if not ok:
            return
        hwnd,title,exe = choices[label]
        source = dict(id=uuid4().hex,title=title,exe=exe)
        self.session_windows[source['id']] = hwnd
        self.scenes.items[self.scenes.active]['avatar_source'] = source
        self.toggle_avatar(True)

    def toggle_avatar(self, enabled):
        item = self.scenes.items[self.scenes.active]
        if enabled and not item.get('avatar_source'):
            self.avatar_enabled.setChecked(False)
            self.pick_avatar()
            return
        item['avatar_enabled'] = enabled
        self.scenes.persist()
        if enabled:
            self.recording.show()
        self.avatar_live = enabled or self.live
        self.sync_avatar()

    def clear_avatar(self):
        self.scenes.items[self.scenes.active].pop('avatar_source',None)
        self.toggle_avatar(False)

    def sync_avatar(self):
        out = self.recording
        item = self.scenes.items[self.scenes.active]
        source = item.get('avatar_source')
        enabled = bool(source and item.get('avatar_enabled',False))
        self.avatar_enabled.setChecked(enabled)
        out.avatar_configured = enabled
        self.avatar_clear.setEnabled(bool(source))
        name = (' · '.join(filter(None,[Path(source['exe']).name,source['title']]))
                if source else '미지정')
        self.avatar_name.setTextFormat(Qt.PlainText)
        self.avatar_name.setText(self.avatar_name.fontMetrics().elidedText(name,Qt.ElideMiddle,180))
        self.avatar_name.setToolTip(source['title'] if source else '')
        if out.editor and out.editor.isVisible():
            out.editor.enable_fields()
        if not enabled or not self.avatar_live:
            out.avatar.stop()
            self.avatar_status.setText('연결 대기' if enabled else
                                      '사용 안 함 · 선택 유지' if source else '사용 안 함')
            return
        matches = [h for h,t in list_windows() if t==source['title'] and executable(h)==source['exe']]
        hwnd = self.session_windows.get(source['id'])
        if hwnd not in matches:
            hwnd = matches[0] if source['exe'] and len(matches)==1 else None
        if hwnd is None:
            out.avatar.stop()
            self.avatar_status.setText('버추얼 창을 식별할 수 없습니다. 다시 선택하세요.')
            return
        self.session_windows[source['id']] = hwnd
        out.avatar.start(hwnd)

    def switch_source(self):
        item = self.scenes.items[self.scenes.active]
        self.capture_group.setTitle(item['name']+' · 게임 캡처')
        self.game_windows.setCurrentIndex(0)
        self.refresh_game_windows()
        source = item.get('source',{})
        self.capture_mode.setCurrentIndex(max(0,self.capture_mode.findData(source.get('mode','auto'))))
        if not self.recording.isVisible():
            self.live = self.avatar_live = False
        self.sync_avatar()
        if not self.live:
            self.capture_method_label.setText('게임을 선택한 후 연결 버튼을 누르세요.')
            return
        hwnd = self.game_windows.currentData()
        if hwnd is None:
            self.recording.stop_capture()
            msg = ('저장한 게임 창을 찾을 수 없거나 같은 창이 여러 개입니다.' if source
                   else '이 화면에 연결된 게임이 없습니다.')
            self.recording.preview.message = msg
            self.capture_method_label.setText(msg+' 게임을 선택하고 연결하세요.')
            if source.get('exe') and source['mode']!='desktop' and self.preferences.retry.isChecked():
                self.recording.target = (source['exe'],source['title'])
                self.recording.retry_timer.start()
            return
        self.recording.start_capture(hwnd,self.capture_mode.currentData())

    def resize_recording(self):
        self.recording.resize(*self.output_size.currentData())

    def set_chat_font_family(self, font):
        family = font.family()
        self.overlay.chat.set_font_family(family)
        self.recording.chat.set_font_family(family)
        self.settings.setValue("chat_font_family", family)

    def set_chat_font(self, size):
        self.recording.set_font_size(size)
        apply_chat_theme(self.overlay.chat, size)

    def reload_chats(self):
        self.overlay.chat.reload()
        if self.recording.channel:
            self.recording.chat.reload()

    def show_health(self):
        labels = {'idle':'미연결','loading':'연결 중','open':'채팅 소켓 연결',
                  'closed':'연결 끊김','failed':'페이지 오류','auth':'로그인·연령 인증 확인 필요',
                  'unknown':'수신 상태 미확인'}
        parts = []
        for name,view in zip(('오버레이','녹화'),self.receivers):
            if not view.target_url:
                continue
            text = labels.get(view.health,'미확인')
            if view.health in ('closed','failed'):
                text += ' · 자동 재시도 대기' if view.retries<3 else ' · 새로고침 필요'
            parts.append(name+'  '+text)
        msg = '   /   '.join(parts)
        if any(v.health=='auth' for v in self.receivers):
            msg += '\n홈 → 19세 이상 방송 · 공식 로그인 및 인증에서 확인하세요.'
        self.chat_health.setText(msg)
        self.chat_health.setVisible(bool(parts))

    def verify_access(self):
        if self.auth_window:
            self.auth_window.raise_()
            self.auth_window.activateWindow()
            return
        try:
            key = channel_id(self.channel.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        if any(not v.target_url or v.target_url.toString()!=chat_url(key) for v in self.receivers):
            self.connect_chat()
        dialog = self.auth_window = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle('치지직 공식 방송 · 로그인 및 연령 인증')
        dialog.resize(960,720)
        box = QVBoxLayout(dialog)
        box.addWidget(QLabel('공식 페이지에서 로그인과 연령 확인을 마친 뒤 아래 버튼을 누르세요. 화면 공유에 주의하세요.'))
        browser = OfficialChatView(self.overlay.chat.source.profile,dialog,receiver=False)
        browser.page().setAudioMuted(True)
        box.addWidget(browser,1)
        self.add_button(box,'인증 창 닫고 두 채팅 다시 연결',dialog.accept)
        for view in self.receivers:
            view.auth_busy = True
        def done(_):
            self.auth_window = None
            for view in self.receivers:
                view.auth_busy = False
            self.after_login()
        dialog.finished.connect(done)
        dialog.show()
        browser.load(QUrl(f'https://chzzk.naver.com/live/{key}'))

    def after_login(self):
        if not self.closing and not self.auth_window:
            for view in self.receivers:
                if view.target_url:
                    view.reload()

    def open_recording(self):
        hwnd = self.game_windows.currentData()
        if hwnd is None:
            self.status.setText('게임을 실행한 뒤 창 목록을 새로고침하세요.')
            return
        if self.channel.text().strip():
            try:
                key = channel_id(self.channel.text())
            except ValueError as exc:
                self.status.setText(str(exc))
                return
            self.recording.set_channel(key)
        self.resize_recording()
        self.recording.show()
        mode = self.capture_mode.currentData()
        if self.recording.start_capture(hwnd, mode):
            from uuid import uuid4
            source = dict(id=uuid4().hex,title=self.game_windows.currentText(),
                          exe=executable(hwnd),mode=mode)
            self.session_windows[source['id']] = hwnd
            self.scenes.items[self.scenes.active]['source'] = source
            self.scenes.sync()
            self.live = self.avatar_live = True
            self.sync_avatar()

    def return_to_game(self):
        hwnd = getattr(self.recording, 'capture_hwnd', None) or self.game_windows.currentData()
        if not focus_game(hwnd):
            self.status.setText('게임 창을 앞으로 가져오지 못했습니다. Alt+Tab으로 직접 돌아가세요.')

    def sync_buttons(self):
        self.lock_button.setText('편집 모드로 전환' if self.overlay.locked else '게임 모드 켜기 (클릭 통과)')
        self.visible_button.setText('채팅 숨기기' if self.overlay.isVisible() else '채팅 표시')

    def reset_overlay(self):
        self.overlay.set_locked(False)
        self.overlay.reset_position()
        self.overlay.show()
        self.sync_buttons()

    def connect_chat(self):
        try:
            key = channel_id(self.channel.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.channel.setText(f'https://chzzk.naver.com/live/{key}')
        self.settings.setValue('channel', self.channel.text())
        self.overlay.chat.load(QUrl(chat_url(key)))
        self.recording.set_channel(key, reconnect=True)
        self.status.setText('치지직 채팅 페이지를 불러오는 중…')

    def loaded(self, success):
        if self.overlay.chat.url().scheme() == 'https':
            self.status.setText('페이지 로드 완료 · 실제 채팅 연결 상태는 채팅창을 확인하세요.' if success else '채팅 로드 실패 · 네트워크 확인 후 새로고침하세요.')

    def closeEvent(self, event):
        self.closing = True
        if self.auth_window:
            self.auth_window.close()
        self.tray.hide()
        if self.hotkeys is not None:
            self.hotkeys.close()
            self.hotkeys = None
        self.overlay.save()
        self.recording.close()
        self.overlay.close()
        for popup in list(self.overlay.chat.popups):
            popup.close()
        super().closeEvent(event)


STYLE = '''
QWidget { background:#14171c; color:#eaf0f7; font-family:'Malgun Gothic'; font-size:13px; }
QTabWidget::pane {border:1px solid #353e54}
QTabBar::tab {background:#202739;color:#b7c2d9;padding:10px 18px;margin-right:3px}
QTabBar::tab:selected {color:#66f5d7;background:#293546;border-bottom:2px solid #4ce8cc}
QListWidget::item {padding:10px;border-bottom:1px solid #283047}
QListWidget::item:selected {background:#203f48;color:#72ffe4}
QSpinBox,QComboBox {padding:5px}
QLineEdit { background:#202733; border:1px solid #364152; border-radius:5px; padding:9px; }
QPushButton { background:#273342; border:1px solid #405169; border-radius:5px; padding:9px; }
QPushButton:hover { background:#36516a; }
'''


def main():
    import tempfile
    smoke = '--package-smoke' in sys.argv
    smoke_dir = tempfile.TemporaryDirectory(prefix='chzzk-package-test-') if smoke else None
    app = QApplication(sys.argv)
    app.setApplicationName('ChzzkOverlayPython')
    app.setStyleSheet(STYLE)
    profile = QWebEngineProfile(app) if smoke else QWebEngineProfile('chzzk-overlay', app)
    storage = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)) / 'browser'
    profile.setPersistentStoragePath(str(storage))
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
    settings = QSettings(str(Path(smoke_dir.name) / 'settings.ini'), QSettings.Format.IniFormat) if smoke else None
    window = Controller(profile, settings, register_hotkeys=not smoke)
    window.show()
    QTimer.singleShot(0, window.show_settings)
    if smoke:
        def check_startup():
            import ctypes
            from ctypes import wintypes
            visible = ctypes.windll.user32.IsWindowVisible
            visible.argtypes = [wintypes.HWND]
            if not visible(int(window.winId())):
                print('PACKAGE_SMOKE_SETTINGS_HIDDEN', flush=True)
                app.exit(2)
                return
            print('PACKAGE_SMOKE_SETTINGS_VISIBLE', flush=True)
            window.hide()
            window.settings_action.trigger()
            if not visible(int(window.winId())):
                print('PACKAGE_SMOKE_TRAY_RESTORE_FAILED', flush=True)
                app.exit(3)
                return
            print('PACKAGE_SMOKE_TRAY_RESTORE_OK', flush=True)
            window.close()
        QTimer.singleShot(1500, check_startup)
    result = app.exec()
    import shiboken6
    shiboken6.delete(window.overlay)
    shiboken6.delete(window.recording)
    shiboken6.delete(window)
    shiboken6.delete(profile)
    if smoke_dir:
        smoke_dir.cleanup()
    return result


if __name__ == '__main__':
    sys.exit(main())
