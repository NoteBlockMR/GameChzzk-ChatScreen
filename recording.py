"""OBS에서 창 하나로 캡처하는 게임 + 오른쪽 채팅 출력 창."""
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from scene import SceneEditor, read_scene, scaled_rect, AVATAR_RECT
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from capture import GameCapture, DesktopRegionCapture, window_state, list_windows, executable
import time
from channel import chat_url
from chat_theme import apply_chat_theme


class GamePreview(QWidget):
    def __init__(self):
        super().__init__()
        self.image = None
        self.message = '게임 화면을 기다리고 있습니다'
        self.setMinimumWidth(240)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#080c12'))
        if self.image is None:
            painter.setPen(QColor('#9cafbf'))
            painter.drawText(self.rect().adjusted(25, 25, -25, -25),
                             Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)
            return
        size = self.image.size().scaled(self.size(), self.aspect)
        rect = self.rect()
        rect.setSize(size)
        rect.moveCenter(self.rect().center())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(rect, self.image)


class AvatarLayer(QWidget):
    """Independent window capture, never fall back to desktop pixels."""
    notice = Signal(str)
    stopped = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet('background:transparent')
        self.capture = self.image = self.hwnd = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.hide()

    def start(self, hwnd):
        if hwnd == self.hwnd and self.capture and not self.capture.closed:
            return
        self.stop()
        try:
            self.hwnd = hwnd
            self.capture = GameCapture(hwnd, alpha=True)
            self.capture.start()
        except Exception as exc:
            self.stop()
            self.notice.emit(f'버추얼 캡처 실패 · {exc}')
            return
        self.started = time.monotonic()
        self.timer.start(33)
        self.notice.emit('버추얼 연결 중')

    def tick(self):
        if self.capture.closed:
            self.stop()
            self.notice.emit('버추얼 창 종료 · 다시 선택하세요')
            return
        if window_state(self.hwnd):
            if self.image is not None:
                self.hide()
                self.image = None
                self.notice.emit('버추얼 창을 복원하세요')
            return
        frame = self.capture.take_frame()
        if frame is not None:
            if self.image is None:
                self.notice.emit('버추얼 연결됨')
            self.image = frame
            self.show()
            self.update()
        elif self.image is None and self.started and time.monotonic()-self.started>5:
            self.started = None
            self.notice.emit('버추얼 화면 대기 중 · 최소화 여부 확인')

    def paintEvent(self,event):
        if self.image is not None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            rect = self.rect()
            rect.setSize(self.image.size().scaled(self.size(), Qt.KeepAspectRatio))
            rect.moveCenter(self.rect().center())
            painter.drawImage(rect,self.image)

    def stop(self):
        self.hide()
        self.timer.stop()
        capture = self.capture
        self.capture = self.image = self.hwnd = None
        if capture:
            self.stopped.emit()
            try:
                capture.stop()
            except Exception as exc:
                self.notice.emit(f'버추얼 종료 오류 · {exc}')


class RecordingWindow(QWidget):
    output_closed = Signal()
    scene_saved = Signal()
    scene_changed = Signal(bool)
    status = Signal(str)
    capture_method_changed = Signal(str)

    def __init__(self, profile, chat_factory, settings):
        super().__init__()
        self.setWindowTitle('CHZZK 게임 + 채팅 — OBS 녹화용')
        self.setMinimumSize(800, 450)
        self.resize(1280, 720)
        self.settings = settings
        self.capture = None
        self.channel = ''
        self.frame_count = 0
        self.elapsed_ticks = 0
        self.setObjectName('recording')
        self.setStyleSheet('#recording {background:#080c12}')
        self.art = QLabel(self)
        self.art.setStyleSheet('background:transparent')
        self.art.setScaledContents(True)
        self.art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.preview = GamePreview()
        self.preview.setParent(self)
        self.panel = QWidget(self)
        self.panel.setObjectName('chatPanel')
        self.panel.setStyleSheet('#chatPanel { background:#0e1020; border-left:1px solid #38334f; }')
        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        header = QWidget()
        header.setStyleSheet('background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #302745,stop:1 #171b30);')
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(20, 18, 20, 16)
        label = QLabel('CHAT LOUNGE')
        label.setStyleSheet('background:transparent;color:#e8dfff;font-size:21px;font-weight:bold;letter-spacing:2px;')
        header_layout.addWidget(label)
        subtitle = QLabel('CHZZK  /  플레이에 대화를 더하다')
        subtitle.setStyleSheet('background:transparent;color:#b5a8d1;font-size:11px;')
        header_layout.addWidget(subtitle)
        panel_layout.addWidget(header)
        self.chat = chat_factory(profile, self.panel)
        panel_layout.addWidget(self.chat, 1)
        self.header = header
        self.avatar = AvatarLayer(self)
        self.avatar_configured = False
        self.chat_width = 340
        self.editor = None
        path = settings.value('scene/path', '')
        pixmap = QPixmap(path) if path else QPixmap()
        self.apply_scene(path if not pixmap.isNull() else '', pixmap, read_scene(settings, path))
        apply_chat_theme(self.chat)
        self.chat.setHtml('<html lang="ko"><body style="background:#101923;color:#9aafc1;font:16px sans-serif;padding:30px;line-height:1.8">채널을 연결하면<br>이곳에 채팅이 표시됩니다.</body></html>')
        self.chat.loadFinished.connect(self.chat_loaded)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.retry_timer = QTimer(self)
        self.retry_timer.setInterval(2500)
        self.retry_timer.timeout.connect(self.reconnect)
        self.target = None
        self.timer.timeout.connect(self.update_frame)

    def set_channel(self, channel, *, reconnect=False):
        url = chat_url(channel)
        if reconnect or channel != self.channel:
            self.channel = channel
            self.chat.load(QUrl(url))

    def chat_loaded(self, ok):
        if self.chat.url().scheme() == 'https':
            self.status.emit('녹화용 채팅 페이지 로드 완료' if ok else '녹화용 채팅 로드 실패 · 새로고침하세요.')

    def set_chat_width(self, width):
        self.chat_width = max(280, min(500, int(width)))
        self.arrange()

    def edit_scene(self):
        if self.editor is None:
            self.editor = SceneEditor(self)
        self.editor.open_editor()

    def apply_scene(self, path, pixmap, scene):
        self.path, self.scene = path, scene
        self.scene_changed.emit(bool(path))
        self.art.setPixmap(pixmap)
        self.art.setVisible(bool(path))
        self.art.stackUnder(self.panel if path and scene['front'] else self.preview)
        self.header.setVisible(not path)
        self.panel.setStyleSheet('background:transparent' if path else
                                 '#chatPanel { background:#0e1020; border-left:1px solid #38334f; }')
        self.chat.set_overlay_style(bool(path))
        self.preview.setMinimumWidth(0 if path else 240)
        self.preview.aspect = (Qt.AspectRatioMode.IgnoreAspectRatio if path and scene['stretch']
                               else Qt.AspectRatioMode.KeepAspectRatio)
        self.preview.update()
        self.arrange()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        self.avatar.setGeometry(scaled_rect(self.scene.get('avatar',AVATAR_RECT),self.size()))
        if hasattr(self,'curtain'):
            self.curtain.setGeometry(self.rect())
        if self.path:
            self.art.setGeometry(self.rect())
            self.preview.setGeometry(scaled_rect(self.scene['game'], self.size()))
            self.panel.setGeometry(scaled_rect(self.scene['chat'], self.size()))
        else:
            split = self.width() - self.chat_width
            self.preview.setGeometry(0, 0, split, self.height())
            self.panel.setGeometry(split, 0, self.chat_width, self.height())

    def set_font_size(self, size):
        apply_chat_theme(self.chat, size)

    def set_retry(self,enabled):
        self.settings.setValue('retry',enabled)
        if not enabled:
            self.retry_timer.stop()
            self.target = None
        elif self.capture and self.capture_mode!='desktop':
            self.remember_game(self.capture_hwnd)

    def remember_game(self,hwnd):
        title = dict(list_windows()).get(hwnd)
        path = executable(hwnd)
        if title and path:
            self.target = (path,title)

    def reconnect(self):
        if not self.target or not self.isVisible():
            self.retry_timer.stop()
            return
        path,title = self.target
        matches = [h for h,t in list_windows() if t==title and executable(h)==path]
        if len(matches)==1 and not window_state(matches[0]):
            target = self.target
            if not self.start_capture(matches[0],'window'):
                self.target = target
                self.retry_timer.start()

    def start_capture(self, hwnd, mode='window'):
        self.stop_capture()
        self.capture_hwnd = hwnd
        self.capture_mode = mode
        self.timeout_reported = False
        self.waiting_message = ''
        try:
            state = window_state(hwnd)
            if state:
                raise RuntimeError(state)
            interval = 16 if self.settings.value('fps',30,type=int)==60 else 33
            self.timer.setInterval(interval)
            if mode!='desktop' and self.settings.value('retry',False,type=bool):
                self.remember_game(hwnd)
            self.capture = (DesktopRegionCapture(hwnd,int(self.winId()),interval)
                            if mode=='desktop' else GameCapture(hwnd,interval))
            self.capture.start()
        except Exception as exc:
            self.stop_capture()
            if mode == 'auto' and not window_state(hwnd):
                return self.start_capture(hwnd, 'desktop')
            self.preview.message = f'게임 연결 실패\n{exc}'
            self.preview.update()
            self.status.emit(f'게임 연결 실패: {exc}')
            return False
        self.frame_count = 0
        self.elapsed_ticks = 0
        self.preview.message = '게임 연결 중…\n게임 창을 최소화하지 마세요.'
        self.preview.update()
        self.last_frame_at = time.monotonic()
        self.timer.start()
        self.capture_method_changed.emit('화면 영역 캡처 · 게임을 맨 앞으로 두세요' if mode == 'desktop' else 'Windows 게임 창 캡처')
        self.status.emit('게임 연결 중 · OBS에서 녹화용 창을 윈도우 캡처로 선택하세요.')
        return True

    def update_frame(self):
        if self.capture is None:
            return
        if self.capture.closed:
            message = self.capture.error or '게임 창이 닫혔거나 캡처가 종료되었습니다.'
            target = self.target
            self.stop_capture()
            if target:
                self.target = target
                self.retry_timer.start()
                message += ' 게임 재연결 대기 중…'
            self.preview.message = message
            self.status.emit(message)
            return
        self.elapsed_ticks += 1
        waiting = getattr(self.capture, 'waiting', '') or window_state(self.capture_hwnd)
        if waiting:
            if self.waiting_message == waiting:
                return
            self.waiting_message = waiting
            self.preview.image = None
            self.preview.message = waiting
            self.preview.update()
            self.status.emit(waiting)
            return
        if self.waiting_message:
            self.waiting_message = ''
            self.timeout_reported = False
            self.last_frame_at = time.monotonic()
            self.preview.message = '게임 화면을 기다리고 있습니다'
            self.preview.update()
            self.status.emit(self.preview.message)
        image = self.capture.take_frame()
        if image is not None:
            resumed = self.preview.image is None or self.timeout_reported
            self.timeout_reported = False
            self.preview.image = image
            self.preview.update()
            self.frame_count += 1
            self.last_frame_at = time.monotonic()
            if resumed:
                self.status.emit('게임 화면 수신 중 · 실제 게임 조작은 원래 게임 창에서 하세요.')
        elif not self.timeout_reported and time.monotonic() - self.last_frame_at >= 5:
            self.timeout_reported = True
            if self.frame_count:
                # Static windows may legitimately stop producing frames.
                self.status.emit('5초 동안 새 화면이 없습니다. 게임이 움직여도 화면이 멈춰 있으면 다시 연결하세요.')
                return
            if self.capture_mode == 'auto':
                self.start_capture(self.capture_hwnd, 'desktop')
                return
            message = '게임 화면을 받지 못했습니다.\n게임의 최소화를 해제하고 창 모드로 바꿔 보세요.\n계속 안 되면 설정의 캡처 방식을 호환 모드로 바꾸고 다시 연결하세요.'
            self.preview.message = message
            self.preview.update()
            self.status.emit(message.replace('\n', ' '))

    def stop_capture(self):
        self.capture_hwnd = None
        self.retry_timer.stop()
        self.target = None
        self.timer.stop()
        capture, self.capture = self.capture, None
        if capture:
            try:
                capture.stop()
            except Exception as exc:
                self.status.emit(f'캡처 종료: {exc}')
        self.preview.image = None
        self.preview.message = '설정 창에서 게임을 선택하고 연결하세요.'
        self.preview.update()

    def closeEvent(self, event):
        self.avatar.stop()
        self.stop_capture()
        self.output_closed.emit()
        for popup in list(self.chat.popups):
            popup.close()
        self.status.emit('녹화용 창을 닫았습니다. 게임 연결 버튼으로 다시 열 수 있습니다.')
        super().closeEvent(event)
