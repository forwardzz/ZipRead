# -*- coding: utf-8 -*-
"""应用入口：命令行与 GUI 启动。"""

import ctypes
import ctypes.wintypes as wt
import os
import sys
import traceback
from quicktranslate.qt_compat import QApplication, QFont, QLocalServer, QT6, QTimer, Qt, TRAY_WARNING
from quicktranslate.config_store import (
    APP_NAME, APP_VERSION, SERVER_NAME, append_history, load_config, log,
)
from quicktranslate.llm import is_translatable, provider_chain, translate_text
from quicktranslate.win_platform import connect_existing, copy_to_clipboard
from quicktranslate.ui.main_window import MainWindow

USAGE = """QuickTranslate %s

  pythonw qt.py                 启动托盘常驻
  python  qt.py <中文>          命令行翻译
  python  qt.py --copy <中文>   翻译并写入剪贴板
  python  qt.py --force <中文>  跳过缓存重新请求
""" % APP_VERSION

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
