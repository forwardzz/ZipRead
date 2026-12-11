# -*- coding: utf-8 -*-
"""截图翻译控制器：收拢热键注册、框选防抖、请求代际防竞态、结果卡片与重译生命周期。"""

from quicktranslate.qt_compat import QImage, QObject, QRect, QTimer
from quicktranslate.config_store import SHOT_HOTKEY_ID, log
from quicktranslate.ui.shot_overlay import ScreenshotOverlay
from quicktranslate.shot.shot_types import ShotResult
from quicktranslate.ui.shot_window import ShotCard
import quicktranslate.win_platform as win_platform
import quicktranslate.workers as workers

SHOT_AUTO_DELAY_MS = 1000
BLACK_SCREEN_LUMA = 3.0


def logical_anchor(geometry, rect, scale):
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


class ShotController(QObject):
    """管理截图翻译完整会话与后台任务，避免 MainWindow 耦合截图状态机。"""

    def __init__(self, host, overlay_factory=None, auto_delay_getter=None):
        super().__init__(host)
        self._host = host
        self._overlay_factory = overlay_factory or (lambda: ScreenshotOverlay)
        self._auto_delay_getter = auto_delay_getter or (lambda: SHOT_AUTO_DELAY_MS)

        self.active_hotkey = host.cfg.get("hotkey_screenshot", "Alt+S")
        self.hotkey_ok = False
        self.busy = False
        self.overlay = None
        self.card = None
        self.frozen = None
        self.anchor = None
        self.workers = []
        self.pending = None
        self.place_pending = False
        self.req = 0
        self._capture_callbacks = None

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._start_pending)

    # ---------- 内部状态与取消

    def _bump_req(self):
        """递增请求代际并通知在途后台任务停止，防止过期回调覆盖当前状态。"""
        self.req += 1
        for worker in list(self.workers):
            cancel = getattr(worker, "cancel", None)
            if callable(cancel):
                try:
                    cancel()
                except Exception:
                    pass
        return self.req

    def _report_error(self, msg):
        self._host._shot_error(msg)

    def _close_overlay(self):
        overlay, self.overlay = self.overlay, None
        if overlay is None:
            return
        if hasattr(overlay, "_done"):
            try:
                overlay._done = True
            except Exception:
                pass
        if hasattr(overlay, "close"):
            try:
                overlay.close()
            except Exception:
                pass

    def _clear_hint(self):
        overlay = self.overlay
        if overlay is None or not hasattr(overlay, "set_hint"):
            return
        try:
            overlay.set_hint("")
        except Exception:
            pass

    def _connect_card(self, card):
        card.retranslate.connect(self.retranslate)
        card.direction_changed.connect(self.retranslate)
        card.closed.connect(self.on_card_closed)

    # ---------- 热键

    def register_hotkey(self):
        """注册截图翻译热键；与呼出/选中热键冲突时跳过，不影响启动。"""
        self.active_hotkey = self._host.cfg.get("hotkey_screenshot") or "Alt+S"
        self.hotkey_ok = False
        try:
            want = win_platform.parse_hotkey(self.active_hotkey)
        except Exception as e:
            log("截图热键格式无效：%s（%s）" % (self.active_hotkey, e))
            return
        taken = set()
        for combo in (self._host._active_hotkey, self._host._active_selection_hotkey):
            try:
                taken.add(win_platform.parse_hotkey(combo))
            except Exception:
                pass
        if want in taken:
            win_platform.unregister_hotkey(SHOT_HOTKEY_ID)
            log("截图热键与其它热键冲突，跳过注册：%s" % self.active_hotkey)
            return
        try:
            if win_platform.register_hotkey(self.active_hotkey, SHOT_HOTKEY_ID):
                self.hotkey_ok = True
        except Exception as e:
            log("截图热键注册异常 %s：%s" % (self.active_hotkey, e))
        if self.hotkey_ok:
            log("截图热键已注册：%s" % self.active_hotkey)
        else:
            log("截图热键注册失败：%s" % self.active_hotkey)

    # ---------- 截图会话流程

    def _begin_overlay(self, hint=None):
        """抓屏并拉起框选遮罩；成功返回 overlay，失败或互斥返回 None。"""
        if self._host._modal_active() or self.busy:
            return None
        if self.overlay is not None or self.card is not None:
            return None
        try:
            import quicktranslate.shot.screenshot_capture as screenshot_capture
            frozen = screenshot_capture.capture_desktop()
        except Exception as e:
            self._report_capture_error("截图失败：%s" % e)
            return None
        if frozen is None or frozen.isNull():
            self._report_capture_error("截图失败：没有拿到屏幕图像")
            return None
        try:
            luma = screenshot_capture.average_luma(frozen)
        except Exception:
            luma = 255.0
        if luma < BLACK_SCREEN_LUMA:
            self._report_capture_error("该窗口禁止截屏（画面全黑），换个窗口再试")
            return None
        self._bump_req()
        self.frozen = frozen
        self.busy = True
        overlay_cls = self._overlay_factory()
        overlay = overlay_cls(frozen)
        self.overlay = overlay
        overlay.selected.connect(self.on_region)
        overlay.canceled.connect(self.on_canceled)
        overlay.selection_started.connect(self.on_reselect)
        if hasattr(overlay, "selection_aborted"):
            overlay.selection_aborted.connect(self.on_selection_aborted)
        overlay.original_toggled.connect(self.on_toggle_original)
        overlay.start()
        if hint is not None and hasattr(overlay, "set_hint"):
            try:
                overlay.set_hint(hint)
            except Exception:
                pass
        return overlay

    def _report_capture_error(self, msg):
        callbacks, self._capture_callbacks = self._capture_callbacks, None
        cb = (callbacks or {}).get("on_error")
        if callable(cb):
            cb(msg)
        else:
            self._report_error(msg)

    def start(self):
        """Alt+S：冻结屏幕 -> 框选 -> OCR + 翻译 -> 结果卡片。"""
        self._capture_callbacks = None
        return self._begin_overlay() is not None

    def start_capture(self, on_captured, on_canceled=None, on_error=None, hint=None):
        """仅框选取图模式：不触发 OCR/翻译与 1 秒防抖，松手即回调 QImage。"""
        if self._host._modal_active() or self.busy:
            return False
        if self.overlay is not None or self.card is not None:
            self.on_canceled()
        self._capture_callbacks = {
            "on_captured": on_captured,
            "on_canceled": on_canceled,
            "on_error": on_error,
        }
        overlay = self._begin_overlay(
            hint=hint or "拖拽选择截图插入对话 · Esc / 右键取消"
        )
        return overlay is not None

    def on_canceled(self):
        callbacks, self._capture_callbacks = self._capture_callbacks, None
        self._bump_req()
        self.timer.stop()
        self.pending = None
        self.place_pending = False
        self.busy = False
        self._close_overlay()
        self.frozen = None
        card, self.card = self.card, None
        if card is not None:
            try:
                card.close()
                card.deleteLater()
            except Exception:
                pass
        if callbacks and callable(callbacks.get("on_canceled")):
            callbacks["on_canceled"]()

    def on_reselect(self):
        """重新拖选：取消上一轮计时与在途请求，等新选区稳定后再翻译。"""
        self._bump_req()
        self.timer.stop()
        self.pending = None
        self.place_pending = True
        self.busy = True
        card = self.card
        if card is not None and hasattr(card, "show_loading"):
            card.show_loading("等待选区稳定…")

    def on_selection_aborted(self):
        """重选拖出后又缩回无效小选区：恢复现有卡片，不再卡在等待态。"""
        self.place_pending = False
        self.busy = False
        card = self.card
        if card is not None and hasattr(card, "cancel_loading"):
            card.cancel_loading()

    def _abort_region_error(self, msg):
        callbacks, self._capture_callbacks = self._capture_callbacks, None
        self.busy = False
        self.place_pending = False
        self._close_overlay()
        self.frozen = None
        card = self.card
        if card is not None and getattr(card, "_loading", False) and hasattr(card, "cancel_loading"):
            card.cancel_loading()
        if callbacks and callable(callbacks.get("on_error")):
            callbacks["on_error"](msg)
        else:
            self._report_error(msg)

    def on_region(self, rect):
        overlay = self.overlay
        frozen = self.frozen
        self._bump_req()
        self.timer.stop()
        self.pending = None
        if frozen is None or rect is None or rect.isNull():
            self._abort_region_error("选区无效，请重新截图")
            return
        try:
            import quicktranslate.shot.screenshot_capture as screenshot_capture
            image = screenshot_capture.crop_region(frozen, rect)
            geometry = screenshot_capture.virtual_desktop_geometry()
        except Exception as e:
            self._abort_region_error("裁剪选区失败：%s" % e)
            return
        if image is None or image.isNull():
            self._abort_region_error("选区太小或超出屏幕，请重新框选")
            return

        if self._capture_callbacks is not None:
            callbacks, self._capture_callbacks = self._capture_callbacks, None
            self.busy = False
            self.place_pending = False
            self._close_overlay()
            self.frozen = None
            cb = callbacks.get("on_captured")
            if callable(cb):
                cb(image)
            return

        anchor = QRect()
        if overlay is not None and hasattr(overlay, "logical_selection_rect"):
            try:
                anchor = overlay.logical_selection_rect()
            except Exception:
                anchor = QRect()
        if anchor.isNull() or anchor.width() <= 0 or anchor.height() <= 0:
            scale = 1.0
            try:
                if overlay is not None:
                    scale = overlay.physical_scale()
            except Exception:
                scale = 1.0
            anchor = logical_anchor(geometry, rect, scale)

        self.anchor = anchor
        self.pending = image
        self.place_pending = True
        self.busy = True
        card = self.card
        if card is not None and hasattr(card, "show_loading"):
            card.show_loading("正在识别新选区…")
        try:
            if overlay is not None:
                overlay.set_hint("选区已锁定 · 1 秒后自动翻译 · 点空白可重新框选")
        except Exception:
            pass
        # 选区稳定 1 秒再翻译；1 秒内重新框选会重置计时。
        self.timer.start(int(self._auto_delay_getter()))

    def _start_pending(self):
        image, self.pending = self.pending, None
        if image is None:
            self.busy = False
            return
        if self.overlay is None:
            self.busy = False
            return
        try:
            self.overlay.set_hint("正在识别文字并翻译…")
        except Exception:
            pass
        self.busy = False
        self._run_worker(workers.ShotWorker(self._host.cfg, image=image))

    def _run_worker(self, worker):
        req = self.req
        self.workers.append(worker)
        # 绑定到 QObject 方法并用 QueuedConnection/主线程调度，避免 lambda 在子线程
        # 内直接触发移除引用导致 "QThread: Destroyed while thread is still running" 崩溃。
        worker._shot_req = req
        worker.done.connect(self._on_worker_done)
        worker.fail.connect(self._on_worker_fail)
        worker.finished.connect(self._on_worker_finished)
        worker.start()

    def _on_worker_done(self, result):
        sender = self.sender()
        req = getattr(sender, "_shot_req", None) if sender is not None else None
        self.on_done(result, req=req)

    def _on_worker_fail(self, msg):
        sender = self.sender()
        req = getattr(sender, "_shot_req", None) if sender is not None else None
        self.on_fail(msg, req=req)

    def _on_worker_finished(self):
        sender = self.sender()
        if sender is not None:
            self._cleanup_worker(sender)

    def _cleanup_worker(self, worker):
        try:
            if hasattr(worker, "isRunning") and worker.isRunning():
                QTimer.singleShot(20, lambda w=worker: self._cleanup_worker(w))
                return
        except Exception:
            pass
        if worker in self.workers:
            self.workers.remove(worker)
        try:
            worker.deleteLater()
        except Exception:
            pass

    def show_error_card(self, msg):
        """后台线程失败也弹一张可见卡片，不再只靠托盘气泡。"""
        msg = str(msg or "截图翻译失败")
        card = self.card
        if card is not None:
            card.show_error(msg)
        else:
            result = ShotResult(image=QImage(), lines=[], error=msg)
            card = ShotCard(result, self._host.cfg, dark=self._host._dark)
            self._connect_card(card)
            self.card = card
            if self.anchor is not None:
                card.place_near(self.anchor)
            self.place_pending = False
        card.show()
        card.raise_()
        card.toolbar.raise_()
        return card

    def on_done(self, result, req=None):
        if req is not None and req != self.req:
            return
        if result is None:
            self._report_error("截图翻译没有返回结果")
            return
        card = self.card
        created = card is None
        will_place = bool((created or self.place_pending) and self.anchor is not None)
        if card is not None:
            card.update_result(result, reposition=not will_place)
        else:
            card = ShotCard(result, self._host.cfg, dark=self._host._dark)
            self._connect_card(card)
            self.card = card
        # 只有新卡片/新选区才重新定位；用户拖动过或点“重译”时保持原位。
        if will_place:
            card.place_near(self.anchor)
            self.place_pending = False
        card.show()
        card.raise_()
        card.toolbar.raise_()
        # 结果已出：清掉底部「正在识别文字并翻译…」，否则会一直挂在桌面上。
        self._clear_hint()
        err = getattr(result, "error", "") or ""
        if err:
            self._report_error(str(err))

    def on_fail(self, msg, req=None):
        if req is not None and req != self.req:
            return
        message = str(msg or "截图翻译失败")
        self.busy = False
        self.show_error_card(message)
        self._clear_hint()
        self._report_error(message)

    def on_toggle_original(self):
        """遮罩层按 Tab：转给结果卡片切原文/译文。"""
        card = self.card
        if card is not None and hasattr(card, "toggle_original"):
            card.toggle_original()

    def on_card_closed(self):
        self._bump_req()
        card, self.card = self.card, None
        self.timer.stop()
        self.pending = None
        self.place_pending = False
        self.busy = False
        self._close_overlay()
        self.frozen = None
        if card is not None:
            try:
                card.deleteLater()
            except Exception:
                pass

    def retranslate(self, direction=None):
        card = self.card
        if card is None or card.result is None:
            return
        lines = list(getattr(card.result, "lines", []) or [])
        if not lines:
            self._report_error("没有可重译的文字")
            return
        source_result = card.result
        target = direction or getattr(source_result, "direction", "")
        image = getattr(source_result, "image", None)
        paragraphs = getattr(source_result, "paragraphs", None)
        engine = getattr(source_result, "engine", "")
        self._bump_req()
        if hasattr(card, "show_loading"):
            card.show_loading("正在重新翻译…", keep_size=True)
        worker = workers.ShotWorker(
            self._host.cfg, image=image, lines=lines, direction=target, force=True)
        if hasattr(worker, "set_source_meta"):
            worker.set_source_meta(paragraphs=paragraphs, engine=engine)
        self._run_worker(worker)

    def apply_theme(self, cfg, dark):
        if self.card is not None:
            self.card.refresh_theme(cfg, dark)

    def shutdown(self):
        self._bump_req()
        self.timer.stop()
        for widget in (self.overlay, self.card):
            if widget is not None:
                try:
                    widget.close()
                except Exception:
                    pass
        return list(self.workers)
