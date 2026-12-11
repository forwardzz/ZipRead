# -*- coding: utf-8 -*-
"""截图框选遮罩：冻结屏幕图 + 半透明遮罩 + 红框选区。"""

from quicktranslate.qt_compat import (
    ANTIALIASING, QApplication, QColor, QFontMetrics, QImage, QPainter, QRect, Qt, QWidget,
    QT6, pyqtSignal,
)

if QT6:
    from PyQt6.QtGui import QPen
else:
    from PyQt5.QtGui import QPen

MIN_SELECTION = 8
MASK_ALPHA = 115          # 45% 黑
BORDER_COLOR = "#E53935"
HINT_TEXT = "拖拽选择区域 · Esc / 右键取消"


def _event_pos(event):
    """鼠标事件的控件内逻辑坐标：Qt6 用 position()，Qt5 用 pos()。"""
    try:
        return event.position().toPoint()
    except AttributeError:
        return event.pos()


class ScreenshotOverlay(QWidget):
    """覆盖虚拟桌面的框选遮罩。

    selected 发出图像内坐标（物理像素，相对冻结图左上角）；
    canceled 在 Esc / 右键取消时发出（选区过小只提示，不取消）。
    """

    selected = pyqtSignal(QRect)
    canceled = pyqtSignal()
    selection_started = pyqtSignal()
    selection_aborted = pyqtSignal()
    original_toggled = pyqtSignal()

    def __init__(self, frozen, parent=None):
        super().__init__(parent)
        self._frozen = frozen
        self._start = None
        self._current = None
        self._dragging = False
        self._drag_notified = False
        self._done = False
        self._locked = False
        self._hint = HINT_TEXT
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    # ---------- 生命周期

    def start(self):
        """覆盖整个虚拟桌面并显示。"""
        screen = QApplication.primaryScreen()
        virtual_geo = screen.virtualGeometry() if screen is not None else None
        if virtual_geo is not None:
            self.setGeometry(virtual_geo)
        self.show()
        if virtual_geo is not None and self.geometry() != virtual_geo:
            self.setGeometry(virtual_geo)
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)

    def _finish(self):
        if self._done:
            return
        self._done = True
        self.hide()
        self.close()

    def _lock(self):
        """松手后保留选区：只留遮罩和红框，等用户看结果或重新拖选。"""
        self._locked = True
        self._hint = ""
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def set_hint(self, text):
        """锁定后仍可显示一条状态提示（如“1 秒后自动翻译”）。"""
        self._hint = str(text or "")
        self.update()

    # ---------- 坐标换算

    def _to_image(self, point):
        w = max(1, self.width())
        h = max(1, self.height())
        iw = max(1, self._frozen.width())
        ih = max(1, self._frozen.height())
        x = int(round(point.x() * iw / float(w)))
        y = int(round(point.y() * ih / float(h)))
        return max(0, min(iw - 1, x)), max(0, min(ih - 1, y))

    def _selection_rect(self):
        if self._start is None or self._current is None:
            return QRect()
        return QRect(self._start, self._current).normalized()

    def logical_selection_rect(self):
        """当前选区的全局 Qt 逻辑坐标矩形，用于多屏混合 DPI 下精确贴靠结果卡。"""
        rect = self._selection_rect()
        if rect.isNull() or rect.width() <= 0 or rect.height() <= 0:
            return QRect()
        return QRect(self.mapToGlobal(rect.topLeft()), rect.size())

    def physical_scale(self):
        """冻结图物理像素 / 控件逻辑像素（DPI 200% 时为 2.0）。"""
        if self._frozen is None or self._frozen.isNull() or self.width() <= 0:
            return 1.0
        return self._frozen.width() / float(self.width())

    def image_selection(self):
        """当前选区换算到图像像素（供测试/调试）。"""
        rect = self._selection_rect()
        if rect.isNull():
            return QRect()
        x1, y1 = self._to_image(rect.topLeft())
        x2, y2 = self._to_image(rect.topRight())
        x3, y3 = self._to_image(rect.bottomLeft())
        left = min(x1, x2)
        top = min(y1, y3)
        right = max(x1, x2)
        bottom = max(y1, y3)
        return QRect(left, top, max(0, right - left), max(0, bottom - top))

    # ---------- 鼠标 / 键盘

    def _clamp_pos(self, pos):
        if self.width() <= 0 or self.height() <= 0:
            return pos
        x = max(0, min(self.width() - 1, pos.x()))
        y = max(0, min(self.height() - 1, pos.y()))
        return pos.__class__(x, y)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.canceled.emit()
            self._finish()
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            pos = self._clamp_pos(_event_pos(event))
            self._locked = False
            self._start = pos
            self._current = pos
            self._dragging = True
            self._drag_notified = False
            self._hint = HINT_TEXT
            self.setCursor(Qt.CrossCursor)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._current = self._clamp_pos(_event_pos(event))
            if (not self._drag_notified and self._start is not None
                    and (abs(self._current.x() - self._start.x()) >= 4
                         or abs(self._current.y() - self._start.y()) >= 4)):
                self._drag_notified = True
                self.selection_started.emit()
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._dragging:
            self._dragging = False
            self._current = self._clamp_pos(_event_pos(event))
            rect = self._selection_rect()
            if rect.width() < MIN_SELECTION or rect.height() < MIN_SELECTION:
                self._hint = "选区太小，请重新框选"
                self._start = None
                self._current = None
                if self._drag_notified:
                    self._drag_notified = False
                    self.selection_aborted.emit()
                self.update()
                event.accept()
                return
            if not self._drag_notified:
                self._drag_notified = True
                self.selection_started.emit()
            image_rect = self.image_selection()
            self._lock()
            self.selected.emit(image_rect)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            # 长按 Tab 触发的自动连发直接吞掉，避免频繁闪烁切换。
            if not event.isAutoRepeat():
                self.original_toggled.emit()
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.canceled.emit()
            self._finish()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusNextPrevChild(self, next):
        # Tab 交给卡片切原文，不做焦点遍历。
        return False

    def closeEvent(self, event):
        if not self._done:
            self._done = True
            self.canceled.emit()
        super().closeEvent(event)

    # ---------- 绘制

    @staticmethod
    def _draw_badge(painter, rect, text):
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 175))
        painter.drawRoundedRect(rect, 4, 4)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(rect, Qt.AlignCenter, text)
        painter.restore()

    def _hint_anchor_rect(self):
        """多屏时把底部提示放到主屏底中央，避免压在双屏拼接缝上。"""
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            local = QRect(self.mapFromGlobal(geo.topLeft()), geo.size()).intersected(self.rect())
            if not local.isEmpty():
                return local
        return self.rect()

    def paintEvent(self, event):
        p = QPainter(self)
        if self._frozen is not None and not self._frozen.isNull():
            p.drawImage(self.rect(), self._frozen)
        else:
            p.fillRect(self.rect(), QColor("#000000"))

        p.setRenderHint(ANTIALIASING)
        rect = self._selection_rect()
        if rect.isNull() or rect.width() <= 0 or rect.height() <= 0:
            p.fillRect(self.rect(), QColor(0, 0, 0, MASK_ALPHA))
        else:
            self._paint_mask(p, rect)
            p.setPen(QPen(QColor(BORDER_COLOR), 2))
            p.drawRect(rect.adjusted(0, 0, -1, -1))
            if not self._locked:
                self._paint_handles(p, rect)
                img_rect = self.image_selection()
                label = "%d × %d" % (img_rect.width(), img_rect.height())
                fm = QFontMetrics(p.font())
                bw = fm.horizontalAdvance(label) + 14
                bh = fm.height() + 6
                bx = max(4, min(rect.left(), self.width() - bw - 4))
                by = rect.top() - bh - 4 if rect.top() >= bh + 6 else rect.top() + 4
                self._draw_badge(p, QRect(bx, by, bw, bh), label)

        if self._hint:
            fm = QFontMetrics(p.font())
            hw = fm.horizontalAdvance(self._hint) + 20
            hh = fm.height() + 10
            area = self._hint_anchor_rect()
            hx = area.left() + max(0, (area.width() - hw) // 2)
            hy = area.bottom() - hh - 14
            self._draw_badge(p, QRect(hx, hy, hw, hh), self._hint)
        p.end()

    def _paint_mask(self, painter, rect):
        """选区外铺 45% 黑：四块矩形，避开选区。"""
        mask = QColor(0, 0, 0, MASK_ALPHA)
        top = QRect(0, 0, self.width(), max(0, rect.top()))
        bottom = QRect(0, rect.bottom() + 1, self.width(),
                       max(0, self.height() - rect.bottom() - 1))
        left = QRect(0, max(0, rect.top()), max(0, rect.left()),
                     max(0, rect.height()))
        right = QRect(rect.right() + 1, max(0, rect.top()),
                      max(0, self.width() - rect.right() - 1),
                      max(0, rect.height()))
        for part in (top, bottom, left, right):
            if part.width() > 0 and part.height() > 0:
                painter.fillRect(part, mask)

    @staticmethod
    def _paint_handles(painter, rect):
        painter.setPen(QPen(QColor("#FFFFFF"), 1))
        painter.setBrush(QColor(BORDER_COLOR))
        size = 6
        corners = [
            rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight(),
        ]
        for point in corners:
            painter.drawRect(QRect(point.x() - size // 2, point.y() - size // 2,
                                   size, size))
        painter.setBrush(Qt.NoBrush)
