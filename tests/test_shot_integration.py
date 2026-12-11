# -*- coding: utf-8 -*-
"""截图翻译集成测试：ShotWorker 链路 + 主窗口 start_shot 全流程。

全部离屏：真实抓屏、真实热键、真实翻译都被替换，不弹窗、不联网。
"""

import pytest

import quicktranslate.llm as llm
import quicktranslate.ui.main_window as main_window
import qt
import quicktranslate.shot.screenshot_capture as screenshot_capture
import quicktranslate.shot.shot_pipeline as shot_pipeline
import quicktranslate.win_platform as win_platform
import quicktranslate.workers as workers
from quicktranslate.qt_compat import QImage, QRect, Qt, pyqtSignal
from quicktranslate.shot.shot_types import OcrLine, ShotError, ShotResult
from quicktranslate.ui.shot_window import ShotCard

try:  # PyQt6 主线
    from PyQt6.QtCore import QObject
    from PyQt6.QtTest import QTest

    _FMT_RGB32 = QImage.Format.Format_RGB32
except ImportError:  # PyQt5 兼容
    from PyQt5.QtCore import QObject
    from PyQt5.QtTest import QTest

    _FMT_RGB32 = QImage.Format_RGB32


# ---------------------------------------------------------------- 辅助

def make_image(width=320, height=240, value=48):
    image = QImage(width, height, _FMT_RGB32)
    image.fill(value)
    return image


def make_result(translation="", lines=None, direction="zh2en"):
    lines = list(lines) if lines is not None else [
        OcrLine("hello", QRect(4, 4, 80, 18), height=18)]
    result = ShotResult(image=make_image(120, 80), lines=lines)
    result.direction = direction
    if translation:
        result.translations = [translation]
        result.translated_text = translation
    result.error = ""
    return result


class FakeOverlay(QObject):
    selected = pyqtSignal(QRect)
    canceled = pyqtSignal()
    selection_started = pyqtSignal()
    original_toggled = pyqtSignal()

    instances = []

    def __init__(self, frozen, parent=None):
        super().__init__(parent)
        self.frozen = frozen
        self.started = False
        self.hints = []
        FakeOverlay.instances.append(self)

    def start(self):
        self.started = True

    def set_hint(self, text):
        self.hints.append(str(text or ""))


@pytest.fixture()
def win(qapp, data_dir, monkeypatch):
    monkeypatch.setattr(win_platform, "register_hotkey",
                        lambda combo, hotkey_id=None: True)
    monkeypatch.setattr(win_platform, "unregister_hotkey",
                        lambda hotkey_id=None: None)
    w = qt.MainWindow(qt.load_config())
    yield w
    for worker in list(getattr(w, "_shot_workers", [])):
        try:
            worker.wait(3000)
        except Exception:
            pass
    card = getattr(w, "_shot_card", None)
    if card is not None:
        try:
            card.close()
        except Exception:
            pass
    w.hide()
    w.deleteLater()


# ---------------------------------------------------------------- ShotWorker

def test_shot_worker_image_uses_pipeline(qapp, monkeypatch):
    expected = make_result("你好")
    calls = []

    def fake_run_shot(image, cfg, force=False):
        calls.append((image, cfg, force))
        return expected

    monkeypatch.setattr(shot_pipeline, "run_shot", fake_run_shot)
    worker = workers.ShotWorker({"hotkey_screenshot": "Alt+S"}, image=make_image())
    done, failed = [], []
    worker.done.connect(done.append)
    worker.fail.connect(failed.append)
    worker.run()
    assert done == [expected]
    assert failed == []
    assert len(calls) == 1
    assert calls[0][2] is False


def test_shot_worker_maps_shot_error_to_fail(qapp, monkeypatch):
    def boom(image, cfg, force=False):
        raise ShotError("没有识别到文字")

    monkeypatch.setattr(shot_pipeline, "run_shot", boom)
    worker = workers.ShotWorker({}, image=make_image())
    done, failed = [], []
    worker.done.connect(done.append)
    worker.fail.connect(failed.append)
    worker.run()
    assert done == []
    assert failed == ["没有识别到文字"]


def test_shot_worker_emits_partial_result_on_shot_error(qapp, monkeypatch):
    partial = make_result("")
    partial.error = ""

    def boom(image, cfg, force=False):
        error = ShotError("选区文字过多（96 行 / 1688 字）")
        error.result = partial
        raise error

    monkeypatch.setattr(shot_pipeline, "run_shot", boom)
    worker = workers.ShotWorker({}, image=make_image())
    done, failed = [], []
    worker.done.connect(done.append)
    worker.fail.connect(failed.append)
    worker.run()
    assert failed == []
    assert done and done[0] is partial
    assert "选区文字过多" in partial.error


def test_shot_worker_keeps_ocr_result_when_translation_fails(qapp, monkeypatch):
    def boom(image, cfg, force=False):
        raise RuntimeError("没有配置 API Key")

    monkeypatch.setattr(shot_pipeline, "run_shot", boom)
    ocr_result = make_result("")
    monkeypatch.setattr(workers.ShotWorker, "_ocr_only_result",
                        lambda self: ocr_result)
    worker = workers.ShotWorker({}, image=make_image())
    done, failed = [], []
    worker.done.connect(done.append)
    worker.fail.connect(failed.append)
    worker.run()
    assert failed == []
    assert done and done[0] is ocr_result
    assert done[0].error == "没有配置 API Key"
    assert done[0].lines


def test_shot_worker_translate_only(qapp, monkeypatch):
    result = make_result("")
    monkeypatch.setattr(shot_pipeline, "build_result",
                        lambda image, passed: make_result("", lines=passed))
    monkeypatch.setattr(llm, "translate_lines",
                        lambda *args, **kwargs: ["甲", "乙"])
    lines = [OcrLine("a", QRect(0, 0, 10, 10)), OcrLine("b", QRect(0, 12, 10, 10))]
    worker = workers.ShotWorker({}, lines=lines, direction="zh2en", force=True)
    done, failed = [], []
    worker.done.connect(done.append)
    worker.fail.connect(failed.append)
    worker.run()
    assert failed == []
    assert done and done[0].translations == ["甲", "乙"]
    assert done[0].direction == "zh2en"
    assert done[0].translated_text == "甲\n乙"
    assert done[0].aligned is True


# ---------------------------------------------------------------- 主窗口

def test_mainwindow_start_shot_full_chain(win, qapp, monkeypatch):
    frozen = make_image(400, 300, 90)
    cropped = make_image(120, 80, 60)
    expected = make_result("你好")
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: frozen)
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 90.0)
    monkeypatch.setattr(screenshot_capture, "crop_region",
                        lambda img, rect: cropped)
    monkeypatch.setattr(screenshot_capture, "virtual_desktop_geometry",
                        lambda: QRect(0, 0, 1920, 1080))
    monkeypatch.setattr(shot_pipeline, "run_shot",
                        lambda image, cfg, force=False: expected)
    monkeypatch.setattr(main_window, "ScreenshotOverlay", FakeOverlay)
    monkeypatch.setattr(main_window, "SHOT_AUTO_DELAY_MS", 30)
    FakeOverlay.instances.clear()
    errors = []
    monkeypatch.setattr(win, "_shot_error", lambda msg: errors.append(str(msg)))

    win.start_shot()
    assert win._shot_busy is True
    assert len(FakeOverlay.instances) == 1
    overlay = FakeOverlay.instances[0]
    assert overlay.started is True
    assert overlay.frozen is frozen

    overlay.selected.emit(QRect(20, 10, 120, 80))
    # 选区稳定 1 秒才翻译；测试把间隔缩短到 30ms，验证定时器真的会触发。
    assert win._shot_busy is True
    assert win._shot_timer.isActive()
    assert win._shot_anchor == QRect(20, 10, 120, 80)
    assert len(win._shot_workers) == 0
    QTest.qWait(80)
    qapp.processEvents()
    assert win._shot_busy is False
    # worker 可能已经瞬间跑完并被 finished 清理，不能把列表长度当同步屏障。
    assert len(win._shot_workers) <= 1
    if win._shot_workers:
        win._shot_workers[0].wait(5000)
    for _ in range(50):
        qapp.processEvents()
        if win._shot_card is not None:
            break
        QTest.qWait(10)

    assert win._shot_card is not None
    assert win._shot_card.result is expected
    assert win._shot_card.body.toPlainText() == "你好"
    assert win._shot_overlay is overlay  # 选区红框保留，等用户关闭或重新框选
    # 翻译完成后底部「正在识别文字并翻译…」必须清掉，不能挂在桌面上。
    assert overlay.hints and overlay.hints[-1] == ""
    # 遮罩上按 Tab 直接切卡片原文/译文。
    overlay.original_toggled.emit()
    assert win._shot_card.preview.show_original is True
    overlay.original_toggled.emit()
    assert win._shot_card.preview.show_original is False
    assert errors == []


def test_reselect_shows_loading_on_existing_card(win, qapp):
    card = ShotCard(make_result("旧译文"), win.cfg, dark=win._dark)
    win._shot_card = card
    card.show()
    qapp.processEvents()
    assert card._overlay_active() is True

    win._on_shot_reselect()
    assert card._loading is True
    assert "等待选区稳定" in card.status_label.text()
    assert card.body.toPlainText() == ""

    card.update_result(make_result("新译文"))
    assert card._loading is False
    assert "新译文" in card.body.toPlainText()
    card.close()


def test_shot_reselect_cancels_pending_timer(win, qapp, monkeypatch):
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: make_image())
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 120.0)
    monkeypatch.setattr(screenshot_capture, "crop_region",
                        lambda img, rect: make_image(120, 80, 60))
    monkeypatch.setattr(screenshot_capture, "virtual_desktop_geometry",
                        lambda: QRect(0, 0, 1920, 1080))
    monkeypatch.setattr(main_window, "ScreenshotOverlay", FakeOverlay)
    monkeypatch.setattr(main_window, "SHOT_AUTO_DELAY_MS", 30)
    FakeOverlay.instances.clear()
    win.start_shot()
    overlay = FakeOverlay.instances[0]
    overlay.selected.emit(QRect(20, 10, 120, 80))
    assert win._shot_timer.isActive()
    # 用户立刻重新框选：旧选区的计时必须取消，不能延迟后翻译旧图。
    overlay.selection_started.emit()
    assert not win._shot_timer.isActive()
    assert win._shot_pending is None
    QTest.qWait(80)
    qapp.processEvents()
    assert win._shot_workers == []
    win._on_shot_canceled()


def test_start_shot_capture_failure_shows_error(win, monkeypatch):
    def boom():
        raise RuntimeError("抓屏被拒绝")

    monkeypatch.setattr(screenshot_capture, "capture_desktop", boom)
    errors = []
    monkeypatch.setattr(win, "_shot_error", lambda msg: errors.append(str(msg)))
    win.start_shot()
    assert errors and "截图失败" in errors[0]
    assert win._shot_busy is False
    assert win._shot_overlay is None


def test_start_shot_black_screen_rejected(win, monkeypatch):
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: make_image())
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 2.0)
    errors = []
    monkeypatch.setattr(win, "_shot_error", lambda msg: errors.append(str(msg)))
    win.start_shot()
    assert errors and "禁止截屏" in errors[0]
    assert win._shot_busy is False


def test_start_shot_cancel_resets_state(win, monkeypatch):
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: make_image())
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 120.0)
    monkeypatch.setattr(main_window, "ScreenshotOverlay", FakeOverlay)
    FakeOverlay.instances.clear()
    win.start_shot()
    assert win._shot_busy is True
    FakeOverlay.instances[0].canceled.emit()
    assert win._shot_busy is False
    assert win._shot_overlay is None
    assert win._shot_frozen is None


def test_start_shot_regions_too_small(win, monkeypatch):
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: make_image())
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 120.0)
    monkeypatch.setattr(screenshot_capture, "crop_region", lambda img, rect: QImage())
    monkeypatch.setattr(screenshot_capture, "virtual_desktop_geometry",
                        lambda: QRect(0, 0, 1920, 1080))
    monkeypatch.setattr(main_window, "ScreenshotOverlay", FakeOverlay)
    FakeOverlay.instances.clear()
    errors = []
    monkeypatch.setattr(win, "_shot_error", lambda msg: errors.append(str(msg)))
    win.start_shot()
    FakeOverlay.instances[0].selected.emit(QRect(5, 5, 3, 3))
    assert errors and "选区太小" in errors[0]
    assert win._shot_workers == []


def test_shot_fail_creates_visible_error_card(win, monkeypatch):
    errors = []
    monkeypatch.setattr(win, "_shot_error", lambda msg: errors.append(str(msg)))
    win._shot_anchor = QRect(100, 100, 1200, 700)
    win._shot_busy = True
    overlay = FakeOverlay(make_image())
    win._shot_overlay = overlay
    win._on_shot_fail("选区文字过多（96 行 / 1688 字）")
    assert overlay.hints and overlay.hints[-1] == ""
    card = win._shot_card
    assert card is not None
    assert card.isVisible()
    assert card.result.lines == []
    assert "选区文字过多" in card.result.error
    assert "选区文字过多" in card.status_label.text()
    assert card.width() <= 720
    assert card.width() < win._shot_anchor.width()
    assert errors and "选区文字过多" in errors[0]
    assert win._shot_busy is False


def test_retranslate_reuses_lines(win, monkeypatch):
    calls = []

    class FakeWorker(QObject):
        done = pyqtSignal(object)
        fail = pyqtSignal(str)
        finished = pyqtSignal()

        def __init__(self, cfg, image=None, lines=None, direction="", force=False):
            super().__init__()
            calls.append({"lines": list(lines or []), "direction": direction,
                          "force": force})

        def start(self):
            pass

    monkeypatch.setattr(workers, "ShotWorker", FakeWorker)
    from quicktranslate.ui.shot_window import ShotCard
    card = ShotCard(make_result("你好"), win.cfg, dark=True)
    win._shot_card = card
    win.retranslate_shot()
    assert len(calls) == 1
    assert [line.text for line in calls[0]["lines"]] == ["hello"]
    assert calls[0]["direction"] == "zh2en"
    assert calls[0]["force"] is True
    win._shot_card = None
    card.close()


def test_retranslate_explicit_direction(win, monkeypatch):
    calls = []

    class FakeWorker(QObject):
        done = pyqtSignal(object)
        fail = pyqtSignal(str)
        finished = pyqtSignal()

        def __init__(self, cfg, image=None, lines=None, direction="", force=False):
            super().__init__()
            calls.append({"direction": direction, "force": force})

        def start(self):
            pass

    monkeypatch.setattr(workers, "ShotWorker", FakeWorker)
    from quicktranslate.ui.shot_window import ShotCard
    card = ShotCard(make_result("你好"), win.cfg, dark=True)
    win._shot_card = card
    win.retranslate_shot("en2zh")
    assert calls == [{"direction": "en2zh", "force": True}]
    win._shot_card = None
    card.close()


def test_retranslate_without_lines_reports(win):
    from quicktranslate.ui.shot_window import ShotCard
    card = ShotCard(make_result("", lines=[]), win.cfg, dark=True)
    win._shot_card = card
    errors = []
    win._shot_error_orig = win._shot_error
    win._shot_error = lambda msg: errors.append(str(msg))
    win.retranslate_shot()
    assert errors and "没有可重译" in errors[0]
    win._shot_card = None
    card.close()


# ---------------------------------------------------------------- 热键 / 托盘

def test_register_shot_hotkey_uses_dedicated_id(win, monkeypatch):
    calls = []

    def fake_register(combo, hotkey_id=None):
        calls.append((combo, hotkey_id))
        return True

    monkeypatch.setattr(win_platform, "register_hotkey", fake_register)
    win.cfg["hotkey_screenshot"] = "Alt+S"
    win._active_hotkey = "Alt+Q"
    win._active_selection_hotkey = "Alt+W"
    win._register_shot_hotkey()
    assert calls == [("Alt+S", qt.SHOT_HOTKEY_ID)]
    assert win._shot_hotkey_ok is True


def test_register_shot_hotkey_skips_conflict(win, monkeypatch):
    calls = []
    monkeypatch.setattr(win_platform, "register_hotkey",
                        lambda combo, hotkey_id=None: calls.append(combo) or True)
    win._active_hotkey = "Alt+S"
    win._active_selection_hotkey = "Alt+W"
    win._register_shot_hotkey()
    assert calls == []
    assert win._shot_hotkey_ok is False


def test_tray_menu_has_shot_action(win):
    assert getattr(win, "act_shot", None) is not None
    assert "截图翻译" in win.act_shot.text()
