# -*- coding: utf-8 -*-
"""截图翻译架构重构与缺陷修复回归测试。"""

import threading

import pytest

import llm
import main_window
import ocr_engine
import qt
import screenshot_capture
import shot_layout
import shot_pipeline
import shot_window
import win_platform
import workers
from qt_compat import QColor, QImage, QObject, QPoint, QRect, pyqtSignal
from shot_overlay import ScreenshotOverlay
from shot_types import NoTextError, OcrLine, ShotCanceledError, ShotResult
from shot_window import ShotCard

try:
    _FMT_RGB32 = QImage.Format.Format_RGB32
except AttributeError:
    _FMT_RGB32 = QImage.Format_RGB32


def _img(width=200, height=120, color=QColor(60, 60, 60)):
    image = QImage(width, height, _FMT_RGB32)
    image.fill(color)
    return image


def _line(text, x=0, y=0, w=80, h=20):
    return OcrLine(text=text, rect=QRect(x, y, w, h), height=h)


def _result(lines=None, translations=None, direction="en2zh", engine="rapid"):
    lines = list(lines) if lines is not None else [_line("Enabled", 10, 10, 70, 20)]
    res = ShotResult(
        image=_img(200, 120),
        lines=lines,
        translations=list(translations or ["已启用"]),
        direction=direction,
        engine=engine,
        paragraphs=[[i for i in range(len(lines))]],
        translated_text="\n".join(translations or ["已启用"]),
        aligned=True,
    )
    return res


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
    if w._shot_card is not None:
        try:
            w._shot_card.close()
        except Exception:
            pass
    w.hide()
    w.deleteLater()


# ---------------------------------------------------------------- 1. 空间去重（表格相同单元格不误删）

def test_filter_lines_keeps_identical_table_cells_in_different_rows():
    lines = [
        _line("Service A", 10, 10, 100, 20),
        _line("Enabled", 200, 10, 70, 20),
        _line("Service B", 10, 50, 100, 20),
        _line("Enabled", 200, 50, 70, 20),
        _line("Service C", 10, 90, 100, 20),
        _line("Enabled", 200, 90, 70, 20),
    ]
    kept = shot_pipeline.filter_lines(lines)
    assert [line.text for line in kept] == [
        "Service A", "Enabled", "Service B", "Enabled", "Service C", "Enabled",
    ]


def test_filter_lines_drops_spatially_overlapping_duplicate():
    lines = [
        _line("Redis", 10, 50, 100, 20),
        _line("redis", 12, 56, 100, 20),  # 明显重叠，属于重复识别
    ]
    kept = shot_pipeline.filter_lines(lines)
    assert [line.text for line in kept] == ["Redis"]


# ---------------------------------------------------------------- 2. 请求代际防竞态与取消

class _ManualWorker(QObject):
    done = pyqtSignal(object)
    fail = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, cfg, image=None, lines=None, direction="", force=False):
        super().__init__()
        self.cfg = cfg
        self.image = image
        self.lines = list(lines or [])
        self.direction = direction
        self.force = force
        self.canceled = False
        self.meta = None

    def set_source_meta(self, paragraphs=None, engine=""):
        self.meta = (paragraphs, engine)

    def cancel(self):
        self.canceled = True

    def start(self):
        pass


def test_stale_worker_ignored_after_cancel_and_close(win, qapp):
    w1 = _ManualWorker(win.cfg)
    win._shot._run_worker(w1)
    assert w1 in win._shot_workers

    # 用户按 Esc 取消：旧 worker 应被标记取消，后续晚到的 done/fail 必须丢弃
    win._on_shot_canceled()
    assert w1.canceled is True

    errors = []
    win._shot_error = lambda msg: errors.append(msg)
    w1.done.emit(_result())
    w1.fail.emit("超时错误")
    assert win._shot_card is None
    assert errors == []


def test_stale_worker_cannot_overwrite_newer_reselect_result(win, qapp):
    w1 = _ManualWorker(win.cfg)
    win._shot._run_worker(w1)

    # 重新框选后启动 w2
    win._on_shot_reselect()
    assert w1.canceled is True
    w2 = _ManualWorker(win.cfg)
    win._shot._run_worker(w2)

    newer = _result(translations=["新结果"])
    older = _result(translations=["旧结果"])
    w2.done.emit(newer)
    assert win._shot_card is not None
    assert win._shot_card.result is newer

    # 旧任务晚到，绝不能覆盖新结果
    w1.done.emit(older)
    assert win._shot_card.result is newer


# ---------------------------------------------------------------- 3. 重译保留原图、引擎与段落

def test_retranslate_preserves_image_engine_and_overlay_mode(win, qapp, monkeypatch):
    created = []

    def make_worker(cfg, image=None, lines=None, direction="", force=False):
        w = _ManualWorker(cfg, image=image, lines=lines, direction=direction, force=force)
        created.append(w)
        return w

    monkeypatch.setattr(workers, "ShotWorker", make_worker)
    orig = _result(lines=[_line("hello", 10, 10, 60, 20)],
                   translations=["你好"], direction="en2zh", engine="rapid")
    card = ShotCard(orig, win.cfg, dark=True)
    win._shot_card = card
    card.place_near(QRect(100, 100, 240, 120))
    size_before = card.size()

    win.retranslate_shot("zh2en")
    assert len(created) == 1
    assert created[0].image is orig.image
    assert created[0].meta == (orig.paragraphs, "rapid")
    # 重译加载态不折叠卡片尺寸，按钮禁用
    assert card._loading is True
    assert card.size() == size_before
    assert not card.retry_btn.isEnabled()


def test_shot_worker_retranslate_keeps_image_and_skips_build_result(qapp, monkeypatch):
    def forbid_build_result(*args, **kwargs):
        raise AssertionError("已有 paragraphs 时不应重复调用 build_result")

    monkeypatch.setattr(shot_pipeline, "build_result", forbid_build_result)
    monkeypatch.setattr(llm, "translate_lines",
                        lambda *args, **kwargs: ["已启用", "已启用"])

    img = _img(200, 120)
    lines = [_line("Enabled", 10, 10), _line("Enabled", 10, 50)]
    worker = workers.ShotWorker(
        {"model": "m"}, image=img, lines=lines, direction="en2zh", force=True)
    worker.set_source_meta(paragraphs=[[0], [1]], engine="rapid")

    got = []
    worker.done.connect(got.append)
    worker.run()
    assert len(got) == 1
    res = got[0]
    assert not res.image.isNull()
    assert res.engine == "rapid"
    assert res.translations == ["已启用", "已启用"]
    assert res.translated_text == "已启用\n\n已启用"


# ---------------------------------------------------------------- 4. 取消与配置快照

def test_shot_worker_snapshots_cfg():
    cfg = {"model": "m1", "fallback": {"enabled": False}}
    worker = workers.ShotWorker(cfg, image=_img())
    cfg["model"] = "m2"
    cfg["fallback"]["enabled"] = True
    assert worker.cfg["model"] == "m1"
    assert worker.cfg["fallback"]["enabled"] is False


def test_translate_texts_stops_immediately_when_canceled(monkeypatch):
    ev = threading.Event()
    calls = []

    def fake_translate(cfg, batch, **kwargs):
        calls.append(list(batch))
        ev.set()
        return ["T:" + x for x in batch]

    monkeypatch.setattr(llm, "translate_lines", fake_translate)
    with pytest.raises(ShotCanceledError):
        shot_pipeline.translate_texts(
            {"shot_max_lines": 1}, ["a", "b", "c"], cancel_event=ev)
    assert len(calls) == 1


# ---------------------------------------------------------------- 5. 暗色桌面阈值与全黑选区提示

def test_dark_desktop_not_rejected_as_black_screen(win, monkeypatch):
    monkeypatch.setattr(screenshot_capture, "capture_desktop", lambda: _img())
    monkeypatch.setattr(screenshot_capture, "average_luma", lambda img: 6.0)
    started = []

    class DummyOverlay(QObject):
        selected = pyqtSignal(QRect)
        canceled = pyqtSignal()
        selection_started = pyqtSignal()
        original_toggled = pyqtSignal()

        def __init__(self, frozen):
            super().__init__()

        def start(self):
            started.append(True)

    monkeypatch.setattr(main_window, "ScreenshotOverlay", DummyOverlay)
    win.start_shot()
    assert started == [True]
    win._on_shot_canceled()


def test_run_shot_black_crop_gives_drm_hint(monkeypatch):
    monkeypatch.setattr(ocr_engine, "recognize", lambda image, cfg: ([], "rapid"))
    black = _img(100, 60, QColor(0, 0, 0))
    with pytest.raises(NoTextError) as exc:
        shot_pipeline.run_shot(black, {})
    assert "全黑" in str(exc.value)


# ---------------------------------------------------------------- 6. 独立 shot_layout 与逻辑选区

def test_shot_layout_reexported_by_shot_window():
    assert shot_window.build_table is shot_layout.build_table
    assert shot_window.table_html is shot_layout.table_html
    assert shot_layout.join_fragment("57", "行") == "57行"
    assert shot_layout.median([10, 30, 20]) == 20.0


def test_overlay_logical_selection_rect(qapp):
    overlay = ScreenshotOverlay(_img(400, 300))
    overlay.setGeometry(100, 50, 400, 300)
    overlay._start = QPoint(20, 30)
    overlay._current = QPoint(120, 90)
    logical = overlay.logical_selection_rect()
    assert logical.size().width() == 101
    assert logical.size().height() == 61
    overlay.close()


# ---------------------------------------------------------------- 7. 长按 Tab / 工具条可见性 / 重译与换向边界

def _key_event(key, autorep=False):
    try:
        from PyQt6.QtCore import QEvent
        from PyQt6.QtGui import QKeyEvent
        ev_type = QEvent.Type.KeyPress
    except ImportError:
        from PyQt5.QtCore import QEvent
        from PyQt5.QtGui import QKeyEvent
        ev_type = QEvent.KeyPress
    from qt_compat import Qt
    return QKeyEvent(ev_type, key, Qt.NoModifier, "", autorep)


def test_long_press_tab_autorepeat_ignored_on_overlay_and_card(qapp):
    from qt_compat import QApplication, Qt

    # 1. ScreenshotOverlay：长按 Tab 自动连发不重复触发 original_toggled
    overlay = ScreenshotOverlay(_img(300, 200))
    toggles = []
    overlay.original_toggled.connect(lambda: toggles.append(True))
    QApplication.sendEvent(overlay, _key_event(Qt.Key_Tab, autorep=False))
    QApplication.sendEvent(overlay, _key_event(Qt.Key_Tab, autorep=True))
    QApplication.sendEvent(overlay, _key_event(Qt.Key_Tab, autorep=True))
    assert len(toggles) == 1
    overlay.close()

    # 2. ShotCard 与 body(eventFilter)：长按 Tab 自动连发不反复闪烁
    card = ShotCard(_result(), {}, dark=True)
    assert card.preview.show_original is False
    QApplication.sendEvent(card, _key_event(Qt.Key_Tab, autorep=False))
    assert card.preview.show_original is True
    QApplication.sendEvent(card, _key_event(Qt.Key_Tab, autorep=True))
    assert card.preview.show_original is True
    QApplication.sendEvent(card.body, _key_event(Qt.Key_Tab, autorep=True))
    assert card.preview.show_original is True
    QApplication.sendEvent(card.body, _key_event(Qt.Key_Tab, autorep=False))
    assert card.preview.show_original is False
    card.close()


def test_toolbar_has_opaque_themed_background_for_visibility(qapp):
    for dark in (True, False):
        card = ShotCard(_result(), {}, dark=dark)
        card.place_near(QRect(100, 100, 360, 140))
        card.show()
        qapp.processEvents()
        img = card.toolbar.grab().toImage()
        center = img.pixelColor(img.width() // 2, img.height() // 2)
        assert center.alpha() >= 200
        card.close()


def test_retranslate_failure_with_original_fallback_still_shows_error(qapp):
    res = _result()
    res.translations = []
    res.translated_text = res.original_text()
    res.aligned = False
    res.error = "请求超时（15s）"
    card = ShotCard(res, {}, dark=True)
    assert not card.status_label.isHidden()
    assert "请求超时" in card.status_label.text()
    assert card.retry_btn.isEnabled() is True
    assert card.dir_btn.isEnabled() is True
    card.close()


def test_retranslate_keep_size_preserves_content_and_same_text_keeps_overlay(qapp):
    res = _result(lines=[_line("hello", 10, 10, 60, 20)], translations=["你好"])
    card = ShotCard(res, {}, dark=True)
    card.place_near(QRect(100, 100, 240, 120))
    card.show_loading("正在重新翻译…", keep_size=True)
    # 重译等待态不把卡片清成空白
    assert card.preview.result is res

    # 切换方向后译文与原文一致时，原图模式仍可用，不被强制踢回文本视图
    same = _result(lines=[_line("hello", 10, 10, 60, 20)],
                   translations=["hello"], direction="zh2en")
    card.update_result(same)
    assert card._preview_available() is True
    assert card._overlay_active() is True
    card.close()
