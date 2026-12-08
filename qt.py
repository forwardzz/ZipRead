#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QuickTranslate —— Windows 全局热键中文速查翻译工具。

用法：
    pythonw qt.py               # 托盘常驻（无控制台）
    python  qt.py 刚度           # 命令行直接翻译
    python  qt.py --copy 刚度    # 翻译并把结果写入剪贴板

配置与历史保存在 %APPDATA%\\QuickTranslate\\。
"""

import copy
import base64
import ctypes
import ctypes.wintypes as wt
import datetime as _dt
import html
import json
import os
import queue
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:  # Qt 6 / PyQt6：v2.0 主线
    from PyQt6.QtCore import (
        Qt as _Qt, QPoint, QTimer, QThread, pyqtSignal,
        QAbstractNativeEventFilter, QEvent, QSize, QMimeData, QByteArray,
    )
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from PyQt6.QtGui import (
        QIcon, QFont, QColor, QPalette, QPainter, QPixmap, QCursor, QAction,
    )
    from PyQt6.QtWidgets import (
        QApplication, QWidget, QFrame, QLineEdit, QListWidget, QListWidgetItem,
        QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QSystemTrayIcon, QMenu,
        QDialog, QFormLayout, QComboBox, QMessageBox, QTextBrowser, QSizePolicy,
        QGraphicsDropShadowEffect, QSpinBox, QCheckBox, QScrollArea, QPlainTextEdit,
    )
    QT6 = True
except ImportError:  # Qt 5 / PyQt5：兼容旧环境
    from PyQt5.QtCore import (
        Qt as _Qt, QPoint, QTimer, QThread, pyqtSignal,
        QAbstractNativeEventFilter, QEvent, QSize, QMimeData, QByteArray,
    )
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    from PyQt5.QtGui import QIcon, QFont, QColor, QPalette, QPainter, QPixmap, QCursor
    from PyQt5.QtWidgets import (
        QApplication, QWidget, QFrame, QLineEdit, QListWidget, QListWidgetItem,
        QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QSystemTrayIcon, QMenu,
        QAction, QDialog, QFormLayout, QComboBox, QMessageBox, QTextBrowser, QSizePolicy,
        QGraphicsDropShadowEffect, QSpinBox, QCheckBox, QScrollArea, QPlainTextEdit,
    )
    QT6 = False

# QFrame.NoFrame 在 PyQt6 里挪进了 QFrame.Shape
FRAME_NONE = getattr(QFrame, "NoFrame", None) or QFrame.Shape.NoFrame
try:
    ANTIALIASING = QPainter.RenderHint.Antialiasing  # PyQt6
except AttributeError:
    ANTIALIASING = QPainter.Antialiasing  # PyQt5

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

APP_NAME = "QuickTranslate"
APP_VERSION = "2.0.0"
WINDOW_W = 520
HOTKEY_ID = 0x51A7
SELECTION_HOTKEY_ID = 0x51A8
SERVER_NAME = "QuickTranslate-" + (os.environ.get("USERNAME") or "user")

_data_override = os.environ.get("QT_DATA_DIR")
DATA_DIR = (
    Path(_data_override)
    if _data_override
    else Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
)
CONFIG_PATH = DATA_DIR / "config.json"
HISTORY_PATH = DATA_DIR / "history.jsonl"
CACHE_PATH = DATA_DIR / "detail_cache.json"
TRANSLATE_CACHE_PATH = DATA_DIR / "translate_cache.json"
LOG_PATH = DATA_DIR / "app.log"
CACHE_MAX_ITEMS = 500
CACHE_TTL = 7 * 86400
STARTUP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "Microsoft/Windows/Start Menu/Programs/Startup"
STARTUP_FILE = STARTUP_DIR / (APP_NAME + ".vbs")
BASE_DIR = Path(__file__).resolve().parent
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else BASE_DIR

USAGE = """QuickTranslate %s

  pythonw qt.py                 启动托盘常驻
  python  qt.py <中文>          命令行翻译
  python  qt.py --copy <中文>   翻译并写入剪贴板
  python  qt.py --force <中文>  跳过缓存重新请求
""" % APP_VERSION

PROVIDER_PRESETS = {
    "dashscope": {
        "label": "DashScope（qwen）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen3.8-flash",
        "params": {"enable_thinking": False},
    },
    "opencode": {
        "label": "OpenCode（deepseek）",
        "base_url": "https://opencode.ai/zen/go/v1",
        "model": "deepseek-v4.1-flash",
        "params": {"reasoning_effort": "none"},
    },
    "custom": {"label": "自定义", "base_url": "", "model": "", "params": {}},
}

# 自定义模型列表的内置直连预设（F16），可在设置「高级 → 模型列表」里一键插入
MODEL_PRESETS = (
    {"name": "Ollama 本地", "provider": "ollama", "params": {},
     "base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b"},
    {"name": "OpenAI", "provider": "openai", "params": {},
     "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    {"name": "DeepSeek", "provider": "deepseek", "params": {},
     "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
)

# 输入框右侧模型菜单的可选项（只列当前 provider 下验证过的）
MODEL_CHOICES = {
    "dashscope": [
        ("qwen4-35b-a3b", "qwen4-35b-a3b · 推荐"),
        ("qwen3.7-flash", "qwen3.7-flash · 最省"),
        ("qwen3.8-flash", "qwen3.8-flash"),
        ("qwen-flash", "qwen-flash"),
        ("qwen3.5-flash", "qwen3.5-flash"),
    ],
    "opencode": [
        ("deepseek-v4.1-flash", "deepseek-v4.1-flash"),
    ],
    "custom": [],
}

DEFAULT_CONFIG = {
    "version": 1,
    "appearance": "system",
    "provider": "dashscope",
    "api_key": "",
    "base_url": PROVIDER_PRESETS["dashscope"]["base_url"],
    "model": PROVIDER_PRESETS["dashscope"]["model"],
    "default_model": "",
    "params": {"enable_thinking": False},
    "extra_headers": {},
    "hotkey": "Alt+Q",
    "hotkey_selection": "Alt+W",
    "custom_models": [],
    "max_candidates": 3,
    "timeout": 15,
    "fallback": {
        "enabled": False,
        "provider": "opencode",
        "api_key": "",
        "base_url": PROVIDER_PRESETS["opencode"]["base_url"],
        "model": PROVIDER_PRESETS["opencode"]["model"],
        "params": {"reasoning_effort": "none"},
        "extra_headers": {},
    },
}

# ---------------------------------------------------------------- 提示词层（G1）
# 方向 × 领域 组合成 system prompt，避免以后每个领域复制一段提示词。

# ---------------------------------------------------------------- 主题与外观

APPEARANCE_OPTIONS = (("system", "跟随系统"), ("light", "浅色"), ("dark", "深色"))

THEMES = {
    "light": {
        "window_bg": "#FCFCFD",
        "border": "#E1E4EA",
        "text": "#1F2329",
        "subtext": "#8A8F99",
        "field_bg": "#FFFFFF",
        "field_border": "#D9DEE7",
        "hover": "#F0F3F8",
        "selected": "#E9F0FF",
        "detail_bg": "#F6F7F9",
        "scroll": "#C9CED8",
        "button_bg": "#FFFFFF",
        "button_text": "#333333",
        "accent": "#2F6BFF",
        "accent_hover": "#2557D6",
        "danger": "#C0392B",
        "success": "#1E8E3E",
        "link": "#1F6FEB",
        "list_hover": "#F2F4F8",
        "shadow": 55,
        "menu_bg": "#FFFFFF",
    },
    "dark": {
        "window_bg": "#1E2126",
        "border": "#343A43",
        "text": "#E8EAED",
        "subtext": "#9AA0A8",
        "field_bg": "#262A31",
        "field_border": "#3A404A",
        "hover": "#2E343D",
        "selected": "#2A3B5C",
        "detail_bg": "#22262C",
        "scroll": "#4A5260",
        "button_bg": "#262A31",
        "button_text": "#E8EAED",
        "accent": "#5B8DEF",
        "accent_hover": "#4677D4",
        "danger": "#F08A85",
        "success": "#6FCF97",
        "link": "#7FA8FF",
        "list_hover": "#2E343D",
        "shadow": 120,
        "menu_bg": "#262A31",
    },
}

# 提示文字颜色是按浅色写死的，深色下映射到提亮版本
_TOAST_DARK = {
    "#1E8E3E": "#6FCF97",
    "#C0392B": "#F08A85",
    "#8A8F99": "#9AA0A8",
    "#2F6BFF": "#7FA8FF",
}


def detect_system_dark():
    """读 Windows 的应用主题：AppsUseLightTheme=0 表示深色。"""
    try:
        import winreg
        path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return int(value) == 0
    except Exception:
        return False


def resolve_dark(cfg):
    mode = str((cfg or {}).get("appearance") or "system").lower()
    if mode == "dark":
        return True
    if mode == "light":
        return False
    return detect_system_dark()


def theme_colors(dark=False):
    return THEMES["dark" if dark else "light"]


def toast_color(dark, color):
    if dark:
        return _TOAST_DARK.get(str(color).upper(), color)
    return color


def app_palette(t):
    """深色下让 QMessageBox / 菜单等原生控件也读得清。"""
    p = QPalette()
    p.setColor(PALETTE_WINDOW, QColor(t["window_bg"]))
    p.setColor(PALETTE_WINDOW_TEXT, QColor(t["text"]))
    p.setColor(PALETTE_BASE, QColor(t["field_bg"]))
    p.setColor(PALETTE_ALTERNATE_BASE, QColor(t["detail_bg"]))
    p.setColor(PALETTE_TEXT, QColor(t["text"]))
    p.setColor(PALETTE_BUTTON, QColor(t["button_bg"]))
    p.setColor(PALETTE_BUTTON_TEXT, QColor(t["button_text"]))
    p.setColor(PALETTE_HIGHLIGHT, QColor(t["selected"]))
    p.setColor(PALETTE_HIGHLIGHTED_TEXT, QColor(t["text"]))
    p.setColor(PALETTE_TOOLTIP_BASE, QColor(t["field_bg"]))
    p.setColor(PALETTE_TOOLTIP_TEXT, QColor(t["text"]))
    p.setColor(PALETTE_DISABLED, PALETTE_TEXT, QColor(t["subtext"]))
    p.setColor(PALETTE_DISABLED, PALETTE_BUTTON_TEXT, QColor(t["subtext"]))
    try:
        p.setColor(PALETTE_PLACEHOLDER, QColor(t["subtext"]))
    except Exception:
        pass
    return p


def main_qss(t):
    return """
        #panel { background: %(window_bg)s; border: 1px solid %(border)s; border-radius: 14px; }
        QLineEdit {
            border: none; background: transparent; color: %(text)s;
            font-size: 16px; selection-background-color: %(selected)s;
        }
        #hint { color: %(subtext)s; font-size: 11px; }
        #modelBtn {
            border: none; background: transparent; color: %(subtext)s;
            font-size: 11px; padding: 0 4px; border-radius: 6px;
        }
        #modelBtn:hover { background: %(hover)s; color: %(text)s; }
        #modelBtn::menu-indicator { image: none; width: 0; }
        #historyTitle { color: %(subtext)s; font-size: 11px; }
        #clearBtn {
            border: none; background: transparent; color: %(subtext)s;
            font-size: 11px; padding: 0 6px; border-radius: 5px;
        }
        #clearBtn:hover { background: %(selected)s; color: %(danger)s; }
        #detailBtn {
            border: none; background: %(hover)s; color: %(button_text)s;
            border-radius: 6px; padding: 0 10px; font-size: 11px;
        }
        #detailBtn:hover { background: %(selected)s; }
        #detailBtn:disabled { color: %(subtext)s; }
        QListWidget {
            background: transparent; border: none; outline: none;
            font-size: 15px; color: %(text)s;
        }
        QListWidget::item { padding: 0 8px; border-radius: 6px; }
        QListWidget::item:selected { background: %(selected)s; color: %(text)s; }
        QListWidget::item:hover { background: %(list_hover)s; }
        QScrollBar:vertical { width: 6px; background: transparent; }
        QScrollBar::handle:vertical { background: %(scroll)s; border-radius: 3px; min-height: 20px; }
    """ % t


def detail_qss(t):
    return """
        QTextBrowser {
            border: none; background: %(detail_bg)s; border-radius: 8px;
            padding: 6px; color: %(text)s;
        }
        QScrollBar:vertical { width: 6px; background: transparent; }
        QScrollBar::handle:vertical { background: %(scroll)s; border-radius: 3px; min-height: 20px; }
    """ % t


def settings_qss(t):
    return """
        QDialog { background: %(window_bg)s; }
        QLabel { color: %(text)s; font-size: 13px; }
        QLineEdit, QComboBox, QSpinBox {
            border: 1px solid %(field_border)s; border-radius: 6px; padding: 5px 8px;
            background: %(field_bg)s; color: %(text)s; font-size: 13px; min-height: 20px;
        }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: %(accent)s; }
        QComboBox QAbstractItemView {
            background: %(field_bg)s; color: %(text)s;
            selection-background-color: %(selected)s; selection-color: %(text)s;
        }
        QCheckBox { color: %(text)s; font-size: 13px; }
        QPushButton {
            border: 1px solid %(field_border)s; border-radius: 6px; padding: 5px 14px;
            background: %(button_bg)s; color: %(button_text)s; font-size: 13px;
        }
        QPushButton:hover { background: %(hover)s; }
        QPushButton#primary { background: %(accent)s; color: #FFFFFF; border-color: %(accent)s; }
        QPushButton#primary:hover { background: %(accent_hover)s; }
        QToolButton#advBtn {
            border: none; background: transparent; color: %(subtext)s;
            font-size: 12px; padding: 2px 0; text-align: left;
        }
        QToolButton#advBtn:hover { color: %(accent)s; }
    """ % t


def history_qss(t):
    return """
        QDialog { background: %(window_bg)s; }
        QListWidget {
            border: 1px solid %(border)s; border-radius: 8px; background: %(field_bg)s;
            color: %(text)s; font-size: 13px; padding: 4px;
        }
        QListWidget::item { padding: 6px; border-radius: 4px; }
        QListWidget::item:selected { background: %(selected)s; color: %(text)s; }
        QLabel { color: %(subtext)s; }
        QPushButton {
            border: 1px solid %(field_border)s; border-radius: 6px; padding: 5px 14px;
            background: %(button_bg)s; color: %(button_text)s; font-size: 13px;
        }
        QPushButton:hover { background: %(hover)s; }
    """ % t


def popup_qss(t):
    return (
        "#modelPopup { background:%(menu_bg)s; border:1px solid %(border)s; }"
        "#modelRow { border:none; background:transparent; text-align:left;"
        " padding:0 10px; font-size:12px; color:%(text)s; }"
        "#modelRow:hover { background:%(selected)s; }"
        "#modelRow:disabled { color:%(subtext)s; }"
        "#defaultBtn { border:none; border-left:1px solid %(border)s;"
        " background:%(detail_bg)s; color:%(accent)s; font-size:12px; padding:0 8px; }"
        "#defaultBtn:hover { background:%(selected)s; }"
        "#defaultBtn:disabled { color:%(subtext)s; background:%(detail_bg)s; }"
        "#settingsBtn { border:none; border-top:1px solid %(border)s;"
        " background:transparent; text-align:left; padding:0 10px;"
        " font-size:12px; color:%(text)s; }"
    ) % t


TRANSLATE_DIRECTIONS = ("zh2en", "en2zh")
DOMAINS = {"general": "通用", "dev": "编程", "academic": "学术"}

# 输入框领域前缀：只认「斜杠 + dev/ac + 空格」，避免 /etc、/tmp 被误判。
_DOMAIN_PREFIX_RE = re.compile(r"^/(dev|ac)[ \t]+(.*)$", re.IGNORECASE | re.DOTALL)


def parse_domain_prefix(text):
    """解析 /dev、/ac 前缀，返回 (领域, 去掉前缀的正文, 是否命中)。

    前缀后必须有空格；不命中时领域为 general，正文原样返回。
    """
    raw = text or ""
    m = _DOMAIN_PREFIX_RE.match(raw)
    if not m:
        return "general", raw, False
    return ("academic" if m.group(1).lower() == "ac" else "dev",
            m.group(2).strip(), True)

_DOMAIN_HINTS = {
    "general": "",
    "dev": "按软件开发语境理解，优先给编程与计算机领域里最常用的译法。",
    "academic": "按学术与工程技术语境理解，优先给论文、机械/材料等专业领域里最常用的术语。",
}

_TRANSLATE_TEMPLATES = {
    "zh2en": (
        "你是中英词典。把用户输入的中文词或短句翻译成最自然、最常用的英文。"
        "只输出英文译文本身：单词返回 1-3 个最常用对应词，每行一个，按常用度排序；"
        "短语或句子只返回一行译文。不要编号、不要解释、不要加引号或标点以外的内容。%s"
    ),
    "en2zh": (
        "你是英汉词典。把用户输入的英文单词或短语翻译成最自然、最常用的中文。"
        "只输出中文译文本身：单词返回 1-3 个最常用对应词，每行一个，按常用度排序；"
        "短语或句子只返回一行译文。不要编号、不要解释、不要加引号或标点以外的内容。%s"
    ),
}


def has_cjk(text):
    """是否含汉字（含扩展 A 区与兼容区，够覆盖日常输入）。"""
    return any("\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf" for ch in (text or ""))


def detect_direction(text):
    """含汉字按中→英，否则按英→中。"""
    return "zh2en" if has_cjk(text) else "en2zh"


def is_translatable(text):
    """至少含一个字母或汉字才值得发请求；纯数字、符号直接拦掉。"""
    return any(ch.isalpha() or has_cjk(ch) for ch in (text or ""))


def build_translate_system(direction="zh2en", domain="general"):
    if direction not in TRANSLATE_DIRECTIONS:
        raise ValueError("未知翻译方向：%s" % direction)
    if domain not in DOMAINS:
        raise ValueError("未知领域：%s" % domain)
    return _TRANSLATE_TEMPLATES[direction] % _DOMAIN_HINTS[domain]


# 兼容旧调用：默认中→英、通用领域
TRANSLATE_SYSTEM = build_translate_system("zh2en", "general")

DETAIL_SYSTEM = "你是词典编辑。只输出严格 JSON，不要 Markdown 代码块，不要任何解释。"

DETAIL_USER = (
    '为中文词「%s」生成词典信息，输出 JSON：\n'
    '{"ipa":"英文音标，没有就空字符串","pos":["n.","v."],'
    '"senses":["中文义项1","中文义项2"],'
    '"collocations":["英文搭配1","英文搭配2"],'
    '"examples":[{"en":"英文例句","zh":"中文翻译"}]}\n'
    "要求：senses 2-3 条，collocations 3-5 条，examples 2 条。只输出 JSON。"
)


# ---------------------------------------------------------------- 基础工具

def log(msg):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (_dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


class LLMError(Exception):
    pass


# 后台线程的强引用，避免对话框关闭后 QThread 被 GC 时仍在运行
_BG_WORKERS = set()


# ---------------------------------------------------------------- 配置

# API Key 用 Windows DPAPI 加密后存为 dpapi:<base64>。
# DPAPI 绑定当前用户 + 当前机器：换机/换用户解密失败时降级为「未配置」，
# 绝不抛异常，也绝不回落成明文。

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _blob_from_bytes(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _dpapi_protect(data):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    blob_in, _keep = _blob_from_bytes(data)
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(blob_in), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(data):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    blob_in, _keep = _blob_from_bytes(data)
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def is_encrypted_secret(value):
    return isinstance(value, str) and value.startswith("dpapi:")


def encrypt_secret(plain):
    """明文 → dpapi:<base64>；已经是密文则原样返回；空值返回空串。"""
    if not plain:
        return ""
    if is_encrypted_secret(plain):
        return plain
    token = base64.b64encode(_dpapi_protect(plain.encode("utf-8"))).decode("ascii")
    return "dpapi:" + token


def decrypt_secret(value):
    """密文 → 明文；明文原样返回；解密失败返回 None（调用方降级为未配置）。"""
    if not value:
        return ""
    if not is_encrypted_secret(value):
        return value
    try:
        raw = base64.b64decode(value[len("dpapi:"):], validate=True)
        return _dpapi_unprotect(raw).decode("utf-8")
    except Exception as e:
        log("API Key 解密失败（可能换机或换用户）：%s" % e)
        return None


def _public_config(cfg):
    """去掉运行时私有字段（下划线开头），只写用户配置。"""
    return {k: v for k, v in cfg.items() if not str(k).startswith("_")}


def _needs_key_migration(raw):
    if not isinstance(raw, dict):
        return False
    if raw.get("api_key") and not is_encrypted_secret(raw.get("api_key")):
        return True
    fb = raw.get("fallback")
    return bool(isinstance(fb, dict) and fb.get("api_key")
                and not is_encrypted_secret(fb.get("api_key")))


def _clean_model_entry(raw, index):
    if not isinstance(raw, dict):
        return None, "模型列表第 %d 项不是对象" % index
    model = str(raw.get("model") or "").strip()
    if not model:
        return None, "模型列表第 %d 项缺少 model" % index
    name = str(raw.get("name") or model).strip() or model
    provider = str(raw.get("provider") or "custom").strip() or "custom"
    base_url = str(raw.get("base_url") or "").strip()
    params = raw.get("params")
    if not isinstance(params, dict):
        params = {}
    return ({"name": name, "provider": provider, "base_url": base_url,
             "model": model, "params": params}, "")


def normalize_models(raw):
    """把 config 里的 models 规整成 [{name,provider,base_url,model,params}]。

    返回 (列表, 错误)。错误只用于设置界面提示；配置文件里的坏项会被拒绝。
    """
    if raw is None:
        return [], ""
    if not isinstance(raw, list):
        return [], "models 必须是数组"
    out = []
    seen = set()
    for index, item in enumerate(raw, 1):
        entry, err = _clean_model_entry(item, index)
        if err:
            return [], err
        name = entry["name"]
        base = name
        n = 2
        while name.casefold() in seen:
            name = "%s (%d)" % (base, n)
            n += 1
        entry["name"] = name
        seen.add(name.casefold())
        out.append(entry)
    return out, ""


def migrate_models(cfg):
    """F16 迁移：models 优先；旧配置从 custom_models / 当前模型 / 内置候选生成。"""
    models, _ = normalize_models(cfg.get("models"))
    if models:
        return models
    provider = (cfg.get("provider") or "dashscope").strip() or "dashscope"
    preset = PROVIDER_PRESETS.get(provider) or {}
    base_url = (cfg.get("base_url") or "").strip() or preset.get("base_url", "")
    params = dict(preset.get("params") or {})
    seeds = []

    def add(model):
        model = (model or "").strip()
        if model and model not in [m["model"] for m in seeds]:
            seeds.append({"name": model, "provider": provider,
                          "base_url": base_url, "model": model,
                          "params": dict(params)})

    for model in cfg.get("custom_models") or []:
        if isinstance(model, str):
            add(model)
    add(cfg.get("model"))
    add(cfg.get("default_model"))
    for model, _label in MODEL_CHOICES.get(provider, []):
        add(model)
    return seeds


def parse_models_text(text):
    """解析设置里「模型列表」的 JSON 文本，返回 (列表, 错误)。"""
    raw = (text or "").strip()
    if not raw:
        return [], ""
    try:
        data = json.loads(raw)
    except Exception as e:
        return [], "模型列表不是合法 JSON：%s" % e
    return normalize_models(data)


def _merge_config(raw):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k == "fallback" and isinstance(v, dict):
                fb = dict(cfg["fallback"])
                fb.update(v)
                cfg["fallback"] = fb
            else:
                cfg[k] = v
    for key in ("params", "extra_headers"):
        if not isinstance(cfg.get(key), dict):
            cfg[key] = {}
    return cfg


def load_config():
    raw = {}
    try:
        if CONFIG_PATH.exists():
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        log("读取配置失败：%s" % e)
    cfg = _merge_config(raw)
    # 兼容旧配置：没有默认模型时，把当前模型当作默认
    if not (cfg.get("default_model") or "").strip():
        cfg["default_model"] = (cfg.get("model") or "").strip()
    # F16：模型列表统一成 models 数组；旧配置无感迁移
    cfg["models"] = migrate_models(cfg)

    # 密文解密；失败则置空并打标记，由 GUI/CLI 提示重填
    lost = []
    plain = decrypt_secret(cfg.get("api_key") or "")
    if plain is None:
        cfg["api_key"] = ""
        lost.append("主服务商")
    else:
        cfg["api_key"] = plain
    fb = cfg.get("fallback") or {}
    if isinstance(fb, dict) and fb.get("api_key"):
        plain = decrypt_secret(fb["api_key"])
        if plain is None:
            fb["api_key"] = ""
            lost.append("备用服务商")
        else:
            fb["api_key"] = plain
    if lost:
        cfg["_key_error"] = "API Key 需重新填写（原 Key 可能来自另一台电脑）：%s" % "、".join(lost)

    if _needs_key_migration(raw):
        try:
            save_config(cfg)
            log("已将明文 API Key 迁移为 DPAPI 密文")
        except Exception as e:
            log("API Key 迁移失败：%s" % e)

    env_map = {
        "QT_API_KEY": "api_key",
        "QT_BASE_URL": "base_url",
        "QT_MODEL": "model",
        "QT_PROVIDER": "provider",
        "QT_HOTKEY": "hotkey",
        "QT_TIMEOUT": "timeout",
    }
    for env, key in env_map.items():
        val = os.environ.get(env)
        if val:
            if key == "timeout":
                try:
                    cfg[key] = int(val)
                except ValueError:
                    pass
            else:
                cfg[key] = val
    if os.environ.get("QT_EXTRA_HEADERS"):
        try:
            cfg["extra_headers"] = json.loads(os.environ["QT_EXTRA_HEADERS"])
        except Exception:
            pass
    if cfg.get("api_key"):
        cfg.pop("_key_error", None)
    return cfg


def save_config(cfg):
    """写配置：API Key 一律 DPAPI 加密，运行时私有字段不落盘。"""
    data = json.loads(json.dumps(_public_config(cfg)))
    data["api_key"] = encrypt_secret(data.get("api_key") or "")
    fb = data.get("fallback")
    if isinstance(fb, dict):
        fb["api_key"] = encrypt_secret(fb.get("api_key") or "")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(CONFIG_PATH))


def is_local_endpoint(base_url):
    """本地 Ollama / LM Studio 等端点允许不填 API Key。"""
    try:
        host = (urllib.parse.urlparse(base_url or "").hostname or "").lower()
    except Exception:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def provider_chain(cfg):
    chain = []
    key = cfg.get("api_key") or ""
    if (key or is_local_endpoint(cfg.get("base_url"))) \
            and cfg.get("base_url") and cfg.get("model"):
        chain.append({
            "provider": cfg.get("provider", "custom"),
            "api_key": cfg["api_key"],
            "base_url": cfg["base_url"],
            "model": cfg["model"],
            "params": cfg.get("params") or {},
            "extra_headers": cfg.get("extra_headers") or {},
        })
    fb = cfg.get("fallback") or {}
    if fb.get("enabled") and fb.get("api_key") and fb.get("base_url") and fb.get("model"):
        chain.append({
            "provider": fb.get("provider", "fallback"),
            "api_key": fb["api_key"],
            "base_url": fb["base_url"],
            "model": fb["model"],
            "params": fb.get("params") or {},
            "extra_headers": fb.get("extra_headers") or {},
        })
    return chain


# ---------------------------------------------------------------- 模型调用

def _chat_one(p, messages, max_tokens, timeout):
    url = p["base_url"].rstrip("/") + "/chat/completions"
    body = {
        "model": p["model"],
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
    }
    body.update(p.get("params") or {})
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "OpenAI/Python 1.0",
    }
    if p.get("api_key"):
        headers["Authorization"] = "Bearer " + p["api_key"]
    headers.update(p.get("extra_headers") or {})
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        snippet = ""
        try:
            snippet = e.read()[:300].decode("utf-8", "replace")
        except Exception:
            pass
        if e.code == 401:
            raise LLMError("API Key 无效或未授权（401）")
        if e.code == 403:
            raise LLMError("请求被拒绝（403），可能是 Key 或请求头不对")
        if e.code == 429:
            raise LLMError("请求过于频繁（429）")
        raise LLMError("HTTP %s：%s" % (e.code, snippet or e.reason))
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise LLMError("请求超时")
        raise LLMError("网络错误：%s" % (reason,))
    except TimeoutError:
        raise LLMError("请求超时")
    try:
        payload = json.loads(raw)
    except Exception:
        raise LLMError("接口返回非 JSON：%s" % raw[:120])
    try:
        return payload["choices"][0]["message"]["content"] or ""
    except Exception:
        raise LLMError("模型返回格式异常：%s" % str(payload)[:200])


def chat(cfg, messages, max_tokens, timeout=None):
    chain = provider_chain(cfg)
    if not chain:
        raise LLMError("未配置 API Key（本地服务可留空）")
    timeout = timeout or cfg.get("timeout") or 15
    errors = []
    for p in chain:
        try:
            return _chat_one(p, messages, max_tokens, timeout)
        except LLMError as e:
            errors.append("%s：%s" % (p.get("provider"), e))
    raise LLMError("；".join(errors))


def parse_candidates(content, limit=3):
    if not content:
        return []
    text = content.strip()
    text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    lines = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        s = re.sub(r"^\s*(?:[-*•·]|\d+[.)、])\s*", "", s)
        s = s.strip().strip('"“”\'‘’`').strip()
        s = s.strip("*").strip()
        if not s:
            continue
        s = re.sub(r"^(?:translation|english|answer|译文|英文|翻译)\s*[:：]\s*", "", s, flags=re.I)
        if s:
            lines.append(s)
    out, seen = [], set()
    for s in lines:
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def translate_text(cfg, text, domain="general", force=False):
    """翻译并落本地缓存。force=True（Ctrl+Enter）跳过缓存重新请求。"""
    key = translate_cache_key(cfg, text, domain)
    cache = load_cache(TRANSLATE_CACHE_PATH)
    if not force:
        hit = cache_get(cache, key, CACHE_TTL)
        if isinstance(hit, list) and hit:
            return list(hit)
    messages = [
        {"role": "system", "content": build_translate_system(detect_direction(text), domain)},
        {"role": "user", "content": text},
    ]
    content = chat(cfg, messages, max_tokens=256)
    cands = parse_candidates(content, int(cfg.get("max_candidates") or 3))
    if not cands:
        raise LLMError("模型返回为空")
    cache[key] = {"ts": time.time(), "data": list(cands)}
    save_cache(TRANSLATE_CACHE_PATH, cache)
    return cands


def _normalize_detail(d):
    def strings(v):
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        return []

    examples = []
    for ex in d.get("examples") or []:
        if isinstance(ex, dict):
            en = str(ex.get("en") or "").strip()
            zh = str(ex.get("zh") or "").strip()
            if en or zh:
                examples.append({"en": en, "zh": zh})
        elif isinstance(ex, str) and ex.strip():
            examples.append({"en": ex.strip(), "zh": ""})
    return {
        "ipa": str(d.get("ipa") or "").strip(),
        "pos": strings(d.get("pos")),
        "senses": strings(d.get("senses")),
        "collocations": strings(d.get("collocations")),
        "examples": examples,
    }


def fetch_detail(cfg, word):
    content = chat(cfg, [
        {"role": "system", "content": DETAIL_SYSTEM},
        {"role": "user", "content": DETAIL_USER % word},
    ], max_tokens=700)
    s = content.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*```$", "", s)
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b <= a:
        raise LLMError("详情返回不是 JSON")
    try:
        data = json.loads(s[a:b + 1])
    except Exception:
        raise LLMError("详情 JSON 解析失败")
    if not isinstance(data, dict):
        raise LLMError("详情 JSON 结构异常")
    return _normalize_detail(data)


# ---------------------------------------------------------------- 历史与缓存

def load_history(limit=500):
    if not HISTORY_PATH.exists():
        return []
    out = []
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if isinstance(rec, dict) and rec.get("q"):
                        out.append(rec)
                except Exception:
                    continue
    except Exception as e:
        log("读取历史失败：%s" % e)
        return []
    return out[-limit:]


def append_history(q, results):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "q": q,
            "r": list(results)[:5],
        }
        with open(HISTORY_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        log("写历史失败：%s" % e)
        return
    compact_history()


def compact_history(limit=500, threshold=256 * 1024):
    """history.jsonl 只追加不删；超过阈值时按查询去重重写，避免无限膨胀。"""
    try:
        if not HISTORY_PATH.exists() or HISTORY_PATH.stat().st_size < threshold:
            return
        seen = set()
        out = []
        for rec in reversed(load_history(limit)):
            q = rec.get("q")
            if q in seen:
                continue
            seen.add(q)
            out.append(rec)
        out.reverse()
        tmp = HISTORY_PATH.with_name(HISTORY_PATH.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for rec in out:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        os.replace(tmp, HISTORY_PATH)
    except Exception as e:
        log("压缩历史失败：%s" % e)


def clear_history():
    try:
        if HISTORY_PATH.exists():
            HISTORY_PATH.unlink()
    except Exception as e:
        log("清空历史失败：%s" % e)


def load_cache(path):
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception as e:
        # 缓存损坏不致命：静默重建，下次保存会覆盖
        log("读取缓存失败(%s)：%s" % (path.name, e))
    return {}


def save_cache(path, cache, ttl=CACHE_TTL, limit=CACHE_MAX_ITEMS):
    """统一落盘：保留最后 limit 条、丢弃超过 ttl 的条目；失败只记日志。"""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        now = time.time()
        pruned = {}
        for k, v in list(cache.items())[-limit:]:
            if isinstance(v, dict) and now - float(v.get("ts", 0)) < ttl:
                pruned[k] = v
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(pruned, ensure_ascii=False), encoding="utf-8")
        os.replace(str(tmp), str(path))
        return pruned
    except Exception as e:
        log("写缓存失败(%s)：%s" % (path.name, e))
        return cache


def cache_get(cache, key, ttl=CACHE_TTL):
    item = cache.get(key)
    if not isinstance(item, dict):
        return None
    try:
        age = time.time() - float(item.get("ts", 0))
    except (TypeError, ValueError):
        return None
    if age > ttl:
        return None
    return item.get("data")


def translate_cache_key(cfg, text, domain="general"):
    """模型与领域都进 key：换模型、换领域不能串缓存。"""
    return "%s|%s|%s" % ((cfg.get("model") or "").strip(), domain, text)


def load_detail_cache():
    return load_cache(CACHE_PATH)


def save_detail_cache(cache):
    return save_cache(CACHE_PATH, cache)


def get_cached_detail(cache, key, ttl=86400):
    data = cache_get(cache, key, ttl)
    return data if isinstance(data, dict) else None


# ---------------------------------------------------------------- 剪贴板（CLI）

def copy_to_clipboard(text):
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    k32.GlobalAlloc.restype = ctypes.c_void_p
    k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    k32.GlobalFree.argtypes = [ctypes.c_void_p]
    u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    u32.SetClipboardData.restype = ctypes.c_void_p
    u32.OpenClipboard.argtypes = [ctypes.c_void_p]
    data = (text + "\x00").encode("utf-16-le")
    opened = False
    for _ in range(3):
        if u32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.03)
    if not opened:
        raise RuntimeError("剪贴板被占用")
    try:
        u32.EmptyClipboard()
        handle = k32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            raise RuntimeError("内存分配失败")
        ptr = k32.GlobalLock(handle)
        if not ptr:
            k32.GlobalFree(handle)
            raise RuntimeError("内存锁定失败")
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(handle)
        if not u32.SetClipboardData(CF_UNICODETEXT, handle):
            k32.GlobalFree(handle)
            raise RuntimeError("写入剪贴板失败")
    finally:
        u32.CloseClipboard()


# ---------------------------------------------------------------- 选中即译

VK_MENU = 0x12
VK_CONTROL = 0x11
KEYEVENTF_KEYUP = 0x0002


def snapshot_clipboard():
    """把剪贴板所有格式读进内存，供 Ctrl+C 后原样还原。"""
    snap = []
    try:
        mime = QApplication.clipboard().mimeData()
        if mime is None:
            return snap
        for fmt in mime.formats():
            snap.append((str(fmt), bytes(mime.data(fmt))))
    except Exception as e:
        log("剪贴板快照失败：%s" % e)
    return snap


def restore_clipboard(snapshot):
    try:
        md = QMimeData()
        for fmt, data in snapshot:
            md.setData(fmt, QByteArray(data))
        QApplication.clipboard().setMimeData(md)
    except Exception as e:
        log("剪贴板还原失败：%s" % e)


def send_copy_shortcut():
    """向前台窗口发 Ctrl+C；先松开 Alt，避免变成 Alt+Ctrl+C。"""
    u32 = ctypes.windll.user32
    u32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.02)
    u32.keybd_event(VK_CONTROL, 0, 0, 0)
    u32.keybd_event(ord("C"), 0, 0, 0)
    time.sleep(0.02)
    u32.keybd_event(ord("C"), 0, KEYEVENTF_KEYUP, 0)
    u32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def capture_selection(timeout=0.35):
    """抓当前选中文本，返回 (文本, 剪贴板快照)。

    剪贴板文本没变化就视为没选中；调用方负责稍后还原快照。
    """
    cb = QApplication.clipboard()
    before_text = cb.text()
    snapshot = snapshot_clipboard()
    send_copy_shortcut()
    deadline = time.monotonic() + timeout
    text = before_text
    while time.monotonic() < deadline:
        text = cb.text()
        if text != before_text:
            break
        time.sleep(0.02)
    if text == before_text:
        return "", snapshot
    return text, snapshot


# ---------------------------------------------------------------- 热键与自启

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008


def parse_hotkey(combo):
    parts = [p.strip().upper() for p in (combo or "").split("+") if p.strip()]
    mods = 0
    vk = None
    for p in parts:
        if p in ("ALT",):
            mods |= MOD_ALT
        elif p in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif p == "SHIFT":
            mods |= MOD_SHIFT
        elif p in ("WIN", "META"):
            mods |= MOD_WIN
        elif len(p) == 1 and p.isalnum() and p.isascii():
            vk = ord(p)
        elif re.fullmatch(r"F\d{1,2}", p):
            n = int(p[1:])
            if 1 <= n <= 24:
                vk = 0x6F + n
        elif p == "SPACE":
            vk = 0x20
    if not mods or not vk:
        raise ValueError("热键格式不对：%s" % combo)
    return mods, vk


def unregister_hotkey(hotkey_id=HOTKEY_ID):
    u32 = ctypes.windll.user32
    u32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
    u32.UnregisterHotKey.restype = ctypes.c_bool
    try:
        u32.UnregisterHotKey(None, hotkey_id)
    except Exception:
        pass


def register_hotkey(combo, hotkey_id=HOTKEY_ID):
    mods, vk = parse_hotkey(combo)
    u32 = ctypes.windll.user32
    u32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
    u32.RegisterHotKey.restype = ctypes.c_bool
    unregister_hotkey(hotkey_id)
    # MOD_NOREPEAT：按住热键时不重复触发
    return bool(u32.RegisterHotKey(None, hotkey_id, mods | 0x4000, vk))


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wt.HWND),
        ("message", wt.UINT),
        ("wParam", wt.WPARAM),
        ("lParam", wt.LPARAM),
        ("time", wt.DWORD),
        ("pt", wt.POINT),
    ]


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback, selection_callback=None, theme_callback=None):
        super().__init__()
        self.callback = callback
        self.selection_callback = selection_callback
        self.theme_callback = theme_callback

    def nativeEventFilter(self, eventType, message):
        try:
            # PyQt5 传进来的是 QByteArray，不是 bytes/str，必须先 bytes() 再解码
            et = bytes(eventType).decode("ascii", "ignore")
            if et in ("windows_generic_MSG", "windows_dispatcher_MSG"):
                msg = _MSG.from_address(int(message))
                if msg.message == 0x001A and self.theme_callback is not None:
                    # WM_SETTINGCHANGE：系统主题/强调色变化，延后重绘
                    QTimer.singleShot(250, self.theme_callback)
                if msg.message == 0x0312:
                    hotkey_id = int(msg.wParam)
                    # 回调会 show()/建原生窗口，延后到下一轮事件循环，
                    # 避免在原生消息过滤期间重入 Qt 事件循环。
                    if hotkey_id == HOTKEY_ID:
                        QTimer.singleShot(0, self.callback)
                        return True, 0
                    if hotkey_id == SELECTION_HOTKEY_ID and self.selection_callback:
                        QTimer.singleShot(0, self.selection_callback)
                        return True, 0
        except Exception as e:
            log("nativeEventFilter 异常：%s" % e)
        return False, 0


def autostart_enabled():
    return STARTUP_FILE.exists()


def set_autostart(enabled):
    if enabled:
        STARTUP_DIR.mkdir(parents=True, exist_ok=True)
        target = (
            str(Path(sys.executable).resolve())
            if FROZEN
            else str(APP_DIR / "start.vbs")
        )
        content = (
            'CreateObject("WScript.Shell").Run """%s""", 0, False\r\n'
            % target
        )
        STARTUP_FILE.write_text(content, encoding="utf-8")
    else:
        try:
            STARTUP_FILE.unlink()
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------- 单实例

def connect_existing():
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


# ---------------------------------------------------------------- 后台线程

class TranslateWorker(QThread):
    done = pyqtSignal(list)
    fail = pyqtSignal(str)

    def __init__(self, cfg, text, force=False, domain="general"):
        super().__init__()
        self.cfg = cfg
        self.text = text
        self.force = force
        self.domain = domain

    def run(self):
        try:
            self.done.emit(translate_text(self.cfg, self.text, self.domain, force=self.force))
        except Exception as e:
            self.fail.emit(str(e))


class DetailWorker(QThread):
    done = pyqtSignal(dict, str)
    fail = pyqtSignal(str)

    def __init__(self, cfg, word):
        super().__init__()
        self.cfg = cfg
        self.word = word

    def run(self):
        try:
            self.done.emit(fetch_detail(self.cfg, self.word),
                           str(self.cfg.get("model") or ""))
        except Exception as e:
            self.fail.emit(str(e))


class TestWorker(QThread):
    done = pyqtSignal(str)
    fail = pyqtSignal(str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg

    def run(self):
        try:
            self.done.emit(chat(self.cfg, [{"role": "user", "content": "只回复 OK"}],
                                max_tokens=8, timeout=12))
        except Exception as e:
            self.fail.emit(str(e))


# ---------------------------------------------------------------- 设置窗口

def fit_dialog_size(width, height, avail_width, avail_height,
                    min_width=420, min_height=360):
    """把窗口希望尺寸夹到屏幕可用区内，避免 150%/175% 缩放下被裁切。"""
    max_w = max(int(min_width), int(avail_width) - 40)
    max_h = max(int(min_height), int(avail_height) - 80)
    w = min(max(int(width), int(min_width)), max_w)
    h = min(max(int(height), int(min_height)), max_h)
    return int(w), int(h)


class SettingsDialog(QDialog):
    def __init__(self, cfg, parent=None, dark=None):
        super().__init__(parent)
        self.cfg = json.loads(json.dumps(cfg))
        self._dark = resolve_dark(self.cfg) if dark is None else bool(dark)
        self.setWindowTitle("QuickTranslate 设置")
        self.setMinimumWidth(480)
        self.setStyleSheet(settings_qss(theme_colors(self._dark)))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self.provider = QComboBox()
        for key in ("dashscope", "opencode", "custom"):
            self.provider.addItem(PROVIDER_PRESETS[key]["label"], key)
        idx = self.provider.findData(self.cfg.get("provider", "dashscope"))
        self.provider.setCurrentIndex(max(0, idx))

        self.appearance = QComboBox()
        for key, label in APPEARANCE_OPTIONS:
            self.appearance.addItem(label, key)
        idx = self.appearance.findData(self.cfg.get("appearance") or "system")
        self.appearance.setCurrentIndex(max(0, idx))

        self.key = QLineEdit(self.cfg.get("api_key", ""))
        self.key.setEchoMode(ECHO_PASSWORD)
        self.key.setPlaceholderText("粘贴你自己的 API Key")

        self.base = QLineEdit(self.cfg.get("base_url", ""))
        self.model = QLineEdit(self.cfg.get("model", ""))
        self.session = QLineEdit(
            (self.cfg.get("extra_headers") or {}).get("x-opencode-session", "")
        )
        self.session.setPlaceholderText("OpenCode 需要，形如 ses_xxx")

        self.test_btn = QPushButton("测试连接")
        self.test_btn.clicked.connect(self._test)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.test_row = QWidget()
        row = QHBoxLayout(self.test_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(self.test_btn)
        row.addWidget(self.status, 1)

        form.addRow("外观", self.appearance)
        form.addRow("服务商", self.provider)
        form.addRow("API Key", self.key)
        form.addRow("Base URL", self.base)
        form.addRow("模型", self.model)
        form.addRow("会话 ID", self.session)
        form.addRow("", self.test_row)

        # 高级设置：默认折叠，避免把常用配置挤下去
        self.adv_btn = QToolButton()
        self.adv_btn.setObjectName("advBtn")
        self.adv_btn.setText("高级设置 ▸")
        self.adv_btn.setCursor(Qt.PointingHandCursor)
        self.adv_btn.setCheckable(True)
        self.adv_btn.setToolTip("热键、超时、候选数、备用服务商")
        self.adv_btn.toggled.connect(self._toggle_advanced)

        self.adv_panel = QWidget()
        adv_form = QFormLayout(self.adv_panel)
        adv_form.setContentsMargins(0, 6, 0, 0)
        adv_form.setLabelAlignment(Qt.AlignRight)
        adv_form.setHorizontalSpacing(14)
        adv_form.setVerticalSpacing(8)

        self.hotkey = QLineEdit(self.cfg.get("hotkey") or "Alt+Q")
        self.hotkey.setPlaceholderText("Alt+Q，支持 Ctrl/Shift/Win 组合")
        self.sel_hotkey = QLineEdit(self.cfg.get("hotkey_selection") or "Alt+W")
        self.sel_hotkey.setPlaceholderText("Alt+W，选中文本后按此键")
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(3, 120)
        self.timeout_spin.setSuffix(" 秒")
        self.timeout_spin.setValue(int(self.cfg.get("timeout") or 15))
        self.cand_spin = QSpinBox()
        self.cand_spin.setRange(1, 5)
        self.cand_spin.setSuffix(" 个")
        self.cand_spin.setValue(int(self.cfg.get("max_candidates") or 3))

        fb = self.cfg.get("fallback") or {}
        self.fb_enabled = QCheckBox("主服务商失败时自动尝试备用服务商")
        self.fb_provider = QComboBox()
        for key in ("dashscope", "opencode", "custom"):
            self.fb_provider.addItem(PROVIDER_PRESETS[key]["label"], key)
        idx = self.fb_provider.findData(fb.get("provider") or "opencode")
        self.fb_provider.setCurrentIndex(max(0, idx))
        self.fb_key = QLineEdit(fb.get("api_key") or "")
        self.fb_key.setEchoMode(ECHO_PASSWORD)
        self.fb_key.setPlaceholderText("备用服务商的 API Key")
        self.fb_base = QLineEdit(fb.get("base_url") or "")
        self.fb_model = QLineEdit(fb.get("model") or "")
        self.fb_enabled.setChecked(bool(fb.get("enabled")))

        adv_form.addRow("呼出热键", self.hotkey)
        adv_form.addRow("选中即译", self.sel_hotkey)
        adv_form.addRow("请求超时", self.timeout_spin)
        adv_form.addRow("候选数", self.cand_spin)
        adv_form.addRow("", self.fb_enabled)
        adv_form.addRow("备用服务商", self.fb_provider)
        adv_form.addRow("备用 API Key", self.fb_key)
        adv_form.addRow("备用 Base URL", self.fb_base)
        adv_form.addRow("备用模型", self.fb_model)

        self.models_edit = QPlainTextEdit()
        self.models_edit.setFixedHeight(88)
        self.models_edit.setPlaceholderText(
            '[{"name": "Ollama 本地", "provider": "ollama", '
            '"base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b"}]')
        self.models_edit.setPlainText(json.dumps(
            self.cfg.get("models") or [], ensure_ascii=False, indent=2))
        self.preset_combo = QComboBox()
        for preset in MODEL_PRESETS:
            self.preset_combo.addItem(preset["name"], preset["name"])
        add_preset_btn = QPushButton("添加预设")
        add_preset_btn.clicked.connect(self._add_preset)
        preset_row = QWidget()
        preset_lay = QHBoxLayout(preset_row)
        preset_lay.setContentsMargins(0, 0, 0, 0)
        preset_lay.setSpacing(8)
        preset_lay.addWidget(self.preset_combo, 1)
        preset_lay.addWidget(add_preset_btn)
        adv_form.addRow("模型列表", self.models_edit)
        adv_form.addRow("", preset_row)
        self.adv_panel.hide()

        self.fb_enabled.toggled.connect(self._sync_fallback_fields)
        self.fb_provider.currentIndexChanged.connect(self._on_fallback_provider_changed)
        self._sync_fallback_fields()

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton("保存")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self._save)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.save_btn)

        content = QWidget()
        content_lay = QVBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.addLayout(form)
        content_lay.addSpacing(4)
        content_lay.addWidget(self.adv_btn)
        content_lay.addWidget(self.adv_panel)
        content_lay.addStretch(1)

        # 高缩放下内容可能高于屏幕，用滚动区兜底，保证底部按钮始终可点。
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(FRAME_NONE)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(content)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.addWidget(self.scroll, 1)
        layout.addSpacing(6)
        layout.addLayout(buttons)

        self.provider.currentIndexChanged.connect(self._on_provider_changed)
        self._sync_session_visibility()
        self._test_worker = None
        if self.cfg.get("_key_error"):
            self._set_status(self.cfg["_key_error"], False)
        self._fit_to_available()

    def _on_provider_changed(self):
        key = self.provider.currentData()
        preset = PROVIDER_PRESETS.get(key) or {}
        if key != "custom":
            self.base.setText(preset.get("base_url", ""))
            self.model.setText(preset.get("model", ""))
        self._sync_session_visibility()

    def _sync_session_visibility(self):
        self.session.setEnabled(self.provider.currentData() == "opencode")

    def _toggle_advanced(self, checked):
        self.adv_panel.setVisible(bool(checked))
        self.adv_btn.setText("高级设置 ▾" if checked else "高级设置 ▸")
        self._fit_to_available()

    def _fit_to_available(self):
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        self.resize(*fit_dialog_size(
            self.sizeHint().width(), self.sizeHint().height(),
            avail.width(), avail.height()))

    def _add_preset(self):
        preset = dict(MODEL_PRESETS[self.preset_combo.currentIndex()])
        models, err = parse_models_text(self.models_edit.toPlainText())
        if err:
            self._set_status(err, False)
            return
        if any(m["model"] == preset["model"]
               and m["base_url"] == preset["base_url"] for m in models):
            self._set_status("该预设已在模型列表中", False)
            return
        models.append(preset)
        self.models_edit.setPlainText(
            json.dumps(models, ensure_ascii=False, indent=2))
        self._set_status("已添加预设：%s" % preset["name"], True)

    def _sync_fallback_fields(self):
        enabled = self.fb_enabled.isChecked()
        for w in (self.fb_provider, self.fb_key, self.fb_base, self.fb_model):
            w.setEnabled(enabled)

    def _on_fallback_provider_changed(self):
        key = self.fb_provider.currentData()
        preset = PROVIDER_PRESETS.get(key) or {}
        if key != "custom":
            self.fb_base.setText(preset.get("base_url", ""))
            self.fb_model.setText(preset.get("model", ""))

    def build_config(self):
        cfg = dict(self.cfg)
        cfg["appearance"] = self.appearance.currentData() or "system"
        key = self.provider.currentData()
        preset = PROVIDER_PRESETS.get(key) or {}
        cfg["provider"] = key
        cfg["api_key"] = self.key.text().strip()
        cfg["base_url"] = self.base.text().strip()
        cfg["model"] = self.model.text().strip()
        if key != (self.cfg.get("provider") or ""):
            # 换服务商后旧默认模型可能不属于新服务商，同步为当前模型
            cfg["default_model"] = cfg["model"]
        cfg["params"] = dict(preset.get("params") or {})
        headers = dict(self.cfg.get("extra_headers") or {})
        headers.pop("x-opencode-session", None)
        session = self.session.text().strip()
        if key == "opencode" and session:
            headers["x-opencode-session"] = session
        cfg["extra_headers"] = headers

        cfg["hotkey"] = (self.hotkey.text() or "").strip() or "Alt+Q"
        cfg["hotkey_selection"] = (
            (self.sel_hotkey.text() or "").strip() or "Alt+W")
        cfg["timeout"] = int(self.timeout_spin.value())
        cfg["max_candidates"] = int(self.cand_spin.value())

        fallback = dict(self.cfg.get("fallback") or {})
        fb_provider = self.fb_provider.currentData()
        fallback["enabled"] = self.fb_enabled.isChecked()
        fallback["provider"] = fb_provider
        fallback["api_key"] = self.fb_key.text().strip()
        fallback["base_url"] = self.fb_base.text().strip()
        fallback["model"] = self.fb_model.text().strip()
        fallback["params"] = dict(
            (PROVIDER_PRESETS.get(fb_provider) or {}).get("params") or {})
        fallback["extra_headers"] = dict(fallback.get("extra_headers") or {})
        cfg["fallback"] = fallback
        models, _err = parse_models_text(self.models_edit.toPlainText())
        if _err:
            models = list(self.cfg.get("models") or [])
        cfg["models"] = models
        return cfg

    def _test(self):
        cfg = self.build_config()
        if not cfg["api_key"] and not is_local_endpoint(cfg["base_url"]):
            self._set_status("先填 API Key（本地服务可留空）", False)
            return
        if not cfg["base_url"] or not cfg["model"]:
            self._set_status("Base URL 和模型不能为空", False)
            return
        if self._test_worker is not None:
            return
        self._set_status("测试中…", None)
        self.test_btn.setEnabled(False)
        self._test_worker = TestWorker(cfg)
        _BG_WORKERS.add(self._test_worker)
        self._test_worker.done.connect(self._on_test_done)
        self._test_worker.fail.connect(self._on_test_fail)
        self._test_worker.finished.connect(self._on_test_finished)
        self._test_worker.finished.connect(lambda w=self._test_worker: _BG_WORKERS.discard(w))
        self._test_worker.start()

    def _on_test_done(self, content):
        self._set_status("连接正常：%s" % ((content or "").strip()[:30] or "OK"), True)

    def _on_test_fail(self, err):
        self._set_status(str(err)[:150], False)

    def _on_test_finished(self):
        self.test_btn.setEnabled(True)
        self._test_worker = None

    def _detach_test_worker(self):
        worker = self._test_worker
        if worker is None:
            return
        for sig in (worker.done, worker.fail, worker.finished):
            try:
                sig.disconnect()
            except Exception:
                pass
        worker.finished.connect(lambda w=worker: _BG_WORKERS.discard(w))
        self._test_worker = None
        if not worker.isRunning():
            _BG_WORKERS.discard(worker)

    def accept(self):
        self._detach_test_worker()
        super().accept()

    def reject(self):
        self._detach_test_worker()
        super().reject()

    def _set_status(self, text, ok):
        self.status.setText(text)
        t = theme_colors(self._dark)
        if ok is True:
            color = t["success"]
        elif ok is False:
            color = t["danger"]
        else:
            color = t["subtext"]
        self.status.setStyleSheet("color:%s;font-size:12px;" % color)

    def _save(self):
        if (not self.key.text().strip()
                and not is_local_endpoint(self.base.text().strip())):
            self._set_status("API Key 不能为空（本地服务可留空）", False)
            return
        if not self.base.text().strip() or not self.model.text().strip():
            self._set_status("Base URL 和模型不能为空", False)
            return
        models, models_err = parse_models_text(self.models_edit.toPlainText())
        if models_err:
            self._set_status(models_err, False)
            return
        self.cfg["models"] = models
        try:
            primary = parse_hotkey(self.hotkey.text())
            selection = parse_hotkey(self.sel_hotkey.text())
        except ValueError as e:
            self._set_status(str(e), False)
            return
        if primary == selection:
            self._set_status("呼出热键和选中即译热键不能相同", False)
            return
        if self.fb_enabled.isChecked():
            if not (self.fb_key.text().strip() and self.fb_base.text().strip()
                    and self.fb_model.text().strip()):
                self._set_status(
                    "备用服务商已启用，API Key、Base URL、模型都要填", False)
                return
        self.accept()


# ---------------------------------------------------------------- 历史窗口

class HistoryDialog(QDialog):
    def __init__(self, parent, history, dark=False):
        super().__init__(parent)
        self._dark = bool(dark)
        self.setWindowTitle("翻译历史")
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(*fit_dialog_size(
                620, 420, avail.width(), avail.height(),
                min_width=420, min_height=300))
        else:
            self.resize(620, 420)
        self.setStyleSheet(history_qss(theme_colors(self._dark)))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)

        self.list = QListWidget()
        for rec in reversed(history[-200:]):
            first = (rec.get("r") or [""])[0]
            ts = str(rec.get("ts", "")).replace("T", " ")[:16]
            item = QListWidgetItem("%s    %s    →  %s" % (ts, rec.get("q", ""), first))
            item.setData(Qt.UserRole, rec)
            item.setToolTip("\n".join(rec.get("r") or []))
            self.list.addItem(item)
        self.list.itemDoubleClicked.connect(self._copy_selected)
        layout.addWidget(self.list, 1)

        self.hint = QLabel("双击一条复制首选译文")
        self.hint.setStyleSheet(
            "color:%s;font-size:11px;" % theme_colors(self._dark)["subtext"])
        clear_btn = QPushButton("清空历史")
        clear_btn.clicked.connect(self._clear)
        copy_btn = QPushButton("复制所选")
        copy_btn.clicked.connect(self._copy_selected)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.hint, 1)
        row.addWidget(clear_btn)
        row.addWidget(copy_btn)
        row.addWidget(close_btn)
        layout.addLayout(row)

    def _selected_record(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _copy_selected(self, *_):
        rec = self._selected_record()
        if not rec:
            return
        results = rec.get("r") or []
        if results:
            QApplication.clipboard().setText(results[0])
            self.accept()

    def _clear(self):
        if QMessageBox.question(
            self, "清空历史", "确定清空全部翻译历史？",
            MB_YES | MB_NO, MB_NO,
        ) != MB_YES:
            return
        try:
            HISTORY_PATH.unlink()
        except FileNotFoundError:
            pass
        self.list.clear()


# ---------------------------------------------------------------- 主窗口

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


def _event_global_pos(event):
    """鼠标事件的全局坐标：Qt6 用 globalPosition()，Qt5 用 globalPos()。"""
    try:
        return event.globalPosition().toPoint()
    except AttributeError:
        return event.globalPos()


class MainWindow(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = dict(cfg)
        self.mode = "history"
        self.candidates = []
        self.result_query = None
        self._req = 0
        self._detail_req = 0
        self._workers = []
        self._detail_workers = []
        self._quitting = False
        self._modal_open = False
        self._history_nav = False
        self._filling = False
        self._active_domain = "general"
        self._shown_at = 0.0
        self._drag_pos = None
        self._active_hotkey = self.cfg.get("hotkey", "Alt+Q")
        self._hotkey_ok = False
        self._hotkey_retry = 0
        self._active_selection_hotkey = self.cfg.get("hotkey_selection", "Alt+W")
        self._selection_hotkey_ok = False
        self._history = load_history()
        self._cache = load_detail_cache()
        self._dark = resolve_dark(self.cfg)
        self._detail_data = None
        self._detail_word = ""
        self._detail_pending = ""

        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(WINDOW_W)

        self._build_ui()
        self._build_tray()
        self._install_hotkey()
        self._update_hint()
        self.adjust_height()

    # ---------- UI

    def _build_ui(self):

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(0)

        self.panel = QFrame()
        self.panel.setObjectName("panel")
        outer.addWidget(self.panel)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 55))
        self.panel.setGraphicsEffect(shadow)

        inner = QVBoxLayout(self.panel)
        inner.setContentsMargins(16, 12, 16, 10)
        inner.setSpacing(6)

        self.input = SmartLineEdit()
        self.input.setPlaceholderText("输入中文或英文，回车翻译")
        self.input.setFixedHeight(36)
        self.input.setClearButtonEnabled(True)
        self.input.textChanged.connect(self.on_text_changed)
        self.input.textEdited.connect(self.on_text_edited)
        self.input.returnPressed.connect(self.on_enter)
        self.input.installEventFilter(self)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(2)
        input_row.addWidget(self.input, 1)
        self.model_btn = QToolButton()
        self.model_btn.setObjectName("modelBtn")
        self.model_btn.setCursor(Qt.PointingHandCursor)
        self.model_btn.setFocusPolicy(Qt.NoFocus)
        self.model_btn.setFixedHeight(24)
        self.model_btn.setFixedWidth(138)
        self.model_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.model_btn.setArrowType(Qt.NoArrow)
        self.model_btn.setToolTip("切换模型")
        self.model_btn.clicked.connect(self._toggle_model_popup)
        input_row.addWidget(self.model_btn, 0, Qt.AlignVCenter)
        inner.addLayout(input_row)
        self._model_popup = None
        self._update_model_button()

        self.history_header = QWidget()
        self.history_header.setFixedHeight(22)
        header_row = QHBoxLayout(self.history_header)
        header_row.setContentsMargins(2, 0, 2, 0)
        header_row.setSpacing(6)
        title = QLabel("搜索历史")
        title.setObjectName("historyTitle")
        clear_btn = QToolButton()
        clear_btn.setObjectName("clearBtn")
        clear_btn.setText("清空")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFocusPolicy(Qt.NoFocus)
        clear_btn.setFixedHeight(20)
        clear_btn.setToolTip("清空全部搜索历史")
        clear_btn.clicked.connect(self.on_clear_history)
        header_row.addWidget(title)
        header_row.addStretch(1)
        header_row.addWidget(clear_btn)
        self.history_header.hide()
        inner.addWidget(self.history_header)

        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setWordWrap(False)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list.setSpacing(0)
        self.list.itemClicked.connect(self.on_item_clicked)
        self.list.itemDoubleClicked.connect(self.on_item_double_clicked)
        self.list.currentRowChanged.connect(self._on_row_changed)
        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.timeout.connect(self._sync_detail_to_selection)
        self.list.hide()
        inner.addWidget(self.list)

        self.detail = QTextBrowser()
        self.detail.setFixedHeight(200)
        self.detail.setOpenExternalLinks(False)
        self.detail.setOpenLinks(False)
        self.detail.anchorClicked.connect(self.on_detail_link)
        self.detail.hide()
        inner.addWidget(self.detail)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 0, 0)
        footer.setSpacing(6)
        self.hint = QLabel("")
        self.hint.setObjectName("hint")
        self.detail_btn = QPushButton("详情")
        self.detail_btn.setObjectName("detailBtn")
        self.detail_btn.setCursor(Qt.PointingHandCursor)
        self.detail_btn.setFixedHeight(24)
        self.detail_btn.clicked.connect(self.on_detail)
        self.detail_btn.hide()
        footer.addWidget(self.hint, 1)
        footer.addWidget(self.detail_btn, 0)
        inner.addLayout(footer)
        self.apply_theme()

    def apply_theme(self):
        """按 config.appearance 重新套色；跟随系统时由 WM_SETTINGCHANGE 触发。"""
        self._dark = resolve_dark(self.cfg)
        t = theme_colors(self._dark)
        self.setStyleSheet(main_qss(t))
        self.detail.setStyleSheet(detail_qss(t))
        if self._detail_data:
            self.detail.setHtml(build_detail_html(
                self._detail_data, self._detail_word or self.result_query or "",
                self._dark))
        app = QApplication.instance()
        if app is not None:
            app.setPalette(app_palette(t))
        try:
            self.panel.graphicsEffect().setColor(QColor(0, 0, 0, t["shadow"]))
        except Exception:
            pass
        icon = self._make_icon(self._dark)
        self.setWindowIcon(icon)
        if hasattr(self, "tray"):
            self.tray.setIcon(icon)
        if getattr(self, "_model_popup", None) is not None:
            self._model_popup.setStyleSheet(popup_qss(t))
        self._update_hint()

    def _model_entries(self):
        """当前可切换的模型配置；旧配置缺 models 时就地迁移一次。"""
        entries, _err = normalize_models(self.cfg.get("models"))
        if not entries:
            entries = migrate_models(self.cfg)
            self.cfg["models"] = entries
        return entries

    def _model_options(self):
        options = []
        seen = set()
        for entry in self._model_entries():
            model = entry["model"]
            if model in seen:
                continue
            seen.add(model)
            label = entry["name"]
            if label != model:
                label = "%s · %s" % (label, model)
            options.append((model, label))
        return options

    def _model_entry(self, model):
        model = (model or "").strip()
        for entry in self._model_entries():
            if entry["model"] == model:
                return entry
        return None

    def _update_model_button(self):
        current = (self.cfg.get("model") or "").strip()
        default = (self.cfg.get("default_model") or "").strip()
        self.model_btn.setText((current or "未设置模型") + " ▾")
        self.model_btn.setToolTip(
            "当前模型：%s\n默认模型：%s\n点击切换或设默认"
            % (current or "未设置", default or "未设置")
        )

    def _toggle_model_popup(self):
        if self._model_popup is not None and self._model_popup.isVisible():
            self._model_popup.hide()
            return
        if self._model_popup is None:
            self._model_popup = ModelPopup(self)
        self._model_popup.refresh()
        self._model_popup.popup_under(self.model_btn)

    def _switch_model(self, model, note=None, from_popup=False):
        model = (model or "").strip()
        if not model or model == (self.cfg.get("model") or "").strip():
            if not (self._model_popup is not None and self._model_popup.isVisible()):
                self.input.setFocus()
            return
        entry = self._model_entry(model)
        if entry:
            if entry.get("base_url"):
                self.cfg["base_url"] = entry["base_url"]
            if entry.get("provider"):
                provider = entry["provider"]
                self.cfg["provider"] = (
                    provider if provider in PROVIDER_PRESETS else "custom")
            if isinstance(entry.get("params"), dict) and entry["params"]:
                self.cfg["params"] = dict(entry["params"])
        self.cfg["model"] = model
        try:
            save_config(self.cfg)
        except Exception as e:
            log("保存模型失败：%s" % e)
            self._toast("模型已切换，但保存失败", "#C0392B")
        else:
            self._toast(note or ("已切换模型：%s" % model), "#2F6BFF")
        self._update_model_button()
        if self._model_popup is not None and self._model_popup.isVisible():
            # 弹层不关，右侧「设为默认」随当前模型刷新
            self._model_popup.refresh()
            return
        self._shown_at = time.monotonic()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _set_default_model(self):
        current = (self.cfg.get("model") or "").strip()
        if not current:
            return
        old = self.cfg.get("default_model")
        if (old or "").strip() == current:
            self._toast("当前模型已是默认", "#8A8F99")
            return
        self.cfg["default_model"] = current
        try:
            save_config(self.cfg)
        except Exception as e:
            self.cfg["default_model"] = old or ""
            log("保存默认模型失败：%s" % e)
            self._toast("设置默认模型失败", "#C0392B")
            return
        self._toast("已设为默认模型：%s" % current, "#2F6BFF")
        self._update_model_button()
        if self._model_popup is not None:
            self._model_popup.hide()
        self._shown_at = time.monotonic()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _make_icon(self, dark=None):
        if dark is None:
            dark = getattr(self, "_dark", False)
        icon_path = BASE_DIR / "assets" / "icon.ico"
        if icon_path.exists():
            return QIcon(str(icon_path))
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(ANTIALIASING)
        p.setBrush(QColor("#30353E" if dark else "#2F6BFF"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(2, 2, 60, 60, 14, 14)
        p.setPen(QColor("#E8EAED" if dark else "#FFFFFF"))
        p.setFont(QFont("Microsoft YaHei UI", 26, FONT_WEIGHT_BOLD))
        p.drawText(pm.rect(), Qt.AlignCenter, "译")
        p.end()
        return QIcon(pm)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self._make_icon(), self)
        menu = QMenu()
        act_open = QAction("打开 / 关闭（%s）" % self._active_hotkey, self)
        act_open.triggered.connect(self.toggle_window)
        self.act_open = act_open
        menu.addAction(act_open)
        menu.addSeparator()
        act_history = QAction("历史记录…", self)
        act_history.triggered.connect(self.open_history)
        menu.addAction(act_history)
        act_settings = QAction("设置…", self)
        act_settings.triggered.connect(self.open_settings)
        menu.addAction(act_settings)
        self.act_autostart = QAction("开机自启动", self)
        self.act_autostart.setCheckable(True)
        self.act_autostart.setChecked(autostart_enabled())
        self.act_autostart.toggled.connect(self._toggle_autostart)
        menu.addAction(self.act_autostart)
        menu.addSeparator()
        act_quit = QAction("退出", self)
        act_quit.triggered.connect(self.on_quit)
        menu.addAction(act_quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("%s · %s 呼出" % (APP_NAME, self._active_hotkey))
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (TRAY_DOUBLE_CLICK, TRAY_TRIGGER):
            self.summon()

    def _toggle_autostart(self, checked):
        try:
            set_autostart(bool(checked))
        except Exception as e:
            QMessageBox.warning(None, "开机自启动", "设置失败：%s" % e)
            self.act_autostart.blockSignals(True)
            self.act_autostart.setChecked(not checked)
            self.act_autostart.blockSignals(False)

    # ---------- 热键

    def _install_hotkey(self):
        combos = [self.cfg.get("hotkey", "Alt+Q"), "Alt+Q", "Ctrl+Alt+Q", "Ctrl+Shift+Q"]
        seen = set()
        for combo in combos:
            if combo in seen:
                continue
            seen.add(combo)
            try:
                if register_hotkey(combo):
                    self._active_hotkey = combo
                    self._hotkey_ok = True
                    break
            except Exception as e:
                log("热键注册异常 %s：%s" % (combo, e))
        if not self._hotkey_ok:
            log("热键全部注册失败")
        else:
            log("热键已注册：%s" % self._active_hotkey)
            if self._active_hotkey != self.cfg.get("hotkey", "Alt+Q"):
                # 开机时旧实例可能还没释放热键，先回退，稍后自动抢回来
                log("热键 %s 被占用，临时改用 %s"
                    % (self.cfg.get("hotkey", "Alt+Q"), self._active_hotkey))
                self._hotkey_retry = 0
                QTimer.singleShot(3000, self._retry_hotkey)
        self._register_selection_hotkey()
        if not hasattr(self, "_filter"):
            self._filter = HotkeyFilter(self.toggle_window,
                                        self.selection_translate,
                                        self.apply_theme)
            QApplication.instance().installNativeEventFilter(self._filter)
        self._update_tray_tooltip()

    def _register_selection_hotkey(self):
        self._active_selection_hotkey = self.cfg.get("hotkey_selection", "Alt+W")
        self._selection_hotkey_ok = False
        if self._active_selection_hotkey == self._active_hotkey:
            log("选中即译热键与呼出热键相同，跳过注册")
            return
        try:
            if register_hotkey(self._active_selection_hotkey, SELECTION_HOTKEY_ID):
                self._selection_hotkey_ok = True
        except Exception as e:
            log("选中即译热键注册异常 %s：%s"
                % (self._active_selection_hotkey, e))
        if not self._selection_hotkey_ok:
            log("选中即译热键注册失败：%s" % self._active_selection_hotkey)

    def _retry_hotkey(self):
        """回退到备用热键后，重试用户配置的热键（旧实例退出需要时间）。"""
        preferred = self.cfg.get("hotkey", "Alt+Q")
        if self._active_hotkey == preferred or not self._hotkey_ok:
            return
        fallback = self._active_hotkey
        try:
            if register_hotkey(preferred):
                self._active_hotkey = preferred
                self._update_tray_tooltip()
                log("热键 %s 已恢复" % preferred)
                return
        except Exception as e:
            log("热键重试异常 %s：%s" % (preferred, e))
        register_hotkey(fallback)
        self._hotkey_retry = getattr(self, "_hotkey_retry", 0) + 1
        if self._hotkey_retry < 3:
            QTimer.singleShot(5000, self._retry_hotkey)

    def _update_tray_tooltip(self):
        if hasattr(self, "tray"):
            suffix = self._active_hotkey if self._hotkey_ok else "热键不可用"
            tip = "%s · %s 呼出" % (APP_NAME, suffix)
            if self._selection_hotkey_ok:
                tip += " · %s 选中即译" % self._active_selection_hotkey
            self.tray.setToolTip(tip)
        if hasattr(self, "act_open"):
            label = self._active_hotkey if self._hotkey_ok else "热键不可用"
            self.act_open.setText("打开 / 关闭（%s）" % label)

    def _modal_active(self):
        return bool(self._modal_open or QApplication.activeModalWidget())

    def toggle_window(self):
        if self._modal_active():
            return
        if self.isVisible():
            self.hide()
        else:
            self.summon()

    def summon(self):
        if self._modal_active():
            return
        self.mode = "history"
        self.candidates = []
        self.result_query = None
        self._history_nav = False
        self._req += 1
        self._detail_req += 1
        self._hide_detail()
        self.detail_btn.hide()
        self._filling = True
        self.input.clear()
        self._filling = False
        self.refresh_history("")
        self._update_hint()
        self.adjust_height()
        self.move_to_cursor()
        self.show()
        self._shown_at = time.monotonic()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        QTimer.singleShot(20, self._force_foreground)

    def selection_translate(self):
        """Alt+W：抓当前选中文本 → 弹窗自动翻译；取不到就退回空输入框。"""
        if self._modal_active():
            return
        raw_text, snapshot = "", None
        try:
            raw_text, snapshot = capture_selection()
        except Exception as e:
            log("抓取选中文本失败：%s" % e)
        text = (raw_text or "").strip()
        self.summon()
        if not text:
            if raw_text and snapshot is not None:
                self._restore_selection_clipboard(snapshot, raw_text)
            return
        self._filling = True
        self.input.setText(text)
        self._filling = False
        self.input.setCursorPosition(len(text))
        self.translate(text)
        if snapshot is not None:
            QTimer.singleShot(
                500,
                lambda: self._restore_selection_clipboard(snapshot, raw_text))

    def _restore_selection_clipboard(self, snapshot, captured):
        try:
            # 500 ms 内用户若已复制新内容，就不要用旧快照盖掉
            if QApplication.clipboard().text() == captured:
                restore_clipboard(snapshot)
        except Exception as e:
            log("还原剪贴板失败：%s" % e)

    def _force_foreground(self, tries=3):
        hwnd = wt.HWND(int(self.winId()))
        try:
            u32 = ctypes.windll.user32
            k32 = ctypes.windll.kernel32
            u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
            u32.GetForegroundWindow.restype = wt.HWND
            u32.SetForegroundWindow.argtypes = [wt.HWND]
            u32.SetForegroundWindow.restype = ctypes.c_bool
            u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
            u32.GetWindowThreadProcessId.restype = wt.DWORD
            k32.GetCurrentThreadId.restype = wt.DWORD
            u32.ShowWindow(hwnd, 5)
            fg = u32.GetForegroundWindow()
            tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            cur = k32.GetCurrentThreadId()
            if tid and tid != cur:
                u32.AttachThreadInput(cur, tid, True)
                u32.SetForegroundWindow(hwnd)
                u32.AttachThreadInput(cur, tid, False)
            else:
                u32.SetForegroundWindow(hwnd)
        except Exception as e:
            log("前置窗口失败：%s" % e)
        if not self.isActiveWindow():
            # 前台锁定时 SetForegroundWindow 会被系统忽略，用 SwitchToThisWindow 兜底
            try:
                u32 = ctypes.windll.user32
                u32.SwitchToThisWindow.argtypes = [wt.HWND, wt.BOOL]
                u32.SwitchToThisWindow(hwnd, True)
            except Exception as e:
                log("SwitchToThisWindow 失败：%s" % e)
        if tries > 1 and not self.isActiveWindow():
            QTimer.singleShot(120, lambda: self._force_foreground(tries - 1))

    # ---------- 尺寸与位置

    def adjust_height(self):
        list_h = 0
        if not self.list.isHidden() and self.list.count():
            rows = max(1, min(self.list.count(), 6))
            list_h = rows * 30 + 6
        detail_h = 206 if self.detail.isVisible() else 0
        height = 30 + 12 + 36 + 6
        if not self.history_header.isHidden():
            height += 22 + 6
        if list_h:
            height += list_h + 6
        if detail_h:
            height += detail_h + 6
        height += 24 + 10
        self.list.setFixedHeight(list_h) if list_h else self.list.setFixedHeight(0)
        self.setFixedHeight(height)

    def move_to_cursor(self):
        pos = QCursor.pos()
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = pos.x() - w // 2
        y = pos.y() + 18
        if y + h > geo.bottom() - 8:
            y = pos.y() - h - 18
        x = max(geo.left() + 8, min(x, geo.right() - w - 8))
        y = max(geo.top() + 8, min(y, geo.bottom() - h - 8))
        self.move(x, y)

    def _clamp_to_screen(self):
        """展开详情后窗口变高，靠近屏幕底部时上移，避免内容超出可用区域。"""
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = max(geo.left() + 8, min(self.x(), geo.right() - w - 8))
        y = max(geo.top() + 8, min(self.y(), geo.bottom() - h - 8))
        if x != self.x() or y != self.y():
            self.move(x, y)

    # 空白处按住即可拖动窗口；输入框、按钮、列表等子控件会自己消费鼠标事件，
    # 不会走到这里，所以不会影响选择文字和点击。
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = _event_global_pos(event) - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(_event_global_pos(event) - self._drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_pos is not None:
            self._drag_pos = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ---------- 输入与列表

    def on_text_changed(self, text):
        self._active_domain = parse_domain_prefix(text)[0]
        if self._filling:
            return
        if not text and self.mode in ("result", "error", "loading", "empty"):
            self._req += 1
            self._detail_req += 1
            self.mode = "history"
            self.candidates = []
            self.result_query = None
            self._hide_detail()
            self.detail_btn.hide()
            self._update_hint()
        if self.mode == "history":
            self.refresh_history(parse_domain_prefix(text)[1])

    def on_text_edited(self, text):
        self._history_nav = False
        self._active_domain = parse_domain_prefix(text)[0]
        if self.mode != "history" and text == (self.result_query or ""):
            return
        if self.mode != "history":
            self._req += 1
            self._detail_req += 1
            self.mode = "history"
            self.candidates = []
            self.result_query = None
            self._hide_detail()
            self.detail_btn.hide()
            self.refresh_history(parse_domain_prefix(text)[1])
            self._update_hint()

    def _set_history_header(self, on):
        self.history_header.setVisible(bool(on))

    def show_history_dropdown(self):
        """空输入时按 ↑/↓：取消结果态并强制展示历史栏。"""
        if self.mode != "history":
            self._req += 1
            self._detail_req += 1
            self.mode = "history"
            self.candidates = []
            self.result_query = None
            self._hide_detail()
            self.detail_btn.hide()
        self.refresh_history(self.input.text(), show_empty=True)

    def on_clear_history(self):
        if not self._history:
            return
        self._history = []
        clear_history()
        self.refresh_history("")
        self._toast("搜索历史已清空", "#1E8E3E")

    def refresh_history(self, text, show_empty=False):
        if self.mode != "history":
            return
        text = (text or "").strip()
        self.list.clear()
        items = [h for h in reversed(self._history) if not text or text in str(h.get("q", ""))]
        items = items[:8]
        for rec in items:
            first = (rec.get("r") or [""])[0]
            label = "%s    →  %s" % (rec.get("q", ""), first) if first else str(rec.get("q", ""))
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, rec.get("q"))
            item.setToolTip(label)
            item.setSizeHint(QSize(0, 30))
            self.list.addItem(item)
        self._set_history_header(bool(items))
        if items:
            self.list.show()
            self.list.setCurrentRow(-1)
        elif show_empty:
            self._show_placeholder("没有匹配的历史" if text else "暂无搜索历史", "#8A8F99")
        else:
            self.list.hide()
        self.adjust_height()
        self._update_hint()

    def _show_placeholder(self, text, color):
        self.list.clear()
        item = QListWidgetItem(text)
        item.setFlags(Qt.NoItemFlags)
        item.setForeground(QColor(color))
        item.setSizeHint(QSize(0, 30))
        self.list.addItem(item)
        self.list.show()
        self.adjust_height()

    # ---------- 翻译

    def translate(self, text, force=False):
        domain, text, has_prefix = parse_domain_prefix(text or "")
        text = text.strip()
        self._active_domain = domain
        if not text:
            if has_prefix:
                self._req += 1
                self._detail_req += 1
                self.mode = "empty"
                self.result_query = ""
                self.candidates = []
                self._history_nav = False
                self._set_history_header(False)
                self._hide_detail()
                self.detail_btn.hide()
                self._show_placeholder("领域前缀后没有内容", "#8A8F99")
                self._update_hint()
            return
        if not is_translatable(text):
            # 纯数字/符号不发请求，只给空提示
            self._req += 1
            self._detail_req += 1
            self.mode = "empty"
            self.result_query = text
            self.candidates = []
            self._history_nav = False
            self._set_history_header(False)
            self._hide_detail()
            self.detail_btn.hide()
            self._show_placeholder("没有可翻译的字母或汉字", "#8A8F99")
            self._update_hint()
            return
        self._req += 1
        rid = self._req
        self._detail_req += 1
        self.mode = "loading"
        self.result_query = text
        self.candidates = []
        self._history_nav = False
        self._set_history_header(False)
        self._hide_detail()
        self.detail_btn.hide()
        self._show_placeholder("翻译中…", "#8A8F99")
        self._update_hint()

        worker = TranslateWorker(copy.deepcopy(self.cfg), text, force=force,
                                 domain=domain)
        self._workers.append(worker)
        worker.done.connect(lambda cands, rid=rid: self._on_translate_done(rid, cands))
        worker.fail.connect(lambda err, rid=rid: self._on_translate_fail(rid, err))
        worker.finished.connect(lambda worker=worker: self._cleanup_worker(worker))
        worker.start()

    def _on_translate_done(self, rid, cands):
        if rid != self._req:
            return
        self.mode = "result"
        self.candidates = list(cands)
        self._set_history_header(False)
        self.list.clear()
        for c in cands:
            item = QListWidgetItem(c)
            item.setData(Qt.UserRole, c)
            item.setToolTip(c)
            item.setSizeHint(QSize(0, 30))
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.list.show()
        query = self.result_query or ""
        self.detail_btn.setVisible(len(query) <= 30)
        self.detail_btn.setEnabled(True)
        self.detail_btn.setText("详情")
        self.adjust_height()
        self._update_hint()
        append_history(query, cands)
        self._history = [rec for rec in self._history if rec.get("q") != query]
        self._history.append({"q": query, "r": list(cands)[:5]})
        self._history = self._history[-500:]

    def _on_translate_fail(self, rid, err):
        if rid != self._req:
            return
        self.mode = "error"
        self._set_history_header(False)
        self._show_placeholder("翻译失败：%s" % err, "#C0392B")
        self.detail_btn.hide()
        self._update_hint()

    def _cleanup_worker(self, worker):
        try:
            worker.wait(200)
        except Exception:
            pass
        if worker in self._workers:
            self._workers.remove(worker)
        worker.deleteLater()

    # ---------- 详情

    def detail_word(self):
        """详情当前指向的词：结果模式下取选中的候选，否则取查询词。"""
        if self.mode == "result" and self.list.count():
            item = self.list.currentItem()
            if item is not None:
                text = item.text().strip()
                if text:
                    return text
        return self.result_query or ""

    def on_detail(self):
        if self.mode != "result" or not self.result_query:
            return
        word = self.detail_word()
        if self.detail.isVisible() and self._detail_word == word:
            self._hide_detail()
            self.adjust_height()
            return
        self._request_detail(word)

    def _request_detail(self, word):
        self._detail_timer.stop()
        self._detail_pending = word
        key = "%s|%s" % (self.cfg.get("model", ""), word)
        cached = get_cached_detail(self._cache, key)
        if cached:
            self._render_detail(cached, word)
            return

        self._detail_req += 1
        rid = self._detail_req
        self.detail_btn.setEnabled(False)
        self.detail_btn.setText("加载中")
        worker = DetailWorker(copy.deepcopy(self.cfg), word)
        self._detail_workers.append(worker)
        worker.done.connect(
            lambda data, model, rid=rid, w=word: self._on_detail_done(rid, data, model, w))
        worker.fail.connect(lambda err, rid=rid, w=word: self._on_detail_fail(rid, err, w))
        worker.finished.connect(lambda worker=worker: self._cleanup_detail_worker(worker))
        worker.start()

    def _on_row_changed(self, _row):
        if self.mode != "result" or not self.detail.isVisible():
            return
        if self.detail_word() != self._detail_word:
            self._detail_timer.start(220)

    def _sync_detail_to_selection(self):
        if self.mode != "result" or not self.detail.isVisible():
            return
        word = self.detail_word()
        if word and word != self._detail_word and word != self._detail_pending:
            self._request_detail(word)

    def _on_detail_done(self, rid, data, model, word):
        if rid != self._detail_req or word != self.detail_word():
            return
        if word == self._detail_pending:
            self._detail_pending = ""
        key = "%s|%s" % (model, word)
        self._cache[key] = {"ts": time.time(), "data": data}
        save_detail_cache(self._cache)
        self._render_detail(data, word)

    def _on_detail_fail(self, rid, err, word=None):
        if rid != self._detail_req:
            return
        if word is not None and word != self.detail_word():
            return
        if word == self._detail_pending:
            self._detail_pending = ""
        self.detail_btn.setEnabled(True)
        self.detail_btn.setText("详情")
        self._toast("详情失败：%s" % err[:80], "#C0392B")

    def _cleanup_detail_worker(self, worker):
        try:
            worker.wait(200)
        except Exception:
            pass
        if worker in self._detail_workers:
            self._detail_workers.remove(worker)
        worker.deleteLater()

    def on_detail_link(self, url):
        raw = url.toString()
        if raw.startswith("say:"):
            speak_word(urllib.parse.unquote(raw[4:]))

    def _render_detail(self, data, word=""):
        self._detail_data = data
        self._detail_word = word or self.result_query or ""
        self.detail.setHtml(build_detail_html(
            data, self._detail_word, self._dark))
        self.detail.show()
        self.detail_btn.setEnabled(True)
        self.detail_btn.setText("收起")
        self.adjust_height()
        self._clamp_to_screen()

    def _hide_detail(self):
        self.detail.hide()
        self.detail.clear()
        self.detail_btn.setText("详情")
        self._detail_word = ""
        self._detail_pending = ""

    # ---------- 交互

    def on_enter(self):
        if getattr(self.input, "composing", False):
            return
        raw = self.input.text()
        text = raw.strip()
        _domain, query, _has_prefix = parse_domain_prefix(raw)
        mods = QApplication.keyboardModifiers()

        if not text:
            if self.mode == "history" and self.list.isVisible() and self.list.currentRow() >= 0:
                q = self.list.currentItem().data(Qt.UserRole)
                if q:
                    self._fill_and_translate(q)
            return

        if mods & Qt.ControlModifier:
            self.translate(raw, force=True)
            return

        if self.mode == "result" and self.result_query == query and self.candidates:
            if mods & Qt.AltModifier:
                self.copy_text("\n".join(self.candidates), hide=not bool(mods & Qt.ShiftModifier))
                return
            row = max(0, self.list.currentRow())
            row = min(row, len(self.candidates) - 1)
            self.copy_text(self.candidates[row], hide=not bool(mods & Qt.ShiftModifier))
            return

        if self.mode == "error" and self.result_query == query:
            self.translate(raw)
            return

        if self.mode == "history" and self._history_nav and self.list.currentRow() >= 0:
            q = self.list.currentItem().data(Qt.UserRole)
            if q:
                self._fill_and_translate(q)
                return

        self.translate(text)

    def _fill_and_translate(self, q):
        self._filling = True
        self.input.setText(q)
        self._filling = False
        self.input.setCursorPosition(len(q))
        self.translate(q)

    def move_sel(self, delta):
        if self.mode not in ("history", "result"):
            return
        if not self.list.isVisible() or self.list.count() == 0:
            return
        row = self.list.currentRow()
        if row < 0:
            row = 0 if delta > 0 else self.list.count() - 1
        else:
            row = max(0, min(self.list.count() - 1, row + delta))
        self.list.setCurrentRow(row)
        if self.mode == "history":
            self._history_nav = True

    def copy_text(self, text, hide=True):
        QApplication.clipboard().setText(text)
        if hide:
            self.hide()
        else:
            self._toast("已复制", "#1E8E3E")

    def on_item_clicked(self, item):
        if self.mode == "history":
            q = item.data(Qt.UserRole)
            if q:
                self._fill_and_translate(q)

    def on_item_double_clicked(self, item):
        if self.mode != "result":
            return
        idx = self.list.row(item)
        if 0 <= idx < len(self.candidates):
            self.copy_text(self.candidates[idx], hide=True)

    def _toast(self, msg, color):
        self.hint.setText(msg)
        self.hint.setStyleSheet(
            "color:%s;font-size:11px;" % toast_color(self._dark, color))
        QTimer.singleShot(2200, self._restore_hint)

    def _restore_hint(self):
        self.hint.setStyleSheet("")
        self._update_hint()

    def _update_hint(self):
        self.hint.setStyleSheet("")
        if self.mode == "loading":
            text = "翻译中…"
        elif self.mode == "result":
            text = "Enter 复制 · 点击选行 · 双击复制 · 详情 · Esc 关闭"
        elif self.mode == "error":
            text = "Enter 重试 · Esc 关闭"
        else:
            text = "↑↓ 选历史 · Enter 翻译 · Esc 关闭" if self.list.isVisible() else "输入中文或英文，Enter 翻译 · Esc 关闭"
        label = DOMAINS.get(self._active_domain, "")
        if self._active_domain != "general" and label:
            text = "%s · %s" % (label, text)
        self.hint.setText(text)

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == EVENT_KEY_PRESS:
            key = event.key()
            if key == Qt.Key_Escape:
                if self.detail.isVisible():
                    self._hide_detail()
                    self.adjust_height()
                    return True
                self.hide()
                return True
            if getattr(self.input, "composing", False):
                return False
            if key == Qt.Key_Down:
                if not self.input.text().strip() and (self.mode != "history" or self.list.isHidden()):
                    self.show_history_dropdown()
                self.move_sel(1)
                return True
            if key == Qt.Key_Up:
                if not self.input.text().strip() and (self.mode != "history" or self.list.isHidden()):
                    self.show_history_dropdown()
                self.move_sel(-1)
                return True
            if (
                self.mode == "result"
                and Qt.Key_1 <= key <= Qt.Key_9
                and not self.input.hasSelectedText()
                and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier))
            ):
                idx = key - Qt.Key_1
                if idx < len(self.candidates):
                    self.copy_text(self.candidates[idx], hide=True)
                    return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self.detail.isVisible():
                self._hide_detail()
                self.adjust_height()
                return
            self.hide()
            return
        super().keyPressEvent(event)

    def event(self, event):
        if event.type() == EVENT_WINDOW_DEACTIVATE:
            QTimer.singleShot(150, self._maybe_hide)
        return super().event(event)

    def _maybe_hide(self):
        if not self.isVisible() or self._modal_open:
            return
        if time.monotonic() - self._shown_at < 0.45:
            QTimer.singleShot(250, self._maybe_hide)
            return
        if self.isActiveWindow():
            return
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return
        self.hide()

    def closeEvent(self, event):
        self.hide()
        event.ignore()

    def hideEvent(self, event):
        if getattr(self, "_model_popup", None) is not None:
            self._model_popup.hide()
        super().hideEvent(event)

    # ---------- 设置 / 历史

    @staticmethod
    def _present_dialog(dialog):
        """显示对话框并强制置前。

        start.vbs 若用 SW_HIDE 启动，Windows 会把进程的第一个窗口按隐藏处理；
        首次运行的设置窗正好是第一个窗口，会出现「进程在、窗口不可见、热键被模态吞掉」。
        """
        dialog.show()
        try:
            screen = QApplication.primaryScreen().availableGeometry()
            dialog.move(screen.center() - dialog.rect().center())
            u32 = ctypes.windll.user32
            u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
            u32.ShowWindow(int(dialog.winId()), 5)  # SW_SHOWNORMAL
        except Exception:
            pass
        dialog.raise_()
        dialog.activateWindow()

    def open_settings(self):
        was_visible = self.isVisible()
        if was_visible:
            self.hide()
        self._modal_open = True
        try:
            dialog = SettingsDialog(self.cfg, None, self._dark)
            self._present_dialog(dialog)
            if dialog.exec() == DIALOG_ACCEPTED:
                cfg = dialog.build_config()
                try:
                    save_config(cfg)
                except Exception as e:
                    QMessageBox.warning(
                        None, "保存失败",
                        "API Key 加密失败，配置未写入：\n%s" % e,
                    )
                    return
                self.apply_config(cfg)
                if hasattr(self, "tray"):
                    self.tray.showMessage(APP_NAME, "设置已保存", TRAY_INFORMATION, 1500)
        finally:
            self._modal_open = False
            if was_visible and not self.isVisible():
                self.summon()

    def open_history(self):
        if self.isVisible():
            self.hide()
        self._modal_open = True
        try:
            dialog = HistoryDialog(None, self._history, self._dark)
            self._present_dialog(dialog)
            dialog.exec()
            self._history = load_history()
        finally:
            self._modal_open = False

    def apply_config(self, cfg):
        self.cfg = dict(cfg)
        combo = self.cfg.get("hotkey", "Alt+Q")
        if combo != self._active_hotkey or not self._hotkey_ok:
            self._hotkey_ok = False
            self._install_hotkey()
            if not self._hotkey_ok:
                self._toast("热键注册失败：%s" % combo, "#C0392B")
        self._update_tray_tooltip()
        if self._model_popup is not None:
            self._model_popup.hide()
        self._update_model_button()
        self.apply_theme()

    def on_quit(self):
        # aboutToQuit 与托盘菜单都会触发，标志位保证只执行一次
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        unregister_hotkey()
        if hasattr(self, "tray"):
            self.tray.hide()
        workers = list(self._workers) + list(self._detail_workers)
        for worker in workers:
            try:
                worker.wait(250)
            except Exception:
                pass
        if any(worker.isRunning() for worker in workers):
            # urlopen 阻塞无法中断；Qt 销毁运行中的 QThread 会直接 abort
            log("退出时仍有请求在途，跳过 Qt 析构直接结束进程")
            os._exit(0)
        QApplication.quit()


# ---------------------------------------------------------------- 发音（SAPI）

_TTS_QUEUE = queue.Queue()
_TTS_THREAD = None
_TTS_LOCK = threading.Lock()


def _tts_worker():
    """独立线程播报：SAPI 创建与 Speak 都是同步阻塞，不能放 UI 线程。"""
    try:
        ctypes.windll.ole32.CoInitialize(None)
    except Exception:
        pass
    voice = None
    while True:
        text = _TTS_QUEUE.get()
        if text is None:
            return
        try:
            if voice is None:
                import comtypes.client
                voice = comtypes.client.CreateObject("SAPI.SpVoice")
            # Async=1：立即返回；Purge=2：打断上一条，连点不叠音
            voice.Speak(text, 1 | 2)
        except Exception as e:
            log("发音失败：%s" % e)


def speak_word(text):
    """把文本交给播报线程；空文本或缺少 comtypes 时返回 False。"""
    global _TTS_THREAD
    text = (text or "").strip()
    if not text:
        return False
    try:
        import comtypes  # noqa: F401
    except Exception as e:
        log("发音不可用：缺少 comtypes（%s）" % e)
        return False
    with _TTS_LOCK:
        if _TTS_THREAD is None or not _TTS_THREAD.is_alive():
            _TTS_THREAD = threading.Thread(
                target=_tts_worker, name="quicktranslate-tts", daemon=True)
            _TTS_THREAD.start()
        _TTS_QUEUE.put(text)
    return True


# ---------------------------------------------------------------- 详情 HTML

def build_detail_html(d, word="", dark=False):
    t = theme_colors(dark)

    def esc(s):
        return html.escape(str(s))

    rows = []
    if d.get("ipa"):
        say = ""
        if word:
            say = (' <a href="say:%s" title="朗读" '
                   'style="text-decoration:none;color:%s;font-size:12px">🔊 朗读</a>'
                   % (urllib.parse.quote(str(word), safe=""), t["link"]))
        rows.append('<p style="margin:2px 0"><span style="color:%s">音标&nbsp;&nbsp;</span>/%s/%s</p>'
                    % (t["subtext"], esc(str(d["ipa"]).strip("/")), say))
    if d.get("pos"):
        rows.append('<p style="margin:2px 0"><span style="color:%s">词性&nbsp;&nbsp;</span>%s</p>'
                    % (t["subtext"], esc("，".join(d["pos"]))))
    if d.get("senses"):
        rows.append('<p style="margin:8px 0 2px 0;color:%s">义项</p>' % t["subtext"])
        rows.append("<ul style='margin:2px 0 2px 18px'>" + "".join(
            "<li>%s</li>" % esc(x) for x in d["senses"]) + "</ul>")
    if d.get("collocations"):
        rows.append('<p style="margin:8px 0 2px 0;color:%s">搭配</p>' % t["subtext"])
        rows.append("<p style='margin:2px 0'>%s</p>" % esc("；".join(d["collocations"])))
    if d.get("examples"):
        rows.append('<p style="margin:8px 0 2px 0;color:%s">例句</p>' % t["subtext"])
        for ex in d["examples"]:
            rows.append(
                '<p style="margin:3px 0">%s<br><span style="color:%s">%s</span></p>'
                % (esc(ex.get("en", "")), t["subtext"], esc(ex.get("zh", "")))
            )
    if not rows:
        rows.append("<p>暂无详情</p>")
    return (
        "<div style='font-family:Microsoft YaHei UI,Segoe UI;font-size:13px;"
        "line-height:1.55;color:%s'>%s</div>" % (t["text"], "".join(rows))
    )


def _ensure_console():
    """打包成无控制台 exe 后，从终端跑 CLI 时把 stdout/stderr 接回父控制台。

    PyInstaller 的 windowed 模式不继承控制台，print 会写向 None；这里
    AttachConsole 到父进程，接不上就退回 devnull，保证 CLI 不崩。
    """
    if not getattr(sys, "frozen", False):
        return
    attached = False
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.AttachConsole.argtypes = [wt.DWORD]
        kernel32.AttachConsole.restype = ctypes.c_int
        attached = bool(kernel32.AttachConsole(0xFFFFFFFF))
        if attached:
            sys.stdout = open("CONOUT$", "w", encoding="utf-8",
                              buffering=1, errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8",
                              buffering=1, errors="replace")
    except Exception:
        pass
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            try:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            except Exception:
                pass


def cli_main(argv):
    _ensure_console()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    copy_flag = False
    force_flag = False
    words = []
    for arg in argv:
        if arg in ("--copy", "-c"):
            copy_flag = True
        elif arg in ("--force", "-f"):
            force_flag = True
        elif arg in ("-h", "--help"):
            print(USAGE)
            return 0
        elif arg == "--version":
            print(APP_VERSION)
            return 0
        else:
            words.append(arg)
    text = " ".join(words).strip()
    if not text:
        print(USAGE, file=sys.stderr)
        return 2
    if not is_translatable(text):
        print("输入中没有可翻译的字母或汉字", file=sys.stderr)
        return 0
    cfg = load_config()
    if cfg.get("_key_error"):
        print(cfg["_key_error"], file=sys.stderr)
    if not provider_chain(cfg):
        print("未配置可用的模型接口：填 API Key，或把 Base URL 指向本地服务。", file=sys.stderr)
        return 2
    try:
        cands = translate_text(cfg, text, force=force_flag)
    except Exception as e:
        print("翻译失败：%s" % e, file=sys.stderr)
        return 1
    out = "\n".join(cands)
    print(out)
    if copy_flag:
        try:
            copy_to_clipboard(out)
        except Exception as e:
            print("复制失败：%s" % e, file=sys.stderr)
    append_history(text, cands)
    return 0


# ---------------------------------------------------------------- GUI 入口

def gui_main():
    if not QT6:  # Qt 6 默认启用高 DPI，这两个属性已被移除
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))

    def _excepthook(exc_type, exc_value, exc_tb):
        log("".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook

    if connect_existing():
        return 0

    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    if not server.listen(SERVER_NAME):
        log("单实例服务监听失败：%s" % server.errorString())

    cfg = load_config()
    window = MainWindow(cfg)
    app.setWindowIcon(window._make_icon())
    if not server.isListening():
        window.tray.showMessage(APP_NAME, "单实例监听失败，热键可能被占用", TRAY_WARNING, 2500)

    if server.isListening():
        def _on_new_connection():
            while server.hasPendingConnections():
                conn = server.nextPendingConnection()
                try:
                    conn.waitForReadyRead(100)
                    conn.readAll()
                finally:
                    conn.disconnectFromServer()
            QTimer.singleShot(0, window.summon)

        server.newConnection.connect(_on_new_connection)

    app.aboutToQuit.connect(window.on_quit)

    if cfg.get("_key_error"):
        window.tray.showMessage(
            APP_NAME, cfg["_key_error"], TRAY_WARNING, 6000,
        )
    if not provider_chain(cfg):
        QTimer.singleShot(500, window.open_settings)

    return app.exec()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(cli_main(sys.argv[1:]))
    sys.exit(gui_main())
