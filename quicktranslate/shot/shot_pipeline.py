# -*- coding: utf-8 -*-
"""截图翻译流水线：OCR 文本归一化 → 过滤 → 分段 → 方向判定 → 翻译 → ShotResult。

坐标与文本规则见 docs/截图翻译实现任务书.md 第 3 节：
- 汉字之间因 OCR 产生的空格必须去掉；
- 行尾连字符与下一行小写字母开头的单词合并；
- 过滤空行、空间重叠的重复行、低信息量行，保留表格中不同位置的相同单元格与纯数字/符号行；
- 段落按行框中位高度 1.6 倍的行间距切分；
- 单批最多 60 行 / 4000 字，超出自动分批翻译；单次选区硬上限 240 行 / 16000 字。
"""

import re

import quicktranslate.llm as llm
import quicktranslate.ocr.ocr_engine as ocr_engine
from quicktranslate.qt_compat import QImage
from quicktranslate.shot.shot_layout import join_fragment as _join_fragment
from quicktranslate.shot.shot_layout import median as _median
from quicktranslate.shot.shot_layout import rect_overlap_ratio
from quicktranslate.shot.shot_types import (
    NoTextError, OcrLine, RegionTooLargeError, ShotCanceledError, ShotError, ShotResult,
)

MAX_LINES = 60
MAX_CHARS = 4000
MAX_TOTAL_LINES = MAX_LINES * 4
MAX_TOTAL_CHARS = MAX_CHARS * 4
GAP_RATIO = 1.6
DUPLICATE_OVERLAP_RATIO = 0.4

_CJK_RANGES = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_CJK_RE = re.compile("[%s]" % _CJK_RANGES)
_CJK_GAP_RE = re.compile("(?<=[%s])[ \t\u3000]+(?=[%s])" % (_CJK_RANGES, _CJK_RANGES))
_SPACE_RE = re.compile(r"[ \t\u3000]+")
_SOFT_HYPHEN_RE = re.compile(r"[A-Za-z]-$")


def has_cjk(text):
    return bool(_CJK_RE.search(text or ""))


def normalize_line_text(text: str) -> str:
    """去汉字之间的空格、压缩连续空白、去首尾空白。"""
    value = str(text or "").replace("\u200b", "")
    value = _CJK_GAP_RE.sub("", value)
    value = _SPACE_RE.sub(" ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _merge_hyphen(prev, nxt):
    """行尾 "word-" + 下一行小写开头 → 合并为一行（需垂直邻近，避免跨列误拼）。"""
    if not prev.text.endswith("-") or not _SOFT_HYPHEN_RE.search(prev.text):
        return None
    if not nxt.text or not ("a" <= nxt.text[0] <= "z"):
        return None
    prev_h = max(1, prev.height or prev.rect.height())
    nxt_h = max(1, nxt.height or nxt.rect.height())
    line_h = max(prev_h, nxt_h)
    if nxt.rect.top() < prev.rect.top():
        return None
    if nxt.rect.top() - prev.rect.bottom() - 1 > max(24.0, line_h * 2.5):
        return None
    text = prev.text[:-1] + nxt.text
    rect = prev.rect.united(nxt.rect)
    return OcrLine(text=text, rect=rect, height=line_h,
                   confidence=min(prev.confidence, nxt.confidence))


def normalize_lines(lines: list[OcrLine]) -> list[OcrLine]:
    """逐行归一化，并合并被软换行拆开的英文单词；返回新列表。"""
    cleaned = []
    for line in lines or []:
        text = normalize_line_text(getattr(line, "text", ""))
        if not text:
            continue
        cleaned.append(OcrLine(text=text, rect=line.rect, height=line.height or line.rect.height(),
                               confidence=line.confidence))
    merged = []
    for current in cleaned:
        if merged:
            combined = _merge_hyphen(merged[-1], current)
            if combined is not None:
                merged[-1] = combined
                continue
        merged.append(current)
    return merged


def _is_single_cjk(text):
    return len(text or "") == 1 and has_cjk(text)


def _merge_pair(first, second, median_height):
    """判断两行碎片是否属于同一段文字；能合就返回合并后的 OcrLine。"""
    a, b = first.rect, second.rect
    same_row = (min(a.bottom(), b.bottom()) - max(a.top(), b.top()) + 1
                >= max(1, min(a.height(), b.height())) * 0.5)
    if same_row:
        if a.center().x() <= b.center().x():
            left, right = first, second
        else:
            left, right = second, first
        gap = right.rect.left() - left.rect.right() - 1
        if gap <= max(5.0, median_height * 0.6):
            text = _join_fragment(left.text, right.text)
            if len(text) <= 120:
                rect = left.rect.united(right.rect)
                return OcrLine(
                    text=text, rect=rect, height=max(left.height, right.height),
                    confidence=min(left.confidence, right.confidence))
    # 竖排/OCR 把一个词拆成上下两个单字（如“位”“置”）时也合并，
    # 但要求水平方向基本对齐，避免把相邻两列拼成一句。
    if _is_single_cjk(first.text) or _is_single_cjk(second.text):
        overlap = (min(a.right(), b.right()) - max(a.left(), b.left()) + 1)
        if overlap >= max(1, min(a.width(), b.width())) * 0.5:
            top, bottom = (first, second) if a.center().y() <= b.center().y() else (second, first)
            vertical_gap = bottom.rect.top() - top.rect.bottom() - 1
            if vertical_gap <= max(4.0, median_height * 0.6):
                text = top.text + bottom.text
                if len(text) <= 120:
                    rect = top.rect.united(bottom.rect)
                    return OcrLine(
                        text=text, rect=rect, height=max(top.height, bottom.height),
                        confidence=min(top.confidence, bottom.confidence))
    return None


def merge_fragments(lines: list[OcrLine]) -> list[OcrLine]:
    """合并同一行被 OCR 切碎的片段，以及被拆成上下单字的词。

    表格相邻列之间通常有明显水平间距，不会在这里被误合并；只有间距小于
    约半个字高的碎片才会拼接，保证「57」和「行」能作为一行送翻。
    """
    items = list(lines or [])
    if len(items) < 2:
        return items
    heights = [max(1, line.height or line.rect.height()) for line in items]
    median_height = _median(heights) or 1.0
    groups = []
    for index, line in enumerate(items):
        merged = None
        for group in groups:
            combined = _merge_pair(group["line"], line, median_height)
            if combined is not None:
                merged = (group, combined)
                break
        if merged is None:
            groups.append({"line": line, "first": index})
            continue
        group, combined = merged
        group["line"] = combined
    groups.sort(key=lambda group: group["first"])
    return [group["line"] for group in groups]


def _repeat_ratio(text):
    counts = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    return max(counts.values()) / float(len(text)) if counts else 0.0


def _is_noise(text):
    """低信息量行：唯一字符 ≤2 且长度 ≥5，或单字重复率 >60%。只看含文字的行。"""
    compact = "".join(text.split())
    if not compact:
        return True
    if not (has_cjk(compact) or any(ch.isalpha() for ch in compact)):
        return False  # 纯数字/符号保留
    if len(compact) >= 5 and len(set(compact)) <= 2:
        return True
    if len(compact) >= 4 and _repeat_ratio(compact) > 0.6:
        return True
    return False


def _is_spatial_duplicate(rect, seen_rects):
    """仅当两行在空间上明显重叠时才视为重复识别，避免误删表格中不同行的相同单元格。"""
    for prev in seen_rects:
        if rect.isEmpty() and prev.isEmpty():
            if rect == prev:
                return True
            continue
        if rect_overlap_ratio(rect, prev) >= DUPLICATE_OVERLAP_RATIO:
            return True
    return False


def filter_lines(lines: list[OcrLine]) -> list[OcrLine]:
    """去空、去空间重叠重复行（忽略空白与大小写）、去低信息量行；保持原顺序。"""
    kept = []
    seen_rects = {}
    for line in lines or []:
        text = normalize_line_text(getattr(line, "text", ""))
        if not text:
            continue
        if _is_noise(text):
            continue
        key = "".join(text.split()).casefold()
        rects = seen_rects.get(key)
        if rects and _is_spatial_duplicate(line.rect, rects):
            continue
        seen_rects.setdefault(key, []).append(line.rect)
        kept.append(line if line.text == text else
                    OcrLine(text=text, rect=line.rect, height=line.height or line.rect.height(),
                            confidence=line.confidence))
    return kept


def group_paragraphs(lines: list[OcrLine], gap_ratio: float = GAP_RATIO) -> list[list[int]]:
    """按行间距切段，返回每段的行下标列表。"""
    if not lines:
        return []
    heights = [line.height or line.rect.height() for line in lines]
    median_height = _median(heights) or 1.0
    threshold = max(1.0, median_height * float(gap_ratio))
    row_tol = max(4.0, median_height * 0.5)
    paragraphs = [[0]]
    for index in range(1, len(lines)):
        prev = lines[index - 1].rect
        current = lines[index].rect
        gap = current.top() - prev.bottom() - 1
        same_row = abs(current.center().y() - prev.center().y()) <= row_tol
        if gap > threshold or (current.top() < prev.top() and not same_row):
            paragraphs.append([index])
        else:
            paragraphs[-1].append(index)
    return paragraphs


def compose_text(lines, translations, paragraphs):
    """按段落分组把逐行译文（缺译文时回退原文）拼成整段文本，段落间空一行。"""
    def pick(index):
        if translations and index < len(translations) and translations[index]:
            return translations[index]
        return lines[index].text if index < len(lines) else ""

    groups = [p for p in (paragraphs or []) if p]
    if not groups:
        count = len(lines) if lines else len(translations or [])
        groups = [list(range(count))] if count else []
    chunks = []
    for group in groups:
        chunk = "\n".join(pick(index) for index in group if pick(index))
        if chunk:
            chunks.append(chunk)
    return "\n\n".join(chunks)


_compose_text = compose_text


def _detect_direction(text):
    compact = "".join(text.split())
    if not compact:
        return "en2zh"
    cjk = len(_CJK_RE.findall(compact))
    if cjk / float(len(compact)) > 0.3:
        return "zh2en"
    # 文件名/命令列表这类“少量中文 + 大量英文”的选区，默认英→中，
    # 避免把「名称」这类标题当成中文段落而把整段译成英文。
    letters = len(re.findall(r"[A-Za-z]", compact))
    if letters >= max(4, cjk * 2):
        return "en2zh"
    try:
        return llm.detect_direction(text) or "en2zh"
    except Exception:
        return "zh2en" if cjk else "en2zh"


def build_result(image: QImage, lines: list[OcrLine], engine: str = "winrt") -> ShotResult:
    """归一化 → 过滤 → 分段 → 方向 → 填 translated_text（此刻仍是原文）。"""
    cleaned = filter_lines(normalize_lines(lines))
    filtered = filter_lines(merge_fragments(cleaned))
    paragraphs = group_paragraphs(filtered)
    text = "\n".join(line.text for line in filtered)
    result = ShotResult(
        image=image,
        lines=filtered,
        translations=[],
        direction=_detect_direction(text),
        engine=engine,
        paragraphs=paragraphs,
        translated_text=compose_text(filtered, [], paragraphs),
        aligned=True,
    )
    return result


def _max_batch_lines(cfg):
    try:
        value = int((cfg or {}).get("shot_max_lines") or MAX_LINES)
    except (TypeError, ValueError):
        value = MAX_LINES
    return max(1, min(MAX_TOTAL_LINES, value))


def _chunk_ranges(texts, max_lines, max_chars):
    """按行数/字数把文本切成连续批次；单行超长时独占一批。"""
    chunks = []
    start = 0
    total = len(texts)
    while start < total:
        end = start
        chars = 0
        while end < total:
            text_len = len(texts[end])
            if end > start and (end - start >= max_lines or chars + text_len > max_chars):
                break
            chars += text_len
            end += 1
        if end == start:
            end += 1
        chunks.append((start, end))
        start = end
    return chunks


def _check_canceled(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise ShotCanceledError("截图翻译已取消")


def translate_texts(cfg, texts, direction="auto", force=False, max_lines=None,
                    cancel_event=None):
    """分批翻译并合并结果，保持输出与输入等长。

    shot_max_lines 是单批上限，不是选区硬上限；超过时按行切片，
    每批都保持同一翻译方向，缓存键仍由 llm.translate_lines 按批生成。
    """
    texts = list(texts or [])
    if not texts:
        return []
    batch_lines = _max_batch_lines(cfg) if max_lines is None else max(1, int(max_lines))
    batch_lines = min(batch_lines, MAX_TOTAL_LINES)
    translations = []
    for start, end in _chunk_ranges(texts, batch_lines, MAX_CHARS):
        _check_canceled(cancel_event)
        batch = texts[start:end]
        kwargs = {"direction": direction, "force": force}
        if cancel_event is not None:
            kwargs["cancel_event"] = cancel_event
        part = llm.translate_lines(cfg, batch, **kwargs)
        _check_canceled(cancel_event)
        if len(part) != len(batch):
            raise llm.UnalignedError(
                "译文与原文行数不一致，请重试", text="\n".join(part))
        translations.extend(part)
    return translations


def _is_nearly_black(image):
    try:
        import quicktranslate.shot.screenshot_capture as screenshot_capture
        return screenshot_capture.average_luma(image) < 3.0
    except Exception:
        return False


def run_shot(image: QImage, cfg: dict, force: bool = False,
             cancel_event=None) -> ShotResult:
    """OCR + 组装 + 分批翻译。错误保留 result 并挂在异常的 .result 上抛出。"""
    if image is None or image.isNull():
        raise ShotError("截图图像为空")
    _check_canceled(cancel_event)
    cfg = cfg or {}
    raw_lines, engine = ocr_engine.recognize(image, cfg)
    _check_canceled(cancel_event)
    result = build_result(image, raw_lines, engine=engine)
    if not result.lines:
        msg = (
            "选区画面全黑（可能受防截屏保护），请换个窗口或重新框选"
            if _is_nearly_black(image)
            else "未识别到文字，请重新框选"
        )
        err = NoTextError(msg)
        err.result = result
        raise err
    total_lines = len(result.lines)
    total_chars = len(result.original_text())
    if total_lines > MAX_TOTAL_LINES or total_chars > MAX_TOTAL_CHARS:
        err = RegionTooLargeError(
            "选区文字过多（%d 行 / %d 字），单次最多 %d 行 / %d 字，请缩小范围"
            % (total_lines, total_chars, MAX_TOTAL_LINES, MAX_TOTAL_CHARS)
        )
        err.result = result
        raise err

    texts = [line.text for line in result.lines]
    try:
        translations = translate_texts(
            cfg, texts, direction=result.direction, force=force,
            max_lines=_max_batch_lines(cfg), cancel_event=cancel_event)
    except ShotCanceledError:
        raise
    except llm.UnalignedError as e:
        result.translations = []
        result.translated_text = getattr(e, "text", "") or ""
        result.aligned = False
        e.result = result
        raise
    except Exception as e:
        result.translations = []
        result.translated_text = result.original_text()
        result.aligned = False
        e.result = result
        raise

    result.translations = list(translations)
    result.translated_text = compose_text(result.lines, result.translations, result.paragraphs)
    result.aligned = len(result.translations) == len(result.lines)
    return result
