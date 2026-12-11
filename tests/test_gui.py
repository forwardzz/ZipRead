# -*- coding: utf-8 -*-
"""GUI 层测试：offscreen 平台，不弹窗、不注册真实全局热键、不联网。"""

import pytest

qt = pytest.importorskip("qt")
config_store = pytest.importorskip("quicktranslate.config_store")
win_platform = pytest.importorskip("quicktranslate.win_platform")
workers = pytest.importorskip("quicktranslate.workers")


@pytest.fixture()
def win(qapp, data_dir, monkeypatch):
    monkeypatch.setattr(win_platform, "register_hotkey",
                        lambda combo, hotkey_id=None: True)
    monkeypatch.setattr(win_platform, "unregister_hotkey",
                        lambda hotkey_id=None: None)
    w = qt.MainWindow(qt.load_config())
    yield w
    w.hide()
    w.deleteLater()


def test_settings_provider_switch_syncs_preset(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({}))
    dlg.provider.setCurrentIndex(dlg.provider.findData("opencode"))
    preset = qt.PROVIDER_PRESETS["opencode"]
    assert dlg.base.text() == preset["base_url"]
    assert dlg.model.text() == preset["model"]
    assert dlg.session.isEnabled() is True

    dlg.key.setText("sk-test")
    dlg.session.setText("ses_abc")
    out = dlg.build_config()
    assert out["provider"] == "opencode"
    assert out["api_key"] == "sk-test"
    assert out["default_model"] == out["model"]
    assert out["params"] == {"reasoning_effort": "none"}
    assert out["extra_headers"]["x-opencode-session"] == "ses_abc"
    dlg.deleteLater()


def test_settings_switch_back_removes_session_header(qapp):
    cfg = qt._merge_config({
        "provider": "opencode",
        "extra_headers": {"x-opencode-session": "ses_old", "X-Keep": "1"},
    })
    dlg = qt.SettingsDialog(cfg)
    dlg.provider.setCurrentIndex(dlg.provider.findData("custom"))
    dlg.session.setText("ses_ignored")
    out = dlg.build_config()
    assert out["provider"] == "custom"
    assert "x-opencode-session" not in out["extra_headers"]
    assert out["extra_headers"]["X-Keep"] == "1"
    dlg.deleteLater()


def test_settings_shows_key_error(qapp):
    cfg = qt._merge_config({"api_key": ""})
    cfg["_key_error"] = "API Key 需重新填写（原 Key 可能来自另一台电脑）：主服务商"
    dlg = qt.SettingsDialog(cfg)
    assert "重新填写" in dlg.status.text()
    dlg.deleteLater()


def test_advanced_panel_collapsed_by_default(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({"api_key": "sk"}))
    assert dlg.adv_panel.isHidden() is True
    dlg.adv_btn.click()
    assert dlg.adv_panel.isHidden() is False
    dlg.adv_btn.click()
    assert dlg.adv_panel.isHidden() is True
    dlg.deleteLater()


def test_advanced_config_roundtrip(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({"api_key": "sk-main"}))
    dlg.hotkey.setText("Ctrl+Alt+Q")
    dlg.timeout_spin.setValue(30)
    dlg.cand_spin.setValue(2)
    dlg.fb_enabled.setChecked(True)
    dlg.fb_provider.setCurrentIndex(dlg.fb_provider.findData("opencode"))
    dlg.fb_key.setText("sk-fb")
    out = dlg.build_config()
    assert out["hotkey"] == "Ctrl+Alt+Q"
    assert out["timeout"] == 30
    assert out["max_candidates"] == 2
    assert out["fallback"]["enabled"] is True
    assert out["fallback"]["provider"] == "opencode"
    assert out["fallback"]["api_key"] == "sk-fb"
    assert out["fallback"]["base_url"] == qt.PROVIDER_PRESETS["opencode"]["base_url"]
    assert out["fallback"]["params"] == {"reasoning_effort": "none"}
    dlg.deleteLater()


def test_advanced_validation_blocks_save(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({"api_key": "sk-main"}))
    dlg.hotkey.setText("Bad+")
    dlg._save()
    assert dlg.result() == 0
    assert "热键" in dlg.status.text()

    dlg.hotkey.setText("Alt+Q")
    dlg.fb_enabled.setChecked(True)
    dlg.fb_key.setText("")
    dlg._save()
    assert dlg.result() == 0
    assert "备用" in dlg.status.text()
    dlg.deleteLater()


def test_advanced_fallback_fields_enabled_state(qapp):
    cfg = qt._merge_config({"api_key": "sk-main"})
    cfg["fallback"]["enabled"] = True
    dlg = qt.SettingsDialog(cfg)
    assert dlg.fb_key.isEnabled() is True
    dlg.fb_enabled.setChecked(False)
    assert dlg.fb_key.isEnabled() is False
    assert dlg.fb_provider.isEnabled() is False
    dlg.deleteLater()


def test_window_symbols_do_not_send_request(win):
    win.translate("12345")
    assert win.mode == "empty"
    assert win.candidates == []


def test_window_apply_config_registers_new_hotkey(win, monkeypatch):
    calls = []

    def fake_register(combo):
        calls.append(combo)
        return True

    monkeypatch.setattr(win_platform, "register_hotkey", fake_register)
    cfg = dict(win.cfg)
    cfg["hotkey"] = "Ctrl+Alt+Q"
    win.apply_config(cfg)
    assert calls == ["Ctrl+Alt+Q"]
    assert win._active_hotkey == "Ctrl+Alt+Q"
    assert win._hotkey_ok is True


def test_window_model_button_reflects_config(win):
    win.cfg["model"] = "deepseek-v4.1-flash"
    win._update_model_button()
    assert "deepseek-v4.1-flash" in win.model_btn.text()


# ---------------------------------------------------------------- F7 领域前缀

def _install_fake_worker(monkeypatch):
    try:
        from PyQt6.QtCore import QObject
    except ImportError:
        from PyQt5.QtCore import QObject
    from qt import pyqtSignal

    calls = []

    class FakeTranslateWorker(QObject):
        done = pyqtSignal(list)
        fail = pyqtSignal(str)
        finished = pyqtSignal()

        def __init__(self, cfg, text, force=False, domain="general"):
            super().__init__()
            calls.append({"text": text, "domain": domain, "force": force})

        def start(self):
            pass

        def wait(self, *args):
            return True

    monkeypatch.setattr(workers, "TranslateWorker", FakeTranslateWorker)
    return calls


def test_window_domain_prefix_dev(win, monkeypatch):
    calls = _install_fake_worker(monkeypatch)
    win.translate("/dev 兜底")
    assert calls == [{"text": "兜底", "domain": "dev", "force": False}]
    assert win.result_query == "兜底"
    assert "编程" in win.hint.text()


def test_window_domain_prefix_academic_force(win, monkeypatch):
    calls = _install_fake_worker(monkeypatch)
    win.translate("/ac 刚度", force=True)
    assert calls == [{"text": "刚度", "domain": "academic", "force": True}]
    assert "学术" in win.hint.text()


def test_window_prefix_without_text_does_not_request(win, monkeypatch):
    calls = _install_fake_worker(monkeypatch)
    win.translate("/ac   ")
    assert calls == []
    assert win.mode == "empty"
    assert "领域前缀后没有内容" in win.list.item(0).text()


def test_window_plain_slash_path_stays_general(win, monkeypatch):
    calls = _install_fake_worker(monkeypatch)
    win.translate("/etc/hosts")
    assert calls == [{"text": "/etc/hosts", "domain": "general", "force": False}]


# ---------------------------------------------------------------- F8 选中即译

def test_settings_writes_selection_hotkey(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({"api_key": "sk"}))
    dlg.sel_hotkey.setText("Ctrl+Alt+E")
    assert dlg.build_config()["hotkey_selection"] == "Ctrl+Alt+E"
    dlg.deleteLater()


def test_settings_rejects_duplicate_hotkeys(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({"api_key": "sk"}))
    dlg.hotkey.setText("Alt+W")
    dlg.sel_hotkey.setText("Alt+W")
    dlg._save()
    assert dlg.result() == 0
    assert "不能相同" in dlg.status.text()
    dlg.deleteLater()


def test_window_selection_translate_fills_and_requests(win, monkeypatch):
    calls = _install_fake_worker(monkeypatch)
    monkeypatch.setattr(win_platform, "capture_selection",
                        lambda: ("fallback", [("text/plain", b"old")]))
    monkeypatch.setattr(win, "_restore_selection_clipboard", lambda *args: None)
    win.selection_translate()
    assert calls == [{"text": "fallback", "domain": "general", "force": False}]
    assert win.input.text() == "fallback"
    assert win.isVisible() is True


def test_window_selection_translate_without_text(win, monkeypatch):
    calls = _install_fake_worker(monkeypatch)
    monkeypatch.setattr(win_platform, "capture_selection", lambda: ("   ", []))
    win.selection_translate()
    assert calls == []
    assert win.input.text() == ""
    assert win.mode == "history"


def test_window_apply_config_registers_selection_hotkey(win, monkeypatch):
    calls = []

    def fake_register(combo, hotkey_id=qt.HOTKEY_ID):
        calls.append((combo, hotkey_id))
        return True

    monkeypatch.setattr(win_platform, "register_hotkey", fake_register)
    cfg = dict(win.cfg)
    cfg["hotkey"] = "Ctrl+Alt+Q"
    cfg["hotkey_selection"] = "Ctrl+Alt+E"
    win.apply_config(cfg)
    assert ("Ctrl+Alt+Q", qt.HOTKEY_ID) in calls
    assert ("Ctrl+Alt+E", qt.SELECTION_HOTKEY_ID) in calls


def test_settings_appearance_default_and_switch(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({"appearance": "dark"}))
    assert dlg._dark is True
    assert dlg.appearance.currentData() == "dark"
    assert dlg.build_config()["appearance"] == "dark"
    dlg.appearance.setCurrentIndex(dlg.appearance.findData("light"))
    assert dlg.build_config()["appearance"] == "light"
    dlg.deleteLater()


def test_main_appearance_switch_without_restart(qapp, monkeypatch):
    monkeypatch.setattr(win_platform, "register_hotkey", lambda combo: True)
    monkeypatch.setattr(win_platform, "unregister_hotkey", lambda: None)
    cfg = qt._merge_config({
        "appearance": "dark",
        "api_key": "sk-test",
        "base_url": "https://example.com/v1",
        "model": "qwen-test",
    })
    w = qt.MainWindow(cfg)
    try:
        assert w._dark is True
        assert "#1E2126" in w.styleSheet()
        w.apply_config(dict(cfg, appearance="light"))
        assert w._dark is False
        assert "#FCFCFD" in w.styleSheet()
    finally:
        w.hide()
        w.deleteLater()


def test_fit_dialog_size_math():
    # 100% 不缩；150%/175% 只压高度，宽度保持 520
    assert qt.fit_dialog_size(520, 900, 1920, 1040) == (520, 900)
    assert qt.fit_dialog_size(520, 900, 1280, 693) == (520, 613)
    assert qt.fit_dialog_size(520, 900, 1097, 594) == (520, 514)
    # 下限兜底
    assert qt.fit_dialog_size(300, 200, 1920, 1040) == (420, 360)


def test_settings_scrolls_instead_of_clipping(qapp):
    try:
        from PyQt6.QtTest import QTest
    except ImportError:
        from PyQt5.QtTest import QTest
    dlg = qt.SettingsDialog(qt._merge_config({}), dark=True)
    dlg._toggle_advanced(True)
    dlg.show()
    QTest.qWait(20)
    avail = dlg.screen().availableGeometry()
    assert dlg.height() <= max(360, avail.height() - 80)
    assert dlg.scroll.verticalScrollBar().maximum() > 0
    dlg.close()
    dlg.deleteLater()


def test_normalize_models_filters_and_dedupes():
    models, err = qt.normalize_models([
        {"name": "a", "model": "m1", "base_url": "u1"},
        {"name": "a", "model": "m2", "params": {"x": 1}},
    ])
    assert err == ""
    assert [m["name"] for m in models] == ["a", "a (2)"]
    assert models[1]["provider"] == "custom"
    assert models[1]["params"] == {"x": 1}

    assert qt.normalize_models([{"name": "no-model"}])[1]
    assert "数组" in qt.normalize_models({"model": "m"})[1]
    assert qt.parse_models_text("{bad json")[1].startswith("模型列表不是合法 JSON")
    assert qt.parse_models_text("") == ([], "")


def test_migrate_models_from_legacy_config():
    cfg = qt._merge_config({
        "provider": "custom",
        "base_url": "https://legacy/v1",
        "model": "old-a",
        "default_model": "old-b",
        "custom_models": ["extra-c"],
        "models": [],
    })
    models = qt.migrate_models(cfg)
    ids = [m["model"] for m in models]
    assert ids[:3] == ["extra-c", "old-a", "old-b"]
    assert all(m["provider"] == "custom" for m in models)
    assert all(m["base_url"] == "https://legacy/v1" for m in models)


def test_model_popup_lists_configured_models_and_switches(qapp, monkeypatch):
    monkeypatch.setattr(win_platform, "register_hotkey", lambda combo: True)
    monkeypatch.setattr(win_platform, "unregister_hotkey", lambda: None)
    saved = []
    monkeypatch.setattr(config_store, "save_config", lambda cfg: saved.append(dict(cfg)))
    cfg = qt._merge_config({
        "provider": "dashscope",
        "api_key": "sk-test",
        "base_url": "https://dashscope/v1",
        "model": "qwen-a",
        "models": [
            {"name": "Qwen A", "provider": "dashscope",
             "base_url": "https://dashscope/v1", "model": "qwen-a"},
            {"name": "Ollama 本地", "provider": "ollama",
             "base_url": "http://127.0.0.1:11434/v1", "model": "llama3"},
            {"name": "DeepSeek", "provider": "custom",
             "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
        ],
    })
    w = qt.MainWindow(cfg)
    try:
        w._model_popup = qt.ModelPopup(w)
        w._model_popup.refresh()
        assert len(w._model_popup.rows) == 3
        assert "Qwen A" in w._model_popup.rows[0].text()

        w._switch_model("llama3")
        assert w.cfg["model"] == "llama3"
        assert w.cfg["provider"] == "custom"  # ollama 不是内置服务商
        assert w.cfg["base_url"] == "http://127.0.0.1:11434/v1"
        assert saved and saved[-1]["model"] == "llama3"

        w._switch_model("deepseek-chat")
        assert w.cfg["provider"] == "custom"
        assert w.cfg["base_url"] == "https://api.deepseek.com/v1"
    finally:
        w._model_popup.hide()
        w.hide()
        w.deleteLater()


def test_settings_adds_preset_into_models_editor(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({}))
    dlg._add_preset()
    assert "Ollama" in dlg.models_edit.toPlainText()
    out = dlg.build_config()
    assert len(out["models"]) == 1
    assert out["models"][0]["model"] == "qwen2.5:7b"
    dlg.deleteLater()


def test_local_ollama_allows_empty_key(monkeypatch):
    assert qt.is_local_endpoint("http://127.0.0.1:11434/v1") is True
    assert qt.is_local_endpoint("http://localhost:11434/v1") is True
    assert qt.is_local_endpoint("https://api.deepseek.com/v1") is False
    cfg = qt._merge_config({
        "provider": "custom",
        "api_key": "",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
    })
    chain = qt.provider_chain(cfg)
    assert len(chain) == 1 and chain[0]["model"] == "qwen2.5:7b"

    dlg = qt.SettingsDialog(cfg)
    dlg.key.setText("")
    assert dlg.build_config()["api_key"] == ""
    dlg.deleteLater()


def test_mainwindow_does_not_override_native_event():
    """Qt 6 + PyQt6 下重写 nativeEvent 再调 super() 会让真实平台的 show() 崩溃。"""
    assert "nativeEvent" not in vars(qt.MainWindow)


def test_hotkey_filter_defers_callback(qapp):
    import ctypes

    calls = []
    filt = qt.HotkeyFilter(lambda: calls.append("show"))
    msg = qt._MSG()
    msg.message = 0x0312
    msg.wParam = qt.HOTKEY_ID
    handled, _ = filt.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))
    assert handled is True
    assert calls == []
    qapp.processEvents()
    assert calls == ["show"]


def test_hotkey_fallback_retries_preferred(win, monkeypatch):
    seen = []

    def fake_register(combo, hotkey_id=qt.HOTKEY_ID):
        seen.append(combo)
        return combo == "Alt+Q"

    monkeypatch.setattr(win_platform, "register_hotkey", fake_register)
    win.cfg["hotkey"] = "Alt+Q"
    win._active_hotkey = "Ctrl+Alt+Q"
    win._hotkey_ok = True
    win._retry_hotkey()
    assert seen == ["Alt+Q"]
    assert win._active_hotkey == "Alt+Q"




def _qt_modules():
    import importlib

    prefix = "PyQt6" if qt.QApplication.__module__.startswith("PyQt6") else "PyQt5"
    return (importlib.import_module(prefix + ".QtCore"),
            importlib.import_module(prefix + ".QtGui"))


def _mouse_event(kind, local, global_, button=None, buttons=None):
    QtCore, QtGui = _qt_modules()
    mods = getattr(QtCore.Qt, "KeyboardModifier", QtCore.Qt).NoModifier
    lb = getattr(QtCore.Qt, "MouseButton", QtCore.Qt).LeftButton
    return QtGui.QMouseEvent(kind, QtCore.QPointF(*local), QtCore.QPointF(*global_),
                             button or lb, buttons or lb, mods), lb


def _event_types():
    QtCore, _QtGui = _qt_modules()
    ev = getattr(QtCore.QEvent, "Type", QtCore.QEvent)
    return ev.MouseButtonPress, ev.MouseMove, ev.MouseButtonRelease


def test_drag_moves_window(win, qapp):
    press_t, move_t, release_t = _event_types()
    win.show()
    qapp.processEvents()
    start = (win.x(), win.y())
    press, lb = _mouse_event(press_t, (20, 20), (start[0] + 20, start[1] + 20))
    win.mousePressEvent(press)
    move, _ = _mouse_event(move_t, (50, 60), (start[0] + 50, start[1] + 60), lb, lb)
    win.mouseMoveEvent(move)
    assert (win.x(), win.y()) == (start[0] + 30, start[1] + 40)
    release, _ = _mouse_event(release_t, (50, 60), (start[0] + 50, start[1] + 60), lb, None)
    win.mouseReleaseEvent(release)
    assert win._drag_pos is None


def test_drag_requires_left_button(win):
    QtCore, _QtGui = _qt_modules()
    press_t, _move_t, _release_t = _event_types()
    start = (win.x(), win.y())
    right = getattr(QtCore.Qt, "MouseButton", QtCore.Qt).RightButton
    press, _ = _mouse_event(press_t, (20, 20), (start[0] + 20, start[1] + 20), right, None)
    win.mousePressEvent(press)
    assert win._drag_pos is None


def test_clamp_to_screen_keeps_window_visible(win, qapp):
    win.adjust_height()
    screen = qapp.primaryScreen().availableGeometry()
    win.move(screen.left() + 20, screen.bottom() - 10)
    win._clamp_to_screen()
    assert win.y() + win.height() <= screen.bottom() - 8
    assert win.x() >= screen.left() + 8


def _set_results(w, word, cands):
    w.mode = "result"
    w.result_query = word
    w.candidates = list(cands)
    w.list.clear()
    for c in cands:
        item = qt.QListWidgetItem(c)
        item.setData(qt.Qt.UserRole, c)
        item.setSizeHint(qt.QSize(0, 30))
        w.list.addItem(item)
    w.list.setCurrentRow(0)
    w.list.show()


def test_single_click_selects_instead_of_copying(win, qapp):
    _set_results(win, "license", ["许可证", "执照", "许可"])
    qapp.clipboard().setText("sentinel")
    win.show()
    win.list.setCurrentRow(1)
    win.on_item_clicked(win.list.item(1))
    assert win.list.currentRow() == 1
    assert qapp.clipboard().text() == "sentinel"
    assert win.isVisible()


def test_double_click_copies_and_hides(win, qapp):
    _set_results(win, "license", ["许可证", "执照", "许可"])
    win.show()
    win.on_item_double_clicked(win.list.item(2))
    assert qapp.clipboard().text() == "许可"
    assert not win.isVisible()


def test_detail_uses_selected_candidate(win, qapp):
    _set_results(win, "license", ["许可证", "执照", "许可"])
    win.show()
    win.list.setCurrentRow(1)
    calls = []
    win._request_detail = calls.append
    win.on_detail()
    assert calls == ["执照"]

    win.detail.show()
    win._detail_word = "许可证"
    win.list.setCurrentRow(2)
    win._sync_detail_to_selection()
    assert calls == ["执照", "许可"]


def test_detail_ignores_stale_response(win, qapp):
    _set_results(win, "license", ["许可证", "执照", "许可"])
    win.list.setCurrentRow(1)
    win._detail_req = 3
    win._detail_data = None
    win._on_detail_done(3, {"senses": ["旧结果"]}, "m", "许可证")
    assert win._detail_data is None


def test_long_translation_wraps_and_expands_row_height(win, qapp):
    long_text = (
        "Start typing the title of your target journal, transaction, or letter, "
        "and then select the matching option from the dropdown menu right away."
    )
    win._req = 7
    win._on_translate_done(7, [long_text])
    assert win.list.wordWrap() is True
    assert win.list.textElideMode() == qt.Qt.ElideNone
    item = win.list.item(0)
    assert item.sizeHint().height() > 30
    assert win.list.height() > 36
