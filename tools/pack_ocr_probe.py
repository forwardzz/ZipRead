# -*- coding: utf-8 -*-
"""截图翻译 P0 探针：打包成 onefile 后验证 winrt OCR 在缺 Python 的机器上可用。

模块顶层只导入标准库；PyQt6 / ocr_winrt / winrt 全部延迟导入，
保证本文件可被 tests/test_packaging.py 安全 import（两个解释器都不炸）。
"""

import argparse
import sys
import time
from pathlib import Path


def _prepare_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _load_image(path):
    try:
        from PyQt6.QtGui import QImage
    except ImportError:  # PyQt5 兼容环境
        from PyQt5.QtGui import QImage
    image = QImage(str(path))
    if image.isNull():
        raise SystemExit("无法读取图片：%s" % path)
    return image


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="用 ocr_winrt 识别一张图片，打印行文本与耗时"
    )
    parser.add_argument("--image", required=True, help="待识别的 PNG/JPG 路径")
    parser.add_argument(
        "--lang", default="auto", help="OCR 语言：auto / zh-Hans-CN / en-US"
    )
    args = parser.parse_args(argv)

    path = Path(args.image).expanduser()
    if not path.is_file():
        print("图片不存在：%s" % path)
        return 2

    _prepare_stdout()
    # 源码方式运行时脚本在 tools/ 下，仓库根目录要进 sys.path 才能 import ocr_winrt
    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from quicktranslate.ocr.ocr_winrt import available_languages, is_available, recognize

    langs = []
    try:
        langs = available_languages()
    except Exception as exc:  # 语言枚举失败不该让探针直接崩
        print("读取 OCR 语言包失败：%s" % exc)
    print("OCR 可用：%s" % is_available())
    print("已装语言：%s" % (", ".join(langs) if langs else "无"))
    if not is_available():
        print("系统缺少 Windows OCR 语言包，无法识别。")
        return 3

    image = _load_image(path)
    started = time.perf_counter()
    try:
        lines = recognize(image, lang=args.lang)
    except Exception as exc:
        print("识别失败：%s: %s" % (type(exc).__name__, exc))
        return 4
    elapsed = time.perf_counter() - started

    print("图片：%dx%d  识别到 %d 行" % (image.width(), image.height(), len(lines)))
    for index, line in enumerate(lines, 1):
        rect = line.rect
        print(
            "[%02d] %s  (%d,%d %dx%d)"
            % (index, line.text, rect.x(), rect.y(), rect.width(), rect.height())
        )
    print("耗时：%.0f ms" % (elapsed * 1000))
    return 0 if lines else 1


if __name__ == "__main__":
    raise SystemExit(main())
