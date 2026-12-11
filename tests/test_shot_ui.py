# -*- coding: utf-8 -*-
"""截图翻译 UI 单测：框选遮罩、结果卡片、高级设置三项（全部离屏，不抓屏）。"""

import pytest

import qt
from quicktranslate.qt_compat import QApplication, QColor, QImage, QPoint, QRect, Qt
from quicktranslate.ui.shot_overlay import MIN_SELECTION, ScreenshotOverlay
from quicktranslate.ui.shot_window import (MAX_WIDTH, MIN_WIDTH, ShotCard, ShotPreview,
                         _rect_overlap_ratio, build_table, table_html)
from quicktranslate.shot.shot_types import OcrLine, ShotResult

try:  # PyQt6 主线
    from PyQt6.QtGui import QFont, QFontDatabase
    from PyQt6.QtTest import QTest

    _FMT_RGB32 = QImage.Format.Format_RGB32
except ImportError:  # PyQt5 兼容
    from PyQt5.QtGui import QFont, QFontDatabase
    from PyQt5.QtTest import QTest

    _FMT_RGB32 = QImage.Format_RGB32


# ---------------------------------------------------------------- 辅助

def make_image(width=400, height=300, color=QColor(32, 32, 32)):
    image = QImage(width, height, _FMT_RGB32)
    image.fill(color)
    return image


def make_result(lines=None, translation="", direction="zh2en", error=""):
    lines = list(lines) if lines is not None else [
        OcrLine("hello", QRect(10, 10, 60, 16), height=16)]
    result = ShotResult(image=make_image(200, 100), lines=lines)
    result.direction = direction
    result.translated_text = translation
    if translation:
        result.translations = [translation]
    result.error = error
    return result


def send_mouse_move(widget, pos):
    """PyQt5 的 QTest.mouseMove 在 offscreen 下不投递，手动发一个左键拖动事件。"""
    try:
        from PyQt6.QtCore import QEvent as _Event, QPointF
        from PyQt6.QtGui import QMouseEvent
        move_type = _Event.Type.MouseMove
    except ImportError:
        from PyQt5.QtCore import QEvent as _Event, QPointF
        from PyQt5.QtGui import QMouseEvent
        move_type = _Event.MouseMove
    local = QPointF(pos)
    event = QMouseEvent(move_type, local, local, QPointF(widget.mapToGlobal(pos)),
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(widget, event)


def make_overlay(width=400, height=300):
    overlay = ScreenshotOverlay(make_image(width, height))
    overlay.setGeometry(0, 0, width, height)
    overlay.show()
    QTest.qWait(10)
    return overlay


# ---------------------------------------------------------------- 框选遮罩

def test_overlay_drag_emits_selected_image_rect(qapp):
    overlay = make_overlay()
    got = []
    overlay.selected.connect(got.append)
    QTest.mousePress(overlay, Qt.LeftButton, Qt.NoModifier, QPoint(50, 40))
    send_mouse_move(overlay, QPoint(200, 150))
    qapp.processEvents()
    QTest.mouseRelease(overlay, Qt.LeftButton, Qt.NoModifier, QPoint(200, 150))
    qapp.processEvents()
    assert len(got) == 1
    rect = got[0]
    # 控件与冻结图 1:1，选区落在 (50,40) 到 (200,150) 之间
    assert rect.left() == 50
    assert rect.top() == 40
    assert 145 <= rect.width() <= 151
    assert 105 <= rect.height() <= 111


def test_overlay_selection_locks_and_keeps_frame(qapp):
    overlay = make_overlay()
    selected = []
    overlay.selected.connect(selected.append)
    QTest.mousePress(overlay, Qt.LeftButton, Qt.NoModifier, QPoint(50, 40))
    send_mouse_move(overlay, QPoint(200, 150))
    QTest.mouseRelease(overlay, Qt.LeftButton, Qt.NoModifier, QPoint(200, 150))
    qapp.processEvents()
    assert len(selected) == 1
    assert overlay._locked is True
    assert overlay.isVisible() is True
    # 再按下即解除锁定，允许重新框选
    QTest.mousePress(overlay, Qt.LeftButton, Qt.NoModifier, QPoint(60, 50))
    assert overlay._locked is False
    overlay.close()


def test_overlay_escape_cancels(qapp):
    overlay = make_overlay()
    canceled = []
    overlay.canceled.connect(lambda: canceled.append(True))
    QTest.keyClick(overlay, Qt.Key_Escape)
    qapp.processEvents()
    assert canceled == [True]


def test_overlay_right_click_cancels(qapp):
    overlay = make_overlay()
    canceled = []
    overlay.canceled.connect(lambda: canceled.append(True))
    QTest.mouseClick(overlay, Qt.RightButton, Qt.NoModifier, QPoint(120, 90))
    qapp.processEvents()
    assert canceled == [True]


def test_overlay_tiny_selection_stays_open(qapp):
    overlay = make_overlay()
    selected, canceled = [], []
    overlay.selected.connect(selected.append)
    overlay.canceled.connect(lambda: canceled.append(True))
    QTest.mousePress(overlay, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
    QTest.mouseRelease(overlay, Qt.LeftButton, Qt.NoModifier,
                       QPoint(10 + MIN_SELECTION - 2, 10 + MIN_SELECTION - 2))
    qapp.processEvents()
    assert selected == []
    assert canceled == []
    assert "太小" in overlay._hint
    overlay.close()


def test_overlay_tab_emits_original_toggle(qapp):
    overlay = make_overlay()
    toggles = []
    overlay.original_toggled.connect(lambda: toggles.append(True))
    QTest.keyClick(overlay, Qt.Key_Tab)
    assert toggles == [True]
    overlay.close()


# ---------------------------------------------------------------- 结果卡片

def test_card_width_clamped_to_limits(qapp):
    card = ShotCard(make_result(), {}, dark=True)
    assert card.card_width(QRect(0, 0, 80, 40)) == MIN_WIDTH
    assert card.card_width(None) == MIN_WIDTH
    assert card.card_width(QRect(0, 0, 5000, 40)) == MAX_WIDTH
    card.deleteLater()


def test_card_place_near_right_edge_flips_left(qapp):
    card = ShotCard(make_result(), {}, dark=True)
    avail = qapp.primaryScreen().availableGeometry()
    # 高度占满屏幕：右侧、下方、上方都放不下，只能翻到左侧。
    anchor = QRect(avail.right() - 60, avail.top() + 20,
                   50, avail.height() - 40)
    card.place_near(anchor)
    geo = card.geometry()
    assert geo.left() >= avail.left()
    assert geo.right() <= avail.right()
    assert geo.top() >= avail.top()
    assert geo.bottom() <= avail.bottom()
    # 右侧、下方、上方都放不下，卡片翻到选区左边
    assert geo.right() < anchor.left()
    card.deleteLater()


def test_card_place_near_prefers_right_side(qapp):
    card = ShotCard(make_result(), {}, dark=True)
    avail = qapp.primaryScreen().availableGeometry()
    anchor = QRect(avail.left() + 40, avail.top() + 40, 240, 120)
    card.place_near(anchor)
    geo = card.geometry()
    assert geo.left() > anchor.right()
    assert not geo.intersects(anchor)
    card.deleteLater()


def ok_size(size, anchor_size):
    return (size.width(), size.height()) == (anchor_size.width(), anchor_size.height())

class _FixedScreen:
    def __init__(self, rect):
        self._rect = rect

    def availableGeometry(self):
        return self._rect


def test_card_place_near_matches_selection_size_when_no_side(qapp):
    """内容区必须和选区一样大；四周放不下时直接覆盖选区原位置。"""
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(288, 198, 864, 495)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    assert (card.width(), card.height()) == (anchor.width(), anchor.height())
    assert card.geometry() == anchor
    assert (card.panel.width(), card.panel.height()) == (
        anchor.width(), anchor.height())
    assert card.toolbar.isVisible()
    card.deleteLater()


def test_toolbar_sits_outside_content_with_transparent_border(qapp):
    """按钮在内容框外侧，工具条具备高对比度主题底色与边框，清晰可见且防点击穿透。"""
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(100, 100, 420, 180)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    toolbar = card.toolbar
    assert toolbar.parent() is card
    assert toolbar.isVisible()
    assert not toolbar.geometry().intersects(card.geometry())
    assert toolbar.testAttribute(Qt.WA_TranslucentBackground)
    sheet = toolbar.styleSheet()
    assert "border: 1px solid" in sheet
    # paintEvent 必须绘制高不透明度底色与边框，既清晰可见又避免透明区点击穿透。
    image = toolbar.grab().toImage()
    mid = image.height() // 2
    edge = [image.pixelColor(x, mid).alpha() for x in (0, 1, 2)]
    center_alpha = image.pixelColor(image.width() // 2, mid).alpha()
    assert max(edge) > 0
    assert center_alpha >= 200
    card.deleteLater()

def test_card_place_near_keeps_selection_size_when_side_available(qapp):
    """右侧放得下时贴到右侧，内容尺寸仍严格等于选区尺寸。"""
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(100, 100, 600, 150)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    geo = card.geometry()
    assert (geo.width(), geo.height()) == (anchor.width(), anchor.height())
    assert geo.left() > anchor.right()
    assert not geo.intersects(anchor)
    assert not card.toolbar.geometry().intersects(card.geometry())
    card.deleteLater()


def test_card_keeps_selection_size_after_content_update(qapp):
    """重译后内容区尺寸不变，长正文在卡片内部滚动，不再把窗口撑高。"""
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(100, 100, 600, 150)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    lines = [
        OcrLine("line %02d longer content" % i,
                QRect(10, i * 24, 500, 20), height=20)
        for i in range(18)
    ]
    translations = ["译: " + line.text for line in lines]
    result = ShotResult(image=make_image(600, 150), lines=lines)
    result.direction = "en2zh"
    result.translations = translations
    result.translated_text = "\n".join(translations)
    card.update_result(result)
    card._view_mode = "text"
    card._refresh_view()
    qapp.processEvents()
    assert (card.width(), card.height()) == (anchor.width(), anchor.height())
    assert card.body.verticalScrollBar().maximum() > 0
    card.deleteLater()


def test_card_place_near_below_keeps_selection_height(qapp):
    """选区下方放得下时，卡片仍保持选区的高度。"""
    lines = [
        OcrLine("row %02d with a long line of text" % i,
                QRect(10, i * 24, 900, 20), height=20)
        for i in range(40)
    ]
    translations = ["译文: " + line.text for line in lines]
    result = ShotResult(image=make_image(1080, 300), lines=lines)
    result.direction = "zh2en"
    result.translations = translations
    result.translated_text = "\n".join(translations)
    card = ShotCard(result, {}, dark=True)
    card._view_mode = "text"
    card._refresh_view()
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(100, 100, 1080, 300)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    geo = card.geometry()
    assert screen.availableGeometry().contains(geo)
    assert not geo.intersects(anchor)
    assert geo.top() > anchor.bottom()
    assert (geo.width(), geo.height()) == (anchor.width(), anchor.height())
    assert card.body.verticalScrollBar().maximum() > 0
    card.deleteLater()


def test_card_place_near_covers_selection_when_no_side(qapp):
    """同尺寸内容四周都放不下时覆盖选区，原图对照铺满整个内容区。"""
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(100, 100, 1080, 532)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    assert card.geometry() == anchor
    assert card.stack.currentWidget() is card.preview
    assert ok_size(card.preview.size(), anchor.size())
    card.deleteLater()

def test_table_card_keeps_selection_size(qapp):
    """表格卡片也按选区尺寸显示，内容多时在内部滚动。"""
    lines = _table_lines()
    result = ShotResult(image=make_image(920, 360), lines=lines)
    result.direction = "en2zh"
    result.translations = _table_translations()
    result.translated_text = "Name\nType"
    card = ShotCard(result, {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(110, 68, 1080, 563)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    assert card.geometry() == anchor
    assert card._table is not None
    assert card._table["row_count"] == 4
    card.deleteLater()


def test_card_place_near_bottom_keeps_inside_screen(qapp):
    card = ShotCard(make_result(), {}, dark=True)
    avail = qapp.primaryScreen().availableGeometry()
    anchor = QRect(avail.left() + 20, avail.bottom() - 5, 120, 4)
    card.place_near(anchor)
    geo = card.geometry()
    assert geo.bottom() <= avail.bottom()
    assert geo.top() >= avail.top()
    card.deleteLater()


def test_card_place_near_large_selection_keeps_exact_size(qapp):
    """大选区四周都放不下同尺寸内容时，内容覆盖选区且不缩小。"""
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(80, 220, 1280, 640)
    card.place_near(anchor)
    card.show()
    qapp.processEvents()
    assert card.geometry() == anchor
    assert (card.panel.width(), card.panel.height()) == (
        anchor.width(), anchor.height())
    card.deleteLater()


def test_card_drag_only_on_non_interactive_areas(qapp):
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    card.show()
    qapp.processEvents()
    center = card.rect().center()
    assert card._can_drag_at(center) is True
    card._view_mode = "text"
    card._refresh_view()
    qapp.processEvents()
    assert card._can_drag_at(center) is False
    body = card.body.mapTo(card, QPoint(8, 8))
    assert card._can_drag_at(body) is False
    card.deleteLater()


def test_card_can_be_dragged_from_overlay(qapp):
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    card.move(100, 100)
    card.show()
    qapp.processEvents()
    before = card.pos()
    start = card.rect().center()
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
    press = QMouseEvent(press_type, QPointF(start),
                        QPointF(card.mapToGlobal(start)), Qt.LeftButton,
                        Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(card, press)
    moved = start + QPoint(34, 26)
    move = QMouseEvent(move_type, QPointF(moved),
                       QPointF(card.mapToGlobal(moved)), Qt.NoButton,
                       Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(card, move)
    release = QMouseEvent(release_type, QPointF(moved),
                          QPointF(card.mapToGlobal(moved)), Qt.LeftButton,
                          Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(card, release)
    assert card.pos() == before + QPoint(34, 26)
    card.deleteLater()


def test_card_copy_uses_translated_text(qapp):
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    assert card.copy_all() == "你好"
    assert qapp.clipboard().text() == "你好"
    card.deleteLater()


def test_card_direction_toggle_emits_opposite(qapp):
    card = ShotCard(make_result(translation="Name", direction="zh2en"), {}, dark=True)
    got = []
    card.direction_changed.connect(got.append)
    assert "英→中" in card.dir_btn.text()
    card.dir_btn.click()
    qapp.processEvents()
    assert got == ["en2zh"]
    card.update_result(make_result(translation="名称", direction="en2zh"))
    assert "中→英" in card.dir_btn.text()
    card.dir_btn.click()
    qapp.processEvents()
    assert got == ["en2zh", "zh2en"]
    card.deleteLater()


def test_card_retry_signal(qapp):
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    fired = []
    card.retranslate.connect(lambda: fired.append(True))
    card.retry_btn.click()
    qapp.processEvents()
    assert fired == [True]
    card.deleteLater()


def test_card_update_result_swaps_text(qapp):
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    assert card.body.toPlainText() == "你好"
    card.update_result(make_result(translation="世界"))
    assert card.body.toPlainText() == "世界"
    card.deleteLater()


def _table_lines():
    return [
        OcrLine("名称", QRect(30, 42, 42, 20), height=20),
        OcrLine("类型", QRect(380, 43, 42, 20), height=20),
        OcrLine("大小", QRect(702, 44, 42, 20), height=20),
        OcrLine("report", QRect(30, 123, 42, 17), height=17),
        OcrLine("ocx", QRect(91, 129, 33, 11), height=11),
        OcrLine("Word", QRect(380, 123, 54, 17), height=17),
        OcrLine("128 KB", QRect(702, 124, 65, 16), height=16),
        OcrLine("截图.png", QRect(30, 203, 85, 22), height=22),
        OcrLine("PNG", QRect(382, 204, 42, 16), height=16),
        OcrLine("2.4 MB", QRect(701, 204, 67, 16), height=16),
        OcrLine("f.xlsx", QRect(30, 283, 84, 20), height=20),
        OcrLine("Excel", QRect(382, 283, 48, 17), height=17),
        OcrLine("96 KB", QRect(701, 284, 54, 16), height=16),
    ]


def _table_translations():
    return [
        "Name", "Type", "Size", "report", "ocx", "Word", "128 KB",
        "screenshot.png", "PNG", "2.4 MB", "f.xlsx", "Excel", "96 KB",
    ]


def test_build_table_reconstructs_rows_and_columns():
    lines = _table_lines()
    table = build_table(lines, _table_translations(), 920)
    assert table is not None
    assert table["row_count"] == 4
    assert table["col_count"] == 3
    assert table["rows"][0][0] == {"original": "名称", "translated": "Name"}
    assert table["rows"][2][0]["translated"] == "screenshot.png"
    assert table["plain"].splitlines()[0] == "Name	Type	Size"
    assert table["plain"].splitlines()[3] == "f.xlsx	Excel	96 KB"


def test_build_table_merges_fragment_columns():
    lines = _table_lines() + [
        OcrLine(".docx", QRect(85, 138, 59, 21), height=21),
        OcrLine(".docx", QRect(85, 218, 59, 21), height=21),
    ]
    table = build_table(lines, [], 920)
    assert table is not None
    assert table["col_count"] == 3, table["col_count"]


def test_build_table_ignores_plain_paragraphs():
    lines = [
        OcrLine("first line", QRect(10, 0, 180, 20), height=20),
        OcrLine("second line", QRect(10, 30, 180, 20), height=20),
        OcrLine("third line", QRect(10, 60, 180, 20), height=20),
        OcrLine("fourth line", QRect(10, 90, 180, 20), height=20),
    ]
    assert build_table(lines, ["a", "b", "c", "d"], 200) is None


def test_table_html_escapes_and_aligns_cells(qapp):
    table = {
        "rows": [[{"original": "a < b", "translated": "x & y"}]],
        "col_count": 2,
        "row_count": 1,
        "plain": "x & y",
        "widths": [40, 60],
    }
    rendered = table_html(table, dark=False)
    assert "<table" in rendered
    assert "&lt;" in rendered
    assert "&amp;" in rendered
    assert "width:40" not in rendered  # 宽度写在 td 的 width 属性里
    assert 'width="40%"' in rendered


def test_card_renders_table_and_copies_tab_text(qapp):
    lines = _table_lines()
    result = ShotResult(image=make_image(920, 360), lines=lines)
    result.direction = "en2zh"
    result.translations = _table_translations()
    result.translated_text = "Name\nType"
    card = ShotCard(result, {}, dark=True)
    assert card._table is not None
    assert card._overlay_active()
    # 原图模式复制按行序全文；切到文本表格后复制制表符表格。
    assert card.copy_all() == "Name\nType"
    card.toggle_view()
    assert "<table" in card.body.toHtml().lower()
    assert "Name" in card.body.toHtml()
    assert "\t" in card.copy_all()
    card.deleteLater()


def test_error_card_stays_compact_for_large_selection(qapp):
    card = ShotCard(make_result(lines=[], error="选区文字过多（96 行 / 1688 字）"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    anchor = QRect(100, 100, 1200, 700)
    card.place_near(anchor)
    assert card.width() <= MAX_WIDTH
    assert card.height() <= 220
    assert card.width() < anchor.width()
    assert "选区文字过多" in card.status_label.text()
    card.deleteLater()


def test_card_show_error_keeps_original_text(qapp):
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    card.show_error("翻译超时")
    assert "翻译超时" in card.status_label.text()
    assert card.body.toPlainText() == "hello"
    assert card.retry_btn.isEnabled() is True
    card.deleteLater()


def test_preview_paints_translated_text_over_original(qapp):
    image = make_image(200, 100, QColor(255, 255, 255))
    lines = [OcrLine("hello", QRect(20, 20, 100, 30), height=30)]
    result = ShotResult(image=image, lines=lines)
    result.translations = ["TRANSLATED"]
    result.translated_text = "TRANSLATED"
    font_id = QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    preview = ShotPreview(result, dark=False)
    if families:
        preview.setFont(QFont(families[0], 12))
    preview.resize(400, 200)
    preview.show()
    qapp.processEvents()
    pix = preview.grab().toImage()
    assert pix.width() == 400 and pix.height() == 200
    # 原图 200×100 放大 2×，行框 (20,20,100,30) 映射到 (40,40,200,60)。
    dark = 0
    for x in range(42, 238, 2):
        for y in range(42, 98, 2):
            if pix.pixelColor(x, y).lightness() < 160:
                dark += 1
    assert dark > 0, "译文没有绘制到原图行框内"
    preview.deleteLater()


def test_preview_original_mode_hides_translations(qapp):
    image = make_image(200, 100, QColor(255, 255, 255))
    lines = [OcrLine("hello", QRect(0, 0, 200, 100), height=100)]
    result = ShotResult(image=image, lines=lines)
    result.translations = ["TRANSLATED"]
    result.translated_text = "TRANSLATED"
    preview = ShotPreview(result, dark=False)
    preview.resize(200, 100)
    preview.show()
    qapp.processEvents()
    preview.set_show_original(True)
    qapp.processEvents()
    plain = preview.grab().toImage()
    dark = 0
    for x in range(2, plain.width(), 2):
        for y in range(2, plain.height(), 2):
            if plain.pixelColor(x, y).lightness() < 160:
                dark += 1
    assert dark == 0, "原文模式不应再叠译文"
    preview.deleteLater()


def test_rect_overlap_ratio_detects_stacked_translations():
    assert _rect_overlap_ratio(QRect(0, 0, 20, 20), QRect(0, 0, 20, 20)) == 1.0
    assert _rect_overlap_ratio(QRect(0, 0, 20, 20), QRect(100, 100, 20, 20)) == 0.0
    # 一半面积重叠：绘制时应判定为同一块区域，避免两条译文互相覆盖。
    assert _rect_overlap_ratio(QRect(0, 0, 20, 20), QRect(10, 0, 20, 20)) == 0.5


def test_card_show_loading_clears_old_result(qapp):
    card = ShotCard(make_result(translation="旧译文"), {}, dark=True)
    assert card._overlay_active() is True
    card.show_loading("正在识别新选区…")
    assert card._loading is True
    assert card.status_label.text() == "正在识别新选区…"
    assert card.body.toPlainText() == ""
    assert card.copy_btn.isEnabled() is False
    assert card.retry_btn.isEnabled() is False
    assert card.view_btn.isEnabled() is False
    assert card.dir_btn.isEnabled() is False

    card.update_result(make_result(translation="新译文"))
    assert card._loading is False
    # 重选期间临时切到文本占位，新结果到了要回到用户原先的查看方式
    # （默认原图对照），不能把卡片永久留在文本模式。
    assert card._view_mode == "overlay"
    assert card.stack.currentWidget() is card.preview
    assert card.body.toPlainText() == "新译文"
    assert card.status_label.isHidden()
    assert card.retry_btn.isEnabled() is True
    card.deleteLater()


def test_loading_collapses_placed_card(qapp):
    """已经开始展示的卡片，重新框选时先收成紧凑等待态，别继续挡屏。"""
    card = ShotCard(make_result(translation="旧译文"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    card.show()
    card.place_near(QRect(120, 120, 800, 500))
    qapp.processEvents()
    assert card.height() == 500
    card.show_loading("正在识别新选区…")
    qapp.processEvents()
    assert card.height() == 150
    assert card.stack.currentWidget() is card.body
    assert card._view_mode_before_loading == "overlay"
    card.deleteLater()


def test_new_result_expands_waiting_card_to_selection_size(qapp):
    """等待态收成 150 后，新结果到达必须重新铺成选区大小。"""
    card = ShotCard(make_result(translation="旧译文"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    card.show()
    card.place_near(QRect(120, 120, 800, 500))
    card.show_loading("正在识别新选区…")
    qapp.processEvents()
    assert card.height() == 150
    lines = [OcrLine("hello", QRect(10, 10, 60, 16), height=16)]
    result = ShotResult(image=make_image(800, 500), lines=lines)
    result.translations = ["你好"]
    result.translated_text = "你好"
    card.update_result(result)
    qapp.processEvents()
    assert (card.width(), card.height()) == (800, 500)
    card.deleteLater()


def test_error_after_loading_uses_compact_height(qapp):
    """等待态收成 150 后，错误卡用紧凑高度展示工具条里的错误提示。"""
    card = ShotCard(make_result(translation="旧译文"), {}, dark=True)
    screen = _FixedScreen(QRect(0, 0, 1440, 900))
    card._screen_for = lambda anchor: screen
    card.show()
    card.place_near(QRect(120, 120, 800, 500))
    card.show_loading("正在识别新选区…")
    qapp.processEvents()
    assert card.height() == 150
    msg = "选区文字过多（241 行 / 20000 字），请缩小范围或分段翻译"
    card.show_error(msg)
    qapp.processEvents()
    assert 140 <= card.height() <= 220
    assert msg in card.status_label.text()
    assert card.dir_btn.isEnabled() is False
    card.deleteLater()


def test_card_overlay_defaults_toggle_and_copy(qapp):
    lines = [
        OcrLine("Name", QRect(0, 0, 80, 20), height=20),
        OcrLine("Type", QRect(0, 30, 80, 20), height=20),
    ]
    result = ShotResult(image=make_image(200, 100), lines=lines)
    result.translations = ["名称", "类型"]
    result.translated_text = "名称\n类型"
    card = ShotCard(result, {}, dark=True)
    assert card._overlay_active() is True
    assert card.stack.currentWidget() is card.preview
    assert card.view_btn.text() == "文本"
    assert card.copy_all() == "名称\n类型"
    card.toggle_view()
    assert card.stack.currentWidget() is card.body
    assert card.view_btn.text() == "原图"
    assert "名称" in card.copy_all()
    # 用户切到文本模式后，重译/换方向不应被强行切回原图。
    card.update_result(result)
    assert card._view_mode == "text"
    assert card.stack.currentWidget() is card.body
    card.deleteLater()


def test_card_tab_toggles_original_and_resets(qapp):
    lines = [OcrLine("hello", QRect(0, 0, 120, 20), height=20)]
    result = ShotResult(image=make_image(200, 100), lines=lines)
    result.translations = ["你好"]
    result.translated_text = "你好"
    card = ShotCard(result, {}, dark=True)
    assert card.preview.show_original is False
    card.show()
    QTest.keyClick(card, Qt.Key_Tab)
    assert card._view_mode == "overlay"
    assert card.preview.show_original is True
    assert card.stack.currentWidget() is card.preview
    QTest.keyClick(card, Qt.Key_Tab)
    assert card.preview.show_original is False
    # 文本区获得焦点时也要截住 Tab，不能让焦点跳走。
    card.body.setFocus()
    QTest.keyClick(card.body, Qt.Key_Tab)
    assert card.preview.show_original is True
    QTest.keyClick(card.body, Qt.Key_Tab)
    assert card.preview.show_original is False
    # 文本模式按 Tab 先看原文，第二下回译文。
    card.toggle_view()
    assert card.stack.currentWidget() is card.body
    QTest.keyClick(card, Qt.Key_Tab)
    assert card.preview.show_original is True
    # 新结果或等待态必须重置，不能沿用上一轮的原文状态。
    card.update_result(result)
    assert card.preview.show_original is False
    card.toggle_original()
    card.show_loading("正在识别新选区…")
    assert card.preview.show_original is False
    card.deleteLater()


def test_error_mode_forces_text_view(qapp):
    card = ShotCard(make_result(translation="你好"), {}, dark=True)
    assert card._overlay_active() is True
    card.show_error("翻译超时")
    assert card._view_mode == "text"
    assert card.stack.currentWidget() is card.body
    assert card.view_btn.isEnabled() is False
    card.deleteLater()


def test_preview_extends_table_cell_span(qapp):
    """译文可画到同排下一单元格前，避免只按紧贴文字的 OCR 框裁成 E...。"""
    lines = [
        OcrLine("名称", QRect(10, 10, 40, 20), height=20),
        OcrLine("类型", QRect(200, 10, 40, 20), height=20),
    ]
    result = ShotResult(image=make_image(400, 100), lines=lines)
    result.translations = ["EN:名称", "EN:类型"]
    preview = ShotPreview(result)
    assert preview._line_span(0, lines[0], lines) == 187
    assert preview._line_span(1, lines[1], lines) == 200
    preview.deleteLater()

def test_card_no_lines_disables_retry(qapp):
    card = ShotCard(make_result(lines=[], error=""), {}, dark=True)
    assert card.retry_btn.isEnabled() is False
    assert "未识别到文字" in card.status_label.text()
    card.deleteLater()


def test_card_untranslated_shows_hint_and_allows_retry(qapp):
    card = ShotCard(make_result(translation=""), {}, dark=True)
    assert card.retry_btn.isEnabled() is True
    assert "翻译失败" in card.status_label.text()
    assert card.body.toPlainText() == "hello"
    card.deleteLater()


# ---------------------------------------------------------------- 高级设置

def test_settings_shot_defaults(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({}))
    assert dlg.shot_hotkey.text() == "Alt+S"
    assert dlg.ocr_lang.currentData() == "auto"
    assert dlg.upscale_small.isChecked() is True
    dlg.deleteLater()


def test_settings_shot_fields_roundtrip(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({}))
    dlg.shot_hotkey.setText("Ctrl+Alt+S")
    idx = dlg.ocr_lang.findData("zh-Hans-CN")
    dlg.ocr_lang.setCurrentIndex(idx)
    dlg.upscale_small.setChecked(False)
    cfg = dlg.build_config()
    assert cfg["hotkey_screenshot"] == "Ctrl+Alt+S"
    assert cfg["shot_ocr_lang"] == "zh-Hans-CN"
    assert cfg["shot_upscale_small"] is False
    dlg.deleteLater()


def test_settings_rejects_three_duplicate_hotkeys(qapp):
    dlg = qt.SettingsDialog(qt._merge_config({"api_key": "sk"}))
    dlg.shot_hotkey.setText(dlg.hotkey.text())
    dlg._save()
    assert dlg.result() == 0
    assert "不能相同" in dlg.status.text()
    dlg.deleteLater()
