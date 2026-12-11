#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""截图翻译命令行原型：抓屏/读图 → OCR → 逐行翻译，打印行文本 + 行框 + 耗时。

用法：
    python tools/shot_proto.py --image _agent_tmp/ocr_sample.png
    python tools/shot_proto.py --image shot.png --rect 10,20,800,300 --no-translate
    python tools/shot_proto.py --rect 100,100,900,400 --lang zh-Hans-CN
    python tools/shot_proto.py --image shot.png --json

不读写真实 %APPDATA%\\QuickTranslate：配置来自 DEFAULT_CONFIG + QT_SHOT_* 环境变量，
翻译缓存写到系统临时目录。翻译需要环境变量 QT_TRANSLATE_API_KEY/BASE_URL/MODEL。
"""

import argparse
import copy
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from quicktranslate.qt_compat import QApplication, QImage, QRect  # noqa: E402

import quicktranslate.config_store as config_store  # noqa: E402
import quicktranslate.llm as llm  # noqa: E402
import quicktranslate.ocr.ocr_winrt as ocr_winrt  # noqa: E402
import quicktranslate.shot.screenshot_capture as screenshot_capture  # noqa: E402
import quicktranslate.shot.shot_pipeline as shot_pipeline  # noqa: E402
from quicktranslate.shot.shot_types import (  # noqa: E402
    NoTextError, OcrError, OcrUnavailableError, RegionTooLargeError, ShotError,
)

DEFAULT_LANG = "auto"


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="shot_proto",
        description="截图翻译原型：抓取屏幕或读取 PNG，输出 OCR 行文本、行框与耗时。",
    )
    parser.add_argument("--image", help="读取 PNG 图片而不是抓屏")
    parser.add_argument("--rect", help="区域 x,y,w,h；有 --image 时相对图片，否则为桌面物理坐标")
    parser.add_argument("--lang", default=DEFAULT_LANG, help="OCR 语言，默认 auto（中文优先）")
    parser.add_argument("--no-translate", action="store_true", help="只做 OCR，不调用模型")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出全部结果")
    return parser.parse_args(argv)


def _parse_rect(value):
    if not value:
        return None
    parts = [part.strip() for part in value.replace("，", ",").split(",")]
    if len(parts) != 4:
        raise ShotError("--rect 需要 4 个整数：x,y,w,h")
    try:
        x, y, w, h = [int(part) for part in parts]
    except ValueError:
        raise ShotError("--rect 需要 4 个整数：x,y,w,h")
    if w <= 0 or h <= 0:
        raise ShotError("--rect 的宽高必须大于 0")
    return QRect(x, y, w, h)


def _proto_config(args):
    cfg = copy.deepcopy(config_store.DEFAULT_CONFIG)
    cfg["shot_ocr_lang"] = args.lang or DEFAULT_LANG
    cfg["shot_upscale_small"] = True
    cfg["fallback"] = {"enabled": False}
    if os.environ.get("QT_TRANSLATE_BASE_URL"):
        cfg["base_url"] = os.environ["QT_TRANSLATE_BASE_URL"]
    if os.environ.get("QT_TRANSLATE_API_KEY"):
        cfg["api_key"] = os.environ["QT_TRANSLATE_API_KEY"]
    if os.environ.get("QT_TRANSLATE_MODEL"):
        cfg["model"] = os.environ["QT_TRANSLATE_MODEL"]
    # 原型不碰真实数据目录
    config_store.TRANSLATE_CACHE_PATH = Path(tempfile.gettempdir()) / "qt_shot_proto_cache.json"
    return cfg


def _load_image(args, elapsed):
    """返回 (QImage, 抓屏耗时 ms)。"""
    rect = _parse_rect(args.rect)
    if args.image:
        started = time.perf_counter()
        path = Path(args.image)
        if not path.is_absolute():
            path = Path.cwd() / path
        image = QImage(str(path))
        if image.isNull():
            raise ShotError("无法读取图片：%s" % path)
        image.setDevicePixelRatio(1.0)
        if rect is not None:
            image = screenshot_capture.crop_region(image, rect)
        elapsed["load"] = (time.perf_counter() - started) * 1000.0
        return image

    started = time.perf_counter()
    geometry = screenshot_capture.virtual_desktop_geometry()
    desktop = screenshot_capture.capture_desktop()
    if rect is not None:
        image = screenshot_capture.crop_region(desktop, rect.translated(-geometry.x(), -geometry.y()))
    else:
        image = desktop
    elapsed["capture"] = (time.perf_counter() - started) * 1000.0
    return image


def _check_limits(result):
    if not result.lines:
        raise NoTextError("未识别到文字，请重新框选")
    if len(result.lines) > shot_pipeline.MAX_LINES or len(result.original_text()) > shot_pipeline.MAX_CHARS:
        raise RegionTooLargeError(
            "选区文字过多（%d 行 / %d 字），请缩小范围" % (len(result.lines), len(result.original_text()))
        )


def _run(args):
    elapsed = {}
    cfg = _proto_config(args)
    if not ocr_winrt.is_available():
        raise OcrUnavailableError("WinRT OCR 不可用：请确认系统语言包与 winrt 运行时")

    image = _load_image(args, elapsed)

    if args.no_translate:
        started = time.perf_counter()
        raw_lines = ocr_winrt.recognize(image, lang=cfg["shot_ocr_lang"],
                                        upscale_small=cfg["shot_upscale_small"])
        elapsed["ocr"] = (time.perf_counter() - started) * 1000.0
        result = shot_pipeline.build_result(image, raw_lines)
        _check_limits(result)
        elapsed["translate"] = 0.0
        elapsed["total"] = sum(elapsed.values())
    else:
        started = time.perf_counter()
        result = shot_pipeline.run_shot(image, cfg, force=True)
        elapsed["total"] = (time.perf_counter() - started) * 1000.0
        elapsed["ocr"] = None
        elapsed["translate"] = None
    return image, result, elapsed


def _print_text(image, result, elapsed):
    print("图像: %dx%d" % (image.width(), image.height()))
    print("行数: %d  方向: %s  段落: %d" % (len(result.lines), result.direction, len(result.paragraphs)))
    for index, line in enumerate(result.lines):
        rect = line.rect
        print("[%02d] (%d,%d %dx%d) %s" % (
            index, rect.x(), rect.y(), rect.width(), rect.height(), line.text))
        if result.translations:
            print("     -> %s" % result.translations[index])
    parts = []
    for key in ("load", "capture", "ocr", "translate", "total"):
        value = elapsed.get(key)
        if value is not None:
            parts.append("%s=%.1fms" % (key, value))
    print("耗时: " + "  ".join(parts))
    if not result.aligned and result.translated_text:
        print("⚠ 译文未对齐，整段输出：")
        print(result.translated_text)


def main(argv=None):
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    _app = QApplication.instance() or QApplication(sys.argv[:1])
    try:
        image, result, elapsed = _run(args)
    except (ShotError, OcrError, OcrUnavailableError, NoTextError, RegionTooLargeError, llm.LLMError) as e:
        payload = {"ok": False, "error": str(e), "error_type": type(e).__name__}
        if isinstance(e, llm.UnalignedError):
            payload["text"] = e.text
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("错误: %s" % e, file=sys.stderr)
        return 2
    except Exception as e:  # 原型要给出可读错误，而不是整段 traceback
        if args.json:
            print(json.dumps({"ok": False, "error": str(e), "error_type": type(e).__name__},
                             ensure_ascii=False, indent=2))
        else:
            print("未预期错误: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 2

    if args.json:
        payload = {
            "ok": True,
            "image": {"width": image.width(), "height": image.height()},
            "direction": result.direction,
            "engine": result.engine,
            "aligned": result.aligned,
            "paragraphs": result.paragraphs,
            "lines": [
                {"text": line.text, "x": line.rect.x(), "y": line.rect.y(),
                 "width": line.rect.width(), "height": line.rect.height()}
                for line in result.lines
            ],
            "translations": result.translations,
            "translated_text": result.translated_text,
            "elapsed_ms": {key: (round(value, 1) if value is not None else None)
                           for key, value in elapsed.items()},
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_text(image, result, elapsed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
