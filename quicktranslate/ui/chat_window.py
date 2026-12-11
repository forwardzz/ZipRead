# -*- coding: utf-8 -*-
"""LLM 对话窗口：全局热键唤醒、流式输出、无 OCR 截图注入附件。"""

import ctypes
import ctypes.wintypes as wt
import html
import re
import time

import quicktranslate.config_store as config_store
import quicktranslate.llm as llm
import quicktranslate.shot.screenshot_capture as screenshot_capture
import quicktranslate.workers as workers
from quicktranslate.config_store import append_chat_message, clear_chat_history, load_chat_history, log
from quicktranslate.qt_compat import (
    EVENT_MOUSE_MOVE, EVENT_MOUSE_PRESS, EVENT_MOUSE_RELEASE, FRAME_NONE,
    POLICY_EXPANDING, QApplication, QColor, QCursor, QFrame,
    QGraphicsDropShadowEffect, QHBoxLayout, QImage, QLabel, QPixmap, QPlainTextEdit,
    QPushButton, QScrollArea, QSizeGrip, QTextBrowser, QTimer, QToolButton,
    QVBoxLayout, QWidget, Qt, pyqtSignal,
)
from quicktranslate.theme import chat_qss, resolve_dark, theme_colors, toast_color
from quicktranslate.ui.ui_utils import _event_global_pos, fit_dialog_size

CHAT_DEFAULT_W = 560
CHAT_DEFAULT_H = 640
CHAT_MIN_W = 420
CHAT_MIN_H = 380
MAX_ATTACHMENTS = 6

_FENCE_RE = re.compile(r"```([^\n`]*)\n(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def prepare_image_data_url(image, max_edge=1600):
    """把 QImage 内存缩放为 PNG data URI，绝不落盘，且兼容未打包 JPEG 插件。"""
    if image is None or image.isNull():
        raise ValueError("截图图像为空")
    target = QImage(image)
    target.setDevicePixelRatio(1.0)
    limit = int(max_edge or 0)
    if limit > 0 and max(target.width(), target.height()) > limit:
        target = target.scaled(limit, limit, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        target.setDevicePixelRatio(1.0)
    png_bytes = screenshot_capture.image_to_png_bytes(target)
    return llm.png_bytes_to_data_url(png_bytes)


def _format_inline_markdown(text, t):
    """转义行内文本并渲染 `code` 与 **bold**。"""
    parts = []
    pos = 0
    for m in _INLINE_CODE_RE.finditer(text):
        before = html.escape(text[pos:m.start()])
        before = _BOLD_RE.sub(r"<b>\1</b>", before)
        parts.append(before)
        code = html.escape(m.group(1))
        parts.append(
            "<code style='background:%s;padding:1px 4px;border-radius:3px;"
            "font-family:Consolas,monospace;font-size:12px'>%s</code>"
            % (t["detail_bg"], code)
        )
        pos = m.end()
    tail = html.escape(text[pos:])
    tail = _BOLD_RE.sub(r"<b>\1</b>", tail)
    parts.append(tail)
    return "".join(parts)


def markdown_to_html(text, t):
    """轻量 Markdown → HTML（代码块、标题、列表、粗体、行内代码），全转义防注入。"""
    raw = str(text or "")
    blocks = []
    pos = 0
    for m in _FENCE_RE.finditer(raw):
        if m.start() > pos:
            blocks.append(("text", raw[pos:m.start()], ""))
        blocks.append(("code", m.group(2), m.group(1).strip()))
        pos = m.end()
    if pos < len(raw):
        blocks.append(("text", raw[pos:], ""))

    out = []
    for kind, body, lang in blocks:
        if kind == "code":
            lang_bar = (
                "<div style='color:%s;font-size:11px;margin-bottom:3px'>%s</div>"
                % (t["subtext"], html.escape(lang))
                if lang else ""
            )
            out.append(
                "<div style='background:%s;border:1px solid %s;border-radius:6px;"
                "padding:7px 9px;margin:6px 0'>"
                "%s<pre style='margin:0;white-space:pre-wrap;word-break:break-word;"
                "font-family:Consolas,monospace;font-size:12px;color:%s'>%s</pre></div>"
                % (t["window_bg"], t["border"], lang_bar, t["text"],
                   html.escape(body.rstrip("\r\n")))
            )
            continue
        in_list = False
        for line in body.splitlines():
            s = line.strip()
            if s.startswith(("- ", "* ")):
                if not in_list:
                    out.append("<ul style='margin:3px 0 3px 18px;padding:0'>")
                    in_list = True
                out.append("<li>%s</li>" % _format_inline_markdown(s[2:].strip(), t))
                continue
            if in_list:
                out.append("</ul>")
                in_list = False
            if not s:
                out.append("<div style='height:5px'></div>")
            elif s.startswith("### "):
                out.append("<p style='margin:6px 0 2px 0;font-weight:bold'>%s</p>"
                           % _format_inline_markdown(s[4:].strip(), t))
            elif s.startswith("## ") or s.startswith("# "):
                heading = s.lstrip("#").strip()
                out.append("<p style='margin:7px 0 3px 0;font-weight:bold;font-size:14px'>%s</p>"
                           % _format_inline_markdown(heading, t))
            else:
                out.append("<p style='margin:2px 0;line-height:1.55'>%s</p>"
                           % _format_inline_markdown(line, t))
        if in_list:
            out.append("</ul>")
    return "".join(out) or "<p style='margin:2px 0'>&nbsp;</p>"


def render_chat_html(turns, dark=False):
    """将完整对话轮次渲染为 QTextBrowser 可展示的 HTML。"""
    t = theme_colors(dark)
    if not turns:
        return (
            "<div style='font-family:Microsoft YaHei UI,Segoe UI;color:%s;"
            "padding:26px 12px;text-align:center;line-height:1.7'>"
            "<div style='font-size:14px;color:%s;font-weight:bold;margin-bottom:6px'>"
            "QuickTranslate 对话助手</div>"
            "<div style='font-size:12px'>按 <b>Alt+S</b> 或点击下方「📷 截图」框选画面直接提问（不经 OCR）；"
            "<br>也支持 <b>Ctrl+V</b> 粘贴剪贴板图片，或点击「🔍 截图翻译」做 OCR 翻译。</div>"
            "</div>" % (t["subtext"], t["text"])
        )

    cards = []
    for idx, turn in enumerate(turns):
        role = turn.get("role")
        text = str(turn.get("text") or turn.get("content") or "")
        img_count = int(turn.get("image_count") or len(turn.get("image_urls") or []))
        if role == "user":
            badge = (
                "<span style='display:inline-block;background:%s;color:%s;"
                "border:1px solid %s;border-radius:4px;padding:1px 6px;"
                "font-size:11px;margin-bottom:4px'>🖼 附截图 ×%d</span><br>"
                % (t["field_bg"], t["accent"], t["border"], img_count)
                if img_count > 0 else ""
            )
            body = (
                "<div style='white-space:pre-wrap;word-break:break-word;line-height:1.5'>%s</div>"
                % html.escape(text)
                if text.strip() else ""
            )
            cards.append(
                "<div style='background:%s;border-left:3px solid %s;border-radius:8px;"
                "padding:8px 10px;margin:6px 0'>"
                "<div style='font-size:11px;color:%s;margin-bottom:3px'>你</div>"
                "%s%s</div>"
                % (t["selected"], t["accent"], t["subtext"], badge, body)
            )
        else:
            model = str(turn.get("model") or "").strip()
            streaming = bool(turn.get("streaming"))
            header_right = ""
            if not streaming and text.strip():
                header_right = (
                    " &nbsp;<a href='copy:%d' style='color:%s;text-decoration:none;"
                    "font-size:11px'>复制</a>" % (idx, t["link"])
                )
            elif streaming:
                header_right = " &nbsp;<span style='color:%s'>生成中…</span>" % t["accent"]
            label = "助手%s" % (" · " + html.escape(model) if model else "")
            body_html = (
                markdown_to_html(text, t)
                if text.strip()
                else "<span style='color:%s'>正在思考…</span>" % t["subtext"]
            )
            cards.append(
                "<div style='background:%s;border:1px solid %s;border-radius:8px;"
                "padding:8px 10px;margin:6px 0'>"
                "<div style='font-size:11px;color:%s;margin-bottom:4px'>%s%s</div>"
                "%s</div>"
                % (t["detail_bg"], t["border"], t["subtext"], label, header_right, body_html)
            )
    return (
        "<div style='font-family:Microsoft YaHei UI,Segoe UI;font-size:13px;color:%s'>%s</div>"
        % (t["text"], "".join(cards))
    )


class ChatInputEdit(QPlainTextEdit):
    """多行对话输入框：Enter 发送、Shift+Enter 换行、Ctrl+V 支持粘贴图片。"""

    submit_requested = pyqtSignal()
    image_pasted = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.composing = False
        self.setObjectName("chatInput")
        self.setPlaceholderText("输入问题…（Enter 发送 · Shift+Enter 换行 · Ctrl+V 贴图）")
        self.setFixedHeight(68)

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if (not self.composing
                and event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and not (event.modifiers() & Qt.ShiftModifier)):
            self.submit_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source):
        if source is not None and source.hasImage():
            raw = source.imageData()
            if isinstance(raw, QImage):
                img = raw
            elif isinstance(raw, QPixmap):
                img = raw.toImage()
            else:
                img = QImage()
            if img.isNull():
                cb = QApplication.clipboard()
                if cb is not None:
                    img = cb.image()
            if not img.isNull():
                self.image_pasted.emit(img)
                return
        super().insertFromMimeData(source)


class AttachmentStrip(QWidget):
    """待发送截图附件缩略图条（全程内存，不落盘）。"""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chatAttachBar")
        self._items = []
        self._next_id = 1

        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 5, 6, 5)
        outer.setSpacing(6)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(FRAME_NONE)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(50)

        self.inner = QWidget()
        self.row = QHBoxLayout(self.inner)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        self.row.addStretch(1)
        self.scroll.setWidget(self.inner)
        outer.addWidget(self.scroll, 1)

        self.hide()

    def count(self):
        return len(self._items)

    def images(self):
        return [item["image"] for item in self._items]

    def add_image(self, image):
        if image is None or image.isNull():
            return False, "截图为空"
        if len(self._items) >= MAX_ATTACHMENTS:
            return False, "单条消息最多附带 %d 张截图" % MAX_ATTACHMENTS
        copy_img = QImage(image)
        copy_img.setDevicePixelRatio(1.0)
        att_id = self._next_id
        self._next_id += 1
        self._items.append({
            "id": att_id,
            "image": copy_img,
            "size": "%d×%d" % (copy_img.width(), copy_img.height()),
        })
        self._rebuild()
        self.changed.emit()
        return True, ""

    def remove_image(self, att_id):
        before = len(self._items)
        self._items = [item for item in self._items if item["id"] != att_id]
        if len(self._items) != before:
            self._rebuild()
            self.changed.emit()

    def clear(self):
        if not self._items:
            return
        self._items = []
        self._rebuild()
        self.changed.emit()

    def _rebuild(self):
        while self.row.count():
            item = self.row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        for entry in self._items:
            chip = QFrame()
            chip.setObjectName("chatAttachChip")
            lay = QHBoxLayout(chip)
            lay.setContentsMargins(4, 3, 4, 3)
            lay.setSpacing(5)

            thumb = QLabel()
            pm = QPixmap.fromImage(entry["image"]).scaled(
                44, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            thumb.setPixmap(pm)
            thumb.setToolTip("截图 %s（不经过 OCR，随提问发送给模型）" % entry["size"])
            lay.addWidget(thumb)

            meta = QLabel(entry["size"])
            meta.setObjectName("chatAttachMeta")
            lay.addWidget(meta)

            rm = QToolButton()
            rm.setObjectName("chatAttachRemove")
            rm.setText("×")
            rm.setCursor(Qt.PointingHandCursor)
            rm.setToolTip("移除此截图")
            rm.clicked.connect(lambda checked=False, aid=entry["id"]: self.remove_image(aid))
            lay.addWidget(rm)

            self.row.addWidget(chip)

        self.row.addStretch(1)
        self.setVisible(bool(self._items))


class ChatWindow(QWidget):
    """独立非模态多模态对话窗：快捷键呼出、流式响应、截图直注。"""

    def __init__(self, host):
        super().__init__()
        self._host = host
        self.cfg = dict(getattr(host, "cfg", {}) or {})
        self._dark = resolve_dark(self.cfg)
        self._pinned = True
        self._drag_pos = None
        self._worker = None
        self._streaming_index = None
        self._placed_once = False
        self._hidden_for_capture = False
        self._hidden_for_ocr = False
        self._session_id = llm.new_opencode_session()
        self._turns = self._load_initial_turns()

        self._stream_timer = QTimer(self)
        self._stream_timer.setSingleShot(True)
        self._stream_timer.setInterval(40)
        self._stream_timer.timeout.connect(self._render_messages)

        self._apply_window_flags()
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("QuickTranslate Chat")
        self._fit_default_size()
        self._build_ui()
        self.apply_theme(self._dark, self.cfg)
        self._render_messages()

    def _load_initial_turns(self):
        turns = []
        for rec in load_chat_history():
            turns.append({
                "role": rec.get("role"),
                "text": str(rec.get("content") or ""),
                "image_count": int(rec.get("image_count") or 0),
                "image_urls": [],
                "model": str(rec.get("model") or ""),
                "streaming": False,
            })
        return turns

    def _apply_window_flags(self):
        flags = Qt.Tool | Qt.FramelessWindowHint
        if self._pinned:
            flags |= Qt.WindowStaysOnTopHint
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if was_visible:
            self.show()

    def _fit_default_size(self):
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w, h = fit_dialog_size(
                CHAT_DEFAULT_W, CHAT_DEFAULT_H, avail.width(), avail.height(),
                min_width=CHAT_MIN_W, min_height=CHAT_MIN_H,
            )
            self.resize(w, h)
        else:
            self.resize(CHAT_DEFAULT_W, CHAT_DEFAULT_H)
        self.setMinimumSize(CHAT_MIN_W, CHAT_MIN_H)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(0)

        self.panel = QFrame()
        self.panel.setObjectName("chatPanel")
        outer.addWidget(self.panel)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 60))
        self.panel.setGraphicsEffect(shadow)

        root = QVBoxLayout(self.panel)
        root.setContentsMargins(0, 0, 0, 8)
        root.setSpacing(0)

        # 顶栏（可拖动）
        self.header = QFrame()
        self.header.setObjectName("chatHeader")
        self.header.setFixedHeight(42)
        self.header.installEventFilter(self)
        hlay = QHBoxLayout(self.header)
        hlay.setContentsMargins(14, 0, 10, 0)
        hlay.setSpacing(6)

        self.title_label = QLabel("QuickTranslate Chat")
        self.title_label.setObjectName("chatTitle")
        hlay.addWidget(self.title_label)

        self.model_tag = QPushButton("")
        self.model_tag.setObjectName("chatModelTag")
        self.model_tag.setCursor(Qt.PointingHandCursor)
        self.model_tag.setFocusPolicy(Qt.NoFocus)
        self.model_tag.setToolTip("打开设置修改对话模型与 OpenCode Key")
        self.model_tag.clicked.connect(self._open_settings)
        hlay.addWidget(self.model_tag)
        hlay.addStretch(1)

        self.pin_btn = QToolButton()
        self.pin_btn.setObjectName("chatIconBtn")
        self.pin_btn.setText("置顶")
        self.pin_btn.setCheckable(True)
        self.pin_btn.setChecked(self._pinned)
        self.pin_btn.setCursor(Qt.PointingHandCursor)
        self.pin_btn.setFocusPolicy(Qt.NoFocus)
        self.pin_btn.setToolTip("切换窗口置顶")
        self.pin_btn.toggled.connect(self._toggle_pin)
        hlay.addWidget(self.pin_btn)

        self.clear_btn = QToolButton()
        self.clear_btn.setObjectName("chatIconBtn")
        self.clear_btn.setText("清空")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.setFocusPolicy(Qt.NoFocus)
        self.clear_btn.setToolTip("清空全部对话记录与待发送截图")
        self.clear_btn.clicked.connect(self.clear_conversation)
        hlay.addWidget(self.clear_btn)

        self.close_btn = QToolButton()
        self.close_btn.setObjectName("chatCloseBtn")
        self.close_btn.setText("×")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setFocusPolicy(Qt.NoFocus)
        self.close_btn.setToolTip("隐藏对话窗（保留上下文）")
        self.close_btn.clicked.connect(self.hide)
        hlay.addWidget(self.close_btn)
        root.addWidget(self.header)

        # 消息展示区
        self.history_view = QTextBrowser()
        self.history_view.setObjectName("chatHistory")
        self.history_view.setOpenExternalLinks(False)
        self.history_view.setOpenLinks(False)
        self.history_view.anchorClicked.connect(self._on_anchor_clicked)
        self.history_view.setSizePolicy(POLICY_EXPANDING, POLICY_EXPANDING)
        root.addWidget(self.history_view, 1)

        # 底部输入与附件区
        composer = QVBoxLayout()
        composer.setContentsMargins(12, 6, 12, 0)
        composer.setSpacing(6)

        self.attach_strip = AttachmentStrip()
        self.attach_strip.changed.connect(self._sync_controls)
        composer.addWidget(self.attach_strip)

        self.input = ChatInputEdit()
        self.input.submit_requested.connect(self.send_message)
        self.input.image_pasted.connect(self.inject_image)
        composer.addWidget(self.input)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(6)

        self.shot_inject_btn = QPushButton("📷 截图")
        self.shot_inject_btn.setObjectName("chatActionBtn")
        self.shot_inject_btn.setCursor(Qt.PointingHandCursor)
        self.shot_inject_btn.setFocusPolicy(Qt.NoFocus)
        self.shot_inject_btn.setToolTip("框选截图注入对话输入栏（不调用 OCR；激活窗口时也可按截图热键）")
        self.shot_inject_btn.clicked.connect(self.trigger_screenshot_inject)
        action_row.addWidget(self.shot_inject_btn)

        self.shot_ocr_btn = QPushButton("🔍 截图翻译")
        self.shot_ocr_btn.setObjectName("chatActionBtn")
        self.shot_ocr_btn.setCursor(Qt.PointingHandCursor)
        self.shot_ocr_btn.setFocusPolicy(Qt.NoFocus)
        self.shot_ocr_btn.setToolTip("手动启动截图 OCR 翻译（不注入对话）")
        self.shot_ocr_btn.clicked.connect(self.trigger_screenshot_ocr)
        action_row.addWidget(self.shot_ocr_btn)

        self.status_label = QLabel("")
        self.status_label.setObjectName("chatHint")
        action_row.addWidget(self.status_label, 1)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setObjectName("chatStopBtn")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setFocusPolicy(Qt.NoFocus)
        self.stop_btn.clicked.connect(self.stop_generation)
        self.stop_btn.hide()
        action_row.addWidget(self.stop_btn)

        self.send_btn = QPushButton("发送")
        self.send_btn.setObjectName("chatSendBtn")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        action_row.addWidget(self.send_btn)

        self.size_grip = QSizeGrip(self.panel)
        self.size_grip.setFixedSize(14, 14)
        action_row.addWidget(self.size_grip, 0, Qt.AlignBottom)

        composer.addLayout(action_row)
        root.addLayout(composer)
        self._sync_model_tag()
        self._sync_controls()

    # ---------- 主题与状态刷新

    def apply_theme(self, dark, cfg=None):
        self._dark = bool(dark)
        if cfg is not None:
            self.cfg = dict(cfg)
        t = theme_colors(self._dark)
        self.panel.setStyleSheet(chat_qss(t))
        eff = self.panel.graphicsEffect()
        if eff is not None:
            eff.setColor(QColor(0, 0, 0, t["shadow"]))
        self._sync_model_tag()
        self._render_messages(scroll_bottom=False)

    def apply_config(self, cfg):
        self.cfg = dict(cfg or {})
        self._sync_model_tag()
        self._sync_controls()

    def _active_model_label(self):
        resolved = llm.resolve_chat_provider(self.cfg)
        if resolved:
            return "%s · %s" % (resolved["provider"], resolved["model"])
        chat_cfg = self.cfg.get("chat") or {}
        model = (chat_cfg.get("model") or "deepseek-v4.1-flash").strip()
        return "%s（未配置 Key）" % model

    def _sync_model_tag(self):
        self.model_tag.setText(self._active_model_label())

    def _sync_controls(self):
        busy = self._worker is not None and self._worker.isRunning()
        self.send_btn.setVisible(not busy)
        self.stop_btn.setVisible(busy)
        self.shot_inject_btn.setEnabled(not busy)
        self.shot_ocr_btn.setEnabled(not busy)

    def _set_status(self, text, color="#8A8F99"):
        c = toast_color(self._dark, color)
        self.status_label.setText(str(text or ""))
        self.status_label.setStyleSheet("color:%s;font-size:11px;" % c)

    def _render_messages(self, scroll_bottom=True):
        sb = self.history_view.verticalScrollBar()
        prev_val = sb.value() if sb is not None else 0
        self.history_view.setHtml(render_chat_html(self._turns, dark=self._dark))
        if sb is not None:
            if scroll_bottom:
                sb.setValue(sb.maximum())
            else:
                sb.setValue(min(prev_val, sb.maximum()))

    # ---------- 呼出、避让与拖动

    def toggle_window(self):
        if self.isVisible():
            self.hide()
        else:
            self.summon()

    def summon(self):
        if not self._placed_once:
            self._place_near_cursor()
            self._placed_once = True
        self._clamp_to_screen()
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        QTimer.singleShot(20, self._force_foreground)

    def _place_near_cursor(self):
        pos = QCursor.pos()
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = max(geo.left() + 8, min(pos.x() - w // 2, geo.right() - w - 8))
        y = max(geo.top() + 8, min(pos.y() - h // 2, geo.bottom() - h - 8))
        self.move(x, y)

    def _clamp_to_screen(self):
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = max(geo.left() + 8, min(self.x(), geo.right() - w - 8))
        y = max(geo.top() + 8, min(self.y(), geo.bottom() - h - 8))
        if x != self.x() or y != self.y():
            self.move(x, y)

    def _force_foreground(self, tries=2):
        try:
            hwnd = wt.HWND(int(self.winId()))
            u32 = ctypes.windll.user32
            u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
            u32.SetForegroundWindow.argtypes = [wt.HWND]
            u32.ShowWindow(hwnd, 5)
            u32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        if tries > 1 and not self.isActiveWindow():
            QTimer.singleShot(100, lambda: self._force_foreground(tries - 1))

    def _toggle_pin(self, checked):
        self._pinned = bool(checked)
        self._apply_window_flags()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _open_settings(self):
        if hasattr(self._host, "open_settings"):
            self._host.open_settings()

    def eventFilter(self, obj, event):
        if obj is self.header:
            etype = event.type()
            if etype == EVENT_MOUSE_PRESS and event.button() == Qt.LeftButton:
                self._drag_pos = _event_global_pos(event) - self.frameGeometry().topLeft()
                event.accept()
                return True
            if etype == EVENT_MOUSE_MOVE and self._drag_pos is not None and (event.buttons() & Qt.LeftButton):
                self.move(_event_global_pos(event) - self._drag_pos)
                event.accept()
                return True
            if etype == EVENT_MOUSE_RELEASE and event.button() == Qt.LeftButton:
                self._drag_pos = None
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self._worker is not None and self._worker.isRunning():
                self.stop_generation()
            else:
                self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        self.hide()
        event.ignore()

    # ---------- 截图注入与 OCR 翻译分流

    def inject_image(self, image):
        ok, err = self.attach_strip.add_image(image)
        if not ok:
            self._set_status(err, "#C0392B")
            return False
        self._set_status("已注入截图（共 %d 张，不经 OCR）" % self.attach_strip.count(), "#1E8E3E")
        return True

    def _shot_ready(self):
        """当前是否允许新开截图会话：无进行中的截图、无模态窗、宿主已就绪。"""
        if self._hidden_for_capture or self._hidden_for_ocr:
            return False
        shot = getattr(self._host, "_shot", None)
        return bool(shot is not None
                    and not getattr(self._host, "_modal_active", lambda: False)()
                    and not shot.busy)

    def trigger_screenshot_inject(self):
        """先隐藏 Chat 避让屏幕，框选后不走 OCR 直接注入输入栏。"""
        if not self._shot_ready():
            return
        self._hidden_for_capture = self.isVisible()
        if self._hidden_for_capture:
            self.hide()
            QTimer.singleShot(80, self._begin_capture_after_hide)
        else:
            self._begin_capture_after_hide()

    def _begin_capture_after_hide(self):
        shot = getattr(self._host, "_shot", None)
        if shot is None:
            self._restore_after_capture()
            return
        started = shot.start_capture(
            on_captured=self._on_screenshot_captured,
            on_canceled=self._on_screenshot_canceled,
            on_error=self._on_screenshot_error,
        )
        if not started and self._hidden_for_capture:
            self._restore_after_capture()

    def _restore_after_capture(self):
        should_restore = self._hidden_for_capture
        self._hidden_for_capture = False
        if should_restore or not self.isVisible():
            self.summon()

    def _on_screenshot_captured(self, image):
        self._restore_after_capture()
        self.inject_image(image)
        self.input.setFocus()

    def _on_screenshot_canceled(self):
        self._restore_after_capture()
        self._set_status("已取消截图", "#8A8F99")

    def _on_screenshot_error(self, msg):
        self._restore_after_capture()
        self._set_status(str(msg or "截图失败"), "#C0392B")

    def trigger_screenshot_ocr(self):
        """从 Chat 内手动触发原有截图 OCR 翻译卡片（不注入对话）。"""
        if not self._shot_ready():
            return
        self._hidden_for_ocr = self.isVisible()
        if self._hidden_for_ocr:
            self.hide()
            QTimer.singleShot(80, self._begin_ocr_after_hide)
        else:
            self._begin_ocr_after_hide()

    def _begin_ocr_after_hide(self):
        shot = getattr(self._host, "_shot", None)
        if shot is None or not shot.start():
            self.notify_ocr_session_closed()

    def notify_ocr_session_closed(self):
        """OCR 翻译卡片关闭或取消后，若由 Chat 内按钮拉起则恢复 Chat 窗。"""
        if self._hidden_for_ocr:
            self._hidden_for_ocr = False
            self.summon()

    # ---------- 发送、流式与持久化

    def _on_anchor_clicked(self, url):
        target = url.toString()
        if target.startswith("copy:"):
            try:
                idx = int(target[5:])
                turn = self._turns[idx]
            except Exception:
                return
            text = str(turn.get("text") or turn.get("content") or "")
            cb = QApplication.clipboard()
            if cb is not None and text:
                cb.setText(text)
                self._set_status("已复制到剪贴板", "#1E8E3E")

    def send_message(self):
        if self._worker is not None and self._worker.isRunning():
            return
        text = self.input.toPlainText().strip()
        images = self.attach_strip.images()
        if not text and not images:
            self._set_status("请输入问题或先截图", "#8A8F99")
            return
        resolved = llm.resolve_chat_provider(self.cfg)
        if not resolved:
            self._set_status("请先配置 OpenCode / 对话 API Key", "#C0392B")
            return

        chat_cfg = self.cfg.get("chat") or {}
        max_edge = int(chat_cfg.get("max_image_edge") or 1600)
        image_urls = []
        try:
            for img in images:
                image_urls.append(prepare_image_data_url(img, max_edge=max_edge))
        except Exception as e:
            self._set_status("截图编码失败：%s" % e, "#C0392B")
            return

        user_turn = {
            "role": "user",
            "text": text,
            "image_count": len(image_urls),
            "image_urls": image_urls,
            "model": "",
            "streaming": False,
        }
        self._turns.append(user_turn)
        append_chat_message("user", text, image_count=len(image_urls))

        self.input.clear()
        self.attach_strip.clear()

        context_turns = max(1, int(chat_cfg.get("context_turns") or 10))
        window_turns = self._turns[-(context_turns * 2):]
        messages = llm.build_chat_messages(
            window_turns,
            system_prompt=str(chat_cfg.get("system_prompt") or ""),
            max_image_turns=2,
        )

        assistant_turn = {
            "role": "assistant",
            "text": "",
            "image_count": 0,
            "image_urls": [],
            "model": resolved["model"],
            "streaming": True,
        }
        self._turns.append(assistant_turn)
        self._streaming_index = len(self._turns) - 1
        self._render_messages()
        self._set_status("正在请求 %s…" % resolved["model"], "#2F6BFF")

        worker = workers.ChatWorker(self.cfg, messages, session_id=self._session_id)
        self._worker = worker
        worker.delta.connect(self._on_worker_delta)
        worker.done.connect(self._on_worker_done)
        worker.fail.connect(self._on_worker_fail)
        worker.canceled.connect(self._on_worker_canceled)
        worker.finished.connect(self._on_worker_finished)
        self._sync_controls()
        worker.start()

    def stop_generation(self):
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.cancel()
            self._set_status("正在停止…", "#8A8F99")

    def _active_assistant_turn(self):
        idx = self._streaming_index
        if idx is None or not (0 <= idx < len(self._turns)):
            return None
        return self._turns[idx]

    def _is_stale_sender(self):
        sender = self.sender()
        return sender is not None and sender is not self._worker

    def _finish_stream(self):
        """停止流式刷新、清空流式索引，返回当前助手轮次（可能为 None）。"""
        self._stream_timer.stop()
        turn = self._active_assistant_turn()
        self._streaming_index = None
        return turn

    def _on_worker_delta(self, chunk):
        if self._is_stale_sender():
            return
        turn = self._active_assistant_turn()
        if turn is None:
            return
        turn["text"] += str(chunk or "")
        if not self._stream_timer.isActive():
            self._stream_timer.start()

    def _on_worker_done(self, full_text):
        if self._is_stale_sender():
            return
        turn = self._finish_stream()
        if turn is not None:
            turn["text"] = str(full_text or turn["text"])
            turn["streaming"] = False
            append_chat_message("assistant", turn["text"], model=turn.get("model", ""))
        self._render_messages()
        self._set_status("完成", "#1E8E3E")

    def _on_worker_canceled(self):
        if self._is_stale_sender():
            return
        turn = self._finish_stream()
        if turn is not None:
            turn["streaming"] = False
            if turn["text"].strip():
                turn["text"] += "\n\n*(已停止)*"
                append_chat_message("assistant", turn["text"], model=turn.get("model", ""))
            else:
                self._turns.pop()
        self._render_messages()
        self._set_status("已停止生成", "#8A8F99")

    def _on_worker_fail(self, msg):
        if self._is_stale_sender():
            return
        turn = self._finish_stream()
        err_text = str(msg or "请求失败")
        if turn is not None:
            turn["streaming"] = False
            if not turn["text"].strip():
                turn["text"] = "请求失败：%s" % err_text
            else:
                turn["text"] += "\n\n[请求中断：%s]" % err_text
        self._render_messages()
        self._set_status(err_text, "#C0392B")

    def _on_worker_finished(self):
        sender = self.sender()
        if sender is self._worker:
            self._worker = None
            self._sync_controls()
        try:
            if sender is not None:
                sender.deleteLater()
        except Exception:
            pass

    def clear_conversation(self):
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker = None
        self._stream_timer.stop()
        self._streaming_index = None
        self._session_id = llm.new_opencode_session()
        self._turns = []
        self.attach_strip.clear()
        clear_chat_history()
        self._sync_controls()
        self._render_messages()
        self._set_status("已清空对话记录", "#1E8E3E")
        self.input.setFocus()

    def shutdown(self):
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.cancel()
        return [worker] if worker is not None else []
