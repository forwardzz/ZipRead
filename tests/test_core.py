# -*- coding: utf-8 -*-
"""核心逻辑测试：不启动 GUI，不联网。

覆盖：方向/领域识别、候选解析、配置合并、DPAPI 配置读写、缓存、历史、CLI。
"""

import json
import os
import sys
import time

import pytest

import qt
import quicktranslate.theme as theme
import quicktranslate.win_platform as win_platform


# ---------------------------------------------------------------- 翻译方向与领域

@pytest.mark.parametrize("text,expected", [
    ("刚度", "zh2en"),
    ("曲轴疲劳寿命", "zh2en"),
    ("stiffness", "en2zh"),
    ("AI 辅助设计", "zh2en"),
    ("123", "en2zh"),
])
def test_detect_direction(text, expected):
    assert qt.detect_direction(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("刚度", True),
    ("stiffness", True),
    ("12345", False),
    ("!@#$%", False),
    ("", False),
    (None, False),
])
def test_is_translatable(text, expected):
    assert qt.is_translatable(text) is expected


def test_build_translate_system_combinations():
    zh = qt.build_translate_system("zh2en", "general")
    assert "中英词典" in zh and "编程" not in zh
    en_dev = qt.build_translate_system("en2zh", "dev")
    assert "英汉词典" in en_dev and "软件开发" in en_dev
    en_ac = qt.build_translate_system("en2zh", "academic")
    assert "学术" in en_ac
    with pytest.raises(ValueError):
        qt.build_translate_system("fr2zh", "general")
    with pytest.raises(ValueError):
        qt.build_translate_system("zh2en", "medical")
    # 旧常量必须与默认组合等价
    assert qt.TRANSLATE_SYSTEM == zh


# ---------------------------------------------------------------- 候选项解析

def test_parse_candidates_numbering_and_dedupe():
    content = "1. debounce\n2. jitter\n- debounce\n* anti-bounce"
    assert qt.parse_candidates(content) == ["debounce", "jitter", "anti-bounce"]


def test_parse_candidates_strips_fence_and_prefix():
    content = "```text\n译文： stiffness\n\"compliance\"\n```"
    assert qt.parse_candidates(content) == ["stiffness", "compliance"]


def test_parse_candidates_limit_and_empty():
    assert qt.parse_candidates("a\nb\nc\nd", limit=2) == ["a", "b"]
    assert qt.parse_candidates("") == []
    assert qt.parse_candidates("   \n\n") == []


# ---------------------------------------------------------------- 配置合并与 DPAPI

def test_merge_config_merges_fallback_and_resets_params():
    cfg = qt._merge_config({
        "provider": "opencode",
        "params": "bad",
        "fallback": {"enabled": True, "model": "m"},
    })
    assert cfg["provider"] == "opencode"
    assert cfg["params"] == {}
    assert cfg["fallback"]["enabled"] is True
    assert cfg["fallback"]["model"] == "m"
    assert cfg["fallback"]["provider"] == qt.DEFAULT_CONFIG["fallback"]["provider"]


def test_parse_hotkey_valid():
    assert qt.parse_hotkey("Alt+Q") == (qt.MOD_ALT, ord("Q"))
    assert qt.parse_hotkey("ctrl+shift+F2") == (
        qt.MOD_CONTROL | qt.MOD_SHIFT, 0x6F + 2)
    assert qt.parse_hotkey("Win+Space") == (qt.MOD_WIN, 0x20)


@pytest.mark.parametrize("combo", ["", "Q", "Alt+", "Alt+Enter", "Shift"])
def test_parse_hotkey_invalid(combo):
    with pytest.raises(ValueError):
        qt.parse_hotkey(combo)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI 仅 Windows")
def test_dpapi_roundtrip(data_dir):
    token = qt.encrypt_secret("sk-secret-123")
    assert token.startswith("dpapi:")
    assert "sk-secret-123" not in token
    assert qt.decrypt_secret(token) == "sk-secret-123"
    # 幂等；空值与明文按原样处理
    assert qt.encrypt_secret(token) == token
    assert qt.encrypt_secret("") == ""
    assert qt.decrypt_secret("") == ""
    assert qt.decrypt_secret("plain-key") == "plain-key"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI 仅 Windows")
def test_dpapi_corrupt_ciphertext_returns_none(data_dir):
    assert qt.decrypt_secret("dpapi:AAAA") is None


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI 仅 Windows")
def test_save_config_never_writes_plaintext(data_dir):
    cfg = qt._merge_config({"api_key": "sk-main", "provider": "dashscope"})
    cfg["fallback"]["api_key"] = "sk-backup"
    cfg["_key_error"] = "运行时私有字段"
    qt.save_config(cfg)

    raw = qt.CONFIG_PATH.read_text(encoding="utf-8")
    assert "sk-main" not in raw and "sk-backup" not in raw
    assert "_key_error" not in raw
    data = json.loads(raw)
    assert data["api_key"].startswith("dpapi:")
    assert data["fallback"]["api_key"].startswith("dpapi:")

    loaded = qt.load_config()
    assert loaded["api_key"] == "sk-main"
    assert loaded["fallback"]["api_key"] == "sk-backup"
    assert "_key_error" not in loaded


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI 仅 Windows")
def test_load_config_migrates_legacy_plaintext(data_dir):
    qt.CONFIG_PATH.write_text(json.dumps({
        "provider": "dashscope",
        "api_key": "sk-legacy",
        "model": "qwen3.8-flash",
    }), encoding="utf-8")

    cfg = qt.load_config()
    assert cfg["api_key"] == "sk-legacy"
    raw = json.loads(qt.CONFIG_PATH.read_text(encoding="utf-8"))
    assert raw["api_key"].startswith("dpapi:")
    assert qt.load_config()["api_key"] == "sk-legacy"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI 仅 Windows")
def test_load_config_degrades_when_decrypt_fails(data_dir):
    qt.CONFIG_PATH.write_text(json.dumps({"api_key": "dpapi:AAAA"}), encoding="utf-8")
    cfg = qt.load_config()
    assert cfg["api_key"] == ""
    assert "重新填写" in cfg.get("_key_error", "")


# ---------------------------------------------------------------- 缓存

def test_save_cache_prunes_expired_and_old(data_dir):
    cache = {
        "old": {"ts": time.time() - 100, "data": ["x"]},
        "a": {"ts": time.time(), "data": ["a"]},
        "b": {"ts": time.time(), "data": ["b"]},
        "c": {"ts": time.time(), "data": ["c"]},
    }
    path = data_dir / "cache.json"
    pruned = qt.save_cache(path, cache, ttl=10, limit=2)
    assert list(pruned) == ["b", "c"]
    assert json.loads(path.read_text(encoding="utf-8")).keys() == {"b", "c"}


def test_load_cache_corrupt_returns_empty(data_dir):
    path = data_dir / "cache.json"
    path.write_text("{not json", encoding="utf-8")
    assert qt.load_cache(path) == {}


def test_cache_get_ttl_and_shape():
    now = time.time()
    cache = {
        "ok": {"ts": now, "data": ["x"]},
        "stale": {"ts": now - 100, "data": ["y"]},
        "bad": {"ts": "not-a-number", "data": ["z"]},
    }
    assert qt.cache_get(cache, "ok", ttl=10) == ["x"]
    assert qt.cache_get(cache, "stale", ttl=10) is None
    assert qt.cache_get(cache, "bad", ttl=10) is None
    assert qt.cache_get(cache, "missing", ttl=10) is None


def test_translate_cache_key_includes_model_and_domain():
    a = qt.translate_cache_key({"model": "m1"}, "刚度", "general")
    b = qt.translate_cache_key({"model": "m2"}, "刚度", "general")
    c = qt.translate_cache_key({"model": "m1"}, "刚度", "dev")
    assert a == "m1|general|刚度"
    assert len({a, b, c}) == 3


def test_translate_text_uses_cache_until_forced(data_dir, fake_chat):
    cfg = {"model": "m1", "max_candidates": 3}
    assert qt.translate_text(cfg, "刚度") == ["debounce", "jitter", "anti-bounce"]
    assert len(fake_chat) == 1
    # 命中缓存：不再请求
    assert qt.translate_text(cfg, "刚度") == ["debounce", "jitter", "anti-bounce"]
    assert len(fake_chat) == 1
    # Ctrl+Enter：强制刷新
    qt.translate_text(cfg, "刚度", force=True)
    assert len(fake_chat) == 2
    # 换模型不串缓存
    qt.translate_text({"model": "m2", "max_candidates": 3}, "刚度")
    assert len(fake_chat) == 3
    # 换领域不串缓存
    qt.translate_text(cfg, "刚度", domain="dev")
    assert len(fake_chat) == 4
    # 缓存落盘
    data = json.loads(qt.TRANSLATE_CACHE_PATH.read_text(encoding="utf-8"))
    assert "m1|general|刚度" in data and data["m1|general|刚度"]["data"]


def test_translate_text_selects_direction_prompt(data_dir, fake_chat):
    cfg = {"model": "m1", "max_candidates": 3}
    qt.translate_text(cfg, "stiffness")
    system = fake_chat[0]["messages"][0]["content"]
    assert "英汉词典" in system
    qt.translate_text(cfg, "刚度")
    assert "中英词典" in fake_chat[1]["messages"][0]["content"]


# ---------------------------------------------------------------- 历史

def test_history_append_load_clear(data_dir):
    qt.append_history("刚度", ["stiffness", "rigidity"])
    qt.append_history("曲轴", ["crankshaft"])
    records = qt.load_history()
    assert [r["q"] for r in records] == ["刚度", "曲轴"]
    assert records[0]["r"] == ["stiffness", "rigidity"]
    assert qt.load_history(limit=1)[0]["q"] == "曲轴"
    qt.clear_history()
    assert qt.load_history() == []


def test_compact_history_dedupes_queries(data_dir):
    lines = [
        {"ts": "2026-01-01T00:00:00", "q": "刚度", "r": ["stiffness"]},
        {"ts": "2026-01-02T00:00:00", "q": "曲轴", "r": ["crankshaft"]},
        {"ts": "2026-01-03T00:00:00", "q": "刚度", "r": ["rigidity"]},
    ]
    qt.HISTORY_PATH.write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines),
        encoding="utf-8")
    qt.compact_history(threshold=0)
    records = qt.load_history()
    assert [r["q"] for r in records] == ["曲轴", "刚度"]
    assert records[-1]["r"] == ["rigidity"]


# ---------------------------------------------------------------- 详情

def test_normalize_detail_shapes():
    d = qt._normalize_detail({
        "ipa": "/ˈstɪfnəs/",
        "pos": ["n.", " adj "] ,
        "senses": " 刚生 ",
        "collocations": [1, "", "stiffness matrix"],
        "examples": [{"en": "x", "zh": "y"}, {"en": "", "zh": ""}, "plain"],
    })
    assert d["pos"] == ["n.", "adj"]
    assert d["senses"] == ["刚生"]
    assert d["collocations"] == ["1", "stiffness matrix"]
    assert d["examples"] == [{"en": "x", "zh": "y"}, {"en": "plain", "zh": ""}]


def test_build_detail_html_escapes_user_content():
    html_out = qt.build_detail_html({
        "ipa": "<b>",
        "senses": ["<script>alert(1)</script>"],
        "examples": [{"en": "<img src=x>", "zh": ""}],
    })
    assert "<script>" not in html_out
    assert "&lt;script&gt;" in html_out
    assert "<img src=x>" not in html_out


def test_detail_html_speaker_link_only_with_word():
    html_out = qt.build_detail_html({"ipa": "ˈfɔːlˌbæk"}, "fallback")
    assert 'href="say:fallback"' in html_out
    assert "音标" in html_out

    plain = qt.build_detail_html({"ipa": "ˈfɔːlˌbæk"})
    assert "say:" not in plain

    spaced = qt.build_detail_html({"ipa": "teɪk ɒf"}, "take off")
    assert 'href="say:take%20off"' in spaced


def test_detail_link_dispatches_say_word(monkeypatch):
    try:
        from PyQt6.QtCore import QUrl
    except ImportError:
        from PyQt5.QtCore import QUrl

    spoken = []
    monkeypatch.setattr(win_platform, "speak_word", lambda text: spoken.append(text) or True)
    qt.MainWindow.on_detail_link(None, QUrl("say:take%20off"))
    assert spoken == ["take off"]


def test_speak_word_rejects_empty_text():
    assert qt.speak_word("") is False
    assert qt.speak_word("   ") is False


# ---------------------------------------------------------------- 主题

def test_resolve_dark_modes(monkeypatch):
    assert qt.resolve_dark({"appearance": "dark"}) is True
    assert qt.resolve_dark({"appearance": "light"}) is False
    monkeypatch.setattr(theme, "detect_system_dark", lambda: True)
    assert qt.resolve_dark({"appearance": "system"}) is True
    assert qt.resolve_dark({}) is True


def test_theme_colors_and_qss():
    light = qt.theme_colors(False)
    dark = qt.theme_colors(True)
    assert light["text"] != dark["text"]
    assert "#1E2126" in qt.main_qss(dark)
    assert "#FCFCFD" in qt.main_qss(light)
    assert "#1E2126" not in qt.main_qss(light)


def test_toast_color_maps_dark_variants():
    assert qt.toast_color(True, "#C0392B") == "#F08A85"
    assert qt.toast_color(True, "#1E8E3E") == "#6FCF97"
    assert qt.toast_color(False, "#C0392B") == "#C0392B"
    assert qt.toast_color(True, "#ABCDEF") == "#ABCDEF"


def test_detail_html_dark_uses_theme_text():
    dark_html = qt.build_detail_html({"ipa": "x", "senses": ["义项"]}, dark=True)
    light_html = qt.build_detail_html({"ipa": "x", "senses": ["义项"]})
    assert qt.THEMES["dark"]["text"] in dark_html
    assert qt.THEMES["light"]["text"] in light_html


# ---------------------------------------------------------------- CLI

def test_cli_version_and_help(capsys):
    assert qt.cli_main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == qt.APP_VERSION
    assert qt.cli_main(["-h"]) == 0
    assert "QuickTranslate" in capsys.readouterr().out


def test_cli_rejects_empty_and_symbols(capsys):
    assert qt.cli_main([]) == 2
    assert "QuickTranslate" in capsys.readouterr().err
    assert qt.cli_main(["12345"]) == 0
    assert "没有可翻译" in capsys.readouterr().err


def test_cli_without_key_returns_2(data_dir, capsys):
    for name in ("QT_API_KEY", "QT_BASE_URL", "QT_MODEL", "QT_PROVIDER"):
        os.environ.pop(name, None)
    assert qt.cli_main(["stiffness"]) == 2
    assert "未配置可用的模型接口" in capsys.readouterr().err


def test_ensure_console_noop_in_source_mode():
    before_out, before_err = sys.stdout, sys.stderr
    qt._ensure_console()
    assert sys.stdout is before_out
    assert sys.stderr is before_err


# ---------------------------------------------------------------- F7 领域前缀

@pytest.mark.parametrize("raw, domain, body, hit", [
    ("/dev 兜底", "dev", "兜底", True),
    ("/ac 刚度", "academic", "刚度", True),
    ("/DEV  fallback", "dev", "fallback", True),
    ("/dev\t刚度", "dev", "刚度", True),
    ("/dev", "general", "/dev", False),
    ("/devx foo", "general", "/devx foo", False),
    ("/etc/hosts", "general", "/etc/hosts", False),
    ("刚度", "general", "刚度", False),
    ("", "general", "", False),
])
def test_parse_domain_prefix(raw, domain, body, hit):
    got_domain, got_body, got_hit = qt.parse_domain_prefix(raw)
    assert (got_domain, got_body, got_hit) == (domain, body, hit)


def test_domain_prefix_only_leaves_empty_body():
    domain, body, hit = qt.parse_domain_prefix("/ac   ")
    assert domain == "academic" and body == "" and hit is True


# ---------------------------------------------------------------- F8 选中即译

def test_parse_hotkey_alt_w():
    assert qt.parse_hotkey("Alt+W") == (qt.MOD_ALT, ord("W"))


def test_clipboard_snapshot_restore_roundtrip(qapp):
    from qt import QApplication

    cb = QApplication.clipboard()
    cb.setText("before")
    snap = qt.snapshot_clipboard()
    cb.setText("after")
    qt.restore_clipboard(snap)
    assert cb.text() == "before"


def test_capture_selection_detects_clipboard_change(qapp, monkeypatch):
    from qt import QApplication

    cb = QApplication.clipboard()
    cb.setText("old")
    monkeypatch.setattr(win_platform, "send_copy_shortcut", lambda: cb.setText("selected"))
    text, snap = qt.capture_selection(timeout=0.1)
    assert text == "selected"
    qt.restore_clipboard(snap)
    assert cb.text() == "old"


def test_capture_selection_no_change_returns_empty(qapp, monkeypatch):
    from qt import QApplication

    QApplication.clipboard().setText("same")
    monkeypatch.setattr(win_platform, "send_copy_shortcut", lambda: None)
    text, snap = qt.capture_selection(timeout=0.05)
    assert text == ""
    assert snap
