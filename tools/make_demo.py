# -*- coding: utf-8 -*-
"""生成 README 演示 GIF：真实渲染主窗的四个状态，拼成动画。

用法（Windows，需在仓库根目录）：
    .venv\\Scripts\\python.exe -X utf8 tools\\make_demo.py

为什么不用录屏：录屏依赖桌面分辨率、鼠标轨迹和窗口位置，重复运行结果不稳定；
这里直接调用真实 MainWindow 渲染并 grab，画面与程序完全一致，产物可复现。
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_DATA_DIR", tempfile.mkdtemp(prefix="qt-demo-"))

from PyQt5.QtCore import QBuffer  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

import qt  # noqa: E402
import quicktranslate.win_platform as win_platform  # noqa: E402
CANVAS = (540, 230)
BG = (21, 24, 29)
FRAMES = []


def snap(win, app):
    import io as _io
    from PIL import Image

    for _ in range(4):
        app.processEvents()
    img = win.grab().toImage()
    ba = QBuffer()
    ba.open(QBuffer.WriteOnly)
    img.save(ba, "PNG")
    return Image.open(_io.BytesIO(bytes(ba.data()))).convert("RGB")


def main():
    from PIL import Image

    app = QApplication(sys.argv)
    win_platform.register_hotkey = lambda combo, hotkey_id=qt.HOTKEY_ID: True
    win_platform.unregister_hotkey = lambda hotkey_id=qt.HOTKEY_ID: None

    win = qt.MainWindow(qt.load_config())
    win.tray.hide()
    win.setFixedWidth(qt.WINDOW_W)
    win.show()
    app.processEvents()

    # 1. 空闲输入
    win.input.setText("防抖")
    win.mode = "input"
    win._update_hint()
    win.adjust_height()
    FRAMES.append((snap(win, app), 1000))

    # 2. 翻译中
    win.mode = "loading"
    win._update_hint()
    FRAMES.append((snap(win, app), 700))

    # 3. 出候选（走真实结果渲染）
    win.result_query = "防抖"
    win.input.setText("防抖")
    win._on_translate_done(win._req, ["debounce", "anti-shake", "jitter"])
    FRAMES.append((snap(win, app), 1700))

    # 4. 按 1 复制后的提示
    win.hint.setText("已复制：debounce")
    win.hint.setStyleSheet("color:%s;font-size:11px;" % qt.toast_color(win._dark, "#1E8E3E"))
    FRAMES.append((snap(win, app), 1300))

    win.hide()

    canvas = Image.new("RGB", CANVAS, BG)
    frames = []
    for img, _ in FRAMES:
        base = Image.new("RGB", CANVAS, BG)
        base.paste(img.convert("RGB"), (10, 10))
        frames.append(base.quantize(colors=128, method=Image.MEDIANCUT).convert("P"))

    out = ROOT / "assets" / "demo.gif"
    durations = [f[1] for f in FRAMES]
    frames[0].save(
        out, save_all=True, append_images=frames[1:],
        duration=durations, loop=0, optimize=True, disposal=1,
    )
    size_kb = out.stat().st_size / 1024
    print("saved %s (%.1f KB, %d frames)" % (out, size_kb, len(frames)))
    if size_kb > 3000:
        raise SystemExit("GIF > 3 MB，需要减少帧或尺寸")


if __name__ == "__main__":
    main()
