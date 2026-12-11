# -*- coding: utf-8 -*-
"""LLM 对话与无 OCR 截图注入测试（全离线：mock HTTP / 截屏 / 热键）。"""

import io
import json
import threading
import urllib.error

import pytest

qt = pytest.importorskip("qt")
chat_window = pytest.importorskip("quicktranslate.ui.chat_window")
config_store = pytest.importorskip("quicktranslate.config_store")
llm = pytest.importorskip("quicktranslate.llm")
main_window = pytest.importorskip("quicktranslate.ui.main_window")
screenshot_capture = pytest.importorskip("quicktranslate.shot.screenshot_capture")
shot_pipeline = pytest.importorskip("quicktranslate.shot.shot_pipeline")
win_platform = pytest.importorskip("quicktranslate.win_platform")
workers = pytest.importorskip("quicktranslate.workers")

from quicktranslate.qt_compat import QColor, QImage, QObject, QRect, pyqtSignal  # noqa: E402

try:
    from PyQt6.QtGui import QKeyEvent  # noqa: E402
    from PyQt6.QtTest import QTest  # noqa: E402
    _FMT_RGB32 = QImage.Format.Format_RGB32
except ImportError:
    from PyQt5.QtGui import QKeyEvent  # noqa: E402
    from PyQt5.QtTest import QTest  # noqa: E402
    _FMT_RGB32 = QImage.Format.Format_RGB32


def _make_image(width=320, height=200, color=QColor(50, 90, 140)):
    img = QImage(width, height, _FMT_RGB32)
    img.fill(color)
    return img


class _FakeOverlay(QObject):
    selected = pyqtSignal(QRect)
    canceled = pyqtSignal()
    selection_started = pyqtSignal()
    selection_aborted = pyqtSignal()
    original_toggled = pyqtSignal()

    instances = []

    def __init__(self, frozen, parent=None):
        super().__init__(parent)
        self.frozen = frozen
        self.started = False
        self.closed = False
        self.hints = []
        self._done = False
        _FakeOverlay.instances.append(self)

    def start(self):
        self.started = True

    def set_hint(self, text):
        self.hints.append(str(text or ""))

    def close(self):
        self.closed = True


class _FakeSseResponse:
    def __init__(self, lines, content_type="text/event-stream"):
        self._lines = list(lines)
        self._idx = 0
        self.headers = {"Content-Type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def readline(self):
        if self._idx >= len(self._lines):
            return b""
        line = self._lines[self._idx]
        self._idx += 1
        return line

    def read(self):
        return b"".join(self._lines)


@pytest.fixture()
def win(qapp, data_dir, monkeypatch):
    monkeypatch.setattr(win_platform, "register_hotkey",
                        lambda combo, hotkey_id=None: True)
    monkeypatch.setattr(win_platform, "unregister_hotkey",
                        lambda hotkey_id=None: None)
    w = qt.MainWindow(qt.load_config())
    yield w
    if w._chat_window is not None:
        w._chat_window.shutdown()
        w._chat_window.hide()
        w._chat_window.deleteLater()
    w.hide()
    w.deleteLater()


# ---------------------------------------------------------------- 配置与持久化

def test_chat_config_defaults_to_opencode_deepseek():
    cfg = qt._merge_config({})
    assert cfg["hotkey_chat"] == "Alt+C"
    assert cfg["chat"]["provider"] == "opencode"
    assert cfg["chat"]["base_url"] == "https://opencode.ai/zen/go/v1"
    assert cfg["chat"]["model"] == "deepseek-v4.1-flash"
    assert cfg["chat"]["params"] == {"reasoning_effort": "none"}
    assert cfg["chat"]["reuse_opencode_auth"] is True


def test_chat_api_key_dpapi_roundtrip_and_corrupt_degrades(data_dir):
    cfg = qt._merge_config({"api_key": "sk-trans"})
    cfg["chat"]["api_key"] = "sk-chat-secret"
    qt.save_config(cfg)

    raw = json.loads(qt.CONFIG_PATH.read_text(encoding="utf-8"))
    assert raw["chat"]["api_key"].startswith("dpapi:")
    assert "sk-chat-secret" not in raw["chat"]["api_key"]

    loaded = qt.load_config()
    assert loaded["chat"]["api_key"] == "sk-chat-secret"
    assert "_key_error" not in loaded

    raw["chat"]["api_key"] = "dpapi:not_valid_cipher"
    qt.CONFIG_PATH.write_text(json.dumps(raw), encoding="utf-8")
    degraded = qt.load_config()
    assert degraded["chat"]["api_key"] == ""
    assert "对话服务商" in degraded.get("_key_error", "")


def test_chat_history_persistence_excludes_pixels(data_dir):
    qt.append_chat_message("user", "看看这张图", image_count=2)
    qt.append_chat_message("assistant", "图里是一个按钮", model="deepseek-v4.1-flash")

    items = qt.load_chat_history()
    assert len(items) == 2
    assert items[0]["role"] == "user"
    assert items[0]["image_count"] == 2
    assert items[1]["role"] == "assistant"
    assert items[1]["model"] == "deepseek-v4.1-flash"

    raw = qt.CHAT_HISTORY_PATH.read_text(encoding="utf-8")
    assert "data:image" not in raw
    assert "base64" not in raw

    qt.clear_chat_history()
    assert qt.load_chat_history() == []


# ---------------------------------------------------------------- 凭据复用与流式多模态

def test_resolve_chat_provider_reuses_opencode_from_fallback():
    cfg = qt._merge_config({
        "provider": "dashscope",
        "api_key": "sk-dash",
        "fallback": {
            "enabled": False,
            "provider": "opencode",
            "api_key": "sk-opencode-fb",
            "base_url": "https://opencode.ai/zen/go/v1",
            "model": "deepseek-v4.1-flash",
            "extra_headers": {"x-opencode-session": "ses_fb_123"},
        },
    })
    resolved = qt.resolve_chat_provider(cfg)
    assert resolved is not None
    assert resolved["provider"] == "opencode"
    assert resolved["api_key"] == "sk-opencode-fb"
    assert resolved["model"] == "deepseek-v4.1-flash"
    assert resolved["extra_headers"]["x-opencode-session"] == "ses_fb_123"

    # 未填 x-opencode-session 时自动生成客户端会话 ID
    cfg_no_ses = qt._merge_config({})
    cfg_no_ses["chat"]["api_key"] = "sk-only-key"
    auto_resolved = qt.resolve_chat_provider(cfg_no_ses)
    assert auto_resolved["extra_headers"]["x-opencode-session"].startswith("ses_")

    # 传入对话级 session_id 时优先采用
    scoped = qt.resolve_chat_provider(cfg_no_ses, session_id="ses_conv_1")
    assert scoped["extra_headers"]["x-opencode-session"] == "ses_conv_1"

    # Chat 单独填写 Key 时应覆盖复用值
    cfg["chat"]["api_key"] = "sk-chat-own"
    cfg["chat"]["extra_headers"] = {"x-opencode-session": "ses_own_999"}
    overridden = qt.resolve_chat_provider(cfg)
    assert overridden["api_key"] == "sk-chat-own"
    assert overridden["extra_headers"]["x-opencode-session"] == "ses_own_999"


def test_build_chat_messages_limits_image_turns_and_handles_disk_history():
    turns = [
        {"role": "user", "text": "", "image_count": 1, "image_urls": []},  # 从磁盘恢复
        {"role": "assistant", "text": "旧回复"},
        {"role": "user", "text": "图1", "image_urls": ["data:image/png;base64,AAA"]},
        {"role": "assistant", "text": "答1"},
        {"role": "user", "text": "图2", "image_urls": ["data:image/png;base64,BBB"]},
        {"role": "assistant", "text": "答2"},
        {"role": "user", "text": "图3", "image_urls": ["data:image/png;base64,CCC"]},
    ]
    msgs = qt.build_chat_messages(turns, system_prompt="简洁回答", max_image_turns=2)
    assert msgs[0] == {"role": "system", "content": "简洁回答"}
    assert msgs[1] == {"role": "user", "content": "[附图 ×1]"}
    assert msgs[3] == {"role": "user", "content": "图1"}  # 仅保留最近 2 轮图片载荷
    assert isinstance(msgs[5]["content"], list)
    assert msgs[5]["content"][1]["image_url"]["url"] == "data:image/png;base64,BBB"
    assert isinstance(msgs[7]["content"], list)
    assert msgs[7]["content"][1]["image_url"]["url"] == "data:image/png;base64,CCC"


def test_prepare_image_data_url_scales_large_image(qapp):
    big = _make_image(2400, 1200)
    url = qt.prepare_image_data_url(big, max_edge=800)
    assert url.startswith("data:image/png;base64,")

    import base64
    raw_png = base64.b64decode(url.split(",", 1)[1])
    decoded = QImage.fromData(raw_png, "PNG")
    assert not decoded.isNull()
    assert decoded.width() == 800
    assert decoded.height() == 400


def test_chat_stream_parses_sse_and_supports_cancel(monkeypatch):
    cfg = qt._merge_config({})
    cfg["chat"]["api_key"] = "sk-opencode"
    captured_req = {}

    def fake_urlopen(req, timeout=60):
        captured_req["url"] = req.full_url
        captured_req["body"] = json.loads(req.data.decode("utf-8"))
        captured_req["auth"] = req.headers.get("Authorization")
        return _FakeSseResponse([
            b'data: {"choices":[{"delta":{"content":"\xe4\xbd\xa0"}}]}\n',
            b"\n",
            b'data: {"choices":[{"delta":{"content":"\xe5\xa5\xbd"}}]}\n',
            b"data: [DONE]\n",
        ])

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    deltas = []
    full = qt.chat_stream(
        cfg,
        [{"role": "user", "content": "hi"}],
        on_delta=deltas.append,
    )
    assert full == "你好"
    assert deltas == ["你", "好"]
    assert captured_req["url"] == "https://opencode.ai/zen/go/v1/chat/completions"
    assert captured_req["body"]["model"] == "deepseek-v4.1-flash"
    assert captured_req["body"]["stream"] is True
    assert captured_req["body"]["reasoning_effort"] == "none"
    assert captured_req["auth"] == "Bearer sk-opencode"

    cancel_evt = threading.Event()
    cancel_evt.set()
    with pytest.raises(qt.ChatCanceledError):
        qt.chat_stream(cfg, [{"role": "user", "content": "hi"}], cancel_event=cancel_evt)


def test_chat_stream_surfaces_vision_unsupported_hint(monkeypatch):
    cfg = qt._merge_config({})
    cfg["chat"]["api_key"] = "sk-opencode"

    def fake_urlopen(req, timeout=60):
        raise urllib.error.HTTPError(
            req.full_url,
            400,
            "Bad Request",
            {},
            io.BytesIO(b'{"error":"This model does not support image input"}'),
        )

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(qt.LLMError) as exc_info:
        qt.chat_stream(cfg, [{"role": "user", "content": "hi"}])
    assert "不支持图片输入" in str(exc_info.value)


# ---------------------------------------------------------------- 截图框选注入与分流

def test_shot_controller_capture_only_skips_ocr_and_timer(win, qapp, monkeypatch):
    frozen = _make_image(400, 300)
    cropped = _make_image(120, 90)
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: frozen)
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 100.0)
    monkeypatch.setattr(screenshot_capture, "crop_region", lambda img, rect: cropped)
    monkeypatch.setattr(screenshot_capture, "virtual_desktop_geometry",
                        lambda: QRect(0, 0, 1920, 1080))
    monkeypatch.setattr(main_window, "ScreenshotOverlay", _FakeOverlay)

    ocr_calls = []
    monkeypatch.setattr(shot_pipeline, "run_shot", lambda *a, **kw: ocr_calls.append(a))

    _FakeOverlay.instances.clear()
    got, canceled = [], []
    started = win._shot.start_capture(
        on_captured=got.append,
        on_canceled=lambda: canceled.append(True),
    )
    assert started is True
    assert len(_FakeOverlay.instances) == 1
    overlay = _FakeOverlay.instances[0]
    assert overlay.started is True
    assert "插入对话" in overlay.hints[-1]

    overlay.selected.emit(QRect(10, 10, 120, 90))
    assert got == [cropped]
    assert canceled == []
    assert ocr_calls == []
    assert not win._shot_timer.isActive()
    assert win._shot_workers == []
    assert overlay.closed is True
    assert overlay._done is True
    assert win._shot_busy is False


def test_chat_window_context_aware_shot_injects_and_sends(win, qapp, monkeypatch):
    win.cfg["chat"]["api_key"] = "sk-opencode"
    frozen = _make_image(400, 300)
    cropped = _make_image(140, 100)
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: frozen)
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 100.0)
    monkeypatch.setattr(screenshot_capture, "crop_region", lambda img, rect: cropped)
    monkeypatch.setattr(screenshot_capture, "virtual_desktop_geometry",
                        lambda: QRect(0, 0, 1920, 1080))
    monkeypatch.setattr(main_window, "ScreenshotOverlay", _FakeOverlay)

    ocr_calls = []
    monkeypatch.setattr(shot_pipeline, "run_shot", lambda *a, **kw: ocr_calls.append(a))

    chat_win = win._ensure_chat_window()
    chat_win.summon()
    qapp.processEvents()

    # 模拟 Chat 激活状态下按 Alt+S：跳过隐藏等待直接测试主流程分支
    monkeypatch.setattr(chat_win, "isActiveWindow", lambda: True)
    _FakeOverlay.instances.clear()
    win.start_shot()
    QTest.qWait(120)
    qapp.processEvents()

    assert len(_FakeOverlay.instances) == 1
    _FakeOverlay.instances[0].selected.emit(QRect(10, 10, 140, 100))
    qapp.processEvents()

    assert chat_win.attach_strip.count() == 1
    assert ocr_calls == []
    assert chat_win.isVisible() is True

    # 发送带截图的消息并持久化文本（不写图）
    sent_payload = {}

    def fake_chat_stream(cfg, messages, max_tokens=None, timeout=None,
                         temperature=0.4, cancel_event=None, on_delta=None,
                         session_id=""):
        sent_payload["messages"] = messages
        sent_payload["session_id"] = session_id
        if on_delta:
            on_delta("这是代码截图")
        return "这是代码截图"

    monkeypatch.setattr(workers, "chat_stream", fake_chat_stream)
    chat_win.input.setPlainText("请解释这个画面")
    chat_win.send_message()
    for _ in range(100):
        qapp.processEvents()
        if chat_win._worker is None:
            break
        QTest.qWait(10)

    assert chat_win.attach_strip.count() == 0
    assert sent_payload["session_id"] == chat_win._session_id
    user_content = sent_payload["messages"][-1]["content"]
    assert isinstance(user_content, list)
    assert user_content[0] == {"type": "text", "text": "请解释这个画面"}
    assert user_content[1]["type"] == "image_url"
    assert user_content[1]["image_url"]["url"].startswith("data:image/png;base64,")

    # 重建 ChatWindow 验证文本历史从 chat_history.jsonl 恢复，且未保存图像数据
    reloaded = qt.ChatWindow(win)
    assert len(reloaded._turns) == 2
    assert reloaded._turns[0]["text"] == "请解释这个画面"
    assert reloaded._turns[0]["image_count"] == 1
    assert reloaded._turns[0]["image_urls"] == []
    assert reloaded._turns[1]["text"] == "这是代码截图"
    reloaded.hide()
    reloaded.deleteLater()


def test_chat_window_ocr_button_runs_ocr_shot_and_restores(win, qapp, monkeypatch):
    shot_calls = []
    monkeypatch.setattr(win._shot, "start", lambda: shot_calls.append(True) or True)

    chat_win = win._ensure_chat_window()
    chat_win.summon()
    qapp.processEvents()
    assert chat_win.isVisible() is True

    chat_win.shot_ocr_btn.click()
    QTest.qWait(120)
    qapp.processEvents()
    assert shot_calls == [True]
    assert chat_win.isVisible() is False

    # 关闭/取消 OCR 翻译卡片后自动恢复 Chat 窗
    win._on_shot_canceled()
    qapp.processEvents()
    assert chat_win.isVisible() is True


def test_chat_hotkey_and_settings_roundtrip(win, qapp, monkeypatch):
    called = []
    flt = qt.HotkeyFilter(lambda: None, chat_callback=lambda: called.append("chat"))
    msg = win_platform._MSG()
    msg.message = 0x0312
    msg.wParam = qt.CHAT_HOTKEY_ID
    import ctypes
    handled, _ = flt.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))
    assert handled is True
    QTest.qWait(20)
    qapp.processEvents()
    assert called == ["chat"]

    dlg = qt.SettingsDialog(qt._merge_config({"api_key": "sk-main"}))
    dlg.chat_hotkey.setText("Ctrl+Alt+C")
    dlg.chat_key.setText("sk-chat-test")
    dlg.chat_session.setText("ses_chat_1")
    dlg.chat_reuse.setChecked(False)
    dlg.chat_timeout.setValue(90)
    built = dlg.build_config()
    assert built["hotkey_chat"] == "Ctrl+Alt+C"
    assert built["chat"]["provider"] == "opencode"
    assert built["chat"]["model"] == "deepseek-v4.1-flash"
    assert built["chat"]["api_key"] == "sk-chat-test"
    assert built["chat"]["extra_headers"]["x-opencode-session"] == "ses_chat_1"
    assert built["chat"]["reuse_opencode_auth"] is False
    assert built["chat"]["timeout"] == 90

    # 四个热键不允许冲突
    dlg.chat_hotkey.setText("Alt+S")
    dlg._save()
    assert dlg.result() == 0
    assert "不能相同" in dlg.status.text()
    dlg.deleteLater()


def test_chat_input_enter_shift_enter_paste_and_clear(win, qapp, monkeypatch):
    from quicktranslate.qt_compat import QMimeData

    chat_win = win._ensure_chat_window()
    chat_win.summon()
    qapp.processEvents()

    # Shift+Enter 不触发发送，普通 Enter 触发 submit_requested
    submitted = []
    chat_win.input.submit_requested.disconnect()
    chat_win.input.submit_requested.connect(lambda: submitted.append(True))
    chat_win.input.setPlainText("hello")
    Qt_NoMod = qt.Qt.NoModifier
    Qt_Shift = qt.Qt.ShiftModifier
    press_shift = QKeyEvent(qt.EVENT_KEY_PRESS, qt.Qt.Key_Return, Qt_Shift)
    chat_win.input.keyPressEvent(press_shift)
    assert submitted == []

    press_enter = QKeyEvent(qt.EVENT_KEY_PRESS, qt.Qt.Key_Return, Qt_NoMod)
    chat_win.input.keyPressEvent(press_enter)
    assert submitted == [True]

    # Ctrl+V / insertFromMimeData 粘贴图片注入附件栏
    mime = QMimeData()
    pasted_img = _make_image(160, 100)
    mime.setImageData(pasted_img)
    chat_win.input.insertFromMimeData(mime)
    assert chat_win.attach_strip.count() == 1

    # 清空会话连同附件条与持久化文件一起清空
    qt.append_chat_message("user", "test", image_count=1)
    assert qt.CHAT_HISTORY_PATH.exists()
    chat_win.clear_conversation()
    assert chat_win.attach_strip.count() == 0
    assert not qt.CHAT_HISTORY_PATH.exists()


def test_start_shot_uses_ocr_when_chat_hidden_or_inactive(win, qapp, monkeypatch):
    ocr_starts = []
    inject_calls = []
    monkeypatch.setattr(win._shot, "start", lambda: ocr_starts.append(True) or True)

    chat_win = win._ensure_chat_window()
    monkeypatch.setattr(chat_win, "trigger_screenshot_inject",
                        lambda: inject_calls.append(True))

    # Chat 未显示时，Alt+S 走 OCR 翻译
    chat_win.hide()
    win.start_shot()
    assert ocr_starts == [True]
    assert inject_calls == []

    # Chat 可见但未激活时，Alt+S 仍走 OCR 翻译
    chat_win.show()
    monkeypatch.setattr(chat_win, "isActiveWindow", lambda: False)
    win.start_shot()
    assert len(ocr_starts) == 2
    assert inject_calls == []
