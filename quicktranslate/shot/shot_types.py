# -*- coding: utf-8 -*-
"""截图翻译共享数据类型与错误。

本模块只放数据结构和异常，不放业务逻辑，供 screenshot_capture / ocr_winrt /
shot_pipeline / shot_overlay / shot_window / shot_controller / workers 共同引用，
避免循环导入。
"""

from dataclasses import dataclass, field

from quicktranslate.qt_compat import QImage, QRect


class ShotError(Exception):
    """截图翻译可预期错误：message 直接展示给用户。"""


class ShotCanceledError(ShotError):
    """截图翻译在执行过程中被用户取消或被新选区取代。"""


class OcrError(ShotError):
    """OCR 失败（引擎异常、系统调用失败等）。"""


class OcrUnavailableError(OcrError):
    """系统没有可用的 OCR 引擎或语言包。"""


class NoTextError(ShotError):
    """选区内没有识别到可用文字。"""


class RegionTooLargeError(ShotError):
    """选区文字过多，超出单次上限。"""


@dataclass
class OcrLine:
    """一行 OCR 结果。rect 为物理像素，相对选区左上角。"""

    text: str
    rect: QRect
    height: int = 0
    confidence: float = 1.0  # WinRT 不返回置信度，占位保持接口稳定

    @property
    def x(self):
        return self.rect.x()

    @property
    def y(self):
        return self.rect.y()


@dataclass
class ShotResult:
    """一次截图翻译的完整结果。"""

    image: QImage
    lines: list = field(default_factory=list)
    translations: list = field(default_factory=list)
    direction: str = ""
    engine: str = "winrt"
    paragraphs: list = field(default_factory=list)  # 行索引分组，如 [[0,1],[2]]
    translated_text: str = ""
    aligned: bool = True
    error: str = ""

    def original_text(self):
        """按行拼接的原文，供复制原文/重译。"""
        return "\n".join(line.text for line in self.lines)

    def has_translation(self):
        return bool(self.translated_text) or any(self.translations)
