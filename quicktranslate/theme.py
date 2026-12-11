# -*- coding: utf-8 -*-
"""主题与外观：配色表、深浅色解析、QSS。"""

from quicktranslate.qt_compat import (
    PALETTE_ALTERNATE_BASE, PALETTE_BASE, PALETTE_BUTTON, PALETTE_BUTTON_TEXT,
    PALETTE_DISABLED, PALETTE_HIGHLIGHT, PALETTE_HIGHLIGHTED_TEXT, PALETTE_PLACEHOLDER,
    PALETTE_TEXT, PALETTE_TOOLTIP_BASE, PALETTE_TOOLTIP_TEXT, PALETTE_WINDOW,
    PALETTE_WINDOW_TEXT, QColor, QPalette,
)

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


def chat_qss(t):
    return """
        #chatPanel {
            background: %(window_bg)s; border: 1px solid %(border)s; border-radius: 14px;
        }
        #chatHeader {
            background: %(detail_bg)s;
            border-top-left-radius: 14px; border-top-right-radius: 14px;
            border-bottom: 1px solid %(border)s;
        }
        #chatTitle { color: %(text)s; font-size: 13px; font-weight: bold; }
        #chatModelTag {
            border: 1px solid %(field_border)s; border-radius: 6px;
            background: %(field_bg)s; color: %(subtext)s;
            font-size: 11px; padding: 2px 8px;
        }
        #chatModelTag:hover { border-color: %(accent)s; color: %(text)s; }
        QToolButton#chatIconBtn {
            border: none; background: transparent; color: %(subtext)s;
            font-size: 12px; padding: 3px 7px; border-radius: 6px;
        }
        QToolButton#chatIconBtn:hover { background: %(hover)s; color: %(text)s; }
        QToolButton#chatIconBtn:checked { background: %(selected)s; color: %(accent)s; }
        QToolButton#chatCloseBtn {
            border: none; background: transparent; color: %(subtext)s;
            font-size: 13px; padding: 2px 7px; border-radius: 6px;
        }
        QToolButton#chatCloseBtn:hover { background: %(selected)s; color: %(danger)s; }
        QTextBrowser#chatHistory {
            border: none; background: transparent; color: %(text)s;
            padding: 8px 10px;
            selection-background-color: %(selected)s;
        }
        #chatAttachBar {
            background: %(detail_bg)s; border: 1px solid %(border)s;
            border-radius: 8px;
        }
        #chatAttachChip {
            background: %(field_bg)s; border: 1px solid %(field_border)s;
            border-radius: 6px;
        }
        #chatAttachMeta { color: %(subtext)s; font-size: 11px; }
        QToolButton#chatAttachRemove {
            border: none; background: transparent; color: %(subtext)s;
            font-size: 12px; padding: 0 4px; border-radius: 4px;
        }
        QToolButton#chatAttachRemove:hover { background: %(hover)s; color: %(danger)s; }
        QPlainTextEdit#chatInput {
            border: 1px solid %(field_border)s; border-radius: 8px;
            background: %(field_bg)s; color: %(text)s;
            font-size: 13px; padding: 6px 8px;
            selection-background-color: %(selected)s;
        }
        QPlainTextEdit#chatInput:focus { border-color: %(accent)s; }
        QPushButton#chatActionBtn {
            border: 1px solid %(field_border)s; border-radius: 6px;
            background: %(button_bg)s; color: %(button_text)s;
            font-size: 12px; padding: 4px 10px;
        }
        QPushButton#chatActionBtn:hover { background: %(hover)s; }
        QPushButton#chatActionBtn:disabled { color: %(subtext)s; }
        QPushButton#chatSendBtn {
            border: 1px solid %(accent)s; border-radius: 6px;
            background: %(accent)s; color: #FFFFFF;
            font-size: 12px; padding: 4px 14px;
        }
        QPushButton#chatSendBtn:hover { background: %(accent_hover)s; border-color: %(accent_hover)s; }
        QPushButton#chatSendBtn:disabled {
            background: %(hover)s; border-color: %(field_border)s; color: %(subtext)s;
        }
        QPushButton#chatStopBtn {
            border: 1px solid %(danger)s; border-radius: 6px;
            background: transparent; color: %(danger)s;
            font-size: 12px; padding: 4px 12px;
        }
        QPushButton#chatStopBtn:hover { background: %(hover)s; }
        #chatHint { color: %(subtext)s; font-size: 11px; }
        QScrollBar:vertical { width: 6px; background: transparent; }
        QScrollBar::handle:vertical { background: %(scroll)s; border-radius: 3px; min-height: 20px; }
    """ % t
