# -*- coding: utf-8 -*-
"""后台线程：翻译、详情、连接测试。"""

from qt_compat import QThread, pyqtSignal
from llm import chat, fetch_detail, translate_text
from shot_types import ShotError

# ---------------------------------------------------------------- 后台线程

class TranslateWorker(QThread):
    done = pyqtSignal(list)
    fail = pyqtSignal(str)

    def __init__(self, cfg, text, force=False, domain="general"):
        super().__init__()
        self.cfg = cfg
        self.text = text
        self.force = force
        self.domain = domain

    def run(self):
        try:
            self.done.emit(translate_text(self.cfg, self.text, self.domain, force=self.force))
        except Exception as e:
            self.fail.emit(str(e))


class DetailWorker(QThread):
    done = pyqtSignal(dict, str)
    fail = pyqtSignal(str)

    def __init__(self, cfg, word):
        super().__init__()
        self.cfg = cfg
        self.word = word

    def run(self):
        try:
            self.done.emit(fetch_detail(self.cfg, self.word),
                           str(self.cfg.get("model") or ""))
        except Exception as e:
            self.fail.emit(str(e))



# ---------------------------------------------------------------- 截图翻译

def _compose_translations(result, translations):
    """按段落分组把逐行译文拼成整段文本，段落间空一行。"""
    if not translations:
        return ""
    paragraphs = [p for p in (result.paragraphs or []) if p]
    if not paragraphs:
        return "\n".join(translations)
    chunks = []
    for para in paragraphs:
        chunk = "\n".join(translations[i] for i in para if 0 <= i < len(translations))
        if chunk:
            chunks.append(chunk)
    return "\n\n".join(chunks) if chunks else "\n".join(translations)


class ShotWorker(QThread):
    """截图翻译后台线程：image 走完整链路，lines 只重译（不碰 UI）。"""

    done = pyqtSignal(object)   # ShotResult
    fail = pyqtSignal(str)

    def __init__(self, cfg, image=None, lines=None, direction="", force=False):
        super().__init__()
        self.cfg = cfg
        self.image = image
        self.lines = list(lines or [])
        self.direction = direction
        self.force = force

    def _run_translate_only(self):
        """重译：已有 OCR 行，只调翻译（同样按单批上限分批）。"""
        from shot_pipeline import build_result, translate_texts
        from qt_compat import QImage

        image = self.image if self.image is not None else QImage()
        result = build_result(image, list(self.lines))
        texts = [line.text for line in result.lines]
        direction = self.direction or result.direction or "auto"
        try:
            translations = translate_texts(
                self.cfg, texts, direction=direction, force=self.force)
        except Exception as err:
            result.translations = []
            result.translated_text = getattr(err, "text", "") or result.original_text()
            result.aligned = False
            err.result = result
            raise
        result.translations = list(translations)
        if direction != "auto":
            result.direction = direction
        result.aligned = len(translations) == len(texts)
        result.translated_text = _compose_translations(result, result.translations)
        return result

    def _ocr_only_result(self):
        """翻译失败时重跑一次纯 OCR，保住可重译的原文。"""
        from ocr_engine import recognize
        from shot_pipeline import build_result

        lines, engine = recognize(self.image, self.cfg)
        return build_result(self.image, lines, engine=engine)

    def _emit_error(self, err):
        """有 OCR 结果就交给卡片（可重译），没有才退回一次性错误提示。"""
        partial = getattr(err, "result", None)
        if partial is not None:
            try:
                partial.error = str(err)
            except Exception:
                pass
            self.done.emit(partial)
            return
        self.fail.emit(str(err))

    def run(self):
        try:
            if self.image is not None:
                from shot_pipeline import run_shot
                try:
                    result = run_shot(self.image, self.cfg, force=self.force)
                except Exception as err:
                    partial = getattr(err, "result", None)
                    if partial is not None:
                        self._emit_error(err)
                        return
                    if isinstance(err, ShotError):
                        self.fail.emit(str(err))
                        return
                    # 翻译失败（无 Key/超时/未对齐等）：重跑纯 OCR 保住原文，允许重译。
                    try:
                        result = self._ocr_only_result()
                    except Exception:
                        self.fail.emit(str(err))
                        return
                    try:
                        result.error = str(err)
                    except Exception:
                        pass
                self.done.emit(result)
                return

            result = self._run_translate_only()
            self.done.emit(result)
        except Exception as err:
            self._emit_error(err)


class TestWorker(QThread):
    done = pyqtSignal(str)
    fail = pyqtSignal(str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg

    def run(self):
        try:
            self.done.emit(chat(self.cfg, [{"role": "user", "content": "只回复 OK"}],
                                max_tokens=8, timeout=12))
        except Exception as e:
            self.fail.emit(str(e))
