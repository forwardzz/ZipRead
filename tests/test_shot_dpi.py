# -*- coding: utf-8 -*-
"""高 DPI 坐标换算与截图行数配置（lead 集成补充用例）。"""

import pytest

from quicktranslate.qt_compat import QImage, QRect

import quicktranslate.ui.main_window as main_window
import quicktranslate.ocr.ocr_winrt as ocr_winrt
import quicktranslate.shot.shot_pipeline as shot_pipeline
from quicktranslate.shot.shot_types import OcrLine, RegionTooLargeError


def _img(w=100, h=100):
    return QImage(w, h, QImage.Format.Format_RGB32)


def test_logical_anchor_divides_physical_by_scale(qapp):
    geometry = QRect(0, 0, 2880, 1800)      # 物理像素（200% 缩放）
    selection = QRect(400, 300, 600, 300)   # 物理像素
    anchor = main_window._logical_anchor(geometry, selection, 2.0)
    assert (anchor.x(), anchor.y(), anchor.width(), anchor.height()) == (200, 150, 300, 150)


def test_logical_anchor_handles_invalid_scale(qapp):
    anchor = main_window._logical_anchor(QRect(0, 0, 100, 100), QRect(10, 10, 20, 20), 0)
    assert anchor == QRect(10, 10, 20, 20)


def test_overlay_maps_widget_rect_to_frozen_pixels(qapp):
    from quicktranslate.ui.shot_overlay import ScreenshotOverlay

    frozen = _img(2000, 1200)
    overlay = ScreenshotOverlay(frozen)
    overlay.setGeometry(0, 0, 1000, 600)
    assert overlay.physical_scale() == 2.0
    selection = QRect(100, 50, 301, 151)
    overlay._start = selection.topLeft()
    overlay._current = selection.bottomRight()
    mapped = overlay.image_selection()
    assert (mapped.x(), mapped.y(), mapped.width(), mapped.height()) == (200, 100, 600, 300)


def test_run_shot_respects_cfg_max_lines(qapp, data_dir, monkeypatch):
    """shot_max_lines 现在是单批行数：3 行配 2 行上限应拆成 2 + 1 两批。"""
    lines = [OcrLine("第%d行文本" % i, QRect(0, i * 20, 100, 16), 16) for i in range(3)]
    monkeypatch.setattr(
        ocr_winrt, "recognize",
        lambda image, lang="auto", upscale_small=True: lines)
    batches = []

    def fake_translate(cfg, texts, **kwargs):
        batches.append(list(texts))
        return ["T" + text for text in texts]

    monkeypatch.setattr(shot_pipeline.llm, "translate_lines", fake_translate)
    cfg = {"shot_ocr_lang": "auto", "shot_ocr_engine": "winrt",
           "shot_upscale_small": True, "shot_max_lines": 2}
    result = shot_pipeline.run_shot(_img(), cfg)
    assert [len(batch) for batch in batches] == [2, 1]
    assert len(result.translations) == 3


def test_run_shot_default_limit_is_60(qapp, data_dir, fake_chat, monkeypatch):
    lines = [OcrLine("第%d行文本" % i, QRect(0, i * 20, 100, 16), 16) for i in range(3)]
    monkeypatch.setattr(
        ocr_winrt, "recognize",
        lambda image, lang="auto", upscale_small=True: lines)
    result = shot_pipeline.run_shot(
        _img(), {"shot_ocr_lang": "auto", "shot_ocr_engine": "winrt"})
    assert len(result.lines) == 3
