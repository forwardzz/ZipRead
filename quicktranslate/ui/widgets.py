# -*- coding: utf-8 -*-
"""自定义控件：输入框与模型弹层。"""

from quicktranslate.qt_compat import (
    POLICY_EXPANDING, POLICY_FIXED, QApplication, QHBoxLayout, QLineEdit, QPoint,
    QPushButton, QTimer, QVBoxLayout, QWidget, Qt,
)
from quicktranslate.theme import popup_qss, theme_colors

# ---------------------------------------------------------------- 控件

class SmartLineEdit(QLineEdit):
    """记录输入法组合状态，避免回车/数字键把拼音候选当成命令。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.composing = False

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

class ModelPopup(QWidget):
    """模型选择弹层：左侧模型列表（点击切换），右侧一列「设为默认」按钮。"""

    ROW_H = 28
    RIGHT_W = 76

    def __init__(self, owner):
        super().__init__(owner, Qt.Popup | Qt.FramelessWindowHint)
        self.owner = owner
        self.setObjectName("modelPopup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setStyleSheet(popup_qss(theme_colors(getattr(owner, "_dark", False))))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(2)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.rows_box = QVBoxLayout()
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(1)
        body.addLayout(self.rows_box, 1)

        self.default_btn = QPushButton("设为默认")
        self.default_btn.setObjectName("defaultBtn")
        self.default_btn.setCursor(Qt.PointingHandCursor)
        self.default_btn.setFocusPolicy(Qt.NoFocus)
        self.default_btn.setFixedWidth(self.RIGHT_W)
        self.default_btn.setSizePolicy(POLICY_FIXED, POLICY_EXPANDING)
        self.default_btn.clicked.connect(self._on_set_default)
        body.addWidget(self.default_btn)
        outer.addLayout(body)

        self.settings_btn = QPushButton("设置…")
        self.settings_btn.setObjectName("settingsBtn")
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setFocusPolicy(Qt.NoFocus)
        self.settings_btn.setFixedHeight(self.ROW_H)
        self.settings_btn.clicked.connect(self._on_settings)
        outer.addWidget(self.settings_btn)

        self.rows = []

    def refresh(self):
        while self.rows_box.count():
            item = self.rows_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # 立即脱离布局，避免旧行和新行在同一帧重叠
                widget.setParent(None)
                widget.deleteLater()
        self.rows = []

        current = (self.owner.cfg.get("model") or "").strip()
        default = (self.owner.cfg.get("default_model") or "").strip()
        options = self.owner._model_options()
        if not options:
            empty = QPushButton("请先在设置里配置模型")
            empty.setObjectName("modelRow")
            empty.setEnabled(False)
            empty.setFixedHeight(self.ROW_H)
            self.rows_box.addWidget(empty)

        for model, label in options:
            text = ("✓  " if model == current else "     ") + label
            if model == default:
                text += "（默认）"
            row = QPushButton(text)
            row.setObjectName("modelRow")
            row.setCursor(Qt.PointingHandCursor)
            row.setFocusPolicy(Qt.NoFocus)
            row.setFixedHeight(self.ROW_H)
            row.setToolTip("点击切换为 %s" % model)
            row.clicked.connect(
                lambda checked=False, m=model: self.owner._switch_model(m, from_popup=True)
            )
            self.rows_box.addWidget(row)
            self.rows.append(row)
        self.rows_box.addStretch(0)

        if current and current == default:
            self.default_btn.setText("已是默认")
            self.default_btn.setEnabled(False)
            self.default_btn.setToolTip("当前模型已经是默认模型")
        else:
            self.default_btn.setText("设为默认")
            self.default_btn.setEnabled(bool(current))
            self.default_btn.setToolTip("把当前模型设为默认")
        self.adjustSize()

    def popup_under(self, btn):
        self.adjustSize()
        top_left = btn.mapToGlobal(QPoint(0, 0))
        bottom_right = btn.mapToGlobal(QPoint(btn.width(), btn.height()))
        screen = QApplication.screenAt(bottom_right) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = bottom_right.x() - self.width()
        y = bottom_right.y() + 4
        if y + self.height() > avail.bottom():
            y = top_left.y() - self.height() - 4
        x = max(avail.left() + 2, min(x, avail.right() - self.width() - 1))
        y = max(avail.top() + 2, min(y, avail.bottom() - self.height() - 1))
        self.move(x, y)
        self.show()
        self.raise_()
        self.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def _on_set_default(self):
        self.owner._set_default_model()

    def _on_settings(self):
        self.hide()
        QTimer.singleShot(0, self.owner.open_settings)
