#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QuickTranslate —— Windows 全局热键中文速查翻译工具。

用法：
    pythonw qt.py               # 托盘常驻（无控制台）
    python  qt.py 刚度           # 命令行直接翻译
    python  qt.py --copy 刚度    # 翻译并把结果写入剪贴板

配置与历史保存在 %APPDATA%\\QuickTranslate\\。
"""

import sys

from quicktranslate.qt_compat import (
    ANTIALIASING, DIALOG_ACCEPTED, ECHO_PASSWORD, EVENT_KEY_PRESS, EVENT_MOUSE_MOVE,
    EVENT_MOUSE_PRESS, EVENT_MOUSE_RELEASE, EVENT_WINDOW_DEACTIVATE,
    FONT_WEIGHT_BOLD, FRAME_NONE, MB_NO, MB_YES, PALETTE_ALTERNATE_BASE, PALETTE_BASE,
    PALETTE_BUTTON, PALETTE_BUTTON_TEXT, PALETTE_DISABLED, PALETTE_HIGHLIGHT,
    PALETTE_HIGHLIGHTED_TEXT, PALETTE_PLACEHOLDER, PALETTE_TEXT, PALETTE_TOOLTIP_BASE,
    PALETTE_TOOLTIP_TEXT, PALETTE_WINDOW, PALETTE_WINDOW_TEXT, POLICY_EXPANDING,
    POLICY_FIXED, QAbstractNativeEventFilter, QAction, QApplication, QByteArray, QCheckBox,
    QColor, QComboBox, QCursor, QDialog, QEvent, QFont, QFormLayout, QFrame,
    QGraphicsDropShadowEffect, QHBoxLayout, QIcon, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QLocalServer, QLocalSocket, QMenu, QMessageBox, QMimeData, QPainter,
    QPalette, QPixmap, QPlainTextEdit, QPoint, QPushButton, QScrollArea, QSize, QSizeGrip,
    QSizePolicy, QSpinBox, QSystemTrayIcon, QT6, QTextBrowser, QThread, QTimer, QToolButton,
    QVBoxLayout, QWidget, Qt, TRAY_DOUBLE_CLICK, TRAY_INFORMATION, TRAY_TRIGGER, TRAY_WARNING,
    _Qt, pyqtSignal,
)

if QT6:  # Qt5 分支没有兼容元类
    from quicktranslate.qt_compat import _QtMeta

from quicktranslate.config_store import (
    APP_DIR, APP_NAME, APP_VERSION, BASE_DIR, CACHE_MAX_ITEMS, CACHE_PATH, CACHE_TTL,
    CHAT_HISTORY_PATH, CHAT_HOTKEY_ID, CONFIG_PATH, CRYPTPROTECT_UI_FORBIDDEN, DATA_DIR,
    DEFAULT_CONFIG, FROZEN, HISTORY_PATH,
    HOTKEY_ID, LOG_PATH, MODEL_CHOICES, MODEL_PRESETS, PROVIDER_PRESETS,
    SELECTION_HOTKEY_ID, SERVER_NAME, SHOT_CACHE_PATH, SHOT_HOTKEY_ID, STARTUP_DIR, STARTUP_FILE,
    TRANSLATE_CACHE_PATH,
    WINDOW_W, _DATA_BLOB, _blob_from_bytes, _clean_model_entry, _data_override,
    _dpapi_protect, _dpapi_unprotect, _merge_config, _needs_key_migration, _public_config,
    append_chat_message, append_history, cache_get, clear_chat_history, clear_history,
    compact_chat_history, compact_history, decrypt_secret,
    encrypt_secret, get_cached_detail, is_encrypted_secret, load_cache, load_chat_history,
    load_config,
    load_detail_cache, load_history, log, migrate_models, normalize_models,
    parse_models_text, save_cache, save_config, save_detail_cache, translate_cache_key,
)

from quicktranslate.llm import (
    ChatCanceledError, DETAIL_SYSTEM, DETAIL_USER, DOMAINS, LLMError, SHOT_CACHE_LIMIT,
    SHOT_CACHE_TTL, TRANSLATE_DIRECTIONS, TRANSLATE_SYSTEM, UnalignedError, _DOMAIN_HINTS,
    _DOMAIN_PREFIX_RE, _TRANSLATE_TEMPLATES, _chat_one, _normalize_detail,
    build_chat_messages, build_translate_system, chat, chat_stream,
    detect_direction, fetch_detail, has_cjk, is_local_endpoint, is_translatable,
    new_opencode_session, parse_candidates, parse_domain_prefix, png_bytes_to_data_url,
    provider_chain, resolve_chat_provider, translate_lines, translate_text,
)

from quicktranslate.theme import (
    APPEARANCE_OPTIONS, THEMES, _TOAST_DARK, app_palette, chat_qss, detail_qss,
    detect_system_dark, history_qss, main_qss, popup_qss, resolve_dark, settings_qss,
    theme_colors, toast_color,
)

from quicktranslate.win_platform import (
    HotkeyFilter, KEYEVENTF_KEYUP, MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, VK_CONTROL,
    VK_MENU, _MSG, _TTS_LOCK, _TTS_QUEUE, _TTS_THREAD, _tts_worker, autostart_enabled,
    capture_selection, connect_existing, copy_to_clipboard, parse_hotkey, register_hotkey,
    restore_clipboard, send_copy_shortcut, set_autostart, snapshot_clipboard, speak_word,
    unregister_hotkey,
)

from quicktranslate.workers import ChatWorker, DetailWorker, ShotWorker, TestWorker, TranslateWorker

from quicktranslate.shot.shot_types import (
    NoTextError, OcrError, OcrLine, OcrUnavailableError, RegionTooLargeError,
    ShotCanceledError, ShotError, ShotResult,
)

from quicktranslate.ui.shot_overlay import ScreenshotOverlay

from quicktranslate.ui.shot_window import ShotCard

from quicktranslate.ui.ui_utils import _event_global_pos, build_detail_html, fit_dialog_size

from quicktranslate.ui.widgets import ModelPopup, SmartLineEdit

from quicktranslate.ui.dialogs import HistoryDialog, SettingsDialog, _BG_WORKERS

from quicktranslate.ui.chat_window import (
    AttachmentStrip, ChatInputEdit, ChatWindow, markdown_to_html, prepare_image_data_url,
    render_chat_html,
)

from quicktranslate.ui.main_window import MainWindow

from quicktranslate.app import USAGE, _ensure_console, cli_main, gui_main

if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(cli_main(sys.argv[1:]))
    sys.exit(gui_main())
