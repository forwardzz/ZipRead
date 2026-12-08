# -*- coding: utf-8 -*-
"""pytest 公共配置：把仓库根加入 sys.path，重定向数据目录，GUI 走 offscreen。

必须在导入 qt 之前设置 QT_DATA_DIR —— qt.DATA_DIR 是模块级常量。
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# GUI 测试不弹窗；数据写到临时目录，绝不碰真实的 %APPDATA%\QuickTranslate
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_DATA_DIR"] = tempfile.mkdtemp(prefix="quicktranslate-tests-")

import pytest  # noqa: E402


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """每个用例独立的配置/历史/缓存目录。"""
    import qt

    monkeypatch.setattr(qt, "DATA_DIR", tmp_path)
    monkeypatch.setattr(qt, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(qt, "HISTORY_PATH", tmp_path / "history.jsonl")
    monkeypatch.setattr(qt, "CACHE_PATH", tmp_path / "detail_cache.json")
    monkeypatch.setattr(qt, "TRANSLATE_CACHE_PATH", tmp_path / "translate_cache.json")
    monkeypatch.setattr(qt, "LOG_PATH", tmp_path / "app.log")
    return tmp_path


@pytest.fixture()
def fake_chat(monkeypatch):
    """替换网络请求，返回固定候选文本并记录调用。"""
    import qt

    calls = []

    def _chat(cfg, messages, max_tokens, timeout=None):
        calls.append({"cfg": dict(cfg), "messages": [dict(m) for m in messages]})
        return "\n".join(["debounce", "jitter", "anti-bounce"])

    monkeypatch.setattr(qt, "chat", _chat)
    return calls


@pytest.fixture(scope="session")
def qapp():
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app
