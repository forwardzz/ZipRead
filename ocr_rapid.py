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

from qt_compat import QImage, QRect

from shot_types import OcrError, OcrLine, OcrUnavailableError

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
MAX_UPSCALE_SIDE = 4000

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
            os.path.dirname(os.path.abspath(__file__)), "assets", "ocr_models")
        if os.path.isdir(local):
            return local
    import config_store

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


def _rect_from_box(box, scale, width, height):
    import numpy as np

    pts = np.asarray(box, dtype=float).reshape(-1, 2)
    xs, ys = pts[:, 0], pts[:, 1]
    x0 = int(np.floor(xs.min() / scale))
    y0 = int(np.floor(ys.min() / scale))
    x1 = int(np.ceil(xs.max() / scale))
    y1 = int(np.ceil(ys.max() / scale))
    x0 = max(0, min(width - 1, x0))
    y0 = max(0, min(height - 1, y0))
    x1 = max(x0 + 1, min(width, x1))
    y1 = max(y0 + 1, min(height, y1))
    return QRect(x0, y0, x1 - x0, y1 - y0)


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
    scale = 1.0
    if upscale_small:
        arr, scale = _upscale_if_small(arr)
    engine = _get_engine()
    with _run_lock:
        try:
            output = engine(arr)
        except OcrError:
            raise
        except Exception as e:
            raise OcrError("RapidOCR 识别失败：%s" % e)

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
        rect = _rect_from_box(box, scale, image.width(), image.height())
        try:
            score = float(scores[index]) if scores is not None else 1.0
        except (IndexError, TypeError, ValueError):
            score = 1.0
        lines.append(OcrLine(text=text, rect=rect, height=rect.height(), confidence=score))
    lines.sort(key=lambda line: (line.rect.y(), line.rect.x()))
    return lines
