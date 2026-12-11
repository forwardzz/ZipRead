# -*- coding: utf-8 -*-
"""Windows.Media.Ocr 封装：QImage → 文本行 + 行框（物理像素，相对原图左上角）。

实现约束（见 docs/截图翻译实现任务书.md 第 3 节）：
- winrt 必须延迟导入：模块顶层不 import winrt，缺失时 is_available() 为 False；
- 预处理链：补白边 → 小图 2× LANCZOS → 灰度 + autocontrast → 大于 2MP 分块（10% 重叠）
  → OCR → 0 行时反色重试一次；
- 返回坐标还原到原图物理像素（撤销补边 / 放大 / 分块偏移 / 超限缩小）；
- 每次 asyncio.run，不复用事件循环；引擎按线程 + 语言缓存，跨线程安全。
"""

import asyncio
import threading

from quicktranslate.qt_compat import QColor, QImage, QPainter, QRect, Qt

from quicktranslate.shot.shot_types import OcrError, OcrLine, OcrUnavailableError

try:  # PyQt6 主线
    from PyQt6.QtCore import QBuffer, QIODevice

    _OPEN_WRITE = QIODevice.OpenModeFlag.WriteOnly
    _FMT_RGB32 = QImage.Format.Format_RGB32
    _FMT_GRAY8 = QImage.Format.Format_Grayscale8
except ImportError:  # PyQt5 兼容
    from PyQt5.QtCore import QBuffer, QIODevice

    _OPEN_WRITE = QIODevice.WriteOnly
    _FMT_RGB32 = QImage.Format_RGB32
    _FMT_GRAY8 = QImage.Format_Grayscale8

MAX_DIM = 10000          # WinRT OcrEngine.max_image_dimension
PAD = 12                 # 小图补白边
SMALL_W = 160
SMALL_H = 60
SMALL_AREA = 10000
TILE = 1400              # 分块目标边长（1280–1600）
OVERLAP = 0.10           # 10% 重叠
CHUNK_AREA = 2_000_000   # 超过 2MP 才分块
ASCII_RATIO = 0.6

_winrt_modules = None
_local = threading.local()


# ---------------------------------------------------------------- 延迟导入

def _winrt():
    """延迟导入 winrt 组件；缺失时抛 OcrUnavailableError。"""
    global _winrt_modules
    if _winrt_modules is not None:
        return _winrt_modules
    try:
        import winrt
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapDecoder
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream
    except Exception as e:  # ImportError / OSError（非 Windows）
        raise OcrUnavailableError("系统未安装 WinRT OCR 组件：%s" % e)
    _winrt_modules = {
        "winrt": winrt,
        "Language": Language,
        "BitmapDecoder": BitmapDecoder,
        "OcrEngine": OcrEngine,
        "DataWriter": DataWriter,
        "InMemoryRandomAccessStream": InMemoryRandomAccessStream,
    }
    return _winrt_modules


def available_languages() -> list[str]:
    """系统已安装的 OCR 语言标签，如 ["en-US", "zh-Hans-CN"]；失败返回 []。"""
    try:
        modules = _winrt()
    except OcrUnavailableError:
        return []
    try:
        return [str(lang.language_tag) for lang in modules["OcrEngine"].available_recognizer_languages]
    except Exception:
        return []


def is_available() -> bool:
    return bool(available_languages())


# ---------------------------------------------------------------- 图像预处理

def _image_bytes(image):
    ptr = image.bits()
    ptr.setsize(image.sizeInBytes())
    return bytes(ptr)


def _from_bytes(data, width, height, stride, fmt):
    image = QImage(data, width, height, stride, fmt).copy()
    return image


def _pad_white(image):
    """四周补 PAD 像素白边。"""
    out = QImage(image.width() + PAD * 2, image.height() + PAD * 2, _FMT_RGB32)
    out.fill(QColor(255, 255, 255))
    painter = QPainter(out)
    painter.drawImage(PAD, PAD, image)
    painter.end()
    return out


def _is_small(width, height):
    return width < SMALL_W or height < SMALL_H or width * height < SMALL_AREA


def _autocontrast(image):
    """灰度图 1%–99% 分位拉伸；均匀图保持不变。"""
    if image.format() != _FMT_GRAY8:
        image = image.convertToFormat(_FMT_GRAY8)
    data = _image_bytes(image)
    if not data:
        return image
    width, height = image.width(), image.height()
    stride = image.bytesPerLine()
    if stride > width and height > 0:
        valid = b"".join(data[r * stride:r * stride + width] for r in range(height))
    else:
        valid = data
    step = max(1, len(valid) // 200000)
    sample = valid[::step]
    hist = [0] * 256
    for value in sample:
        hist[value] += 1
    total = len(sample)
    if not total:
        return image
    low = 0
    acc = 0
    while low < 255:
        acc += hist[low]
        if acc > total * 0.01:
            break
        low += 1
    high = 255
    acc = 0
    while high > 0:
        acc += hist[high]
        if acc > total * 0.01:
            break
        high -= 1
    if high <= low:
        return image
    scale = 255.0 / (high - low)
    table = bytes(min(255, max(0, int(round((i - low) * scale)))) for i in range(256))
    mapped = data.translate(table)
    return _from_bytes(mapped, image.width(), image.height(), image.bytesPerLine(), _FMT_GRAY8)


def _invert(image):
    data = _image_bytes(image)
    table = bytes(255 - i for i in range(256))
    mapped = data.translate(table)
    return _from_bytes(mapped, image.width(), image.height(), image.bytesPerLine(), _FMT_GRAY8)


def _preprocess_base(image, upscale_small):
    """返回 (灰度预处理图, (pad, sx, sy))；pad/sx/sy 用于坐标还原。"""
    width, height = image.width(), image.height()
    sx = sy = 1.0
    img = image

    if max(width, height) > MAX_DIM:
        factor = float(MAX_DIM) / max(width, height)
        new_w = max(1, int(round(width * factor)))
        new_h = max(1, int(round(height * factor)))
        img = img.scaled(new_w, new_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        sx = new_w / float(width)
        sy = new_h / float(height)

    pad = 0
    if _is_small(img.width(), img.height()):
        pad = PAD
        img = _pad_white(img)

    if upscale_small and _is_small(width, height):
        img = img.scaled(
            img.width() * 2, img.height() * 2,
            Qt.IgnoreAspectRatio, Qt.SmoothTransformation,
        )
        sx *= 2.0
        sy *= 2.0
        pad *= 2

    img = img.convertToFormat(_FMT_RGB32).convertToFormat(_FMT_GRAY8)
    img = _autocontrast(img)
    return img, (pad, sx, sy)


def _scale_extra(image, meta, factor):
    pad, sx, sy = meta
    scaled = image.scaled(
        max(1, int(round(image.width() * factor))),
        max(1, int(round(image.height() * factor))),
        Qt.IgnoreAspectRatio, Qt.SmoothTransformation,
    )
    return scaled, (pad * factor, sx * factor, sy * factor)


# ---------------------------------------------------------------- 坐标还原

def _restore_rect(rect, pad, sx, sy):
    """处理图坐标 → 原图坐标：减补边、除缩放，右/下边界向上取整。"""
    left = int(round((rect.left() - pad) / sx))
    top = int(round((rect.top() - pad) / sy))
    right = int(round((rect.right() + 1 - pad) / sx))
    bottom = int(round((rect.bottom() + 1 - pad) / sy))
    width = max(1, right - left)
    height = max(1, bottom - top)
    return QRect(left, top, width, height)


def _tile_starts(total, tile, overlap):
    if total <= tile:
        return [0]
    step = max(1, tile - overlap)
    starts = list(range(0, total - tile + 1, step))
    if starts[-1] != total - tile:
        starts.append(total - tile)
    return starts


def _tile_rects(width, height):
    if width * height <= CHUNK_AREA:
        return [QRect(0, 0, width, height)]
    tw = min(width, TILE)
    th = min(height, TILE)
    ox = max(8, int(tw * OVERLAP))
    oy = max(8, int(th * OVERLAP))
    rects = []
    for y in _tile_starts(height, th, oy):
        for x in _tile_starts(width, tw, ox):
            rects.append(QRect(x, y, min(tw, width - x), min(th, height - y)))
    return rects


def _norm_text(s):
    return "".join((s or "").split()).casefold()


def _same_text(a, b):
    return _norm_text(a) == _norm_text(b)


def _overlap(a, b):
    inter = a.intersected(b)
    if inter.isEmpty():
        return False
    area = inter.width() * inter.height()
    smallest = min(a.width() * a.height(), b.width() * b.height())
    if smallest and area >= smallest * 0.5:
        return True
    # 分块边界会切掉部分字，退化为中心距离判定
    cx1, cy1 = a.center().x(), a.center().y()
    cx2, cy2 = b.center().x(), b.center().y()
    limit = max(4, min(a.height(), b.height()) // 2)
    return abs(cx1 - cx2) <= limit and abs(cy1 - cy2) <= limit


def _dedupe(lines):
    kept = []
    for line in lines:
        t_new = _norm_text(line.text)
        duplicate = False
        replaced = False
        for idx, prev in enumerate(kept):
            if not _overlap(line.rect, prev.rect):
                continue
            t_old = _norm_text(prev.text)
            if t_new == t_old:
                duplicate = True
                break
            if t_new and t_old and (t_new in t_old or t_old in t_new):
                if len(t_new) > len(t_old):
                    kept[idx] = line
                replaced = True
                break
        if not duplicate and not replaced:
            kept.append(line)
    return kept


# ---------------------------------------------------------------- WinRT 调用

def _engine_for(lang):
    modules = _winrt()
    cache = getattr(_local, "engines", None)
    if cache is None:
        cache = {}
        _local.engines = cache
    engine = cache.get(lang)
    if engine is not None:
        return engine
    try:
        modules["winrt"].init_apartment()
    except Exception:
        pass
    engine = modules["OcrEngine"].try_create_from_language(modules["Language"](lang))
    if engine is None:
        raise OcrUnavailableError("系统未安装 %s OCR 语言包" % lang)
    cache[lang] = engine
    return engine


def _png_bytes(image):
    import quicktranslate.shot.screenshot_capture as screenshot_capture
    from quicktranslate.shot.shot_types import ShotError

    try:
        return screenshot_capture.image_to_png_bytes(image)
    except ShotError as e:
        raise OcrError("OCR 预处理图像编码失败：%s" % e)


async def _recognize_async(png, lang):
    modules = _winrt()
    engine = _engine_for(lang)
    stream = modules["InMemoryRandomAccessStream"]()
    writer = modules["DataWriter"](stream)
    writer.write_bytes(png)
    await writer.store_async()
    await writer.flush_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await modules["BitmapDecoder"].create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await engine.recognize_async(bitmap)

    rows = []
    for line in result.lines:
        text = (line.text or "").strip()
        if not text:
            continue
        left = top = None
        right = bottom = None
        for word in line.words:
            r = word.bounding_rect
            x0 = int(round(r.x))
            y0 = int(round(r.y))
            x1 = int(round(r.x + r.width))
            y1 = int(round(r.y + r.height))
            left = x0 if left is None else min(left, x0)
            top = y0 if top is None else min(top, y0)
            right = x1 if right is None else max(right, x1)
            bottom = y1 if bottom is None else max(bottom, y1)
        if left is None:
            continue
        rows.append((text, QRect(left, top, max(1, right - left), max(1, bottom - top))))
    return rows


def _run_async(factory):
    """每次新事件循环；若当前线程已有运行中的循环，则退到独立线程执行。"""
    try:
        return asyncio.run(factory())
    except RuntimeError as e:
        if "event loop" not in str(e).lower() and "running" not in str(e).lower():
            raise
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(factory())).result()


def _ocr_raw(image, lang):
    png = _png_bytes(image)
    try:
        return _run_async(lambda: _recognize_async(png, lang))
    except (OcrUnavailableError, OcrError):
        raise
    except Exception as e:
        raise OcrError("OCR 识别失败：%s" % e)


def _recognize_processed(image, lang, meta, bounds):
    pad, sx, sy = meta
    lines = []
    for tile in _tile_rects(image.width(), image.height()):
        piece = image if tile == QRect(0, 0, image.width(), image.height()) else image.copy(tile)
        for text, rect in _ocr_raw(piece, lang):
            global_rect = QRect(rect.x() + tile.x(), rect.y() + tile.y(),
                                rect.width(), rect.height())
            mapped = _restore_rect(global_rect, pad, sx, sy).intersected(bounds)
            if mapped.isEmpty():
                continue
            lines.append(OcrLine(text=text, rect=mapped, height=mapped.height()))
    lines = _dedupe(lines)
    lines.sort(key=lambda line: (line.rect.y(), line.rect.x()))
    return lines


def _ascii_ratio(lines):
    letters = [ch for ch in "".join(line.text for line in lines) if ch.isalpha()]
    if not letters:
        return 0.0
    ascii_letters = sum(1 for ch in letters if ord(ch) < 128)
    return ascii_letters / float(len(letters))


def _merge_lines(preferred, fallback):
    """以 preferred（英文重跑）为准，保留 fallback 中未被覆盖的行。"""
    merged = list(preferred)
    for line in fallback:
        if any(_overlap(line.rect, kept.rect) for kept in merged):
            continue
        merged.append(line)
    merged = _dedupe(merged)
    merged.sort(key=lambda line: (line.rect.y(), line.rect.x()))
    return merged


# ---------------------------------------------------------------- 对外接口

def recognize(image: QImage, lang: str = "auto", upscale_small: bool = True) -> list[OcrLine]:
    """识别 QImage，返回 OcrLine 列表；坐标已还原到原图物理像素。"""
    if image is None or image.isNull():
        raise OcrError("OCR 输入图像为空")
    _winrt()
    languages = available_languages()
    if not languages:
        raise OcrUnavailableError(
            "系统未安装 OCR 语言包，请在「设置 → 时间和语言 → 语言」中安装中文或英文 OCR"
        )

    requested = (lang or "auto").strip()
    if requested == "auto":
        primary = languages[0]
        for tag in ("zh-Hans-CN", "zh-Hans", "zh-CN", "zh-Hant-TW", "en-US"):
            if tag in languages:
                primary = tag
                break
    else:
        if requested not in languages:
            raise OcrUnavailableError(
                "系统未安装 %s 的 OCR 语言包（已安装：%s）" % (requested, "、".join(languages))
            )
        primary = requested

    base, meta = _preprocess_base(image, bool(upscale_small))
    bounds = QRect(0, 0, image.width(), image.height())
    lines = _recognize_processed(base, primary, meta, bounds)

    if not lines:  # 深色底/低对比：反色重试一次
        lines = _recognize_processed(_invert(base), primary, meta, bounds)

    if requested == "auto" and primary != "en-US" and "en-US" in languages:
        if _ascii_ratio(lines) > ASCII_RATIO:
            can_upscale = (
                max(base.width(), base.height()) * 2 <= MAX_DIM
                and (base.width() * base.height() <= CHUNK_AREA
                     or (lines and sorted(l.height for l in lines)[len(lines) // 2] < 22))
            )
            if can_upscale:
                en_base, en_meta = _scale_extra(base, meta, 2.0)
            else:
                en_base, en_meta = base, meta
            en_lines = _recognize_processed(en_base, "en-US", en_meta, bounds)
            if not en_lines:
                en_lines = _recognize_processed(_invert(en_base), "en-US", en_meta, bounds)
            if en_lines:
                # 英文重跑优先采用更准的英文行框；未被覆盖的中文/其他行保留，避免中英混排丢行
                lines = _merge_lines(en_lines, lines)

    return lines
