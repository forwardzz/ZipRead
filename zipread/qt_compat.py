# -*- coding: utf-8 -*-
"""Qt6/Qt5 兼容层：统一导入、枚举别名与元类。"""

try:  # Qt 6 / PyQt6：v2.0 主线
    from PyQt6.QtCore import (
        Qt as _Qt, QObject, QPoint, QRect, QRectF, QTimer, QThread, pyqtSignal,
        QAbstractNativeEventFilter, QEvent, QSize, QMimeData, QByteArray,
    )
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from PyQt6.QtGui import (
        QIcon, QFont, QFontMetrics, QColor, QImage, QPalette, QPainter, QPixmap,
        QCursor, QAction,
    )
    from PyQt6.QtWidgets import (
        QApplication, QWidget, QFrame, QLineEdit, QListWidget, QListWidgetItem,
        QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QSystemTrayIcon, QMenu,
        QDialog, QFormLayout, QComboBox, QMessageBox, QTextBrowser, QSizePolicy,
        QGraphicsDropShadowEffect, QSpinBox, QCheckBox, QScrollArea, QPlainTextEdit,
        QStackedWidget, QSizeGrip,
    )
    QT6 = True
except ImportError:  # Qt 5 / PyQt5：兼容旧环境
    from PyQt5.QtCore import (
        Qt as _Qt, QObject, QPoint, QRect, QRectF, QTimer, QThread, pyqtSignal,
        QAbstractNativeEventFilter, QEvent, QSize, QMimeData, QByteArray,
    )
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    from PyQt5.QtGui import (
        QIcon, QFont, QFontMetrics, QColor, QImage, QPalette, QPainter, QPixmap, QCursor,
    )
    from PyQt5.QtWidgets import (
        QApplication, QWidget, QFrame, QLineEdit, QListWidget, QListWidgetItem,
        QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QSystemTrayIcon, QMenu,
        QAction, QDialog, QFormLayout, QComboBox, QMessageBox, QTextBrowser, QSizePolicy,
        QGraphicsDropShadowEffect, QSpinBox, QCheckBox, QScrollArea, QPlainTextEdit,
        QStackedWidget, QSizeGrip,
    )
    QT6 = False

# QFrame.NoFrame 在 PyQt6 里挪进了 QFrame.Shape
FRAME_NONE = getattr(QFrame, "NoFrame", None) or QFrame.Shape.NoFrame
try:
    ANTIALIASING = QPainter.RenderHint.Antialiasing  # PyQt6
    SMOOTH_TRANSFORM = QPainter.RenderHint.SmoothPixmapTransform
except AttributeError:
    ANTIALIASING = QPainter.Antialiasing  # PyQt5
    SMOOTH_TRANSFORM = QPainter.SmoothPixmapTransform

if QT6:
    import enum as _enum

    _QT_ENUM_TYPES = [
        _t for _t in (getattr(_Qt, _n) for _n in dir(_Qt))
        if isinstance(_t, type) and issubclass(_t, _enum.Enum)
    ]

    class _QtMeta(type):
        """PyQt6 不再允许 Qt.AlignCenter 这类非限定枚举；这里做一次兼容映射。"""

        def __getattr__(cls, name):
            for enum_type in _QT_ENUM_TYPES:
                if name in enum_type.__members__:
                    return enum_type[name]
            raise AttributeError("Qt 没有成员 %s" % name)

    class Qt(metaclass=_QtMeta):
        pass

    DIALOG_ACCEPTED = int(QDialog.DialogCode.Accepted)
    ECHO_PASSWORD = QLineEdit.EchoMode.Password
    MB_YES = QMessageBox.StandardButton.Yes
    MB_NO = QMessageBox.StandardButton.No
    FONT_WEIGHT_BOLD = int(QFont.Weight.Bold)
    TRAY_DOUBLE_CLICK = QSystemTrayIcon.ActivationReason.DoubleClick
    TRAY_TRIGGER = QSystemTrayIcon.ActivationReason.Trigger
    TRAY_INFORMATION = QSystemTrayIcon.MessageIcon.Information
    TRAY_WARNING = QSystemTrayIcon.MessageIcon.Warning
    EVENT_KEY_PRESS = QEvent.Type.KeyPress
    EVENT_WINDOW_DEACTIVATE = QEvent.Type.WindowDeactivate
    EVENT_MOUSE_PRESS = QEvent.Type.MouseButtonPress
    EVENT_MOUSE_MOVE = QEvent.Type.MouseMove
    EVENT_MOUSE_RELEASE = QEvent.Type.MouseButtonRelease
    POLICY_FIXED = QSizePolicy.Policy.Fixed
    POLICY_EXPANDING = QSizePolicy.Policy.Expanding
    PALETTE_WINDOW = QPalette.ColorRole.Window
    PALETTE_WINDOW_TEXT = QPalette.ColorRole.WindowText
    PALETTE_BASE = QPalette.ColorRole.Base
    PALETTE_ALTERNATE_BASE = QPalette.ColorRole.AlternateBase
    PALETTE_TEXT = QPalette.ColorRole.Text
    PALETTE_BUTTON = QPalette.ColorRole.Button
    PALETTE_BUTTON_TEXT = QPalette.ColorRole.ButtonText
    PALETTE_HIGHLIGHT = QPalette.ColorRole.Highlight
    PALETTE_HIGHLIGHTED_TEXT = QPalette.ColorRole.HighlightedText
    PALETTE_TOOLTIP_BASE = QPalette.ColorRole.ToolTipBase
    PALETTE_TOOLTIP_TEXT = QPalette.ColorRole.ToolTipText
    PALETTE_PLACEHOLDER = QPalette.ColorRole.PlaceholderText
    PALETTE_DISABLED = QPalette.ColorGroup.Disabled
else:
    Qt = _Qt
    DIALOG_ACCEPTED = getattr(QDialog, "Accepted")
    ECHO_PASSWORD = getattr(QLineEdit, "Password")
    MB_YES = getattr(QMessageBox, "Yes")
    MB_NO = getattr(QMessageBox, "No")
    FONT_WEIGHT_BOLD = getattr(QFont, "Bold")
    TRAY_DOUBLE_CLICK = getattr(QSystemTrayIcon, "DoubleClick")
    TRAY_TRIGGER = getattr(QSystemTrayIcon, "Trigger")
    TRAY_INFORMATION = getattr(QSystemTrayIcon, "Information")
    TRAY_WARNING = getattr(QSystemTrayIcon, "Warning")
    EVENT_KEY_PRESS = getattr(QEvent, "KeyPress")
    EVENT_WINDOW_DEACTIVATE = getattr(QEvent, "WindowDeactivate")
    EVENT_MOUSE_PRESS = getattr(QEvent, "MouseButtonPress")
    EVENT_MOUSE_MOVE = getattr(QEvent, "MouseMove")
    EVENT_MOUSE_RELEASE = getattr(QEvent, "MouseButtonRelease")
    POLICY_FIXED = getattr(QSizePolicy, "Fixed")
    POLICY_EXPANDING = getattr(QSizePolicy, "Expanding")
    PALETTE_WINDOW = getattr(QPalette, "Window")
    PALETTE_WINDOW_TEXT = getattr(QPalette, "WindowText")
    PALETTE_BASE = getattr(QPalette, "Base")
    PALETTE_ALTERNATE_BASE = getattr(QPalette, "AlternateBase")
    PALETTE_TEXT = getattr(QPalette, "Text")
    PALETTE_BUTTON = getattr(QPalette, "Button")
    PALETTE_BUTTON_TEXT = getattr(QPalette, "ButtonText")
    PALETTE_HIGHLIGHT = getattr(QPalette, "Highlight")
    PALETTE_HIGHLIGHTED_TEXT = getattr(QPalette, "HighlightedText")
    PALETTE_TOOLTIP_BASE = getattr(QPalette, "ToolTipBase")
    PALETTE_TOOLTIP_TEXT = getattr(QPalette, "ToolTipText")
    PALETTE_PLACEHOLDER = getattr(QPalette, "PlaceholderText")
    PALETTE_DISABLED = getattr(QPalette, "Disabled")
