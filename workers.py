# -*- coding: utf-8 -*-
"""后台线程：翻译、详情、连接测试。"""

from qt_compat import QThread, pyqtSignal
from llm import chat, fetch_detail, translate_text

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
