# -*- coding: utf-8 -*-
"""OCR 引擎调度：默认 RapidOCR（PP-OCRv6 tiny），不可用时回退 Windows OCR。"""

import quicktranslate.config_store as config_store
import quicktranslate.ocr.ocr_rapid as ocr_rapid
import quicktranslate.ocr.ocr_winrt as ocr_winrt

ENGINE_RAPID = "rapid"
ENGINE_WINRT = "winrt"
ENGINE_AUTO = "auto"
ENGINE_CHOICES = (ENGINE_RAPID, ENGINE_WINRT, ENGINE_AUTO)
DEFAULT_ENGINE = ENGINE_RAPID


def preferred(cfg) -> str:
    value = str((cfg or {}).get("shot_ocr_engine") or DEFAULT_ENGINE).strip().lower()
    return value if value in ENGINE_CHOICES else DEFAULT_ENGINE


def recognize(image, cfg):
    """按配置识别截图，返回 (OcrLine 列表, 实际使用的引擎名)。

    默认 RapidOCR；依赖缺失或识别失败时回退 Windows OCR，保证截图翻译仍可用。
    """
    cfg = cfg or {}
    lang = cfg.get("shot_ocr_lang") or "auto"
    upscale = bool(cfg.get("shot_upscale_small", True))
    engine = preferred(cfg)

    if engine == ENGINE_WINRT:
        return ocr_winrt.recognize(image, lang=lang, upscale_small=upscale), ENGINE_WINRT

    if engine in (ENGINE_RAPID, ENGINE_AUTO):
        if ocr_rapid.is_available():
            try:
                lines = ocr_rapid.recognize(image, lang=lang, upscale_small=upscale)
                return lines, ENGINE_RAPID
            except ocr_rapid.OcrUnavailableError:
                pass
            except Exception as exc:
                config_store.log("RapidOCR 识别失败，回退 Windows OCR：%s" % exc)
        elif engine == ENGINE_AUTO:
            config_store.log("RapidOCR 不可用，使用 Windows OCR")
        else:
            config_store.log("RapidOCR 不可用，回退 Windows OCR")

    return ocr_winrt.recognize(image, lang=lang, upscale_small=upscale), ENGINE_WINRT
