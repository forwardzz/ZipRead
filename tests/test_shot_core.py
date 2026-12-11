# -*- coding: utf-8 -*-
"""shot-core 单元与集成测试：归一化 / 过滤 / 分段 / 逐行翻译 / 真实 WinRT OCR。

翻译相关用例全部 monkeypatch llm.chat，不联网；OCR 集成用例无 winrt 时自动 skip。
"""

import pytest

from quicktranslate.qt_compat import QColor, QFont, QImage, QPainter, QRect
from quicktranslate.shot.shot_types import NoTextError, OcrLine, RegionTooLargeError, ShotError

import quicktranslate.llm as llm
import quicktranslate.ocr.ocr_winrt as ocr_winrt
import quicktranslate.shot.screenshot_capture as screenshot_capture
import quicktranslate.shot.shot_pipeline as shot_pipeline

try:  # PyQt6 主线
    from PyQt6.QtGui import QFontDatabase

    _FMT_RGB32 = QImage.Format.Format_RGB32
except ImportError:  # PyQt5 兼容
    from PyQt5.QtGui import QFontDatabase

    _FMT_RGB32 = QImage.Format_RGB32


# ---------------------------------------------------------------- 辅助

def make_line(text, x=0, y=0, width=200, height=20):
    return OcrLine(text=text, rect=QRect(x, y, width, height), height=height)


def make_image(width=200, height=100, color=QColor(255, 255, 255)):
    image = QImage(width, height, _FMT_RGB32)
    image.fill(color)
    return image


def render_mixed():
    """渲染中英混排 PNG：900×260，白底黑字，微软雅黑 20/18px。"""
    font_id = QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    family = families[0] if families else "Microsoft YaHei"
    image = make_image(900, 260)
    painter = QPainter(image)
    painter.setPen(QColor(20, 20, 20))
    painter.setFont(QFont(family, 20))
    painter.drawText(30, 55, "Redis cache penetration prevention")
    painter.drawText(30, 115, "缓存击穿会导致数据库压力骤增")
    painter.setFont(QFont(family, 18))
    painter.drawText(30, 175, "debounce 0.4/2.4 seconds")
    painter.end()
    return image


# ---------------------------------------------------------------- 归一化

def test_normalize_removes_spaces_between_cjk():
    assert shot_pipeline.normalize_line_text("缓 存 击 穿　会 导 致") == "缓存击穿会导致"


def test_normalize_collapses_and_trims_whitespace():
    assert shot_pipeline.normalize_line_text("  Redis   cache\t penetration  ") == "Redis cache penetration"


def test_normalize_lines_merges_soft_hyphen():
    lines = [
        make_line("inter-", 0, 0, 120, 20),
        make_line("national trade", 0, 30, 160, 20),
    ]
    merged = shot_pipeline.normalize_lines(lines)
    assert len(merged) == 1
    assert merged[0].text == "international trade"
    assert merged[0].rect.top() == 0
    assert merged[0].rect.height() == 50


def test_normalize_lines_keeps_uppercase_after_hyphen():
    lines = [make_line("Redis-", 0, 0), make_line("Cache", 0, 30)]
    merged = shot_pipeline.normalize_lines(lines)
    assert len(merged) == 2
    assert merged[0].text == "Redis-"
    assert merged[1].text == "Cache"


def test_merge_fragments_joins_quantifier_and_vertical_chars():
    lines = [
        make_line("57", 0, 0, 20, 16),
        make_line("行", 22, 0, 16, 16),
        make_line("位", 0, 40, 16, 16),
        make_line("置", 0, 58, 16, 16),
        make_line("Name", 300, 40, 50, 16),
        make_line("Type", 300, 80, 50, 16),
    ]
    merged = shot_pipeline.merge_fragments(lines)
    texts = [line.text for line in merged]
    assert "57行" in texts
    assert "位置" in texts
    assert "Name" in texts and "Type" in texts
    assert all("Name Type" != text for text in texts)


def test_merge_fragments_keeps_table_columns_apart():
    lines = [
        make_line("Name", 0, 0, 60, 16),
        make_line("Type", 200, 0, 60, 16),
        make_line("Size", 420, 0, 60, 16),
    ]
    merged = shot_pipeline.merge_fragments(lines)
    assert [line.text for line in merged] == ["Name", "Type", "Size"]


def test_shot_prompt_handles_single_character_labels():
    rule = llm._SHOT_LINES_RULE
    assert "量词" in rule
    assert "行" in rule and "位" in rule
    assert "不要原样保留汉字" in rule


    lines = [make_line("Redis-", 0, 0), make_line("Cache", 0, 30)]
    merged = shot_pipeline.normalize_lines(lines)
    assert [line.text for line in merged] == ["Redis-", "Cache"]


# ---------------------------------------------------------------- 过滤

def test_filter_drops_empty_duplicates_and_noise():
    lines = [
        make_line("", 0, 0),
        make_line("   ", 0, 10),
        make_line("abcdef", 0, 20),
        make_line("aaaaaa", 0, 30),
        make_line("ababab", 0, 40),
        make_line("Redis", 0, 50),
        make_line("redis", 0, 60),
        make_line("12345", 0, 70),
        make_line("!!!", 0, 80),
        make_line("哈哈哈哈", 0, 90),
        make_line("好", 0, 100),
    ]
    kept = [line.text for line in shot_pipeline.filter_lines(lines)]
    assert kept == ["abcdef", "Redis", "12345", "!!!", "好"]


# ---------------------------------------------------------------- 分段

def test_group_paragraphs_uses_median_gap():
    lines = [
        make_line("line one", 0, 0, 200, 20),
        make_line("line two", 0, 22, 200, 20),
        make_line("line three", 0, 80, 200, 20),
    ]
    assert shot_pipeline.group_paragraphs(lines) == [[0, 1], [2]]


def test_group_paragraphs_empty():
    assert shot_pipeline.group_paragraphs([]) == []


def test_build_result_pipeline_and_direction():
    image = make_image()
    lines = [
        make_line("缓 存 击 穿", 10, 0),
        make_line("Redis", 10, 60),
    ]
    result = shot_pipeline.build_result(image, lines)
    assert [line.text for line in result.lines] == ["缓存击穿", "Redis"]
    assert result.direction == "zh2en"
    assert result.paragraphs == [[0], [1]]
    assert result.translated_text == "缓存击穿\n\nRedis"


def test_build_result_english_direction():
    result = shot_pipeline.build_result(make_image(), [make_line("redis cache")])
    assert result.direction == "en2zh"


def test_build_result_file_list_prefers_en2zh():
    """文件名列表只有少量中文，不能被判成中译英。"""
    lines = [
        make_line("名称", 0, 0),
        make_line("QuickTranslate.exe", 0, 24),
        make_line("quick-translate-2.0.0-src.zip", 0, 48),
    ]
    result = shot_pipeline.build_result(make_image(), lines)
    assert result.direction == "en2zh"


# ---------------------------------------------------------------- translate_lines

def test_translate_lines_aligned_json(data_dir, monkeypatch):
    calls = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        calls.append(messages)
        return '["hello","world"]'

    monkeypatch.setattr(llm, "chat", fake_chat)
    out = llm.translate_lines({"model": "m"}, ["你好", "世界"])
    assert out == ["hello", "world"]
    assert len(calls) == 1
    user_payload = calls[0][1]["content"]
    assert '"lines"' in user_payload
    assert "JSON" in calls[0][0]["content"]


def test_translate_lines_replaces_model_meta_commentary(data_dir, monkeypatch):
    """模型把“原文似乎被截断/以下是译文”塞进数组时，不能盖到原文上。"""
    source = "Saw quick-translate on GitHub"

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        return "[\"你好。\", \"The text appears to be truncated. Based on what's given, here's the translation: /ldnru\"]"

    monkeypatch.setattr(llm, "chat", fake_chat)
    out = llm.translate_lines({"model": "m"}, ["Hi there", source], direction="en2zh")
    assert out[0] == "你好。"
    assert out[1] == source


def test_translate_lines_retry_once_after_bad_json(data_dir, monkeypatch):
    replies = ["不是 JSON", '\u0060\u0060\u0060json\n["a", "b"]\n\u0060\u0060\u0060']
    calls = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        calls.append(messages)
        return replies[min(len(calls) - 1, len(replies) - 1)]

    monkeypatch.setattr(llm, "chat", fake_chat)
    out = llm.translate_lines({"model": "m"}, ["甲", "乙"])
    assert out == ["a", "b"]
    assert len(calls) == 2


def test_translate_lines_falls_back_to_each_line(data_dir, monkeypatch):
    calls = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        user = messages[1]["content"]
        calls.append(user)
        if user.lstrip().startswith("{"):
            return '["only-one"]'  # 行数永远不符
        return "T:" + user

    monkeypatch.setattr(llm, "chat", fake_chat)
    out = llm.translate_lines({"model": "m"}, ["甲", "乙"])
    assert out == ["T:甲", "T:乙"]
    assert sum(1 for c in calls if c.lstrip().startswith("{")) == 2  # 批量 + 一次重试


def test_translate_lines_unaligned_raises_with_text(data_dir, monkeypatch):
    def fake_chat(cfg, messages, max_tokens, timeout=None):
        user = messages[1]["content"]
        if user.lstrip().startswith("{"):
            return '["x","y","z"]'
        return ""

    monkeypatch.setattr(llm, "chat", fake_chat)
    with pytest.raises(llm.UnalignedError) as info:
        llm.translate_lines({"model": "m"}, ["甲", "乙"])
    assert "x" in info.value.text


def test_translate_lines_numeric_passthrough(data_dir, monkeypatch):
    sent = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        sent.append(messages[1]["content"])
        return '["hello"]'

    monkeypatch.setattr(llm, "chat", fake_chat)
    out = llm.translate_lines({"model": "m"}, ["12345", "--", "hello"])
    assert out == ["12345", "--", "hello"]
    assert '"hello"' in sent[0]
    assert "12345" not in sent[0]


def test_translate_lines_cache_and_force(data_dir, monkeypatch):
    calls = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        calls.append(messages)
        return '["ok"]'

    monkeypatch.setattr(llm, "chat", fake_chat)
    cfg = {"model": "m"}
    assert llm.translate_lines(cfg, ["你好"]) == ["ok"]
    assert llm.translate_lines(cfg, ["你好"]) == ["ok"]
    assert len(calls) == 1
    assert llm.translate_lines(cfg, ["你好"], force=True) == ["ok"]
    assert len(calls) == 2


def test_translate_lines_auto_direction(data_dir, monkeypatch):
    systems = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        systems.append(messages[0]["content"])
        return '["ok"]'

    monkeypatch.setattr(llm, "chat", fake_chat)
    llm.translate_lines({"model": "m"}, ["缓存击穿"], direction="auto")
    assert "中英词典" in systems[0]


# ---------------------------------------------------------------- run_shot 错误路径

def test_run_shot_no_text(monkeypatch):
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: [])
    with pytest.raises(NoTextError) as info:
        shot_pipeline.run_shot(make_image(), {"shot_ocr_lang": "auto", "shot_ocr_engine": "winrt"})
    assert info.value.result is not None
    assert info.value.result.lines == []


def test_run_shot_splits_large_selection_into_batches(monkeypatch):
    """96 行超过单批 60 行，应自动分两批并合并成等长译文。"""
    many = [make_line("line %d" % i, 0, i * 25)
            for i in range(shot_pipeline.MAX_LINES + 36)]
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: many)
    calls = []

    def fake_translate(cfg, texts, **kwargs):
        calls.append(list(texts))
        return ["T:" + text for text in texts]

    monkeypatch.setattr(llm, "translate_lines", fake_translate)
    result = shot_pipeline.run_shot(
        make_image(200, 3100),
        {"shot_ocr_lang": "auto", "shot_max_lines": 60, "shot_ocr_engine": "winrt"},
    )
    assert len(result.lines) == 96
    assert [len(batch) for batch in calls] == [60, 36]
    assert len(result.translations) == 96
    assert result.translations[0] == "T:line 0"
    assert result.translations[-1] == "T:line 95"
    assert result.aligned is True


def test_run_shot_over_total_cap_attaches_result(monkeypatch):
    many = [make_line("line %d" % i, 0, i * 25)
            for i in range(shot_pipeline.MAX_TOTAL_LINES + 1)]
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: many)
    with pytest.raises(RegionTooLargeError) as info:
        shot_pipeline.run_shot(make_image(200, 7000), {"shot_ocr_lang": "auto", "shot_ocr_engine": "winrt"})
    assert info.value.result is not None
    assert len(info.value.result.lines) == shot_pipeline.MAX_TOTAL_LINES + 1
    assert "241" in str(info.value)


def test_run_shot_translation_failure_keeps_result(monkeypatch):
    lines = [make_line("缓存击穿", 0, 0), make_line("database pressure", 0, 30)]

    def boom(*args, **kwargs):
        raise llm.UnalignedError("未对齐", text="缓存击穿\ndatabase pressure")

    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: lines)
    monkeypatch.setattr(llm, "translate_lines", boom)
    with pytest.raises(llm.UnalignedError) as info:
        shot_pipeline.run_shot(make_image(), {"shot_ocr_lang": "auto", "shot_ocr_engine": "winrt"})
    assert info.value.result.lines
    assert info.value.result.translated_text.startswith("缓存击穿")
    assert info.value.result.aligned is False


def test_run_shot_success_composes_paragraphs(monkeypatch):
    image = make_image(200, 120)
    lines = [make_line("缓存击穿", 0, 0), make_line("cache penetration", 0, 60)]
    monkeypatch.setattr(ocr_winrt, "recognize", lambda *a, **k: lines)
    monkeypatch.setattr(llm, "translate_lines", lambda cfg, texts, **k: ["cache breakdown", "cache penetration"])
    result = shot_pipeline.run_shot(image, {"shot_ocr_lang": "auto", "shot_ocr_engine": "winrt"})
    assert result.translations == ["cache breakdown", "cache penetration"]
    assert result.translated_text == "cache breakdown\n\ncache penetration"
    assert result.aligned is True


# ---------------------------------------------------------------- 截屏

def test_crop_region_clips_out_of_bounds():
    image = make_image(100, 100)
    left = screenshot_capture.crop_region(image, QRect(-10, -10, 50, 50))
    assert (left.width(), left.height()) == (40, 40)
    right = screenshot_capture.crop_region(image, QRect(90, 90, 50, 50))
    assert (right.width(), right.height()) == (10, 10)
    with pytest.raises(ShotError):
        screenshot_capture.crop_region(image, QRect(200, 200, 10, 10))


def test_image_to_png_bytes_and_luma():
    white = make_image(32, 32)
    black = make_image(32, 32, QColor(0, 0, 0))
    assert screenshot_capture.image_to_png_bytes(white).startswith(b"\x89PNG")
    assert screenshot_capture.average_luma(white) > 250
    assert screenshot_capture.average_luma(black) < 5


def test_real_capture_size_matches_virtual_desktop(qapp):
    try:
        geometry = screenshot_capture.virtual_desktop_geometry()
        image = screenshot_capture.capture_desktop()
    except ShotError as e:
        pytest.skip("当前会话无法抓屏：%s" % e)
    assert (image.width(), image.height()) == (geometry.width(), geometry.height())
    assert image.format() == _FMT_RGB32
    assert image.devicePixelRatio() == 1.0
    assert 0.0 <= screenshot_capture.average_luma(image) <= 255.0


# ---------------------------------------------------------------- 真实 OCR 集成

def test_restore_rect_undoes_pad_and_scale():
    assert ocr_winrt._restore_rect(QRect(24, 24, 100, 40), 24, 2.0, 2.0) == QRect(0, 0, 50, 20)


@pytest.mark.skipif(not ocr_winrt.is_available(), reason="WinRT OCR 语言包不可用")
def test_real_ocr_mixed_language(qapp):
    image = render_mixed()
    lines = ocr_winrt.recognize(image, lang="auto")
    assert lines, "真实 OCR 未识别到任何文本"
    joined = "".join("".join(line.text.split()) for line in lines)
    assert "Redis" in joined
    assert "缓存" in joined
    for line in lines:
        assert line.height == line.rect.height() > 0
        assert 0 <= line.rect.x() < image.width()
        assert 0 <= line.rect.y() < image.height()
        assert line.rect.right() <= image.width() + 2
        assert line.rect.bottom() <= image.height() + 2
    redis_line = next(line for line in lines if "Redis" in line.text)
    assert 10 <= redis_line.rect.y() <= 60
    assert redis_line.rect.width() > 150
