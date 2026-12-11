# -*- coding: utf-8 -*-
"""截图翻译结果卡片：贴选区显示、可复制 / 重译 / 关闭。"""

import math

from quicktranslate.qt_compat import (
    ANTIALIASING, EVENT_KEY_PRESS, FRAME_NONE, SMOOTH_TRANSFORM, QApplication, QColor, QFont,
    QFontMetrics, QFrame, QHBoxLayout, QImage, QLabel, QPainter, QPushButton,
    QRect, QRectF, QScrollArea, QStackedWidget, QTextBrowser, QVBoxLayout,
    QWidget, Qt, pyqtSignal,
)
from quicktranslate.shot.shot_layout import (
    build_table, median as _median, rect_overlap_ratio as _rect_overlap_ratio, table_html,
)
from quicktranslate.shot.shot_types import ShotResult
from quicktranslate.theme import resolve_dark, theme_colors

MIN_WIDTH = 320
MAX_WIDTH = 720
MIN_HEIGHT = 140
GAP = 12
EDGE_MARGIN = 8


class ShotPreview(QWidget):
    """把选区原图铺成底图，再按 OCR 行框把原文盖成译文。

    视觉上尽量保持截图原有版式：卡片宽度变化时整张图等比缩放，行框和
    文字跟着缩放；覆盖块的底色取自行框外侧，避免在原图上贴出一块白条。
    """

    def __init__(self, result=None, dark=False, parent=None):
        super().__init__(parent)
        self.result = result
        self._dark = bool(dark)
        self.show_original = False
        self.setObjectName("shotPreview")
        self.setMinimumSize(1, 1)

    def set_result(self, result, dark=False):
        self.result = result
        self._dark = bool(dark)
        self.update()

    def set_show_original(self, value):
        """Tab 查看原文时只铺截图，不叠译文。"""
        self.show_original = bool(value)
        self.update()

    def _image_rect(self):
        """返回原图在控件内的绘制区域，保持宽高比并居中。"""
        result = self.result
        if result is None or result.image is None or result.image.isNull():
            return None, 0.0
        image = result.image
        width = max(1, self.width())
        height = max(1, self.height())
        scale = min(width / float(image.width()), height / float(image.height()))
        drawn_w = image.width() * scale
        drawn_h = image.height() * scale
        return QRectF((width - drawn_w) / 2.0, (height - drawn_h) / 2.0,
                      drawn_w, drawn_h), scale

    def _line_span(self, index, line, lines):
        """返回该行可用的横向绘制宽度（像素）。

        OCR 的行框通常紧贴原文本身，直接按框宽画译文会把稍长的译文
        裁成「E...」。同一行若有右侧相邻单元格，就把绘制区延伸到它
        前面；否则延伸到图片右边缘。"""
        rect = line.rect
        image = self.result.image if self.result is not None else None
        right = image.width() if image is not None and not image.isNull() else rect.right()
        for other_index, other in enumerate(lines):
            if other_index == index:
                continue
            other_rect = other.rect
            if other_rect.left() <= rect.left():
                continue
            overlap = min(rect.bottom(), other_rect.bottom()) - max(
                rect.top(), other_rect.top())
            if overlap >= min(rect.height(), other_rect.height()) * 0.5:
                right = min(right, other_rect.left() - 3)
        return max(rect.width(), right - rect.left())

    def _sample_background(self, rect):
        """取行框外侧几个点的平均色，作为覆盖块底色。"""
        image = self.result.image if self.result is not None else None
        if image is None or image.isNull():
            return QColor(255, 255, 255)
        width, height = image.width(), image.height()
        center_x = rect.center().x()
        center_y = rect.center().y()
        points = [
            (rect.left() - 2, center_y),
            (rect.right() + 2, center_y),
            (center_x, rect.top() - 2),
            (center_x, rect.bottom() + 2),
            (rect.left() - 2, rect.top() - 2),
            (rect.right() + 2, rect.bottom() + 2),
        ]
        samples = []
        for x, y in points:
            if 0 <= x < width and 0 <= y < height:
                color = image.pixelColor(int(x), int(y))
                samples.append((color.red(), color.green(), color.blue()))
        if not samples:
            for x, y in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
                color = image.pixelColor(x, y)
                samples.append((color.red(), color.green(), color.blue()))
        if not samples:
            return QColor(255, 255, 255)
        # 行距很紧时，行框上下 2px 可能落在相邻文字的笔画上。直接取平均
        # 会把白底和黑字混成灰条；按亮度取中位数，背景色占多数时仍是纯色。
        samples.sort(key=lambda item: 0.299 * item[0] + 0.587 * item[1]
                     + 0.114 * item[2])
        return QColor(*samples[len(samples) // 2])

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(ANTIALIASING, True)
        painter.setRenderHint(SMOOTH_TRANSFORM, True)
        colors = theme_colors(self._dark)
        painter.fillRect(self.rect(), QColor(colors.get("field_bg", "#FFFFFF")))
        result = self.result
        if result is None or result.image is None or result.image.isNull():
            return
        target, scale = self._image_rect()
        if target is None or scale <= 0:
            return
        painter.drawImage(target, result.image)
        if self.show_original:
            return

        translations = list(getattr(result, "translations", None) or [])
        lines = list(getattr(result, "lines", None) or [])
        entries = []
        for index, line in enumerate(lines):
            if index >= len(translations):
                break
            translated = str(translations[index] or "").strip()
            if not translated or translated == line.text:
                continue
            rect = line.rect
            if rect.width() <= 0 or rect.height() <= 0:
                continue
            span = self._line_span(index, line, lines)
            mapped = QRectF(target.x() + rect.x() * scale,
                            target.y() + rect.y() * scale,
                            max(1.0, span * scale),
                            max(1.0, rect.height() * scale))
            if not mapped.intersects(QRectF(self.rect())):
                continue
            entries.append((translated, rect, mapped))

        # 双语言 OCR 重跑或段落行框重叠时，同一块区域可能拿到两条不同长度的
        # 译文。先画的会被后画的覆盖成「大字压小字」，这里按面积重叠比例跳过
        # 大部分被覆盖的行，只保留先出现的那条。
        median_h = _median([item[2].height() for item in entries]) or 16.0
        font_cap = max(9, min(20, int(round(median_h * 0.8))))
        painted = []
        for translated, rect, mapped in entries:
            font = QFont(self.font())
            size = max(6, min(font_cap, int(mapped.height() * 0.62)))
            font.setPixelSize(size)
            metrics = QFontMetrics(font)
            max_width = max(4, int(mapped.width()) - 2)
            text = translated.replace("\n", " ")
            use_wrap = False
            while size > 6 and metrics.horizontalAdvance(text) > max_width:
                size -= 1
                font.setPixelSize(size)
                metrics = QFontMetrics(font)
            text_w = metrics.horizontalAdvance(text)
            if text_w > max_width:
                if mapped.height() >= 26:
                    wrap_size = max(8, min(font_cap, int(mapped.height() * 0.36)))
                    font.setPixelSize(wrap_size)
                    use_wrap = True
                    cover_w = mapped.width()
                else:
                    text = metrics.elidedText(text, Qt.ElideRight, max_width)
                    cover_w = mapped.width()
            else:
                orig_w = max(1.0, rect.width() * scale)
                cover_w = max(orig_w, min(mapped.width(), float(text_w) + 6.0))
            cover = QRectF(mapped.x(), mapped.y(), cover_w, mapped.height())
            if any(_rect_overlap_ratio(cover, previous) > 0.55 for previous in painted):
                continue
            background = self._sample_background(rect)
            painter.fillRect(cover.adjusted(-0.5, -0.5, 0.5, 0.5), background)
            luminance = (background.red() * 0.299 + background.green() * 0.587
                         + background.blue() * 0.114)
            painter.setPen(QColor("#F7F7F7" if luminance < 140 else "#111111"))
            painter.save()
            painter.setClipRect(cover)
            painter.setFont(font)
            flags = (int(Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap)
                     if use_wrap else int(Qt.AlignVCenter | Qt.AlignLeft))
            painter.drawText(cover, flags, text)
            painter.restore()
            painted.append(cover)


def _event_global_pos(event):
    """Qt6 用 globalPosition()，Qt5 用 globalPos()。"""
    getter = getattr(event, "globalPosition", None)
    if getter is not None:
        try:
            return getter().toPoint()
        except Exception:
            pass
    return event.globalPos()


def _direction_label(direction, lines=None):
    if direction == "zh2en":
        return "中→英"
    if direction == "en2zh":
        return "英→中"
    return "中→英"


class ShotToolbar(QWidget):
    """结果卡外侧工具条：高对比度主题底色与圆角边框，清晰可见且防点击穿透。"""

    def __init__(self, card):
        super().__init__(card)
        self.card = card
        self._drag_offset = None
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setObjectName("shotToolbar")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(2)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.title_label = QLabel("截图翻译", self)
        self.title_label.setObjectName("shotTitle")
        self.view_btn = QPushButton("文本", self)
        self.view_btn.setObjectName("shotView")
        self.dir_btn = QPushButton("⇄ 英→中", self)
        self.dir_btn.setObjectName("shotDir")
        self.copy_btn = QPushButton("复制", self)
        self.copy_btn.setObjectName("shotCopy")
        self.retry_btn = QPushButton("重译", self)
        self.retry_btn.setObjectName("shotRetry")
        self.close_btn = QPushButton("关闭", self)
        self.close_btn.setObjectName("shotClose")
        row.addWidget(self.title_label)
        row.addStretch(1)
        for button in (self.view_btn, self.dir_btn, self.copy_btn,
                       self.retry_btn, self.close_btn):
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.NoFocus)
            button.setFixedHeight(22)
            row.addWidget(button)
        lay.addLayout(row)
        self.status_label = QLabel("", self)
        self.status_label.setObjectName("shotStatus")
        self.status_label.setWordWrap(True)
        self.status_label.hide()
        lay.addWidget(self.status_label)

        self.view_btn.clicked.connect(card.toggle_view)
        self.dir_btn.clicked.connect(card.toggle_direction)
        self.copy_btn.clicked.connect(card.copy_all)
        self.retry_btn.clicked.connect(card.retranslate.emit)
        self.close_btn.clicked.connect(card.close)
        self._apply_style()

    def paintEvent(self, event):
        # 使用高不透明度主题底色 + 清晰边框，既保证在复杂亮/暗桌面下清晰可见，
        # 也避免 Windows 分层透明窗的 alpha=0 区域发生点击穿透误触底层遮罩。
        painter = QPainter(self)
        painter.setRenderHint(ANTIALIASING, True)
        t = theme_colors(self.card._dark)
        bg = QColor(t.get("window_bg", "#202020" if self.card._dark else "#FFFFFF"))
        bg.setAlpha(242)
        border = QColor(t.get("border", "#4A4A4A" if self.card._dark else "#D0D0D0"))
        painter.setPen(border)
        painter.setBrush(bg)
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 7, 7)

    def _apply_style(self):
        t = theme_colors(self.card._dark)
        self.setStyleSheet("""
            #shotToolbar { background: %(window_bg)s; border: 1px solid %(border)s;
                           border-radius: 7px; }
            #shotToolbar QLabel#shotTitle { color: %(text)s; font-size: 11px;
                                            font-weight: 600; }
            #shotToolbar QLabel#shotStatus { color: %(danger)s; font-size: 11px; }
            #shotToolbar QPushButton { background: transparent; border: none;
                                       border-radius: 4px; color: %(text)s;
                                       font-size: 11px; padding: 0 6px; }
            #shotToolbar QPushButton:hover { background: %(hover)s;
                                             color: %(text)s; }
            #shotToolbar QPushButton#shotRetry { color: %(accent)s;
                                                 font-weight: 600; }
            #shotToolbar QPushButton:disabled { color: %(subtext)s; }
        """ % t)
        self.update()

    def place_outside(self, content_rect, screen, anchor):
        """把工具条贴到内容框外侧：下、上、右、左，优先不盖住内容。"""
        if screen is None:
            return
        avail = screen.availableGeometry().adjusted(
            EDGE_MARGIN, EDGE_MARGIN, -EDGE_MARGIN, -EDGE_MARGIN)
        if avail.width() <= 0 or avail.height() <= 0:
            avail = screen.availableGeometry()
        if self.layout() is not None:
            self.layout().activate()
        self.adjustSize()
        width = max(content_rect.width(), self.sizeHint().width())
        height = self.sizeHint().height()
        width = min(max(1, width), avail.width())
        height = min(max(1, height), avail.height())
        x, y = content_rect.left(), content_rect.bottom() + 1 + GAP
        candidates = [
            QRect(content_rect.left(), content_rect.bottom() + 1 + GAP,
                  width, height),
            QRect(content_rect.left(), content_rect.top() - GAP - height,
                  width, height),
            QRect(content_rect.right() + 1 + GAP, content_rect.top(),
                  width, height),
            QRect(content_rect.left() - GAP - width, content_rect.top(),
                  width, height),
        ]
        chosen = None
        for rect in candidates:
            if avail.contains(rect) and not rect.intersects(content_rect):
                chosen = rect
                break
        if chosen is None:
            x = max(avail.left(), min(x, avail.right() - width + 1))
            y = max(avail.top(), min(y, avail.bottom() - height + 1))
            chosen = QRect(x, y, width, height)
        self.resize(chosen.width(), chosen.height())
        self.move(chosen.x(), chosen.y())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            child = self.childAt(event.pos())
            if not isinstance(child, QPushButton):
                self._drag_offset = _event_global_pos(event) - self.card.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.card.move(_event_global_pos(event) - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            if not event.isAutoRepeat():
                self.card.toggle_original()
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.card.close()
            event.accept()
            return
        super().keyPressEvent(event)


class ShotCard(QWidget):
    """截图翻译结果卡片（无边框工具窗，不抢焦点）。"""

    retranslate = pyqtSignal()
    direction_changed = pyqtSignal(str)
    closed = pyqtSignal()

    def __init__(self, result, cfg, dark=None, parent=None):
        super().__init__(parent)
        self.cfg = cfg or {}
        self.result = result
        self._dark = resolve_dark(self.cfg) if dark is None else bool(dark)
        self._anchor = None
        self._placed = False
        self._compact = False
        self._closed = False
        self._drag_offset = None
        self._table = None
        self._copy_text = ""
        self._view_mode = "overlay"
        self._view_mode_before_loading = "overlay"
        self._loading = False
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setObjectName("shotCard")
        self._build_ui()
        self._apply_style()
        self.update_result(result)

    # ---------- 构建

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.panel = QFrame(self)
        self.panel.setObjectName("shotPanel")
        outer.addWidget(self.panel)

        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.body = QTextBrowser(self.panel)
        self.body.setObjectName("shotBody")
        self.body.setReadOnly(True)
        self.body.setOpenLinks(False)
        self.body.setFrameShape(FRAME_NONE)
        self.body.setMinimumHeight(1)

        self.preview = ShotPreview(None, self._dark, self.panel)
        # 原图模式整块都是图，鼠标事件交给卡片本身，保证窗口能拖动。
        self.preview.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.body.installEventFilter(self)
        self.stack = QStackedWidget(self.panel)
        self.stack.setObjectName("shotStack")
        self.stack.addWidget(self.body)
        self.stack.addWidget(self.preview)
        self.stack.setCurrentWidget(self.body)
        lay.addWidget(self.stack, 1)

        # 工具条是独立顶层窗口，放在内容框外侧；不占用内容尺寸，也不给
        # 内容加标题栏或按钮背景。下面的同名属性只是兼容既有调用点。
        self.toolbar = ShotToolbar(self)
        self.title_label = self.toolbar.title_label
        self.status_label = self.toolbar.status_label
        self.dir_btn = self.toolbar.dir_btn
        self.view_btn = self.toolbar.view_btn
        self.copy_btn = self.toolbar.copy_btn
        self.retry_btn = self.toolbar.retry_btn
        self.close_btn = self.toolbar.close_btn
        self.title_label.setToolTip("Tab 切换原文/译文")

    def _apply_style(self):
        t = theme_colors(self._dark)
        self.setStyleSheet("""
            #shotPanel { background: %(window_bg)s; border: none; }
            #shotBody { background: transparent; border: none; color: %(text)s;
                        font-size: 13px; selection-background-color: %(selected)s; }
            QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
            QScrollBar::handle:vertical { background: %(scroll)s; border-radius: 4px;
                                          min-height: 24px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: transparent; }
        """ % t)

    # ---------- 内容

    def _display_text(self):
        result = self.result
        if result is None:
            return ""
        if result.has_translation():
            return result.translated_text
        return result.original_text()

    def _direction_pair(self):
        current = getattr(self.result, "direction", "") if self.result else ""
        if current not in ("zh2en", "en2zh"):
            current = "zh2en"
        target = "en2zh" if current == "zh2en" else "zh2en"
        return current, target

    def toggle_direction(self):
        if self.result is None or not self._has_lines(self.result):
            return
        _current, target = self._direction_pair()
        self.direction_changed.emit(target)

    def _preview_available(self):
        result = self.result
        if result is None or not self._has_lines(result):
            return False
        try:
            if result.image is None or result.image.isNull():
                return False
        except Exception:
            return False
        translations = list(getattr(result, "translations", None) or [])
        if not translations:
            return False
        for index, _line in enumerate(result.lines):
            if index < len(translations) and str(translations[index] or "").strip():
                return True
        return False

    def _overlay_active(self):
        return self._view_mode == "overlay" and self._preview_available()

    def _refresh_view(self):
        active = self._overlay_active()
        available = self._preview_available()
        self.stack.setCurrentWidget(self.preview if active else self.body)
        self.view_btn.setText("文本" if active else "原图")
        self.view_btn.setToolTip(
            "切回文本表格 · Tab 看原文" if active else "切回原图对照")
        self.view_btn.setEnabled(available)
        if active:
            self.preview.set_result(self.result, self._dark)
            self._copy_text = self._display_text()
        elif self._table is not None:
            self._copy_text = self._table.get("plain") or self._display_text()
        else:
            self._copy_text = self._display_text()
        self.copy_btn.setEnabled(bool(self._copy_text))

    def toggle_view(self):
        if not self._preview_available():
            return
        leave_overlay = self._overlay_active()
        self._view_mode = "text" if leave_overlay else "overlay"
        if leave_overlay:
            # 回到文本表格时退出「原文」态，下次回原图仍显示译文。
            self.preview.set_show_original(False)
        self._refresh_view()
        if self._placed:
            self._sync_toolbar()

    def toggle_original(self):
        """Tab：在译文叠图和原始截图之间切换。"""
        if self._loading or not self._preview_available():
            return
        if self._view_mode != "overlay":
            # 文本模式下按 Tab 先回到原图，再按一次看译文。
            self._view_mode = "overlay"
            self.preview.set_show_original(True)
        else:
            self.preview.set_show_original(not self.preview.show_original)
        self._refresh_view()
        if self._placed:
            self._sync_toolbar()

    def show_loading(self, message="正在识别新选区…", keep_size=False):
        """新选区等待 OCR/翻译或重译时，先把旧结果换成明确的等待态。"""
        if not self._loading:
            # 记住用户上一轮的查看方式；错误卡没有可对照的原图，按默认
            # 的原图模式恢复。
            self._view_mode_before_loading = (
                self._view_mode if self._preview_available() else "overlay")
        self._loading = True
        if not keep_size:
            self._view_mode = "text"
            self._table = None
            self._copy_text = ""
            self.body.clear()
            self.preview.set_result(None, self._dark)
            self.preview.set_show_original(False)
            self.stack.setCurrentWidget(self.body)
        self.status_label.setText(str(message or "正在识别新选区…"))
        self.status_label.show()
        for button in (self.copy_btn, self.retry_btn, self.view_btn, self.dir_btn):
            button.setEnabled(False)
        if self._placed and not keep_size:
            # 旧卡片可能正好是整页结果；先收成紧凑等待卡，等新结果到了
            # 再按选区原尺寸铺开。
            self._refit_height()
        else:
            self._sync_toolbar()

    def cancel_loading(self):
        """重选无效或中止时撤销等待态，恢复原有结果。"""
        if not self._loading:
            return
        if self.result is not None:
            self.update_result(self.result)
        else:
            self._loading = False
            self.status_label.hide()

    def refresh_theme(self, cfg, dark):
        self.cfg = dict(cfg or {})
        self._dark = bool(dark)
        self._apply_style()
        self.toolbar._apply_style()
        if self._table is not None:
            self.body.setHtml(table_html(self._table, self._dark))
        self.preview.set_result(self.result, self._dark)

    def update_result(self, result, reposition=True):
        old_has_lines = self._has_lines(self.result)
        was_compact = self._compact
        restore_mode = (self._view_mode_before_loading if self._loading
                        else None)
        self._loading = False
        self.result = result
        current, target = self._direction_pair()
        self.title_label.setText("截图翻译 · %s" % _direction_label(current))
        self.dir_btn.setText("⇄ %s" % _direction_label(target))
        self.dir_btn.setToolTip("切换为%s" % _direction_label(target))
        self.dir_btn.setEnabled(bool(result is not None and self._has_lines(result)))
        text = self._display_text()
        self._table = None
        self._copy_text = text
        if result is not None and self._has_lines(result):
            image_width = 0
            try:
                image_width = result.image.width() if result.image is not None else 0
            except Exception:
                image_width = 0
            self._table = build_table(
                result.lines, getattr(result, "translations", None), image_width)
        if self._table is not None:
            self.body.setHtml(table_html(self._table, self._dark))
        else:
            self.body.setPlainText(text)
        self.preview.set_result(result, self._dark)
        self.preview.set_show_original(False)
        if not self._preview_available():
            self._view_mode = "text"
        elif restore_mode in ("overlay", "text"):
            self._view_mode = restore_mode
        elif self._view_mode not in ("overlay", "text"):
            self._view_mode = "overlay"
        self._refresh_view()

        err = ""
        if result is not None:
            err = str(getattr(result, "error", "") or "")
        if result is not None and not self._has_lines(result):
            self.status_label.setText(err or "未识别到文字")
            self.status_label.show()
            self.retry_btn.setEnabled(False)
        elif err:
            self.status_label.setText(err)
            self.status_label.show()
            self.retry_btn.setEnabled(True)
        elif result is not None and not result.has_translation():
            self.status_label.setText("翻译失败，点「重译」再试")
            self.status_label.show()
            self.retry_btn.setEnabled(True)
        else:
            self.status_label.hide()
            self.retry_btn.setEnabled(True)
        self.copy_btn.setEnabled(bool(self._copy_text))
        if self._placed and reposition:
            if self._has_lines(result) and (was_compact or not old_has_lines):
                # 从等待/错误占位卡恢复到正常结果时，内容区重新铺成选区大小。
                self.place_near(self._anchor)
            else:
                self._refit_height()
        else:
            self._sync_toolbar()

    def _refit_height(self):
        """内容区尺寸固定为选区大小；只处理等待/错误态的紧凑尺寸。"""
        if not self._placed or self._anchor is None:
            return
        if self._loading or not self._has_lines(self.result):
            self.place_near(self._anchor)
        else:
            self._sync_toolbar()

    def _sync_toolbar(self):
        if not self._placed or self._anchor is None:
            return
        center = self.geometry().center()
        screen = (QApplication.screenAt(center)
                  or self._screen_for(self._anchor))
        if screen is not None:
            self.toolbar.place_outside(self.geometry(), screen, self._anchor)


    def show_error(self, msg):
        """错误卡片：保留已经识别出的原文（如果有），并明确提示原因。"""
        self._loading = False
        if self.result is None:
            self.result = ShotResult(image=QImage(), lines=[])
        self.result.error = str(msg or "")
        # 错误态统一回到原文：译文可能为空、也可能只是部分成功，避免用户误以为
        # 当前显示的是完整译文。
        try:
            self.result.translations = []
            self.result.translated_text = ""
            self.result.aligned = False
        except AttributeError:
            pass
        text = self._display_text()
        self._table = None
        self._view_mode = "text"
        self._copy_text = text
        self.body.setPlainText(text)
        self.preview.set_result(self.result, self._dark)
        self._refresh_view()
        self.dir_btn.setEnabled(False)
        self.status_label.setText(self.result.error)
        self.status_label.show()
        self.retry_btn.setEnabled(self._has_lines(self.result))
        self.copy_btn.setEnabled(bool(text))
        # 等待态可能把窗口高度固定成 150，错误信息更长时必须先解除，
        # 否则错误卡会被裁掉。
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        if self._placed:
            self._refit_height()
        else:
            screen = QApplication.primaryScreen()
            avail = (screen.availableGeometry() if screen is not None
                     else QRect(0, 0, 1440, 900))
            width, height = self._compact_content_size(avail)
            self.setFixedSize(width, height)
            self._sync_toolbar()
        return text

    @staticmethod
    def _has_lines(result):
        return bool(getattr(result, "lines", None))

    def copy_all(self):
        text = self._copy_text or self._display_text()
        if text:
            QApplication.clipboard().setText(text)
        return text

    # ---------- 定位

    def card_width(self, anchor=None):
        width = 0
        if anchor is not None:
            width = int(anchor.width())
        width = max(MIN_WIDTH, min(MAX_WIDTH, width or MIN_WIDTH))
        screen = self._screen_for(anchor)
        if screen is not None:
            avail = screen.availableGeometry()
            width = min(width, max(MIN_WIDTH, avail.width() - 16))
        return width

    def _screen_for(self, anchor):
        screen = None
        if anchor is not None:
            screen = QApplication.screenAt(anchor.center())
        return screen or QApplication.primaryScreen()

    def _chrome_height(self):
        """内容面板已去掉标题栏和按钮，固定 chrome 为 0。"""
        return 0

    def _content_height_for(self, width):
        """计算指定宽度下完整展示正文所需的内容高度。

        原图对照模式按图片宽高比直接换算；文本模式测量 QTextDocument。
        这里只算内容区，不含外侧工具条。
        """
        body_width = max(20, int(width) - 2)
        if self._overlay_active():
            image = self.result.image if self.result is not None else None
            if image is not None and not image.isNull() and image.width() > 0:
                natural = body_width * image.height() / float(image.width())
                return max(60, int(round(natural)))
        policy = self.body.verticalScrollBarPolicy()
        self.body.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        try:
            document = self.body.document()
            document.setTextWidth(float(body_width))
            body_height = int(math.ceil(document.size().height())) + 4
        finally:
            self.body.setVerticalScrollBarPolicy(policy)
        return max(60, body_height)

    def _compact_content_size(self, avail):
        width = min(max(MIN_WIDTH, 420), max(1, avail.width()))
        if self._loading:
            height = 150
        else:
            height = max(MIN_HEIGHT, min(self._content_height_for(width), 220))
        height = min(height, max(1, avail.height()))
        return max(1, width), max(1, height)


    def place_near(self, anchor):
        """内容区按选区原尺寸显示，工具条放到内容框外侧。

        内容优先贴在选区右/下/左/上且完整可见；屏幕放不下同尺寸内容时，
        直接覆盖选区原位置，不再为了塞进侧边而缩小内容。等待/错误态没有
        完整内容，使用紧凑占位卡。
        """
        self._anchor = anchor
        screen = self._screen_for(anchor)
        if screen is None:
            return
        avail = screen.availableGeometry().adjusted(
            EDGE_MARGIN, EDGE_MARGIN, -EDGE_MARGIN, -EDGE_MARGIN)
        if avail.width() <= 0 or avail.height() <= 0:
            avail = screen.availableGeometry()

        normal = self._has_lines(self.result) and not self._loading
        self._compact = not normal
        if normal:
            width = max(1, min(int(anchor.width()), avail.width()))
            height = max(1, min(int(anchor.height()), avail.height()))
            self.body.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        else:
            width, height = self._compact_content_size(avail)
            self.body.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFixedSize(width, height)

        def _fit(rect):
            x = max(avail.left(), min(rect.x(), avail.right() - rect.width() + 1))
            y = max(avail.top(), min(rect.y(), avail.bottom() - rect.height() + 1))
            return QRect(x, y, rect.width(), rect.height())

        candidates = [
            QRect(anchor.right() + 1 + GAP, anchor.top(), width, height),
            QRect(anchor.left(), anchor.bottom() + 1 + GAP, width, height),
            QRect(anchor.left() - GAP - width, anchor.top(), width, height),
            QRect(anchor.left(), anchor.top() - GAP - height, width, height),
        ]
        chosen = None
        for rect in candidates:
            fitted = _fit(rect)
            if avail.contains(fitted) and not fitted.intersects(anchor):
                chosen = fitted
                break
        if normal:
            # 同尺寸内容在单屏上通常放不到选区旁边；用户要的是“照搬原图”，
            # 此时覆盖选区原位置比缩小图片更符合预期，仍可拖动移开。
            chosen = chosen or QRect(anchor.x(), anchor.y(), width, height)
        else:
            chosen = chosen or _fit(
                QRect(anchor.left(), anchor.bottom() + 1 + GAP, width, height))
        self._placed = True
        self.move(chosen.x(), chosen.y())
        self._sync_toolbar()


    # ---------- 拖动

    def _can_drag_at(self, pos):
        """标题/面板空白可拖；按钮、正文和滚动条保留原本交互。"""
        widget = self.childAt(pos)
        while widget is not None and widget is not self:
            if isinstance(widget, (QPushButton, QTextBrowser, QScrollArea)):
                return False
            widget = widget.parentWidget()
        return True

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._can_drag_at(event.pos()):
            self._drag_offset = _event_global_pos(event) - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.move(_event_global_pos(event) - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.toolbar.show()
        self.toolbar.raise_()
        self._sync_toolbar()

    def hideEvent(self, event):
        self.toolbar.hide()
        super().hideEvent(event)

    def moveEvent(self, event):
        super().moveEvent(event)
        self._sync_toolbar()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            if not event.isAutoRepeat():
                self.toggle_original()
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusNextPrevChild(self, next):
        # Tab 已用于切换原文，不能让它跳走焦点。
        return False

    def eventFilter(self, obj, event):
        if obj is self.body and event.type() == EVENT_KEY_PRESS:
            if event.key() in (Qt.Key_Tab, Qt.Key_Backtab):
                if not event.isAutoRepeat():
                    self.toggle_original()
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        self.toolbar.close()
        if not self._closed:
            self._closed = True
            self.closed.emit()
        super().closeEvent(event)
