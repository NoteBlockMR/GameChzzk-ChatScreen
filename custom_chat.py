"""Native chat-only presentation; the official browser is a hidden receiver."""
import time
from design import DEFAULT, card_for
import json
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget, QDialog, QVBoxLayout, QScrollArea, QLabel, QFrame

SNAPSHOT = r'''(() => {
 const state = window.__gvTransport || 'unknown';
 const resultFor = (status, rows=[]) => JSON.stringify({status, rows});
 if (location.hostname !== 'chzzk.naver.com') {
   return resultFor(location.hostname === 'nid.naver.com' ? 'auth' : 'unknown');
 }
 // Check visible site notices only, never classify a viewer's message as a prompt.
 const rowSelector = '[class*="live_chatting_list_item"], [class*="chatting_message"]';
 const notices = '[role="dialog"],[role="alert"],button,h1,h2,h3,p,strong,[class*="adult"],[class*="age_limit"],[class*="blind_text"]';
 for (const node of document.querySelectorAll(notices)) {
   if (node.closest(rowSelector) || node.querySelector(rowSelector) || !node.getClientRects().length) continue;
   const text = (node.innerText || '').replace(/\s+/g,'');
   if (text.length > 600) continue;
   if (/성인인증|연령인증|나이인증|19세이상(만|시청|이용|의)|청소년이용불가|성인만(시청|이용)|로그인후(시청|이용가능)/.test(text)) {
     return resultFor('auth');
   }
 }
 const result = [], seen = new Set();
 for (const row of document.querySelectorAll(rowSelector)) {
   const prop = Object.keys(row).find(k => k.startsWith('__reactFiber$'));
   let fiber = prop && row[prop], message;
   for (let i=0; fiber && i<20; i++, fiber=fiber.return) {
     if (fiber.memoizedProps?.chatMessage) { message=fiber.memoizedProps.chatMessage; break; }
   }
   if (!message || typeof message.user !== 'string' || !Number.isFinite(message.time)) continue;
   if (row.closest('[data-gv-moderated]') || row.querySelector('[data-gv-moderated]')) continue;
   if (message.status && message.status !== 'NORMAL') continue;
   const key = message.user + ':' + message.time;
   if (seen.has(key)) continue;
   let profile = message.profile;
   if (typeof profile === 'string') { try { profile=JSON.parse(profile); } catch { profile={}; } }
   const nickname = profile?.nickname || row.querySelector('[class*="nickname"]')?.textContent;
   const content = message.content;
   if (!nickname || typeof content !== 'string' || !content.trim()) continue;
   seen.add(key);
   result.push({key, user:message.user, nickname, content});
 }
 return resultFor(state, result.slice(-100));
})()'''


class CustomChatPanel(QWidget):
    loadFinished = Signal(bool)
    healthChanged = Signal()

    def __init__(self, profile, web_factory, parent=None):
        super().__init__(parent)
        self.font_size = 16
        self.font_family = "Malgun Gothic"
        self.messages = []
        self.design = DEFAULT.copy()
        self.seen_at = {}
        self.cards = {}
        self.last_style = None
        self.generation = 0
        self.pending = False
        self.health = 'idle'
        self.target_url = None
        self.retries = 0
        self.changed_at = time.monotonic()
        self.dialog = QDialog(self)
        self.dialog.setWindowTitle('치지직 로그인 · 연결 확인 (녹화 화면과 별도)')
        self.dialog.resize(460, 720)
        self.login_layout = QVBoxLayout(self.dialog)
        # A never-laid-out/hidden web view has a 0×0 viewport: CHZZK's
        # virtual list then produces no rows. Render offscreen at a real size.
        self.receiver = QWidget(self, Qt.WindowType.Tool)
        self.receiver.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.receiver.resize(380, 800)
        self.receiver_layout = QVBoxLayout(self.receiver)
        self.source = web_factory(profile, self.receiver)
        self.receiver_layout.addWidget(self.source)
        self.receiver.show()
        self.dialog.finished.connect(self._hide_login)
        self.popups = self.source.popups
        self.popups.append(self.dialog)
        self.source.loadStarted.connect(self._starting)
        self.source.loadFinished.connect(self._loaded)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        # Wrapped cards can change height after the first layout pass. Follow
        # the final scroll range, not the previous frame's maximum.
        self.scroll.verticalScrollBar().rangeChanged.connect(self._scroll_to_latest)
        self.scroll.setStyleSheet('QScrollArea,QWidget#chatFeed {background:#101321;} QScrollBar:vertical {width:4px;background:#101321;} QScrollBar::handle:vertical {background:#635c88;min-height:20px;}')
        self.feed = QWidget()
        self.feed.setObjectName('chatFeed')
        self.rows = QVBoxLayout(self.feed)
        self.rows.setContentsMargins(16, 20, 16, 20)
        self.rows.setSpacing(12)
        self.rows.addStretch()
        self.scroll.setWidget(self.feed)
        layout.addWidget(self.scroll)
        self._render()
        self.timer = QTimer(self)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def set_overlay_style(self, enabled):
        if not hasattr(self, 'normal_style'):
            self.normal_style = self.scroll.styleSheet()
        self.scroll.setStyleSheet(self.normal_style.replace('#101321', 'transparent')
                                  if enabled else self.normal_style)
        self.scroll.viewport().setAutoFillBackground(not enabled)
        self.feed.setAutoFillBackground(not enabled)

    def page(self):
        return self.source.page()

    def url(self):
        return self.source.url()

    def load(self, url):
        self.target_url = url
        self.retries = 0
        self._starting()
        self.source.load(url)

    def reload(self):
        if self.target_url:
            self.load(self.target_url)
        else:
            self.source.reload()

    def setHtml(self, *args):
        self.target_url = None
        self.source.setHtml(*args)

    def show_login(self):
        self.login_layout.addWidget(self.source)
        self.source.show()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def _hide_login(self, _result):
        self.receiver_layout.addWidget(self.source)
        self.receiver.show()
        self.source.show()

    def set_font_family(self, family):
        self.font_family = family
        self._render()

    def set_font_size(self, size):
        self.font_size = max(12, min(24, int(size)))
        self._render()

    def _starting(self):
        self.changed_at = time.monotonic()
        self.empty.setText('대화가 모이는 곳\n채널 연결 후 메시지를 기다리고 있어요')
        self._health('loading' if self.target_url else 'idle')
        self.seen_at.clear()
        self.generation += 1
        self.pending = False
        self.messages = []
        self._render()

    def _loaded(self, ok):
        if self.target_url:
            self._health('unknown' if ok else 'failed')
        self.loadFinished.emit(ok)
        if not ok and not self.messages:
            self.empty.setText('연결하지 못했어요\n설정에서 새로고침해 주세요')

    def _health(self, status):
        if self.health != status:
            self.health = status
            self.changed_at = time.monotonic()
            self.healthChanged.emit()

    def _recover(self):
        if not self.target_url or self.dialog.isVisible() or getattr(self,'auth_busy',False):
            return
        elapsed = time.monotonic()-self.changed_at
        if ((self.health == 'loading' and elapsed >= 30) or
                (self.pending and time.monotonic()-self.poll_started >= 10)):
            # Discard replies from the stalled document before retrying.
            self._starting()
            self._loaded(False)
            return
        if self.health == 'open' and elapsed >= 30:
            self.retries = 0
        if self.health in ('closed','failed') and self.retries < 3 and elapsed >= (5,15,45)[self.retries]:
            self.retries += 1
            self._starting()
            self.source.load(self.target_url)

    def _poll(self):
        self._recover()
        if self.health in ('loading','failed'):
            return
        if self.pending:
            return
        self.pending = True
        self.poll_started = time.monotonic()
        generation = self.generation
        def receive(raw):
            if generation != self.generation:
                return
            self.pending = False
            try:
                snapshot = json.loads(raw)
                messages = snapshot['rows']
                status = snapshot['status']
            except (ValueError, TypeError, KeyError):
                return
            if self.target_url:
                self._health(status)
            if isinstance(messages, list) and (messages != self.messages or self.design["lifetime"]):
                self.messages = messages
                self._render()
        self.page().runJavaScript(SNAPSHOT, 0, receive)

    def _scroll_to_latest(self, *_args):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _render(self):
        now = time.monotonic()
        ttl = self.design['lifetime']
        entries = [(m.get('key',str(i)),m) for i,m in enumerate(self.messages)]
        self.seen_at = {k:self.seen_at.get(k,now) for k,m in entries}
        visible = [(k,m) for k,m in entries if not ttl or now-self.seen_at[k]<ttl]
        style = (self.font_size,self.font_family,tuple(self.design.items()))
        if self.last_style == style and visible == [(k,item[0]) for k,item in self.cards.items()]:
            return
        if not hasattr(self,'empty'):
            self.empty = QLabel('대화가 모이는 곳\n채널 연결 후 메시지를 기다리고 있어요')
            self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.empty.setWordWrap(True)
            self.empty.setStyleSheet('color:#8f99b7;background:transparent;padding:24px 0;font-size:13px;')
            self.rows.addWidget(self.empty)
        self.empty.setVisible(not self.messages and not ttl)
        old, self.cards = self.cards, {}
        for index,(key,message) in enumerate(visible,2):
            previous = old.get(key)
            if previous and previous[0]==message and style==self.last_style:
                _,card = old.pop(key)
            else:
                card = card_for(message,self.design,self.font_family,self.font_size,
                                previous is None and index==len(visible)+1)
            self.cards[key] = (message,card)
            if self.rows.indexOf(card)!=index:
                self.rows.insertWidget(index,card)
        for _,card in old.values():
            self.rows.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.last_style = style
        QTimer.singleShot(0,self,self._scroll_to_latest)
