# -*- coding: utf-8 -*-
"""主窗口：热键、翻译、详情、托盘与生命周期。"""

import copy
import ctypes
import ctypes.wintypes as wt
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import config_store
import win_platform
import workers
from qt_compat import (
    ANTIALIASING, DIALOG_ACCEPTED, EVENT_KEY_PRESS, EVENT_WINDOW_DEACTIVATE,
    FONT_WEIGHT_BOLD, QAction, QApplication, QColor, QCursor, QFont, QFrame,
    QGraphicsDropShadowEffect, QHBoxLayout, QIcon, QLabel, QListWidget, QListWidgetItem,
    QImage, QMenu, QMessageBox, QPainter, QPixmap, QPushButton, QRect, QSize,
    QSystemTrayIcon, QTextBrowser, QTimer, QToolButton, QVBoxLayout, QWidget, Qt,
    TRAY_DOUBLE_CLICK, TRAY_INFORMATION, TRAY_TRIGGER,
)
from config_store import (
    APP_NAME, BASE_DIR, PROVIDER_PRESETS, SELECTION_HOTKEY_ID, SHOT_HOTKEY_ID,
    WINDOW_W, append_history,
    clear_history, get_cached_detail, load_detail_cache, load_history, log, migrate_models,
    normalize_models, save_detail_cache,
)
from llm import DOMAINS, is_translatable, parse_domain_prefix
from theme import (
    app_palette, detail_qss, main_qss, popup_qss, resolve_dark, theme_colors, toast_color,
)
from win_platform import (
    HotkeyFilter, autostart_enabled, restore_clipboard, set_autostart,
)
from workers import DetailWorker
from ui_utils import _event_global_pos, build_detail_html
from widgets import ModelPopup, SmartLineEdit
from dialogs import HistoryDialog, SettingsDialog
from shot_overlay import ScreenshotOverlay
from shot_types import ShotResult
from shot_window import ShotCard

SHOT_AUTO_DELAY_MS = 1000


def _logical_anchor(geometry, rect, scale):
    """物理像素矩形 → Qt 逻辑坐标矩形（高 DPI 下卡片定位用）。"""
    try:
        scale = float(scale or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    if scale <= 0:
        scale = 1.0
    return QRect(
        int(round((geometry.x() + rect.x()) / scale)),
        int(round((geometry.y() + rect.y()) / scale)),
        max(1, int(round(rect.width() / scale))),
        max(1, int(round(rect.height() / scale))),
    )


class MainWindow(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = dict(cfg)
        self.mode = "history"
        self.candidates = []
        self.result_query = None
        self._req = 0
        self._detail_req = 0
        self._workers = []
        self._detail_workers = []
        self._quitting = False
        self._modal_open = False
        self._history_nav = False
        self._filling = False
        self._active_domain = "general"
        self._shown_at = 0.0
        self._drag_pos = None
        self._active_hotkey = self.cfg.get("hotkey", "Alt+Q")
        self._hotkey_ok = False
        self._hotkey_retry = 0
        self._active_selection_hotkey = self.cfg.get("hotkey_selection", "Alt+W")
        self._selection_hotkey_ok = False
        self._active_shot_hotkey = self.cfg.get("hotkey_screenshot", "Alt+S")
        self._shot_hotkey_ok = False
        self._shot_busy = False
        self._shot_overlay = None
        self._shot_card = None
        self._shot_frozen = None
        self._shot_anchor = None
        self._shot_workers = []
        self._shot_pending = None
        self._shot_place_pending = False
        self._shot_timer = QTimer(self)
        self._shot_timer.setSingleShot(True)
        self._shot_timer.timeout.connect(self._start_pending_shot)
        self._history = load_history()
        self._cache = load_detail_cache()
        self._dark = resolve_dark(self.cfg)
        self._detail_data = None
        self._detail_word = ""
        self._detail_pending = ""

        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(WINDOW_W)

        self._build_ui()
        self._build_tray()
        self._install_hotkey()
        self._update_hint()
        self.adjust_height()

    # ---------- UI

    def _build_ui(self):

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(0)

        self.panel = QFrame()
        self.panel.setObjectName("panel")
        outer.addWidget(self.panel)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 55))
        self.panel.setGraphicsEffect(shadow)

        inner = QVBoxLayout(self.panel)
        inner.setContentsMargins(16, 12, 16, 10)
        inner.setSpacing(6)

        self.input = SmartLineEdit()
        self.input.setPlaceholderText("输入中文或英文，回车翻译")
        self.input.setFixedHeight(36)
        self.input.setClearButtonEnabled(True)
        self.input.textChanged.connect(self.on_text_changed)
        self.input.textEdited.connect(self.on_text_edited)
        self.input.returnPressed.connect(self.on_enter)
        self.input.installEventFilter(self)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(2)
        input_row.addWidget(self.input, 1)
        self.model_btn = QToolButton()
        self.model_btn.setObjectName("modelBtn")
        self.model_btn.setCursor(Qt.PointingHandCursor)
        self.model_btn.setFocusPolicy(Qt.NoFocus)
        self.model_btn.setFixedHeight(24)
        self.model_btn.setFixedWidth(138)
        self.model_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.model_btn.setArrowType(Qt.NoArrow)
        self.model_btn.setToolTip("切换模型")
        self.model_btn.clicked.connect(self._toggle_model_popup)
        input_row.addWidget(self.model_btn, 0, Qt.AlignVCenter)
        inner.addLayout(input_row)
        self._model_popup = None
        self._update_model_button()

        self.history_header = QWidget()
        self.history_header.setFixedHeight(22)
        header_row = QHBoxLayout(self.history_header)
        header_row.setContentsMargins(2, 0, 2, 0)
        header_row.setSpacing(6)
        title = QLabel("搜索历史")
        title.setObjectName("historyTitle")
        clear_btn = QToolButton()
        clear_btn.setObjectName("clearBtn")
        clear_btn.setText("清空")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFocusPolicy(Qt.NoFocus)
        clear_btn.setFixedHeight(20)
        clear_btn.setToolTip("清空全部搜索历史")
        clear_btn.clicked.connect(self.on_clear_history)
        header_row.addWidget(title)
        header_row.addStretch(1)
        header_row.addWidget(clear_btn)
        self.history_header.hide()
        inner.addWidget(self.history_header)

        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setWordWrap(False)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list.setSpacing(0)
        self.list.itemClicked.connect(self.on_item_clicked)
        self.list.itemDoubleClicked.connect(self.on_item_double_clicked)
        self.list.currentRowChanged.connect(self._on_row_changed)
        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.timeout.connect(self._sync_detail_to_selection)
        self.list.hide()
        inner.addWidget(self.list)

        self.detail = QTextBrowser()
        self.detail.setFixedHeight(200)
        self.detail.setOpenExternalLinks(False)
        self.detail.setOpenLinks(False)
        self.detail.anchorClicked.connect(self.on_detail_link)
        self.detail.hide()
        inner.addWidget(self.detail)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 0, 0)
        footer.setSpacing(6)
        self.hint = QLabel("")
        self.hint.setObjectName("hint")
        self.detail_btn = QPushButton("详情")
        self.detail_btn.setObjectName("detailBtn")
        self.detail_btn.setCursor(Qt.PointingHandCursor)
        self.detail_btn.setFixedHeight(24)
        self.detail_btn.clicked.connect(self.on_detail)
        self.detail_btn.hide()
        footer.addWidget(self.hint, 1)
        footer.addWidget(self.detail_btn, 0)
        inner.addLayout(footer)
        self.apply_theme()

    def apply_theme(self):
        """按 config.appearance 重新套色；跟随系统时由 WM_SETTINGCHANGE 触发。"""
        self._dark = resolve_dark(self.cfg)
        t = theme_colors(self._dark)
        self.setStyleSheet(main_qss(t))
        self.detail.setStyleSheet(detail_qss(t))
        if self._detail_data:
            self.detail.setHtml(build_detail_html(
                self._detail_data, self._detail_word or self.result_query or "",
                self._dark))
        app = QApplication.instance()
        if app is not None:
            app.setPalette(app_palette(t))
        try:
            self.panel.graphicsEffect().setColor(QColor(0, 0, 0, t["shadow"]))
        except Exception:
            pass
        icon = self._make_icon(self._dark)
        self.setWindowIcon(icon)
        if hasattr(self, "tray"):
            self.tray.setIcon(icon)
        if getattr(self, "_model_popup", None) is not None:
            self._model_popup.setStyleSheet(popup_qss(t))
        self._update_hint()

    def _model_entries(self):
        """当前可切换的模型配置；旧配置缺 models 时就地迁移一次。"""
        entries, _err = normalize_models(self.cfg.get("models"))
        if not entries:
            entries = migrate_models(self.cfg)
            self.cfg["models"] = entries
        return entries

    def _model_options(self):
        options = []
        seen = set()
        for entry in self._model_entries():
            model = entry["model"]
            if model in seen:
                continue
            seen.add(model)
            label = entry["name"]
            if label != model:
                label = "%s · %s" % (label, model)
            options.append((model, label))
        return options

    def _model_entry(self, model):
        model = (model or "").strip()
        for entry in self._model_entries():
            if entry["model"] == model:
                return entry
        return None

    def _update_model_button(self):
        current = (self.cfg.get("model") or "").strip()
        default = (self.cfg.get("default_model") or "").strip()
        self.model_btn.setText((current or "未设置模型") + " ▾")
        self.model_btn.setToolTip(
            "当前模型：%s\n默认模型：%s\n点击切换或设默认"
            % (current or "未设置", default or "未设置")
        )

    def _toggle_model_popup(self):
        if self._model_popup is not None and self._model_popup.isVisible():
            self._model_popup.hide()
            return
        if self._model_popup is None:
            self._model_popup = ModelPopup(self)
        self._model_popup.refresh()
        self._model_popup.popup_under(self.model_btn)

    def _switch_model(self, model, note=None, from_popup=False):
        model = (model or "").strip()
        if not model or model == (self.cfg.get("model") or "").strip():
            if not (self._model_popup is not None and self._model_popup.isVisible()):
                self.input.setFocus()
            return
        entry = self._model_entry(model)
        if entry:
            if entry.get("base_url"):
                self.cfg["base_url"] = entry["base_url"]
            if entry.get("provider"):
                provider = entry["provider"]
                self.cfg["provider"] = (
                    provider if provider in PROVIDER_PRESETS else "custom")
            if isinstance(entry.get("params"), dict) and entry["params"]:
                self.cfg["params"] = dict(entry["params"])
        self.cfg["model"] = model
        try:
            config_store.save_config(self.cfg)
        except Exception as e:
            log("保存模型失败：%s" % e)
            self._toast("模型已切换，但保存失败", "#C0392B")
        else:
            self._toast(note or ("已切换模型：%s" % model), "#2F6BFF")
        self._update_model_button()
        if self._model_popup is not None and self._model_popup.isVisible():
            # 弹层不关，右侧「设为默认」随当前模型刷新
            self._model_popup.refresh()
            return
        self._shown_at = time.monotonic()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _set_default_model(self):
        current = (self.cfg.get("model") or "").strip()
        if not current:
            return
        old = self.cfg.get("default_model")
        if (old or "").strip() == current:
            self._toast("当前模型已是默认", "#8A8F99")
            return
        self.cfg["default_model"] = current
        try:
            config_store.save_config(self.cfg)
        except Exception as e:
            self.cfg["default_model"] = old or ""
            log("保存默认模型失败：%s" % e)
            self._toast("设置默认模型失败", "#C0392B")
            return
        self._toast("已设为默认模型：%s" % current, "#2F6BFF")
        self._update_model_button()
        if self._model_popup is not None:
            self._model_popup.hide()
        self._shown_at = time.monotonic()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _make_icon(self, dark=None):
        if dark is None:
            dark = getattr(self, "_dark", False)
        icon_path = BASE_DIR / "assets" / "icon.ico"
        if icon_path.exists():
            return QIcon(str(icon_path))
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(ANTIALIASING)
        p.setBrush(QColor("#30353E" if dark else "#2F6BFF"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(2, 2, 60, 60, 14, 14)
        p.setPen(QColor("#E8EAED" if dark else "#FFFFFF"))
        p.setFont(QFont("Microsoft YaHei UI", 26, FONT_WEIGHT_BOLD))
        p.drawText(pm.rect(), Qt.AlignCenter, "译")
        p.end()
        return QIcon(pm)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self._make_icon(), self)
        menu = QMenu()
        act_open = QAction("打开 / 关闭（%s）" % self._active_hotkey, self)
        act_open.triggered.connect(self.toggle_window)
        self.act_open = act_open
        menu.addAction(act_open)
        act_shot = QAction("截图翻译（%s）" % self._active_shot_hotkey, self)
        act_shot.triggered.connect(self.start_shot)
        self.act_shot = act_shot
        menu.addAction(act_shot)
        menu.addSeparator()
        act_history = QAction("历史记录…", self)
        act_history.triggered.connect(self.open_history)
        menu.addAction(act_history)
        act_settings = QAction("设置…", self)
        act_settings.triggered.connect(self.open_settings)
        menu.addAction(act_settings)
        self.act_autostart = QAction("开机自启动", self)
        self.act_autostart.setCheckable(True)
        self.act_autostart.setChecked(autostart_enabled())
        self.act_autostart.toggled.connect(self._toggle_autostart)
        menu.addAction(self.act_autostart)
        menu.addSeparator()
        act_quit = QAction("退出", self)
        act_quit.triggered.connect(self.on_quit)
        menu.addAction(act_quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("%s · %s 呼出" % (APP_NAME, self._active_hotkey))
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (TRAY_DOUBLE_CLICK, TRAY_TRIGGER):
            self.summon()

    def _toggle_autostart(self, checked):
        try:
            set_autostart(bool(checked))
        except Exception as e:
            QMessageBox.warning(None, "开机自启动", "设置失败：%s" % e)
            self.act_autostart.blockSignals(True)
            self.act_autostart.setChecked(not checked)
            self.act_autostart.blockSignals(False)

    # ---------- 热键

    def _install_hotkey(self):
        combos = [self.cfg.get("hotkey", "Alt+Q"), "Alt+Q", "Ctrl+Alt+Q", "Ctrl+Shift+Q"]
        seen = set()
        for combo in combos:
            if combo in seen:
                continue
            seen.add(combo)
            try:
                if win_platform.register_hotkey(combo):
                    self._active_hotkey = combo
                    self._hotkey_ok = True
                    break
            except Exception as e:
                log("热键注册异常 %s：%s" % (combo, e))
        if not self._hotkey_ok:
            log("热键全部注册失败")
        else:
            log("热键已注册：%s" % self._active_hotkey)
            if self._active_hotkey != self.cfg.get("hotkey", "Alt+Q"):
                # 开机时旧实例可能还没释放热键，先回退，稍后自动抢回来
                log("热键 %s 被占用，临时改用 %s"
                    % (self.cfg.get("hotkey", "Alt+Q"), self._active_hotkey))
                self._hotkey_retry = 0
                QTimer.singleShot(3000, self._retry_hotkey)
        self._register_selection_hotkey()
        self._register_shot_hotkey()
        if not hasattr(self, "_filter"):
            self._filter = HotkeyFilter(self.toggle_window,
                                        self.selection_translate,
                                        self.apply_theme,
                                        shot_callback=self.start_shot)
            QApplication.instance().installNativeEventFilter(self._filter)
        self._update_tray_tooltip()

    def _register_selection_hotkey(self):
        self._active_selection_hotkey = self.cfg.get("hotkey_selection", "Alt+W")
        self._selection_hotkey_ok = False
        if self._active_selection_hotkey == self._active_hotkey:
            log("选中即译热键与呼出热键相同，跳过注册")
            return
        try:
            if win_platform.register_hotkey(self._active_selection_hotkey, SELECTION_HOTKEY_ID):
                self._selection_hotkey_ok = True
        except Exception as e:
            log("选中即译热键注册异常 %s：%s"
                % (self._active_selection_hotkey, e))
        if not self._selection_hotkey_ok:
            log("选中即译热键注册失败：%s" % self._active_selection_hotkey)

    # ---------- 截图翻译

    def _shot_error(self, msg):
        log("截图翻译：%s" % msg)
        try:
            self._toast(str(msg), "#C0392B")
        except Exception:
            pass
        if getattr(self, "tray", None) is not None:
            try:
                self.tray.showMessage(APP_NAME, str(msg), TRAY_INFORMATION, 3500)
            except Exception:
                pass

    def _show_shot_error_card(self, msg):
        """后台线程失败也弹一张可见卡片，不再只靠托盘气泡。"""
        msg = str(msg or "截图翻译失败")
        card = self._shot_card
        if card is not None:
            card.show_error(msg)
        else:
            result = ShotResult(image=QImage(), lines=[], error=msg)
            card = ShotCard(result, self.cfg, dark=self._dark)
            card.retranslate.connect(self.retranslate_shot)
            card.direction_changed.connect(self.retranslate_shot)
            card.closed.connect(self._on_shot_card_closed)
            self._shot_card = card
            if self._shot_anchor is not None:
                card.place_near(self._shot_anchor)
            self._shot_place_pending = False
        card.show()
        card.raise_()
        card.toolbar.raise_()
        return card

    def _register_shot_hotkey(self):
        """注册截图翻译热键；与呼出/选中热键冲突时跳过，不影响启动。"""
        self._active_shot_hotkey = self.cfg.get("hotkey_screenshot") or "Alt+S"
        self._shot_hotkey_ok = False
        try:
            want = win_platform.parse_hotkey(self._active_shot_hotkey)
        except Exception as e:
            log("截图热键格式无效：%s（%s）" % (self._active_shot_hotkey, e))
            return
        taken = set()
        for combo in (self._active_hotkey, self._active_selection_hotkey):
            try:
                taken.add(win_platform.parse_hotkey(combo))
            except Exception:
                pass
        if want in taken:
            log("截图热键与其它热键冲突，跳过注册：%s" % self._active_shot_hotkey)
            return
        try:
            if win_platform.register_hotkey(self._active_shot_hotkey, SHOT_HOTKEY_ID):
                self._shot_hotkey_ok = True
        except Exception as e:
            log("截图热键注册异常 %s：%s" % (self._active_shot_hotkey, e))
        if self._shot_hotkey_ok:
            log("截图热键已注册：%s" % self._active_shot_hotkey)
        else:
            log("截图热键注册失败：%s" % self._active_shot_hotkey)

    def start_shot(self):
        """Alt+S：冻结屏幕 -> 框选 -> OCR + 翻译 -> 结果卡片。"""
        if self._modal_active() or getattr(self, "_shot_busy", False):
            return
        if self._shot_overlay is not None or self._shot_card is not None:
            return
        try:
            import screenshot_capture
            frozen = screenshot_capture.capture_desktop()
        except Exception as e:
            self._shot_error("截图失败：%s" % e)
            return
        if frozen is None or frozen.isNull():
            self._shot_error("截图失败：没有拿到屏幕图像")
            return
        try:
            luma = screenshot_capture.average_luma(frozen)
        except Exception:
            luma = 255.0
        if luma < 8.0:
            self._shot_error("该窗口禁止截屏（画面全黑），换个窗口再试")
            return
        self._shot_frozen = frozen
        self._shot_busy = True
        overlay = ScreenshotOverlay(frozen)
        self._shot_overlay = overlay
        overlay.selected.connect(self._on_shot_region)
        overlay.canceled.connect(self._on_shot_canceled)
        overlay.selection_started.connect(self._on_shot_reselect)
        overlay.original_toggled.connect(self._on_shot_toggle_original)
        overlay.start()

    def _close_shot_overlay(self):
        overlay, self._shot_overlay = self._shot_overlay, None
        if overlay is not None and hasattr(overlay, "close"):
            try:
                overlay.close()
            except Exception:
                pass

    def _on_shot_canceled(self):
        self._shot_timer.stop()
        self._shot_pending = None
        self._shot_place_pending = False
        self._shot_busy = False
        self._close_shot_overlay()
        self._shot_frozen = None
        card, self._shot_card = self._shot_card, None
        if card is not None:
            try:
                card.close()
            except Exception:
                pass

    def _on_shot_reselect(self):
        """重新拖选：取消上一轮的 1 秒计时，等新选区稳定后再翻译。"""
        self._shot_timer.stop()
        self._shot_pending = None
        self._shot_place_pending = True
        self._shot_busy = True
        card = self._shot_card
        if card is not None and hasattr(card, "show_loading"):
            card.show_loading("等待选区稳定…")

    def _on_shot_region(self, rect):
        overlay = self._shot_overlay
        frozen = self._shot_frozen
        self._shot_timer.stop()
        self._shot_pending = None
        if frozen is None or rect is None or rect.isNull():
            self._shot_busy = False
            self._close_shot_overlay()
            self._shot_error("选区无效，请重新截图")
            return
        try:
            import screenshot_capture
            image = screenshot_capture.crop_region(frozen, rect)
            geometry = screenshot_capture.virtual_desktop_geometry()
        except Exception as e:
            self._shot_busy = False
            self._close_shot_overlay()
            self._shot_error("裁剪选区失败：%s" % e)
            return
        if image is None or image.isNull():
            self._shot_busy = False
            self._close_shot_overlay()
            self._shot_error("选区太小或超出屏幕，请重新框选")
            return
        scale = 1.0
        try:
            if overlay is not None:
                scale = overlay.physical_scale()
        except Exception:
            scale = 1.0
        self._shot_anchor = _logical_anchor(geometry, rect, scale)
        self._shot_pending = image
        self._shot_place_pending = True
        self._shot_busy = True
        card = self._shot_card
        if card is not None and hasattr(card, "show_loading"):
            card.show_loading("正在识别新选区…")
        try:
            if overlay is not None:
                overlay.set_hint("选区已锁定 · 1 秒后自动翻译 · 点空白可重新框选")
        except Exception:
            pass
        # 选区稳定 1 秒再翻译；1 秒内重新框选会重置计时。
        self._shot_timer.start(SHOT_AUTO_DELAY_MS)

    def _start_pending_shot(self):
        image, self._shot_pending = self._shot_pending, None
        if image is None:
            self._shot_busy = False
            return
        if self._shot_overlay is None:
            self._shot_busy = False
            return
        try:
            self._shot_overlay.set_hint("正在识别文字并翻译…")
        except Exception:
            pass
        self._shot_busy = False
        self._run_shot_worker(workers.ShotWorker(self.cfg, image=image))

    def _run_shot_worker(self, worker):
        self._shot_workers.append(worker)
        worker.done.connect(self._on_shot_done)
        worker.fail.connect(self._on_shot_fail)
        worker.finished.connect(
            lambda w=worker: self._cleanup_shot_worker(w))
        worker.start()

    def _cleanup_shot_worker(self, worker):
        if worker in self._shot_workers:
            self._shot_workers.remove(worker)
        try:
            worker.deleteLater()
        except Exception:
            pass

    def _on_shot_done(self, result):
        if result is None:
            self._shot_error("截图翻译没有返回结果")
            return
        card = self._shot_card
        created = card is None
        if card is not None:
            card.update_result(result)
        else:
            card = ShotCard(result, self.cfg, dark=self._dark)
            card.retranslate.connect(self.retranslate_shot)
            card.direction_changed.connect(self.retranslate_shot)
            card.closed.connect(self._on_shot_card_closed)
            self._shot_card = card
        # 只有新卡片/新选区才重新定位；用户拖动过或点“重译”时保持原位。
        if (created or self._shot_place_pending) and self._shot_anchor is not None:
            card.place_near(self._shot_anchor)
            self._shot_place_pending = False
        card.show()
        card.raise_()
        card.toolbar.raise_()
        # 结果已出：清掉底部「正在识别文字并翻译…」，否则会一直挂在桌面上。
        self._clear_shot_hint()
        err = getattr(result, "error", "") or ""
        if err:
            self._shot_error(str(err))

    def _on_shot_fail(self, msg):
        message = str(msg or "截图翻译失败")
        self._shot_busy = False
        self._show_shot_error_card(message)
        self._clear_shot_hint()
        self._shot_error(message)

    def _on_shot_toggle_original(self):
        """遮罩层按 Tab：转给结果卡片切原文/译文。"""
        card = self._shot_card
        if card is not None and hasattr(card, "toggle_original"):
            card.toggle_original()

    def _clear_shot_hint(self):
        overlay = self._shot_overlay
        if overlay is None or not hasattr(overlay, "set_hint"):
            return
        try:
            overlay.set_hint("")
        except Exception:
            pass

    def _on_shot_card_closed(self):
        self._shot_card = None
        self._shot_timer.stop()
        self._shot_pending = None
        self._shot_place_pending = False
        self._close_shot_overlay()
        self._shot_frozen = None

    def retranslate_shot(self, direction=None):
        card = self._shot_card
        if card is None or card.result is None:
            return
        lines = list(getattr(card.result, "lines", []) or [])
        if not lines:
            self._shot_error("没有可重译的文字")
            return
        target = direction or getattr(card.result, "direction", "")
        self._run_shot_worker(workers.ShotWorker(
            self.cfg, lines=lines, direction=target, force=True))


    def _retry_hotkey(self):
        """回退到备用热键后，重试用户配置的热键（旧实例退出需要时间）。"""
        preferred = self.cfg.get("hotkey", "Alt+Q")
        if self._active_hotkey == preferred or not self._hotkey_ok:
            return
        fallback = self._active_hotkey
        try:
            if win_platform.register_hotkey(preferred):
                self._active_hotkey = preferred
                self._update_tray_tooltip()
                log("热键 %s 已恢复" % preferred)
                return
        except Exception as e:
            log("热键重试异常 %s：%s" % (preferred, e))
        win_platform.register_hotkey(fallback)
        self._hotkey_retry = getattr(self, "_hotkey_retry", 0) + 1
        if self._hotkey_retry < 3:
            QTimer.singleShot(5000, self._retry_hotkey)

    def _update_tray_tooltip(self):
        if hasattr(self, "tray"):
            suffix = self._active_hotkey if self._hotkey_ok else "热键不可用"
            tip = "%s · %s 呼出" % (APP_NAME, suffix)
            if self._selection_hotkey_ok:
                tip += " · %s 选中即译" % self._active_selection_hotkey
            self.tray.setToolTip(tip)
        if hasattr(self, "act_open"):
            label = self._active_hotkey if self._hotkey_ok else "热键不可用"
            self.act_open.setText("打开 / 关闭（%s）" % label)
        if hasattr(self, "act_shot"):
            shot = self._active_shot_hotkey if self._shot_hotkey_ok else "热键不可用"
            self.act_shot.setText("截图翻译（%s）" % shot)

    def _modal_active(self):
        return bool(self._modal_open or QApplication.activeModalWidget())

    def toggle_window(self):
        if self._modal_active():
            return
        if self.isVisible():
            self.hide()
        else:
            self.summon()

    def summon(self):
        if self._modal_active():
            return
        self.mode = "history"
        self.candidates = []
        self.result_query = None
        self._history_nav = False
        self._req += 1
        self._detail_req += 1
        self._hide_detail()
        self.detail_btn.hide()
        self._filling = True
        self.input.clear()
        self._filling = False
        self.refresh_history("")
        self._update_hint()
        self.adjust_height()
        self.move_to_cursor()
        self.show()
        self._shown_at = time.monotonic()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        QTimer.singleShot(20, self._force_foreground)

    def selection_translate(self):
        """Alt+W：抓当前选中文本 → 弹窗自动翻译；取不到就退回空输入框。"""
        if self._modal_active():
            return
        raw_text, snapshot = "", None
        try:
            raw_text, snapshot = win_platform.capture_selection()
        except Exception as e:
            log("抓取选中文本失败：%s" % e)
        text = (raw_text or "").strip()
        self.summon()
        if not text:
            if raw_text and snapshot is not None:
                self._restore_selection_clipboard(snapshot, raw_text)
            return
        self._filling = True
        self.input.setText(text)
        self._filling = False
        self.input.setCursorPosition(len(text))
        self.translate(text)
        if snapshot is not None:
            QTimer.singleShot(
                500,
                lambda: self._restore_selection_clipboard(snapshot, raw_text))

    def _restore_selection_clipboard(self, snapshot, captured):
        try:
            # 500 ms 内用户若已复制新内容，就不要用旧快照盖掉
            if QApplication.clipboard().text() == captured:
                restore_clipboard(snapshot)
        except Exception as e:
            log("还原剪贴板失败：%s" % e)

    def _force_foreground(self, tries=3):
        try:
            hwnd = wt.HWND(int(self.winId()))
        except (RuntimeError, AttributeError):
            # 120 ms 重试定时器可能在窗口销毁后才触发，拿到已删除对象直接收手
            return
        try:
            u32 = ctypes.windll.user32
            k32 = ctypes.windll.kernel32
            u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
            u32.GetForegroundWindow.restype = wt.HWND
            u32.SetForegroundWindow.argtypes = [wt.HWND]
            u32.SetForegroundWindow.restype = ctypes.c_bool
            u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
            u32.GetWindowThreadProcessId.restype = wt.DWORD
            k32.GetCurrentThreadId.restype = wt.DWORD
            u32.ShowWindow(hwnd, 5)
            fg = u32.GetForegroundWindow()
            tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            cur = k32.GetCurrentThreadId()
            if tid and tid != cur:
                u32.AttachThreadInput(cur, tid, True)
                u32.SetForegroundWindow(hwnd)
                u32.AttachThreadInput(cur, tid, False)
            else:
                u32.SetForegroundWindow(hwnd)
        except Exception as e:
            log("前置窗口失败：%s" % e)
        if not self.isActiveWindow():
            # 前台锁定时 SetForegroundWindow 会被系统忽略，用 SwitchToThisWindow 兜底
            try:
                u32 = ctypes.windll.user32
                u32.SwitchToThisWindow.argtypes = [wt.HWND, wt.BOOL]
                u32.SwitchToThisWindow(hwnd, True)
            except Exception as e:
                log("SwitchToThisWindow 失败：%s" % e)
        if tries > 1 and not self.isActiveWindow():
            QTimer.singleShot(120, lambda: self._force_foreground(tries - 1))

    # ---------- 尺寸与位置

    def adjust_height(self):
        list_h = 0
        if not self.list.isHidden() and self.list.count():
            rows = max(1, min(self.list.count(), 6))
            list_h = rows * 30 + 6
        detail_h = 206 if self.detail.isVisible() else 0
        height = 30 + 12 + 36 + 6
        if not self.history_header.isHidden():
            height += 22 + 6
        if list_h:
            height += list_h + 6
        if detail_h:
            height += detail_h + 6
        height += 24 + 10
        self.list.setFixedHeight(list_h) if list_h else self.list.setFixedHeight(0)
        self.setFixedHeight(height)

    def move_to_cursor(self):
        pos = QCursor.pos()
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = pos.x() - w // 2
        y = pos.y() + 18
        if y + h > geo.bottom() - 8:
            y = pos.y() - h - 18
        x = max(geo.left() + 8, min(x, geo.right() - w - 8))
        y = max(geo.top() + 8, min(y, geo.bottom() - h - 8))
        self.move(x, y)

    def _clamp_to_screen(self):
        """展开详情后窗口变高，靠近屏幕底部时上移，避免内容超出可用区域。"""
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = max(geo.left() + 8, min(self.x(), geo.right() - w - 8))
        y = max(geo.top() + 8, min(self.y(), geo.bottom() - h - 8))
        if x != self.x() or y != self.y():
            self.move(x, y)

    # 空白处按住即可拖动窗口；输入框、按钮、列表等子控件会自己消费鼠标事件，
    # 不会走到这里，所以不会影响选择文字和点击。
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = _event_global_pos(event) - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(_event_global_pos(event) - self._drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_pos is not None:
            self._drag_pos = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ---------- 输入与列表

    def on_text_changed(self, text):
        self._active_domain = parse_domain_prefix(text)[0]
        if self._filling:
            return
        if not text and self.mode in ("result", "error", "loading", "empty"):
            self._req += 1
            self._detail_req += 1
            self.mode = "history"
            self.candidates = []
            self.result_query = None
            self._hide_detail()
            self.detail_btn.hide()
            self._update_hint()
        if self.mode == "history":
            self.refresh_history(parse_domain_prefix(text)[1])

    def on_text_edited(self, text):
        self._history_nav = False
        self._active_domain = parse_domain_prefix(text)[0]
        if self.mode != "history" and text == (self.result_query or ""):
            return
        if self.mode != "history":
            self._req += 1
            self._detail_req += 1
            self.mode = "history"
            self.candidates = []
            self.result_query = None
            self._hide_detail()
            self.detail_btn.hide()
            self.refresh_history(parse_domain_prefix(text)[1])
            self._update_hint()

    def _set_history_header(self, on):
        self.history_header.setVisible(bool(on))

    def show_history_dropdown(self):
        """空输入时按 ↑/↓：取消结果态并强制展示历史栏。"""
        if self.mode != "history":
            self._req += 1
            self._detail_req += 1
            self.mode = "history"
            self.candidates = []
            self.result_query = None
            self._hide_detail()
            self.detail_btn.hide()
        self.refresh_history(self.input.text(), show_empty=True)

    def on_clear_history(self):
        if not self._history:
            return
        self._history = []
        clear_history()
        self.refresh_history("")
        self._toast("搜索历史已清空", "#1E8E3E")

    def refresh_history(self, text, show_empty=False):
        if self.mode != "history":
            return
        text = (text or "").strip()
        self.list.clear()
        items = [h for h in reversed(self._history) if not text or text in str(h.get("q", ""))]
        items = items[:8]
        for rec in items:
            first = (rec.get("r") or [""])[0]
            label = "%s    →  %s" % (rec.get("q", ""), first) if first else str(rec.get("q", ""))
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, rec.get("q"))
            item.setToolTip(label)
            item.setSizeHint(QSize(0, 30))
            self.list.addItem(item)
        self._set_history_header(bool(items))
        if items:
            self.list.show()
            self.list.setCurrentRow(-1)
        elif show_empty:
            self._show_placeholder("没有匹配的历史" if text else "暂无搜索历史", "#8A8F99")
        else:
            self.list.hide()
        self.adjust_height()
        self._update_hint()

    def _show_placeholder(self, text, color):
        self.list.clear()
        item = QListWidgetItem(text)
        item.setFlags(Qt.NoItemFlags)
        item.setForeground(QColor(color))
        item.setSizeHint(QSize(0, 30))
        self.list.addItem(item)
        self.list.show()
        self.adjust_height()

    # ---------- 翻译

    def translate(self, text, force=False):
        domain, text, has_prefix = parse_domain_prefix(text or "")
        text = text.strip()
        self._active_domain = domain
        if not text:
            if has_prefix:
                self._req += 1
                self._detail_req += 1
                self.mode = "empty"
                self.result_query = ""
                self.candidates = []
                self._history_nav = False
                self._set_history_header(False)
                self._hide_detail()
                self.detail_btn.hide()
                self._show_placeholder("领域前缀后没有内容", "#8A8F99")
                self._update_hint()
            return
        if not is_translatable(text):
            # 纯数字/符号不发请求，只给空提示
            self._req += 1
            self._detail_req += 1
            self.mode = "empty"
            self.result_query = text
            self.candidates = []
            self._history_nav = False
            self._set_history_header(False)
            self._hide_detail()
            self.detail_btn.hide()
            self._show_placeholder("没有可翻译的字母或汉字", "#8A8F99")
            self._update_hint()
            return
        self._req += 1
        rid = self._req
        self._detail_req += 1
        self.mode = "loading"
        self.result_query = text
        self.candidates = []
        self._history_nav = False
        self._set_history_header(False)
        self._hide_detail()
        self.detail_btn.hide()
        self._show_placeholder("翻译中…", "#8A8F99")
        self._update_hint()

        worker = workers.TranslateWorker(copy.deepcopy(self.cfg), text, force=force,
                                 domain=domain)
        self._workers.append(worker)
        worker.done.connect(lambda cands, rid=rid: self._on_translate_done(rid, cands))
        worker.fail.connect(lambda err, rid=rid: self._on_translate_fail(rid, err))
        worker.finished.connect(lambda worker=worker: self._cleanup_worker(worker))
        worker.start()

    def _on_translate_done(self, rid, cands):
        if rid != self._req:
            return
        self.mode = "result"
        self.candidates = list(cands)
        self._set_history_header(False)
        self.list.clear()
        for c in cands:
            item = QListWidgetItem(c)
            item.setData(Qt.UserRole, c)
            item.setToolTip(c)
            item.setSizeHint(QSize(0, 30))
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.list.show()
        query = self.result_query or ""
        self.detail_btn.setVisible(len(query) <= 30)
        self.detail_btn.setEnabled(True)
        self.detail_btn.setText("详情")
        self.adjust_height()
        self._update_hint()
        append_history(query, cands)
        self._history = [rec for rec in self._history if rec.get("q") != query]
        self._history.append({"q": query, "r": list(cands)[:5]})
        self._history = self._history[-500:]

    def _on_translate_fail(self, rid, err):
        if rid != self._req:
            return
        self.mode = "error"
        self._set_history_header(False)
        self._show_placeholder("翻译失败：%s" % err, "#C0392B")
        self.detail_btn.hide()
        self._update_hint()

    def _cleanup_worker(self, worker):
        try:
            worker.wait(200)
        except Exception:
            pass
        if worker in self._workers:
            self._workers.remove(worker)
        worker.deleteLater()

    # ---------- 详情

    def detail_word(self):
        """详情当前指向的词：结果模式下取选中的候选，否则取查询词。"""
        if self.mode == "result" and self.list.count():
            item = self.list.currentItem()
            if item is not None:
                text = item.text().strip()
                if text:
                    return text
        return self.result_query or ""

    def on_detail(self):
        if self.mode != "result" or not self.result_query:
            return
        word = self.detail_word()
        if self.detail.isVisible() and self._detail_word == word:
            self._hide_detail()
            self.adjust_height()
            return
        self._request_detail(word)

    def _request_detail(self, word):
        self._detail_timer.stop()
        self._detail_pending = word
        key = "%s|%s" % (self.cfg.get("model", ""), word)
        cached = get_cached_detail(self._cache, key)
        if cached:
            self._render_detail(cached, word)
            return

        self._detail_req += 1
        rid = self._detail_req
        self.detail_btn.setEnabled(False)
        self.detail_btn.setText("加载中")
        worker = DetailWorker(copy.deepcopy(self.cfg), word)
        self._detail_workers.append(worker)
        worker.done.connect(
            lambda data, model, rid=rid, w=word: self._on_detail_done(rid, data, model, w))
        worker.fail.connect(lambda err, rid=rid, w=word: self._on_detail_fail(rid, err, w))
        worker.finished.connect(lambda worker=worker: self._cleanup_detail_worker(worker))
        worker.start()

    def _on_row_changed(self, _row):
        if self.mode != "result" or not self.detail.isVisible():
            return
        if self.detail_word() != self._detail_word:
            self._detail_timer.start(220)

    def _sync_detail_to_selection(self):
        if self.mode != "result" or not self.detail.isVisible():
            return
        word = self.detail_word()
        if word and word != self._detail_word and word != self._detail_pending:
            self._request_detail(word)

    def _on_detail_done(self, rid, data, model, word):
        if rid != self._detail_req or word != self.detail_word():
            return
        if word == self._detail_pending:
            self._detail_pending = ""
        key = "%s|%s" % (model, word)
        self._cache[key] = {"ts": time.time(), "data": data}
        save_detail_cache(self._cache)
        self._render_detail(data, word)

    def _on_detail_fail(self, rid, err, word=None):
        if rid != self._detail_req:
            return
        if word is not None and word != self.detail_word():
            return
        if word == self._detail_pending:
            self._detail_pending = ""
        self.detail_btn.setEnabled(True)
        self.detail_btn.setText("详情")
        self._toast("详情失败：%s" % err[:80], "#C0392B")

    def _cleanup_detail_worker(self, worker):
        try:
            worker.wait(200)
        except Exception:
            pass
        if worker in self._detail_workers:
            self._detail_workers.remove(worker)
        worker.deleteLater()

    def on_detail_link(self, url):
        raw = url.toString()
        if raw.startswith("say:"):
            win_platform.speak_word(urllib.parse.unquote(raw[4:]))

    def _render_detail(self, data, word=""):
        self._detail_data = data
        self._detail_word = word or self.result_query or ""
        self.detail.setHtml(build_detail_html(
            data, self._detail_word, self._dark))
        self.detail.show()
        self.detail_btn.setEnabled(True)
        self.detail_btn.setText("收起")
        self.adjust_height()
        self._clamp_to_screen()

    def _hide_detail(self):
        self.detail.hide()
        self.detail.clear()
        self.detail_btn.setText("详情")
        self._detail_word = ""
        self._detail_pending = ""

    # ---------- 交互

    def on_enter(self):
        if getattr(self.input, "composing", False):
            return
        raw = self.input.text()
        text = raw.strip()
        _domain, query, _has_prefix = parse_domain_prefix(raw)
        mods = QApplication.keyboardModifiers()

        if not text:
            if self.mode == "history" and self.list.isVisible() and self.list.currentRow() >= 0:
                q = self.list.currentItem().data(Qt.UserRole)
                if q:
                    self._fill_and_translate(q)
            return

        if mods & Qt.ControlModifier:
            self.translate(raw, force=True)
            return

        if self.mode == "result" and self.result_query == query and self.candidates:
            if mods & Qt.AltModifier:
                self.copy_text("\n".join(self.candidates), hide=not bool(mods & Qt.ShiftModifier))
                return
            row = max(0, self.list.currentRow())
            row = min(row, len(self.candidates) - 1)
            self.copy_text(self.candidates[row], hide=not bool(mods & Qt.ShiftModifier))
            return

        if self.mode == "error" and self.result_query == query:
            self.translate(raw)
            return

        if self.mode == "history" and self._history_nav and self.list.currentRow() >= 0:
            q = self.list.currentItem().data(Qt.UserRole)
            if q:
                self._fill_and_translate(q)
                return

        self.translate(text)

    def _fill_and_translate(self, q):
        self._filling = True
        self.input.setText(q)
        self._filling = False
        self.input.setCursorPosition(len(q))
        self.translate(q)

    def move_sel(self, delta):
        if self.mode not in ("history", "result"):
            return
        if not self.list.isVisible() or self.list.count() == 0:
            return
        row = self.list.currentRow()
        if row < 0:
            row = 0 if delta > 0 else self.list.count() - 1
        else:
            row = max(0, min(self.list.count() - 1, row + delta))
        self.list.setCurrentRow(row)
        if self.mode == "history":
            self._history_nav = True

    def copy_text(self, text, hide=True):
        QApplication.clipboard().setText(text)
        if hide:
            self.hide()
        else:
            self._toast("已复制", "#1E8E3E")

    def on_item_clicked(self, item):
        if self.mode == "history":
            q = item.data(Qt.UserRole)
            if q:
                self._fill_and_translate(q)

    def on_item_double_clicked(self, item):
        if self.mode != "result":
            return
        idx = self.list.row(item)
        if 0 <= idx < len(self.candidates):
            self.copy_text(self.candidates[idx], hide=True)

    def _toast(self, msg, color):
        self.hint.setText(msg)
        self.hint.setStyleSheet(
            "color:%s;font-size:11px;" % toast_color(self._dark, color))
        QTimer.singleShot(2200, self._restore_hint)

    def _restore_hint(self):
        self.hint.setStyleSheet("")
        self._update_hint()

    def _update_hint(self):
        self.hint.setStyleSheet("")
        if self.mode == "loading":
            text = "翻译中…"
        elif self.mode == "result":
            text = "Enter 复制 · 点击选行 · 双击复制 · 详情 · Esc 关闭"
        elif self.mode == "error":
            text = "Enter 重试 · Esc 关闭"
        else:
            text = "↑↓ 选历史 · Enter 翻译 · Esc 关闭" if self.list.isVisible() else "输入中文或英文，Enter 翻译 · Esc 关闭"
        label = DOMAINS.get(self._active_domain, "")
        if self._active_domain != "general" and label:
            text = "%s · %s" % (label, text)
        self.hint.setText(text)

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == EVENT_KEY_PRESS:
            key = event.key()
            if key == Qt.Key_Escape:
                if self.detail.isVisible():
                    self._hide_detail()
                    self.adjust_height()
                    return True
                self.hide()
                return True
            if getattr(self.input, "composing", False):
                return False
            if key == Qt.Key_Down:
                if not self.input.text().strip() and (self.mode != "history" or self.list.isHidden()):
                    self.show_history_dropdown()
                self.move_sel(1)
                return True
            if key == Qt.Key_Up:
                if not self.input.text().strip() and (self.mode != "history" or self.list.isHidden()):
                    self.show_history_dropdown()
                self.move_sel(-1)
                return True
            if (
                self.mode == "result"
                and Qt.Key_1 <= key <= Qt.Key_9
                and not self.input.hasSelectedText()
                and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier))
            ):
                idx = key - Qt.Key_1
                if idx < len(self.candidates):
                    self.copy_text(self.candidates[idx], hide=True)
                    return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self.detail.isVisible():
                self._hide_detail()
                self.adjust_height()
                return
            self.hide()
            return
        super().keyPressEvent(event)

    def event(self, event):
        if event.type() == EVENT_WINDOW_DEACTIVATE:
            QTimer.singleShot(150, self._maybe_hide)
        return super().event(event)

    def _maybe_hide(self):
        if not self.isVisible() or self._modal_open:
            return
        if time.monotonic() - self._shown_at < 0.45:
            QTimer.singleShot(250, self._maybe_hide)
            return
        if self.isActiveWindow():
            return
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return
        self.hide()

    def closeEvent(self, event):
        self.hide()
        event.ignore()

    def hideEvent(self, event):
        if getattr(self, "_model_popup", None) is not None:
            self._model_popup.hide()
        super().hideEvent(event)

    # ---------- 设置 / 历史

    @staticmethod
    def _present_dialog(dialog):
        """显示对话框并强制置前。

        start.vbs 若用 SW_HIDE 启动，Windows 会把进程的第一个窗口按隐藏处理；
        首次运行的设置窗正好是第一个窗口，会出现「进程在、窗口不可见、热键被模态吞掉」。
        """
        dialog.show()
        try:
            screen = QApplication.primaryScreen().availableGeometry()
            dialog.move(screen.center() - dialog.rect().center())
            u32 = ctypes.windll.user32
            u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
            u32.ShowWindow(int(dialog.winId()), 5)  # SW_SHOWNORMAL
        except Exception:
            pass
        dialog.raise_()
        dialog.activateWindow()

    def open_settings(self):
        was_visible = self.isVisible()
        if was_visible:
            self.hide()
        self._modal_open = True
        try:
            dialog = SettingsDialog(self.cfg, None, self._dark)
            self._present_dialog(dialog)
            if dialog.exec() == DIALOG_ACCEPTED:
                cfg = dialog.build_config()
                try:
                    config_store.save_config(cfg)
                except Exception as e:
                    QMessageBox.warning(
                        None, "保存失败",
                        "API Key 加密失败，配置未写入：\n%s" % e,
                    )
                    return
                self.apply_config(cfg)
                if hasattr(self, "tray"):
                    self.tray.showMessage(APP_NAME, "设置已保存", TRAY_INFORMATION, 1500)
        finally:
            self._modal_open = False
            if was_visible and not self.isVisible():
                self.summon()

    def open_history(self):
        if self.isVisible():
            self.hide()
        self._modal_open = True
        try:
            dialog = HistoryDialog(None, self._history, self._dark)
            self._present_dialog(dialog)
            dialog.exec()
            self._history = load_history()
        finally:
            self._modal_open = False

    def apply_config(self, cfg):
        self.cfg = dict(cfg)
        combo = self.cfg.get("hotkey", "Alt+Q")
        if combo != self._active_hotkey or not self._hotkey_ok:
            self._hotkey_ok = False
            self._install_hotkey()
            if not self._hotkey_ok:
                self._toast("热键注册失败：%s" % combo, "#C0392B")
        shot_combo = self.cfg.get("hotkey_screenshot", "Alt+S")
        if shot_combo != self._active_shot_hotkey or not self._shot_hotkey_ok:
            self._register_shot_hotkey()
        if self._shot_card is not None:
            self._shot_card.cfg = dict(self.cfg)
            self._shot_card._dark = self._dark
            self._shot_card._apply_style()
            self._shot_card.toolbar._apply_style()
        self._update_tray_tooltip()
        if self._model_popup is not None:
            self._model_popup.hide()
        self._update_model_button()
        self.apply_theme()

    def on_quit(self):
        # aboutToQuit 与托盘菜单都会触发，标志位保证只执行一次
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        self._shot_timer.stop()
        win_platform.unregister_hotkey()
        try:
            win_platform.unregister_hotkey(SHOT_HOTKEY_ID)
        except Exception:
            pass
        if hasattr(self, "tray"):
            self.tray.hide()
        for widget in (getattr(self, "_shot_overlay", None),
                       getattr(self, "_shot_card", None)):
            if widget is not None:
                try:
                    widget.close()
                except Exception:
                    pass
        workers = (list(self._workers) + list(self._detail_workers)
                   + list(getattr(self, "_shot_workers", [])))
        for worker in workers:
            try:
                worker.wait(250)
            except Exception:
                pass
        if any(worker.isRunning() for worker in workers):
            # urlopen 阻塞无法中断；Qt 销毁运行中的 QThread 会直接 abort
            log("退出时仍有请求在途，跳过 Qt 析构直接结束进程")
            os._exit(0)
        QApplication.quit()
