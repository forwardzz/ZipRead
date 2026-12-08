# -*- coding: utf-8 -*-
"""离线自测：v1.0.1 修复项回归。不联网、不写真实配置目录。

用法：python tests/selftest.py   （全通过退出码 0）
"""
import ctypes
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import qt  # noqa: E402

ok = 0
fail = []


def check(name, cond, detail=""):
    global ok
    if cond:
        ok += 1
        print("PASS %s" % name)
    else:
        fail.append(name)
        print("FAIL %s %s" % (name, detail))


tmp = Path(tempfile.mkdtemp(prefix="qt-selftest-"))

# A. 自启动目标：打包态指向 exe，源码态指向 start.vbs
qt.STARTUP_DIR = tmp / "Startup"
qt.STARTUP_DIR.mkdir(parents=True, exist_ok=True)
qt.STARTUP_FILE = qt.STARTUP_DIR / "QuickTranslate.vbs"
qt.FROZEN = True
qt.set_autostart(True)
content = qt.STARTUP_FILE.read_text(encoding="utf-8")
check("autostart 打包态指向 exe", str(Path(sys.executable).resolve()) in content, content)
check("autostart 打包态不含 start.vbs", "start.vbs" not in content, content)
qt.FROZEN = False
qt.set_autostart(True)
content = qt.STARTUP_FILE.read_text(encoding="utf-8")
check("autostart 源码态指向 start.vbs", "start.vbs" in content, content)
qt.set_autostart(False)
check("autostart 关闭可删除", not qt.STARTUP_FILE.exists())

# B. 历史压缩：超过阈值去重重写，保留最近 500 条
qt.DATA_DIR = tmp / "data"
qt.DATA_DIR.mkdir(parents=True, exist_ok=True)
qt.HISTORY_PATH = qt.DATA_DIR / "history.jsonl"
with open(qt.HISTORY_PATH, "w", encoding="utf-8") as f:
    for i in range(3000):
        f.write('{"ts":"2026-01-01T00:00:00","q":"w%05d-%s","r":["x","y","z"]}\n'
                % (i, "长" * 40))
check("测试数据超过阈值", qt.HISTORY_PATH.stat().st_size > 256 * 1024,
      "%d B" % qt.HISTORY_PATH.stat().st_size)
qt.append_history("最新词", ["latest"])
lines = qt.HISTORY_PATH.read_text(encoding="utf-8").strip().splitlines()
check("history 压缩后 <=500 行", len(lines) <= 500, "lines=%d" % len(lines))
check("history 保留最新", '"最新词"' in lines[-1], lines[-1] if lines else "")
check("history 大小回落到阈值内", qt.HISTORY_PATH.stat().st_size < 256 * 1024)

# C. 自定义服务商的模型列表来自配置，且过滤空值
class FakeCfg:
    cfg = {"provider": "custom", "custom_models": ["m1", " m2 ", "", 3], "model": "m1"}


options = qt.MainWindow._model_options(FakeCfg())
check("custom 模型列表来自配置", options == [("m1", "m1"), ("m2", "m2")], options)

# D. 剪贴板：写后读回
qt.copy_to_clipboard("快速验证ABC")
time.sleep(0.1)
u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
u32.OpenClipboard.argtypes = [ctypes.c_void_p]
u32.GetClipboardData.restype = ctypes.c_void_p
u32.GetClipboardData.argtypes = [ctypes.c_uint]
k32.GlobalLock.restype = ctypes.c_void_p
k32.GlobalLock.argtypes = [ctypes.c_void_p]
if u32.OpenClipboard(None):
    try:
        h = u32.GetClipboardData(13)
        ptr = k32.GlobalLock(h) if h else None
        got = ctypes.wstring_at(ptr) if ptr else ""
    finally:
        u32.CloseClipboard()
else:
    got = ""
check("剪贴板写读一致", got == "快速验证ABC", repr(got))

if fail:
    print("SELFTEST_FAIL %s" % ",".join(fail))
    sys.exit(1)
print("SELFTEST_OK %d" % ok)
