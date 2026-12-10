# -*- coding: utf-8 -*-
"""对话框：设置与历史。"""

import json

import config_store
import workers
from qt_compat import (
    ECHO_PASSWORD, FRAME_NONE, MB_NO, MB_YES, QApplication, QCheckBox, QComboBox, QDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QToolButton, QVBoxLayout, QWidget,
    Qt,
)
from config_store import MODEL_PRESETS, PROVIDER_PRESETS, parse_models_text

from llm import is_local_endpoint
from theme import (
    APPEARANCE_OPTIONS, history_qss, resolve_dark, settings_qss, theme_colors,
)
from win_platform import parse_hotkey
from ui_utils import fit_dialog_size

# 后台线程的强引用，避免对话框关闭后 QThread 被 GC 时仍在运行
_BG_WORKERS = set()

# OCR 语言：auto 跟随系统，其余为 WinRT 语言标签
OCR_LANG_OPTIONS = (
    ("auto", "自动（跟随系统）"),
    ("zh-Hans-CN", "简体中文"),
    ("en-US", "英文"),
)

# OCR 引擎：默认 RapidOCR（PP-OCRv6 tiny），Windows OCR 作为轻量回退
OCR_ENGINE_OPTIONS = (
    ("rapid", "RapidOCR · PP-OCRv6 tiny（高精度，默认）"),
    ("winrt", "Windows OCR（轻量、零依赖）"),
    ("auto", "自动（优先 RapidOCR）"),
)

class SettingsDialog(QDialog):
    def __init__(self, cfg, parent=None, dark=None):
        super().__init__(parent)
        self.cfg = json.loads(json.dumps(cfg))
        self._dark = resolve_dark(self.cfg) if dark is None else bool(dark)
        self.setWindowTitle("QuickTranslate 设置")
        self.setMinimumWidth(480)
        self.setStyleSheet(settings_qss(theme_colors(self._dark)))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self.provider = QComboBox()
        for key in ("dashscope", "opencode", "custom"):
            self.provider.addItem(PROVIDER_PRESETS[key]["label"], key)
        idx = self.provider.findData(self.cfg.get("provider", "dashscope"))
        self.provider.setCurrentIndex(max(0, idx))

        self.appearance = QComboBox()
        for key, label in APPEARANCE_OPTIONS:
            self.appearance.addItem(label, key)
        idx = self.appearance.findData(self.cfg.get("appearance") or "system")
        self.appearance.setCurrentIndex(max(0, idx))

        self.key = QLineEdit(self.cfg.get("api_key", ""))
        self.key.setEchoMode(ECHO_PASSWORD)
        self.key.setPlaceholderText("粘贴你自己的 API Key")

        self.base = QLineEdit(self.cfg.get("base_url", ""))
        self.model = QLineEdit(self.cfg.get("model", ""))
        self.session = QLineEdit(
            (self.cfg.get("extra_headers") or {}).get("x-opencode-session", "")
        )
        self.session.setPlaceholderText("OpenCode 需要，形如 ses_xxx")

        self.test_btn = QPushButton("测试连接")
        self.test_btn.clicked.connect(self._test)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.test_row = QWidget()
        row = QHBoxLayout(self.test_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(self.test_btn)
        row.addWidget(self.status, 1)

        form.addRow("外观", self.appearance)
        form.addRow("服务商", self.provider)
        form.addRow("API Key", self.key)
        form.addRow("Base URL", self.base)
        form.addRow("模型", self.model)
        form.addRow("会话 ID", self.session)
        form.addRow("", self.test_row)

        # 高级设置：默认折叠，避免把常用配置挤下去
        self.adv_btn = QToolButton()
        self.adv_btn.setObjectName("advBtn")
        self.adv_btn.setText("高级设置 ▸")
        self.adv_btn.setCursor(Qt.PointingHandCursor)
        self.adv_btn.setCheckable(True)
        self.adv_btn.setToolTip("热键、超时、候选数、备用服务商")
        self.adv_btn.toggled.connect(self._toggle_advanced)

        self.adv_panel = QWidget()
        adv_form = QFormLayout(self.adv_panel)
        adv_form.setContentsMargins(0, 6, 0, 0)
        adv_form.setLabelAlignment(Qt.AlignRight)
        adv_form.setHorizontalSpacing(14)
        adv_form.setVerticalSpacing(8)

        self.hotkey = QLineEdit(self.cfg.get("hotkey") or "Alt+Q")
        self.hotkey.setPlaceholderText("Alt+Q，支持 Ctrl/Shift/Win 组合")
        self.sel_hotkey = QLineEdit(self.cfg.get("hotkey_selection") or "Alt+W")
        self.sel_hotkey.setPlaceholderText("Alt+W，选中文本后按此键")
        self.shot_hotkey = QLineEdit(
            self.cfg.get("hotkey_screenshot") or "Alt+S")
        self.shot_hotkey.setPlaceholderText("Alt+S，截图后框选翻译")
        self.ocr_engine = QComboBox()
        for key, label in OCR_ENGINE_OPTIONS:
            self.ocr_engine.addItem(label, key)
        engine = self.cfg.get("shot_ocr_engine") or "rapid"
        self.ocr_engine.setCurrentIndex(max(0, self.ocr_engine.findData(engine)))
        self.ocr_lang = QComboBox()
        for key, label in OCR_LANG_OPTIONS:
            self.ocr_lang.addItem(label, key)
        lang = self.cfg.get("shot_ocr_lang") or "auto"
        self.ocr_lang.setCurrentIndex(max(0, self.ocr_lang.findData(lang)))
        self.upscale_small = QCheckBox("小图自动放大（模糊小字更准）")
        self.upscale_small.setChecked(bool(self.cfg.get("shot_upscale_small", True)))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(3, 120)
        self.timeout_spin.setSuffix(" 秒")
        self.timeout_spin.setValue(int(self.cfg.get("timeout") or 15))
        self.cand_spin = QSpinBox()
        self.cand_spin.setRange(1, 5)
        self.cand_spin.setSuffix(" 个")
        self.cand_spin.setValue(int(self.cfg.get("max_candidates") or 3))

        fb = self.cfg.get("fallback") or {}
        self.fb_enabled = QCheckBox("主服务商失败时自动尝试备用服务商")
        self.fb_provider = QComboBox()
        for key in ("dashscope", "opencode", "custom"):
            self.fb_provider.addItem(PROVIDER_PRESETS[key]["label"], key)
        idx = self.fb_provider.findData(fb.get("provider") or "opencode")
        self.fb_provider.setCurrentIndex(max(0, idx))
        self.fb_key = QLineEdit(fb.get("api_key") or "")
        self.fb_key.setEchoMode(ECHO_PASSWORD)
        self.fb_key.setPlaceholderText("备用服务商的 API Key")
        self.fb_base = QLineEdit(fb.get("base_url") or "")
        self.fb_model = QLineEdit(fb.get("model") or "")
        self.fb_enabled.setChecked(bool(fb.get("enabled")))

        adv_form.addRow("呼出热键", self.hotkey)
        adv_form.addRow("选中即译", self.sel_hotkey)
        adv_form.addRow("截图翻译", self.shot_hotkey)
        adv_form.addRow("识别引擎", self.ocr_engine)
        adv_form.addRow("OCR 语言（Windows OCR）", self.ocr_lang)
        adv_form.addRow("", self.upscale_small)
        adv_form.addRow("请求超时", self.timeout_spin)
        adv_form.addRow("候选数", self.cand_spin)
        adv_form.addRow("", self.fb_enabled)
        adv_form.addRow("备用服务商", self.fb_provider)
        adv_form.addRow("备用 API Key", self.fb_key)
        adv_form.addRow("备用 Base URL", self.fb_base)
        adv_form.addRow("备用模型", self.fb_model)

        self.models_edit = QPlainTextEdit()
        self.models_edit.setFixedHeight(88)
        self.models_edit.setPlaceholderText(
            '[{"name": "Ollama 本地", "provider": "ollama", '
            '"base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b"}]')
        self.models_edit.setPlainText(json.dumps(
            self.cfg.get("models") or [], ensure_ascii=False, indent=2))
        self.preset_combo = QComboBox()
        for preset in MODEL_PRESETS:
            self.preset_combo.addItem(preset["name"], preset["name"])
        add_preset_btn = QPushButton("添加预设")
        add_preset_btn.clicked.connect(self._add_preset)
        preset_row = QWidget()
        preset_lay = QHBoxLayout(preset_row)
        preset_lay.setContentsMargins(0, 0, 0, 0)
        preset_lay.setSpacing(8)
        preset_lay.addWidget(self.preset_combo, 1)
        preset_lay.addWidget(add_preset_btn)
        adv_form.addRow("模型列表", self.models_edit)
        adv_form.addRow("", preset_row)
        self.adv_panel.hide()

        self.fb_enabled.toggled.connect(self._sync_fallback_fields)
        self.fb_provider.currentIndexChanged.connect(self._on_fallback_provider_changed)
        self._sync_fallback_fields()

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton("保存")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self._save)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.save_btn)

        content = QWidget()
        content_lay = QVBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.addLayout(form)
        content_lay.addSpacing(4)
        content_lay.addWidget(self.adv_btn)
        content_lay.addWidget(self.adv_panel)
        content_lay.addStretch(1)

        # 高缩放下内容可能高于屏幕，用滚动区兜底，保证底部按钮始终可点。
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(FRAME_NONE)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(content)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.addWidget(self.scroll, 1)
        layout.addSpacing(6)
        layout.addLayout(buttons)

        self.provider.currentIndexChanged.connect(self._on_provider_changed)
        self.ocr_engine.currentIndexChanged.connect(self._sync_ocr_lang_enabled)
        self._sync_ocr_lang_enabled()
        self._sync_session_visibility()
        self._test_worker = None
        if self.cfg.get("_key_error"):
            self._set_status(self.cfg["_key_error"], False)
        self._fit_to_available()

    def _on_provider_changed(self):
        key = self.provider.currentData()
        preset = PROVIDER_PRESETS.get(key) or {}
        if key != "custom":
            self.base.setText(preset.get("base_url", ""))
            self.model.setText(preset.get("model", ""))
        self._sync_session_visibility()

    def _sync_session_visibility(self):
        self.session.setEnabled(self.provider.currentData() == "opencode")

    def _sync_ocr_lang_enabled(self):
        uses_winrt = self.ocr_engine.currentData() != "rapid"
        self.ocr_lang.setEnabled(uses_winrt)
        self.ocr_lang.setToolTip(
            "" if uses_winrt else "RapidOCR 默认使用统一多语言模型，无需单独选语言"
        )

    def _toggle_advanced(self, checked):
        self.adv_panel.setVisible(bool(checked))
        self.adv_btn.setText("高级设置 ▾" if checked else "高级设置 ▸")
        self._fit_to_available()

    def _fit_to_available(self):
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        self.resize(*fit_dialog_size(
            self.sizeHint().width(), self.sizeHint().height(),
            avail.width(), avail.height()))

    def _add_preset(self):
        preset = dict(MODEL_PRESETS[self.preset_combo.currentIndex()])
        models, err = parse_models_text(self.models_edit.toPlainText())
        if err:
            self._set_status(err, False)
            return
        if any(m["model"] == preset["model"]
               and m["base_url"] == preset["base_url"] for m in models):
            self._set_status("该预设已在模型列表中", False)
            return
        models.append(preset)
        self.models_edit.setPlainText(
            json.dumps(models, ensure_ascii=False, indent=2))
        self._set_status("已添加预设：%s" % preset["name"], True)

    def _sync_fallback_fields(self):
        enabled = self.fb_enabled.isChecked()
        for w in (self.fb_provider, self.fb_key, self.fb_base, self.fb_model):
            w.setEnabled(enabled)

    def _on_fallback_provider_changed(self):
        key = self.fb_provider.currentData()
        preset = PROVIDER_PRESETS.get(key) or {}
        if key != "custom":
            self.fb_base.setText(preset.get("base_url", ""))
            self.fb_model.setText(preset.get("model", ""))

    def build_config(self):
        cfg = dict(self.cfg)
        cfg["appearance"] = self.appearance.currentData() or "system"
        key = self.provider.currentData()
        preset = PROVIDER_PRESETS.get(key) or {}
        cfg["provider"] = key
        cfg["api_key"] = self.key.text().strip()
        cfg["base_url"] = self.base.text().strip()
        cfg["model"] = self.model.text().strip()
        if key != (self.cfg.get("provider") or ""):
            # 换服务商后旧默认模型可能不属于新服务商，同步为当前模型
            cfg["default_model"] = cfg["model"]
        cfg["params"] = dict(preset.get("params") or {})
        headers = dict(self.cfg.get("extra_headers") or {})
        headers.pop("x-opencode-session", None)
        session = self.session.text().strip()
        if key == "opencode" and session:
            headers["x-opencode-session"] = session
        cfg["extra_headers"] = headers

        cfg["hotkey"] = (self.hotkey.text() or "").strip() or "Alt+Q"
        cfg["hotkey_selection"] = (
            (self.sel_hotkey.text() or "").strip() or "Alt+W")
        cfg["hotkey_screenshot"] = (
            (self.shot_hotkey.text() or "").strip() or "Alt+S")
        cfg["shot_ocr_lang"] = self.ocr_lang.currentData() or "auto"
        cfg["shot_ocr_engine"] = self.ocr_engine.currentData() or "rapid"
        cfg["shot_upscale_small"] = bool(self.upscale_small.isChecked())
        cfg["timeout"] = int(self.timeout_spin.value())
        cfg["max_candidates"] = int(self.cand_spin.value())

        fallback = dict(self.cfg.get("fallback") or {})
        fb_provider = self.fb_provider.currentData()
        fallback["enabled"] = self.fb_enabled.isChecked()
        fallback["provider"] = fb_provider
        fallback["api_key"] = self.fb_key.text().strip()
        fallback["base_url"] = self.fb_base.text().strip()
        fallback["model"] = self.fb_model.text().strip()
        fallback["params"] = dict(
            (PROVIDER_PRESETS.get(fb_provider) or {}).get("params") or {})
        fallback["extra_headers"] = dict(fallback.get("extra_headers") or {})
        cfg["fallback"] = fallback
        models, _err = parse_models_text(self.models_edit.toPlainText())
        if _err:
            models = list(self.cfg.get("models") or [])
        cfg["models"] = models
        return cfg

    def _test(self):
        cfg = self.build_config()
        if not cfg["api_key"] and not is_local_endpoint(cfg["base_url"]):
            self._set_status("先填 API Key（本地服务可留空）", False)
            return
        if not cfg["base_url"] or not cfg["model"]:
            self._set_status("Base URL 和模型不能为空", False)
            return
        if self._test_worker is not None:
            return
        self._set_status("测试中…", None)
        self.test_btn.setEnabled(False)
        self._test_worker = workers.TestWorker(cfg)
        _BG_WORKERS.add(self._test_worker)
        self._test_worker.done.connect(self._on_test_done)
        self._test_worker.fail.connect(self._on_test_fail)
        self._test_worker.finished.connect(self._on_test_finished)
        self._test_worker.finished.connect(lambda w=self._test_worker: _BG_WORKERS.discard(w))
        self._test_worker.start()

    def _on_test_done(self, content):
        self._set_status("连接正常：%s" % ((content or "").strip()[:30] or "OK"), True)

    def _on_test_fail(self, err):
        self._set_status(str(err)[:150], False)

    def _on_test_finished(self):
        self.test_btn.setEnabled(True)
        self._test_worker = None

    def _detach_test_worker(self):
        worker = self._test_worker
        if worker is None:
            return
        for sig in (worker.done, worker.fail, worker.finished):
            try:
                sig.disconnect()
            except Exception:
                pass
        worker.finished.connect(lambda w=worker: _BG_WORKERS.discard(w))
        self._test_worker = None
        if not worker.isRunning():
            _BG_WORKERS.discard(worker)

    def accept(self):
        self._detach_test_worker()
        super().accept()

    def reject(self):
        self._detach_test_worker()
        super().reject()

    def _set_status(self, text, ok):
        self.status.setText(text)
        t = theme_colors(self._dark)
        if ok is True:
            color = t["success"]
        elif ok is False:
            color = t["danger"]
        else:
            color = t["subtext"]
        self.status.setStyleSheet("color:%s;font-size:12px;" % color)

    def _save(self):
        if (not self.key.text().strip()
                and not is_local_endpoint(self.base.text().strip())):
            self._set_status("API Key 不能为空（本地服务可留空）", False)
            return
        if not self.base.text().strip() or not self.model.text().strip():
            self._set_status("Base URL 和模型不能为空", False)
            return
        models, models_err = parse_models_text(self.models_edit.toPlainText())
        if models_err:
            self._set_status(models_err, False)
            return
        self.cfg["models"] = models
        try:
            primary = parse_hotkey(self.hotkey.text())
            selection = parse_hotkey(self.sel_hotkey.text())
            shot = parse_hotkey(self.shot_hotkey.text())
        except ValueError as e:
            self._set_status(str(e), False)
            return
        if len({primary, selection, shot}) < 3:
            self._set_status("呼出、选中即译、截图翻译三个热键不能相同", False)
            return
        if self.fb_enabled.isChecked():
            if not (self.fb_key.text().strip() and self.fb_base.text().strip()
                    and self.fb_model.text().strip()):
                self._set_status(
                    "备用服务商已启用，API Key、Base URL、模型都要填", False)
                return
        self.accept()

# ---------------------------------------------------------------- 历史窗口

class HistoryDialog(QDialog):
    def __init__(self, parent, history, dark=False):
        super().__init__(parent)
        self._dark = bool(dark)
        self.setWindowTitle("翻译历史")
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(*fit_dialog_size(
                620, 420, avail.width(), avail.height(),
                min_width=420, min_height=300))
        else:
            self.resize(620, 420)
        self.setStyleSheet(history_qss(theme_colors(self._dark)))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)

        self.list = QListWidget()
        for rec in reversed(history[-200:]):
            first = (rec.get("r") or [""])[0]
            ts = str(rec.get("ts", "")).replace("T", " ")[:16]
            item = QListWidgetItem("%s    %s    →  %s" % (ts, rec.get("q", ""), first))
            item.setData(Qt.UserRole, rec)
            item.setToolTip("\n".join(rec.get("r") or []))
            self.list.addItem(item)
        self.list.itemDoubleClicked.connect(self._copy_selected)
        layout.addWidget(self.list, 1)

        self.hint = QLabel("双击一条复制首选译文")
        self.hint.setStyleSheet(
            "color:%s;font-size:11px;" % theme_colors(self._dark)["subtext"])
        clear_btn = QPushButton("清空历史")
        clear_btn.clicked.connect(self._clear)
        copy_btn = QPushButton("复制所选")
        copy_btn.clicked.connect(self._copy_selected)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.hint, 1)
        row.addWidget(clear_btn)
        row.addWidget(copy_btn)
        row.addWidget(close_btn)
        layout.addLayout(row)

    def _selected_record(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _copy_selected(self, *_):
        rec = self._selected_record()
        if not rec:
            return
        results = rec.get("r") or []
        if results:
            QApplication.clipboard().setText(results[0])
            self.accept()

    def _clear(self):
        if QMessageBox.question(
            self, "清空历史", "确定清空全部翻译历史？",
            MB_YES | MB_NO, MB_NO,
        ) != MB_YES:
            return
        try:
            config_store.HISTORY_PATH.unlink()
        except FileNotFoundError:
            pass
        self.list.clear()
