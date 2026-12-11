# -*- coding: utf-8 -*-
"""截图翻译架构重构与缺陷修复回归测试。"""

import threading

import pytest

import quicktranslate.llm as llm
import quicktranslate.ui.main_window as main_window
import quicktranslate.ocr.ocr_engine as ocr_engine
import qt
import quicktranslate.shot.screenshot_capture as screenshot_capture
import quicktranslate.shot.shot_layout as shot_layout
import quicktranslate.shot.shot_pipeline as shot_pipeline
import quicktranslate.ui.shot_window as shot_window
import quicktranslate.win_platform as win_platform
import quicktranslate.workers as workers
from quicktranslate.qt_compat import QColor, QImage, QObject, QPoint, QRect, pyqtSignal
from quicktranslate.ui.shot_overlay import ScreenshotOverlay
from quicktranslate.shot.shot_types import NoTextError, OcrLine, ShotCanceledError, ShotResult
from quicktranslate.ui.shot_window import ShotCard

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
    from quicktranslate.qt_compat import Qt
    return QKeyEvent(ev_type, key, Qt.NoModifier, "", autorep)


def test_long_press_tab_autorepeat_ignored_on_overlay_and_card(qapp):
    from quicktranslate.qt_compat import QApplication, Qt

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


# ---------------------------------------------------------------- 8. 本轮深度审查修复回归

def test_shot_cache_isolated_and_includes_domain(data_dir, monkeypatch):
    import json
    import time
    import quicktranslate.config_store as config_store

    # 预先写入一条 3 天前的普通翻译缓存，不应被截图缓存的 24h TTL 删掉
    old_ts = time.time() - 3 * 86400
    config_store.save_cache(
        config_store.TRANSLATE_CACHE_PATH,
        {"m|general|刚度": {"ts": old_ts, "data": ["stiffness"]}},
    )
    calls = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        calls.append(messages[0]["content"])
        return '["result-%d"]' % len(calls)

    monkeypatch.setattr(llm, "chat", fake_chat)
    out1 = llm.translate_lines({"model": "m"}, ["刚度"], domain="dev")
    out2 = llm.translate_lines({"model": "m"}, ["刚度"], domain="dev")
    out3 = llm.translate_lines({"model": "m"}, ["刚度"], domain="academic")
    assert out1 == ["result-1"]
    assert out2 == ["result-1"]
    assert out3 == ["result-2"]
    assert len(calls) == 2
    assert config_store.SHOT_CACHE_PATH.exists()
    normal_cache = json.loads(config_store.TRANSLATE_CACHE_PATH.read_text(encoding="utf-8"))
    assert "m|general|刚度" in normal_cache


def test_translate_lines_chunk_fallback_on_large_batch(data_dir, monkeypatch):
    import json

    batch_sizes = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        user = messages[1]["content"]
        if user.lstrip().startswith("{"):
            lines = json.loads(user)["lines"]
            batch_sizes.append(len(lines))
            if len(lines) > llm.SHOT_CHUNK_SIZE:
                return '["bad"]'
            return json.dumps(["T:" + x for x in lines])
        return '["still-bad"]'

    monkeypatch.setattr(llm, "chat", fake_chat)
    lines = ["line %d" % i for i in range(10)]
    out = llm.translate_lines({"model": "m"}, lines, direction="en2zh")
    assert out == ["T:" + x for x in lines]
    # 10 行整批+重试 2 次后按 8 行分块（8 + 2），而不是直接拆成 10 次逐行请求
    assert batch_sizes == [10, 10, 8, 2]


def test_parse_json_array_handles_trailing_brackets_and_scalars():
    assert llm._parse_json_array('["a", "b"]\n[note: extra]') == ["a", "b"]
    assert llm._parse_json_array('[123, true, "ok"]') == ["123", "True", "ok"]


def test_translate_lines_cancel_mid_fallback_does_not_raise(data_dir, monkeypatch):
    import quicktranslate.config_store as config_store

    ev = threading.Event()

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        user = messages[1]["content"]
        if user.lstrip().startswith("{"):
            return '["only-one"]'
        ev.set()
        return "T:" + user

    monkeypatch.setattr(llm, "chat", fake_chat)
    out = llm.translate_lines({"model": "m"}, ["甲", "乙"], cancel_event=ev)
    assert out == ["甲", "乙"]
    assert not config_store.SHOT_CACHE_PATH.exists()


def test_normalize_lines_chains_hyphens_and_keeps_line_height():
    lines = [
        _line("hy-", 0, 0, 40, 20),
        _line("phen-", 0, 24, 50, 20),
        _line("ated", 0, 48, 40, 20),
        _line("far-", 0, 120, 40, 20),
        _line("away", 0, 220, 40, 20),
    ]
    merged = shot_pipeline.normalize_lines(lines)
    assert [line.text for line in merged] == ["hyphenated", "far-", "away"]
    assert merged[0].height == 20


def test_group_paragraphs_tolerates_same_row_jitter():
    lines = [
        _line("名称", 30, 42, 42, 20),
        _line("类型", 380, 43, 42, 20),
        _line("大小", 702, 41, 42, 20),
    ]
    assert shot_pipeline.group_paragraphs(lines) == [[0, 1, 2]]


def test_overlay_tiny_click_does_not_stick_card_in_loading(win, qapp, monkeypatch):
    try:
        from PyQt6.QtTest import QTest
    except ImportError:
        from PyQt5.QtTest import QTest

    overlay = ScreenshotOverlay(_img(400, 300))
    overlay.setGeometry(0, 0, 400, 300)
    win._shot.overlay = overlay
    overlay.selection_started.connect(win._shot.on_reselect)
    overlay.selection_aborted.connect(win._shot.on_selection_aborted)

    card = ShotCard(_result(translations=["已启用"]), win.cfg, dark=True)
    win._shot.card = card
    card.show()
    qapp.processEvents()

    # 1. 纯点击（无拖拽）：不应触发 on_reselect，卡片不能变 loading
    QTest.mousePress(overlay, qt.Qt.LeftButton, qt.Qt.NoModifier, QPoint(20, 20))
    QTest.mouseRelease(overlay, qt.Qt.LeftButton, qt.Qt.NoModifier, QPoint(22, 22))
    qapp.processEvents()
    assert card._loading is False
    assert card.copy_btn.isEnabled() is True

    # 2. 拖出 >= 4px 触发 on_reselect，再缩回 < 8px 松手：selection_aborted 应恢复卡片
    from tests.test_shot_ui import send_mouse_move
    QTest.mousePress(overlay, qt.Qt.LeftButton, qt.Qt.NoModifier, QPoint(20, 20))
    send_mouse_move(overlay, QPoint(26, 20))
    assert card._loading is True
    send_mouse_move(overlay, QPoint(22, 22))
    QTest.mouseRelease(overlay, qt.Qt.LeftButton, qt.Qt.NoModifier, QPoint(22, 22))
    qapp.processEvents()
    assert card._loading is False
    assert card.copy_btn.isEnabled() is True
    assert card.preview.result is not None
    overlay.close()
    card.close()


def test_region_failure_clears_frozen_and_restores_card(win, qapp):
    overlay = ScreenshotOverlay(_img(400, 300))
    win._shot.overlay = overlay
    win._shot.frozen = _img(400, 300)
    card = ShotCard(_result(translations=["已启用"]), win.cfg, dark=True)
    win._shot.card = card
    win._shot_error = lambda msg: None

    win._on_shot_reselect()
    assert card._loading is True
    win._on_shot_region(QRect())
    assert win._shot_frozen is None
    assert win._shot_overlay is None
    assert card._loading is False
    card.close()


def test_apply_theme_refreshes_table_html_and_preview(win, qapp):
    lines = [_line("Name", 10, 10, 40, 20), _line("Type", 200, 10, 40, 20),
             _line("A", 10, 40, 40, 20), _line("B", 200, 40, 40, 20)]
    res = _result(lines=lines, translations=["名称", "类型", "A", "B"])
    card = ShotCard(res, win.cfg, dark=True)
    win._shot.card = card
    dark_html = card.body.toHtml()
    assert "#E8EAED" in dark_html or "#e8eaed" in dark_html
    win._shot.apply_theme(win.cfg, False)
    light_html = card.body.toHtml()
    assert card.preview._dark is False
    assert "#1F2329" in light_html or "#1f2329" in light_html
    card.close()


def test_toolbar_drags_card_in_text_mode(qapp):
    try:
        from PyQt6.QtCore import QEvent as _Event, QPointF
        from PyQt6.QtGui import QMouseEvent
        press_type, move_type, release_type = (
            _Event.Type.MouseButtonPress, _Event.Type.MouseMove,
            _Event.Type.MouseButtonRelease)
    except ImportError:
        from PyQt5.QtCore import QEvent as _Event, QPointF
        from PyQt5.QtGui import QMouseEvent
        press_type, move_type, release_type = (
            _Event.MouseButtonPress, _Event.MouseMove,
            _Event.MouseButtonRelease)

    card = ShotCard(_result(translations=["你好"]), {}, dark=True)
    card.place_near(QRect(120, 120, 360, 140))
    card.show()
    qapp.processEvents()
    before = card.pos()
    start = card.toolbar.title_label.geometry().center()
    QApplication_cls = qt.QApplication
    QApplication_cls.sendEvent(card.toolbar, QMouseEvent(
        press_type, QPointF(start), QPointF(card.toolbar.mapToGlobal(start)),
        qt.Qt.LeftButton, qt.Qt.LeftButton, qt.Qt.NoModifier))
    moved = start + QPoint(25, 18)
    QApplication_cls.sendEvent(card.toolbar, QMouseEvent(
        move_type, QPointF(moved), QPointF(card.toolbar.mapToGlobal(moved)),
        qt.Qt.NoButton, qt.Qt.LeftButton, qt.Qt.NoModifier))
    QApplication_cls.sendEvent(card.toolbar, QMouseEvent(
        release_type, QPointF(moved), QPointF(card.toolbar.mapToGlobal(moved)),
        qt.Qt.LeftButton, qt.Qt.NoButton, qt.Qt.NoModifier))
    assert card.pos() == before + QPoint(25, 18)
    card.close()


def test_shot_worker_translate_only_resolves_direction(qapp, monkeypatch):
    monkeypatch.setattr(llm, "translate_lines", lambda *a, **k: ["你好"])
    worker = workers.ShotWorker({"model": "m"}, image=_img(), lines=[_line("hello")], direction="")
    worker.set_source_meta(paragraphs=[[0]], engine="rapid")
    got = []
    worker.done.connect(got.append)
    worker.run()
    assert got and got[0].direction == "en2zh"


def test_shot_on_done_repositions_existing_card_on_reselect_and_keeps_pos_on_retranslate(
        win, qapp, monkeypatch):
    # 1. card 由 show_error_card 在 anchor=None 时创建（_placed == False），
    #    随后框选新区域完成时必须调用一次 place_near(new_anchor)。
    win._shot.anchor = None
    card = win._shot.show_error_card("上次错误")
    assert card._placed is False

    placed_anchors = []
    orig_place_near = card.place_near

    def tracked_place_near(anchor):
        placed_anchors.append(QRect(anchor))
        return orig_place_near(anchor)

    monkeypatch.setattr(card, "place_near", tracked_place_near)

    anchor1 = QRect(320, 240, 260, 140)
    win._shot.anchor = anchor1
    win._shot.place_pending = True
    win._shot.on_done(_result(translations=["首次成功"]))
    assert placed_anchors == [anchor1]
    assert card._placed is True
    assert card._compact is False
    assert card._anchor == anchor1
    assert win._shot.place_pending is False

    # 2. 卡片已有文本行且处于非紧凑态（was_compact == False），重选新区域时
    #    同样必须且只调用一次 place_near(new_anchor)。
    placed_anchors.clear()
    anchor2 = QRect(480, 300, 280, 150)
    win._shot.anchor = anchor2
    win._shot.place_pending = True
    win._shot.on_done(_result(translations=["重选结果"]))
    assert placed_anchors == [anchor2]
    assert card._anchor == anchor2
    assert win._shot.place_pending is False

    # 3. 用户拖动卡片后点击重译：保持原位，不触发 place_near。
    placed_anchors.clear()
    dragged_pos = card.pos() + QPoint(60, 45)
    card.move(dragged_pos)
    created = []

    def make_worker(cfg, image=None, lines=None, direction="", force=False):
        w = _ManualWorker(cfg, image=image, lines=lines, direction=direction, force=force)
        created.append(w)
        return w

    monkeypatch.setattr(workers, "ShotWorker", make_worker)
    win.retranslate_shot("zh2en")
    assert len(created) == 1
    created[0].done.emit(_result(translations=["hello"], direction="zh2en"))
    assert placed_anchors == []
    assert card.pos() == dragged_pos
    card.close()


def test_chunk_fallback_raises_nonfatal_llm_error_without_line_fallback(data_dir, monkeypatch):
    import json

    batch_sizes = []
    each_line_called = []

    def fake_chat(cfg, messages, max_tokens, timeout=None):
        user = messages[1]["content"]
        lines = json.loads(user)["lines"]
        batch_sizes.append(len(lines))
        if len(lines) > llm.SHOT_CHUNK_SIZE:
            return '["bad"]'
        raise llm.LLMError("请求过于频繁（429）")

    def forbid_each_line(*args, **kwargs):
        each_line_called.append(True)
        raise AssertionError("分块返回非致命 LLMError 时不应降级逐行请求")

    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr(llm, "_translate_each_line", forbid_each_line)
    lines = ["line %d" % i for i in range(10)]
    with pytest.raises(llm.LLMError, match="429"):
        llm.translate_lines({"model": "m"}, lines, direction="en2zh")
    assert batch_sizes == [10, 10, 8]
    assert each_line_called == []


def test_parse_json_array_skips_leading_invalid_arrays():
    assert llm._parse_json_array('[]\n["a", "b"]') == ["a", "b"]
    assert llm._parse_json_array('[[]]\n["c", "d"]') == ["c", "d"]
    assert llm._parse_json_array('[{"k": 1}]\n["e", "f"]') == ["e", "f"]
    assert llm._parse_json_array('[] [[]] [{"k": 1}]') is None


def test_cancel_loading_restores_empty_no_text_card(qapp):
    empty = ShotResult(image=_img(), lines=[], error="")
    card = ShotCard(empty, {}, dark=True)
    assert "未识别到文字" in card.status_label.text()
    assert not card.status_label.isHidden()

    card.show_loading("等待选区稳定…")
    assert card._loading is True
    assert "等待选区稳定" in card.status_label.text()

    card.cancel_loading()
    assert card._loading is False
    assert "未识别到文字" in card.status_label.text()
    assert not card.status_label.isHidden()
    assert card.retry_btn.isEnabled() is False
    assert card.copy_btn.isEnabled() is False
    assert card.dir_btn.isEnabled() is False

    # result 为 None 时仅清理加载态并隐藏提示
    card.result = None
    card.show_loading("等待中…")
    card.cancel_loading()
    assert card._loading is False
    assert card.status_label.isHidden()
    card.close()
