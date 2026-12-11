# -*- coding: utf-8 -*-
"""OCR 引擎调度与 RapidOCR 封装（不依赖真实模型）。"""

import pytest

from quicktranslate.qt_compat import QImage, QRect

import quicktranslate.ocr.ocr_engine as ocr_engine
import quicktranslate.ocr.ocr_rapid as ocr_rapid
import quicktranslate.ocr.ocr_winrt as ocr_winrt
from quicktranslate.shot.shot_types import OcrError, OcrLine, OcrUnavailableError


def _line(text="x"):
    return OcrLine(text, QRect(0, 0, 10, 8), 8)


# ---------------------------------------------------------------- 引擎选择

def test_default_engine_is_rapid():
    assert ocr_engine.preferred({}) == "rapid"
    assert ocr_engine.preferred(None) == "rapid"


def test_explicit_engine_and_unknown_value():
    assert ocr_engine.preferred({"shot_ocr_engine": "winrt"}) == "winrt"
    assert ocr_engine.preferred({"shot_ocr_engine": " AUTO "}) == "auto"
    assert ocr_engine.preferred({"shot_ocr_engine": "tesseract"}) == "rapid"


# ---------------------------------------------------------------- 调度

def test_winrt_engine_skips_rapid(monkeypatch):
    calls = {}

    def fake_winrt(image, lang="auto", upscale_small=True):
        calls["lang"] = lang
        return [_line("w")]

    monkeypatch.setattr(ocr_winrt, "recognize", fake_winrt)
    monkeypatch.setattr(ocr_rapid, "is_available", lambda: pytest.fail("不应探测 rapid"))

    lines, engine = ocr_engine.recognize(1, {"shot_ocr_engine": "winrt", "shot_ocr_lang": "en-US"})
    assert engine == "winrt"
    assert lines[0].text == "w"
    assert calls["lang"] == "en-US"


def test_rapid_engine_used_when_available(monkeypatch):
    monkeypatch.setattr(ocr_rapid, "is_available", lambda: True)
    monkeypatch.setattr(ocr_rapid, "recognize", lambda image, lang="auto", upscale_small=True: [_line("r")])
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: pytest.fail("不应回退 winrt"))

    lines, engine = ocr_engine.recognize(1, {})
    assert engine == "rapid"
    assert lines[0].text == "r"


def test_rapid_unavailable_falls_back(monkeypatch):
    monkeypatch.setattr(ocr_rapid, "is_available", lambda: False)
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: [_line("w")])

    lines, engine = ocr_engine.recognize(1, {})
    assert engine == "winrt"
    assert lines[0].text == "w"


def test_rapid_failure_falls_back_and_logs(monkeypatch):
    logs = []
    monkeypatch.setattr(ocr_rapid, "is_available", lambda: True)

    def boom(*a, **k):
        raise RuntimeError("模型坏了")

    monkeypatch.setattr(ocr_rapid, "recognize", boom)
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: [_line("w")])
    monkeypatch.setattr(ocr_engine.config_store, "log", lambda message: logs.append(message))

    lines, engine = ocr_engine.recognize(1, {})
    assert engine == "winrt"
    assert any("模型坏了" in message for message in logs)


def test_rapid_unavailable_error_falls_back_silently(monkeypatch):
    logs = []
    monkeypatch.setattr(ocr_rapid, "is_available", lambda: True)

    def boom(*a, **k):
        raise OcrUnavailableError("缺依赖")

    monkeypatch.setattr(ocr_rapid, "recognize", boom)
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: [_line("w")])
    monkeypatch.setattr(ocr_engine.config_store, "log", lambda message: logs.append(message))

    lines, engine = ocr_engine.recognize(1, {})
    assert engine == "winrt"
    assert logs == []


def test_auto_engine_uses_rapid_when_available(monkeypatch):
    monkeypatch.setattr(ocr_rapid, "is_available", lambda: True)
    monkeypatch.setattr(ocr_rapid, "recognize", lambda *a, **k: [_line("r")])

    _, engine = ocr_engine.recognize(1, {"shot_ocr_engine": "auto"})
    assert engine == "rapid"


# ---------------------------------------------------------------- RapidOCR 封装（无需模型）

def test_empty_image_raises():
    with pytest.raises(OcrError):
        ocr_rapid.recognize(QImage())


def test_to_bgr_shape_and_order(qapp):
    pytest.importorskip("numpy")
    import numpy as np

    image = QImage(4, 3, QImage.Format.Format_RGB32)
    image.fill(0x112233)  # QRgb: R=0x11 G=0x22 B=0x33
    arr = ocr_rapid._to_bgr(image)
    assert arr.shape == (3, 4, 3)
    assert arr.dtype == np.uint8
    # BGR 顺序：蓝、绿、红
    assert int(arr[0, 0, 0]) == 0x33
    assert int(arr[0, 0, 1]) == 0x22
    assert int(arr[0, 0, 2]) == 0x11


def test_rect_from_box_undoes_upscale():
    pytest.importorskip("numpy")
    rect = ocr_rapid._rect_from_box([[10, 20], [110, 20], [110, 60], [10, 60]], 2.0, 200, 100)
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (5, 10, 50, 20)


def test_rect_from_box_clamps_to_image():
    pytest.importorskip("numpy")
    rect = ocr_rapid._rect_from_box([[-5, -5], [500, -5], [500, 500], [-5, 500]], 1.0, 100, 80)
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (0, 0, 100, 80)


def test_recognize_maps_output_to_lines(qapp, monkeypatch):
    pytest.importorskip("numpy")
    import numpy as np

    class Out:
        boxes = np.array([[[0, 0], [20, 0], [20, 10], [0, 10]]], dtype=float)
        txts = ("缓存击穿",)
        scores = (0.98,)

    monkeypatch.setattr(ocr_rapid, "_get_engine", lambda: (lambda arr: Out()))
    monkeypatch.setattr(ocr_rapid, "_upscale_if_small", lambda arr: (arr, 1.0))

    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(0)
    lines = ocr_rapid.recognize(image)
    assert [line.text for line in lines] == ["缓存击穿"]
    assert lines[0].confidence == pytest.approx(0.98)
    assert (lines[0].rect.x(), lines[0].rect.y()) == (0, 0)


def test_recognize_skips_blank_text(qapp, monkeypatch):
    pytest.importorskip("numpy")
    import numpy as np

    class Out:
        boxes = np.zeros((2, 4, 2), dtype=float)
        txts = ("  ", "ok")
        scores = (0.9, 0.8)

    monkeypatch.setattr(ocr_rapid, "_get_engine", lambda: (lambda arr: Out()))
    monkeypatch.setattr(ocr_rapid, "_upscale_if_small", lambda arr: (arr, 1.0))
    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(0)
    lines = ocr_rapid.recognize(image)
    assert [line.text for line in lines] == ["ok"]


# ---------------------------------------------------------------- 模型目录

def test_model_dir_env_override(monkeypatch):
    monkeypatch.setenv("QT_OCR_MODEL_DIR", "/tmp/models")
    monkeypatch.delattr(ocr_rapid.sys, "frozen", raising=False)
    assert ocr_rapid.model_dir() == "/tmp/models"


def test_model_dir_prefers_repo_assets(monkeypatch, tmp_path):
    monkeypatch.delenv("QT_OCR_MODEL_DIR", raising=False)
    monkeypatch.delattr(ocr_rapid.sys, "frozen", raising=False)
    fake = tmp_path / "quicktranslate" / "ocr" / "ocr_rapid.py"
    fake.parent.mkdir(parents=True, exist_ok=True)
    fake.write_text("", encoding="utf-8")
    assets = tmp_path / "assets" / "ocr_models"
    assets.mkdir(parents=True)
    monkeypatch.setattr(ocr_rapid, "__file__", str(fake))
    assert ocr_rapid.model_dir() == str(assets)


def test_model_dir_falls_back_to_data_dir(monkeypatch, tmp_path):
    import quicktranslate.config_store as config_store

    monkeypatch.delenv("QT_OCR_MODEL_DIR", raising=False)
    monkeypatch.delattr(ocr_rapid.sys, "frozen", raising=False)
    fake = tmp_path / "quicktranslate" / "ocr" / "ocr_rapid.py"
    fake.parent.mkdir(parents=True, exist_ok=True)
    fake.write_text("", encoding="utf-8")
    monkeypatch.setattr(ocr_rapid, "__file__", str(fake))
    monkeypatch.setattr(config_store, "DATA_DIR", tmp_path / "data")
    assert ocr_rapid.model_dir() == str(tmp_path / "data" / "ocr_models")


def test_rapid_tiles_large_image_and_skips_blank_tiles(qapp, monkeypatch):
    pytest.importorskip("numpy")
    import numpy as np

    shapes = []

    class Out:
        def __init__(self, txt):
            self.boxes = np.array([[[10, 10], [90, 10], [90, 30], [10, 30]]], dtype=float)
            self.txts = (txt,)
            self.scores = (0.95,)

    def fake_engine(piece):
        shapes.append(piece.shape[:2])
        return Out("top-left")

    monkeypatch.setattr(ocr_rapid, "_get_engine", lambda: fake_engine)

    # 2600x1800 图：只有左上角有非纯色像素，其余分块纯白应被跳过
    fmt = getattr(QImage, "Format_RGB32", None) or QImage.Format.Format_RGB32
    image = QImage(2600, 1800, fmt)
    image.fill(0xFFFFFF)
    for x in range(20, 40):
        image.setPixel(x, 20, 0x000000)

    lines = ocr_rapid.recognize(image)
    assert len(shapes) == 1
    assert shapes[0] == (1400, 1400)
    assert [line.text for line in lines] == ["top-left"]


def test_rapid_dedupe_keeps_longer_overlap_text():
    short = OcrLine("Hello wor", QRect(100, 50, 120, 20), 20, confidence=0.9)
    full = OcrLine("Hello world", QRect(100, 50, 150, 20), 20, confidence=0.88)
    kept = ocr_rapid._dedupe([short, full])
    assert [line.text for line in kept] == ["Hello world"]
