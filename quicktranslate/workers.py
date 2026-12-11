# -*- coding: utf-8 -*-
"""后台线程：翻译、详情、截图翻译、连接测试。"""

import copy
import threading

from quicktranslate.qt_compat import QThread, pyqtSignal
from quicktranslate.llm import ChatCanceledError, chat, chat_stream, fetch_detail, translate_text
from quicktranslate.shot.shot_types import ShotCanceledError, ShotError, ShotResult


def _snapshot_cfg(cfg):
    try:
        return copy.deepcopy(cfg) if cfg is not None else {}
    except Exception:
        return dict(cfg or {})


# ---------------------------------------------------------------- 后台线程

class TranslateWorker(QThread):
    done = pyqtSignal(list)
    fail = pyqtSignal(str)

    def __init__(self, cfg, text, force=False, domain="general"):
        super().__init__()
        self.cfg = _snapshot_cfg(cfg)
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
        self.cfg = _snapshot_cfg(cfg)
        self.word = word

    def run(self):
        try:
            self.done.emit(fetch_detail(self.cfg, self.word),
                           str(self.cfg.get("model") or ""))
        except Exception as e:
            self.fail.emit(str(e))


# ---------------------------------------------------------------- 截图翻译

class ShotWorker(QThread):
    """截图翻译后台线程：有 lines 时只重译（保留原图与段落），否则走完整 OCR + 翻译链路。"""

    done = pyqtSignal(object)   # ShotResult
    fail = pyqtSignal(str)

    def __init__(self, cfg, image=None, lines=None, direction="", force=False):
        super().__init__()
        self.cfg = _snapshot_cfg(cfg)
        self.image = image
        self.lines = list(lines or [])
        self.direction = direction
        self.force = force
        self._paragraphs = None
        self._engine = ""
        self._cancel_event = threading.Event()

    def set_source_meta(self, paragraphs=None, engine=""):
        """附带已有结果的段落分组与 OCR 引擎名，重译时避免重复跑归一化/过滤。"""
        self._paragraphs = list(paragraphs) if paragraphs is not None else None
        self._engine = str(engine or "")

    def cancel(self):
        """标记当前任务已取消，后续分批请求与 UI 信号发送都会跳过。"""
        self._cancel_event.set()

    def is_canceled(self):
        return self._cancel_event.is_set()

    def _run_translate_only(self):
        """重译：已有 OCR 行，只调翻译（保留原图、段落分组和引擎信息）。"""
        from quicktranslate.shot.shot_pipeline import (
            _detect_direction, build_result, compose_text, group_paragraphs, translate_texts,
        )
        from quicktranslate.qt_compat import QImage

        image = self.image if self.image is not None else QImage()
        if self._paragraphs is not None:
            lines = list(self.lines)
            paragraphs = list(self._paragraphs) or group_paragraphs(lines)
            texts_for_dir = "\n".join(line.text for line in lines)
            result = ShotResult(
                image=image,
                lines=lines,
                translations=[],
                direction=self.direction or _detect_direction(texts_for_dir),
                engine=self._engine or "winrt",
                paragraphs=paragraphs,
                translated_text=compose_text(lines, [], paragraphs),
                aligned=True,
            )
        else:
            result = build_result(image, list(self.lines))
            if self._engine:
                result.engine = self._engine

        texts = [line.text for line in result.lines]
        direction = self.direction or result.direction or _detect_direction("\n".join(texts))
        try:
            translations = translate_texts(
                self.cfg, texts, direction=direction, force=self.force,
                cancel_event=self._cancel_event)
        except ShotCanceledError:
            raise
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
        result.translated_text = compose_text(result.lines, result.translations, result.paragraphs)
        return result

    def _ocr_only_result(self):
        """翻译失败时重跑一次纯 OCR，保住可重译的原文。"""
        from quicktranslate.ocr.ocr_engine import recognize
        from quicktranslate.shot.shot_pipeline import build_result

        lines, engine = recognize(self.image, self.cfg)
        return build_result(self.image, lines, engine=engine)

    def _emit_error(self, err):
        """有 OCR 结果就交给卡片（可重译），没有才退回一次性错误提示。"""
        if self.is_canceled():
            return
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
            if self.is_canceled():
                return
            if self.lines:
                result = self._run_translate_only()
                if not self.is_canceled():
                    self.done.emit(result)
                return

            if self.image is not None:
                from quicktranslate.shot.shot_pipeline import run_shot
                try:
                    try:
                        result = run_shot(
                            self.image, self.cfg, force=self.force,
                            cancel_event=self._cancel_event)
                    except TypeError:
                        # 兼容测试里 monkeypatch 成 3 参数签名的 fake_run_shot
                        result = run_shot(self.image, self.cfg, force=self.force)
                except ShotCanceledError:
                    return
                except Exception as err:
                    if self.is_canceled():
                        return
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
                        if not self.is_canceled():
                            self.fail.emit(str(err))
                        return
                    try:
                        result.error = str(err)
                    except Exception:
                        pass
                if not self.is_canceled():
                    self.done.emit(result)
                return

            result = self._run_translate_only()
            if not self.is_canceled():
                self.done.emit(result)
        except ShotCanceledError:
            return
        except Exception as err:
            self._emit_error(err)


class TestWorker(QThread):
    done = pyqtSignal(str)
    fail = pyqtSignal(str)

    def __init__(self, cfg, use_chat=False):
        super().__init__()
        self.cfg = _snapshot_cfg(cfg)
        self.use_chat = bool(use_chat)

    def run(self):
        try:
            messages = [{"role": "user", "content": "只回复 OK"}]
            if self.use_chat:
                self.done.emit(chat_stream(self.cfg, messages, max_tokens=16, timeout=12))
            else:
                self.done.emit(chat(self.cfg, messages, max_tokens=8, timeout=12))
        except Exception as e:
            self.fail.emit(str(e))


class ChatWorker(QThread):
    """流式多模态对话后台线程，支持中途取消。"""

    delta = pyqtSignal(str)
    done = pyqtSignal(str)
    fail = pyqtSignal(str)
    canceled = pyqtSignal()

    def __init__(self, cfg, messages, max_tokens=None, timeout=None, session_id=""):
        super().__init__()
        self.cfg = _snapshot_cfg(cfg)
        self.messages = list(messages or [])
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.session_id = str(session_id or "")
        self._cancel_event = threading.Event()

    def cancel(self):
        self._cancel_event.set()

    def is_canceled(self):
        return self._cancel_event.is_set()

    def _on_delta(self, chunk):
        if not self.is_canceled() and chunk:
            self.delta.emit(chunk)

    def run(self):
        try:
            full = chat_stream(
                self.cfg,
                self.messages,
                max_tokens=self.max_tokens,
                timeout=self.timeout,
                cancel_event=self._cancel_event,
                on_delta=self._on_delta,
                session_id=self.session_id,
            )
            if self.is_canceled():
                self.canceled.emit()
                return
            self.done.emit(full)
        except ChatCanceledError:
            self.canceled.emit()
        except Exception as e:
            if self.is_canceled():
                self.canceled.emit()
                return
            self.fail.emit(str(e))
