# -*- coding: utf-8 -*-
"""Windows 平台能力：剪贴板、全局热键、自启动、发音。"""

import ctypes
import ctypes.wintypes as wt
import queue
import re
import sys
import threading
import time
from pathlib import Path

from zipread.qt_compat import (
    QAbstractNativeEventFilter, QApplication, QByteArray, QLocalSocket, QMimeData, QTimer,
)
from zipread.config_store import (
    APP_DIR, CHAT_HOTKEY_ID, FROZEN, HOTKEY_ID, SELECTION_HOTKEY_ID, SERVER_NAME,
    LEGACY_STARTUP_FILES, SHOT_HOTKEY_ID, STARTUP_DIR, STARTUP_FILE,
    log,
)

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
    def __init__(self, callback, selection_callback=None, theme_callback=None,
                 shot_callback=None, chat_callback=None):
        super().__init__()
        self.callback = callback
        self.selection_callback = selection_callback
        self.theme_callback = theme_callback
        self.shot_callback = shot_callback
        self.chat_callback = chat_callback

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
                    if hotkey_id == SHOT_HOTKEY_ID and self.shot_callback:
                        QTimer.singleShot(0, self.shot_callback)
                        return True, 0
                    if hotkey_id == CHAT_HOTKEY_ID and self.chat_callback:
                        QTimer.singleShot(0, self.chat_callback)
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


def migrate_legacy_startup():
    """把旧 PeekRead.vbs / QuickTranslate.vbs 迁成 ZipRead.vbs；新文件已存在时删旧文件。"""
    migrated = False
    for legacy in LEGACY_STARTUP_FILES:
        if not legacy.exists():
            continue
        try:
            if STARTUP_FILE.exists():
                legacy.unlink()
            else:
                STARTUP_FILE.parent.mkdir(parents=True, exist_ok=True)
                legacy.replace(STARTUP_FILE)
            migrated = True
        except OSError:
            continue
    return migrated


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
                target=_tts_worker, name="zipread-tts", daemon=True)
            _TTS_THREAD.start()
        _TTS_QUEUE.put(text)
    return True
