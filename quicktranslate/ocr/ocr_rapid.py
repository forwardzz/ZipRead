# -*- coding: utf-8 -*-
"""RapidOCR（PP-OCRv6 tiny）封装：QImage → 文本行 + 行框（物理像素）。

设计约束（见 docs/截图翻译设计.md 1.3）：
- 默认 OCR 引擎：PP-OCRv6 tiny（det 1.8MB + rec 4.5MB + cls 0.6MB），CER 约 1.8%；
- rapidocr / onnxruntime 延迟导入，缺失时 is_available() 返回 False；
- 模型优先用仓库/包内置的 assets/ocr_models；缺失时首次运行下载到数据目录，之后离线；
- 返回坐标已还原到原图物理像素（撤销小图放大）；
- 引擎全局单例 + 调用锁：模型只加载一次，识别串行执行。
"""

import os
import sys
import threading

from quicktranslate.qt_compat import QImage, QRect

from quicktranslate.shot.shot_types import OcrError, OcrLine, OcrUnavailableError

try:  # PyQt6 主线
    _FMT_RGB888 = QImage.Format.Format_RGB888
except AttributeError:  # PyQt5 兼容
    _FMT_RGB888 = QImage.Format_RGB888

# 模型档位：v6 tiny 是准确率/体积/速度的甜点档
DET_VERSION = "PP-OCRv6"
DET_MODEL = "tiny"
REC_VERSION = "PP-OCRv6"
REC_MODEL = "tiny"

# 小图放大阈值，与 ocr_winrt 保持一致（宽/高/面积任一过小就放大）
SMALL_W = 160
SMALL_H = 60
SMALL_AREA = 10000
UPSCALE = 2.0
PAD_UPSCALED = 24
MAX_UPSCALE_SIDE = 4000
TILE = 1400              # 与 ocr_winrt 一致：大于 2MP 或长边 >1600 时分块，避开 RapidOCR max_side_len=2000 压缩小字
OVERLAP = 0.10
CHUNK_AREA = 2_000_000
MAX_SINGLE_SIDE = 1600

_engine = None
_engine_lock = threading.Lock()
_run_lock = threading.Lock()


# ---------------------------------------------------------------- 延迟导入

def _rapidocr_cls():
    try:
        from rapidocr import RapidOCR
    except Exception as e:  # ImportError / OSError
        raise OcrUnavailableError("系统未安装 RapidOCR：%s" % e)
    return RapidOCR


def is_available() -> bool:
    """依赖是否就绪；不触发模型下载。"""
    try:
        _rapidocr_cls()
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def model_dir() -> str:
    """模型目录：环境变量 > 打包内置 > 源码仓库内置 > 用户数据目录。"""
    override = (os.environ.get("QT_OCR_MODEL_DIR") or "").strip()
    if override:
        return override
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", "") or os.path.dirname(sys.executable)
        bundled = os.path.join(base, "ocr_models")
        if os.path.isdir(bundled):
            return bundled
    else:
        # 源码运行优先用仓库里的同款模型，避免开发机每次联网下载
        local = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))), "assets", "ocr_models")
        if os.path.isdir(local):
            return local
    import quicktranslate.config_store as config_store

    return str(config_store.DATA_DIR / "ocr_models")


def _params():
    # rapidocr 要求 ocr_version/model_type 传枚举，不接受字符串
    from rapidocr import ModelType, OCRVersion

    return {
        "Global.model_root_dir": model_dir(),
        "Global.log_level": "error",
        "Global.text_score": 0.5,
        "Det.ocr_version": OCRVersion(DET_VERSION),
        "Det.model_type": ModelType(DET_MODEL),
        "Rec.ocr_version": OCRVersion(REC_VERSION),
        "Rec.model_type": ModelType(REC_MODEL),
    }


def _build_engine():
    RapidOCR = _rapidocr_cls()
    try:
        return RapidOCR(params=_params())
    except Exception as e:
        raise OcrError(
            "RapidOCR 初始化失败：%s\n首次运行需要从 ModelScope 下载约 7 MB 模型，请检查网络后重试"
            % e
        )


def _get_engine():
    global _engine
    if _engine is not None:
        return _engine
    with _engine_lock:
        if _engine is None:
            _engine = _build_engine()
    return _engine


# ---------------------------------------------------------------- 图像转换

def _to_bgr(image):
    """QImage → HxWx3 uint8 BGR（RapidOCR/cv2 习惯的通道序）。"""
    import numpy as np

    img = image
    if img.format() != _FMT_RGB888:
        img = img.convertToFormat(_FMT_RGB888)
    width, height = img.width(), img.height()
    if width <= 0 or height <= 0:
        return None
    stride = img.bytesPerLine()
    ptr = img.bits()
    ptr.setsize(img.sizeInBytes())
    raw = bytes(ptr)
    if len(raw) < stride * height:
        return None
    rows = np.frombuffer(raw, dtype=np.uint8)[: stride * height].reshape(height, stride)
    rgb = rows[:, : width * 3].reshape(height, width, 3)
    return np.ascontiguousarray(rgb[:, :, ::-1])


def _upscale_if_small(arr):
    """小图 2× LANCZOS 放大；返回 (数组, 缩放系数)。"""
    height, width = arr.shape[:2]
    if not (width < SMALL_W or height < SMALL_H or width * height < SMALL_AREA):
        return arr, 1.0
    if max(width, height) * UPSCALE > MAX_UPSCALE_SIDE:
        return arr, 1.0
    try:
        import cv2

        resized = cv2.resize(
            arr,
            (int(round(width * UPSCALE)), int(round(height * UPSCALE))),
            interpolation=cv2.INTER_LANCZOS4,
        )
    except Exception:
        return arr, 1.0
    return resized, UPSCALE


def _pad_border(arr, pad=PAD_UPSCALED):
    if pad <= 0:
        return arr, 0
    try:
        import cv2

        padded = cv2.copyMakeBorder(arr, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        return padded, pad
    except Exception:
        return arr, 0


def _rect_from_box(box, scale, width, height, pad=0):
    import numpy as np

    pts = np.asarray(box, dtype=float).reshape(-1, 2)
    xs, ys = pts[:, 0] - pad, pts[:, 1] - pad
    x0 = int(np.floor(xs.min() / scale))
    y0 = int(np.floor(ys.min() / scale))
    x1 = int(np.ceil(xs.max() / scale))
    y1 = int(np.ceil(ys.max() / scale))
    x0 = max(0, min(width - 1, x0))
    y0 = max(0, min(height - 1, y0))
    x1 = max(x0 + 1, min(width, x1))
    y1 = max(y0 + 1, min(height, y1))
    return QRect(x0, y0, x1 - x0, y1 - y0)


def _tile_starts(total, tile, overlap):
    if total <= tile:
        return [0]
    step = max(1, tile - overlap)
    starts = list(range(0, total - tile + 1, step))
    if starts[-1] != total - tile:
        starts.append(total - tile)
    return starts


def _tile_boxes(width, height):
    if width * height <= CHUNK_AREA and max(width, height) <= MAX_SINGLE_SIDE:
        return [(0, 0, width, height)]
    tw = min(width, TILE)
    th = min(height, TILE)
    ox = max(8, int(tw * OVERLAP))
    oy = max(8, int(th * OVERLAP))
    boxes = []
    for y in _tile_starts(height, th, oy):
        for x in _tile_starts(width, tw, ox):
            boxes.append((x, y, min(width, x + tw), min(height, y + th)))
    return boxes


def _norm_text(s):
    return "".join((s or "").split()).casefold()


def _overlap(a, b):
    inter = a.intersected(b)
    if inter.isEmpty():
        return False
    area = inter.width() * inter.height()
    smallest = min(a.width() * a.height(), b.width() * b.height())
    if smallest and area >= smallest * 0.5:
        return True
    cx1, cy1 = a.center().x(), a.center().y()
    cx2, cy2 = b.center().x(), b.center().y()
    limit = max(4, min(a.height(), b.height()) // 2)
    return abs(cx1 - cx2) <= limit and abs(cy1 - cy2) <= limit


def _dedupe(lines):
    kept = []
    for line in lines:
        t_new = _norm_text(line.text)
        replaced = False
        duplicate = False
        for idx, prev in enumerate(kept):
            if not _overlap(line.rect, prev.rect):
                continue
            t_old = _norm_text(prev.text)
            if t_new == t_old:
                if line.confidence > prev.confidence:
                    kept[idx] = line
                duplicate = True
                break
            # 重叠分块边界截断时保留更完整的那条
            if t_new and t_old and (t_new in t_old or t_old in t_new):
                if len(t_new) > len(t_old):
                    kept[idx] = line
                replaced = True
                break
        if not duplicate and not replaced:
            kept.append(line)
    return kept


def _extract_lines(output, scale, pad, offset_x, offset_y, img_w, img_h):
    boxes = getattr(output, "boxes", None)
    texts = getattr(output, "txts", None)
    scores = getattr(output, "scores", None)
    if boxes is None or texts is None:
        return []
    lines = []
    for index, text in enumerate(texts):
        text = (text or "").strip()
        if not text:
            continue
        try:
            box = boxes[index]
        except (IndexError, TypeError):
            continue
        # 把块内坐标平移到整张预处理图后再映射回原图物理像素
        shifted = [[pt[0] + offset_x, pt[1] + offset_y] for pt in box]
        rect = _rect_from_box(shifted, scale, img_w, img_h, pad=pad)
        try:
            score = float(scores[index]) if scores is not None else 1.0
        except (IndexError, TypeError, ValueError):
            score = 1.0
        lines.append(OcrLine(text=text, rect=rect, height=rect.height(), confidence=score))
    return lines


def _run_tiled(engine, arr, scale, pad, img_w, img_h):
    h, w = arr.shape[:2]
    tiles = _tile_boxes(w, h)
    lines = []
    for x0, y0, x1, y1 in tiles:
        piece = arr if (x0 == 0 and y0 == 0 and x1 == w and y1 == h) else arr[y0:y1, x0:x1]
        if len(tiles) > 1 and piece.size and int(piece.min()) == int(piece.max()):
            continue
        try:
            output = engine(piece)
        except OcrError:
            raise
        except Exception as e:
            raise OcrError("RapidOCR 识别失败：%s" % e)
        lines.extend(_extract_lines(output, scale, pad, x0, y0, img_w, img_h))
    return _dedupe(lines) if len(tiles) > 1 else lines


# ---------------------------------------------------------------- 对外接口

def recognize(image: QImage, lang: str = "auto", upscale_small: bool = True) -> list[OcrLine]:
    """识别 QImage，返回 OcrLine 列表；坐标已还原到原图物理像素。

    lang 仅为与 ocr_winrt 接口一致而保留：v6 tiny 是多语言统一模型，不区分中英文。
    """
    if image is None or image.isNull():
        raise OcrError("OCR 输入图像为空")
    arr = _to_bgr(image)
    if arr is None:
        raise OcrError("OCR 输入图像为空")
    img_w, img_h = image.width(), image.height()
    scale = 1.0
    pad = 0
    if upscale_small:
        arr, scale = _upscale_if_small(arr)
        if scale > 1.0:
            arr, pad = _pad_border(arr)
    engine = _get_engine()
    with _run_lock:
        lines = _run_tiled(engine, arr, scale, pad, img_w, img_h)
        if not lines and pad > 0:
            lines = _run_tiled(engine, 255 - arr, scale, pad, img_w, img_h)

    lines.sort(key=lambda line: (line.rect.y(), line.rect.x()))
    return lines
