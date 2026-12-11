import pytest

pytest.importorskip("qt")

from zipread import config_store, win_platform


def test_migrate_legacy_data_prefers_peekread(tmp_path, monkeypatch):
    peek = tmp_path / "PeekRead"
    old = tmp_path / "QuickTranslate"
    new = tmp_path / "ZipRead"
    peek.mkdir()
    old.mkdir()
    (peek / "config.json").write_text('{"hotkey": "alt+z"}', encoding="utf-8")
    (old / "config.json").write_text('{"hotkey": "alt+q"}', encoding="utf-8")
    models = peek / "ocr_models"
    models.mkdir()
    (models / "model.onnx").write_bytes(b"model")
    monkeypatch.setattr(config_store, "LEGACY_DATA_DIRS", (peek, old))
    monkeypatch.setattr(config_store, "DATA_DIR", new)
    monkeypatch.setattr(config_store, "_data_override", None)

    assert config_store.migrate_legacy_data() is True
    assert (new / "config.json").read_text(encoding="utf-8") == '{"hotkey": "alt+z"}'
    assert (new / "ocr_models" / "model.onnx").read_bytes() == b"model"
    assert config_store.migrate_legacy_data() is False


def test_migrate_legacy_data_falls_back_to_quicktranslate(tmp_path, monkeypatch):
    old = tmp_path / "QuickTranslate"
    new = tmp_path / "ZipRead"
    old.mkdir()
    (old / "config.json").write_text('{"hotkey": "alt+q"}', encoding="utf-8")
    monkeypatch.setattr(
        config_store, "LEGACY_DATA_DIRS", (tmp_path / "PeekRead", old)
    )
    monkeypatch.setattr(config_store, "DATA_DIR", new)
    monkeypatch.setattr(config_store, "_data_override", None)

    assert config_store.migrate_legacy_data() is True
    assert (new / "config.json").read_text(encoding="utf-8") == '{"hotkey": "alt+q"}'


def test_migrate_legacy_startup_prefers_peekread(tmp_path, monkeypatch):
    peek = tmp_path / "PeekRead.vbs"
    old = tmp_path / "QuickTranslate.vbs"
    new = tmp_path / "ZipRead.vbs"
    peek.write_text("peek", encoding="utf-8")
    old.write_text("old", encoding="utf-8")
    monkeypatch.setattr(win_platform, "LEGACY_STARTUP_FILES", (peek, old))
    monkeypatch.setattr(win_platform, "STARTUP_FILE", new)

    assert win_platform.migrate_legacy_startup() is True
    assert new.read_text(encoding="utf-8") == "peek"
    assert not peek.exists()
    assert not old.exists()


def test_migrate_legacy_startup_falls_back_to_quicktranslate(tmp_path, monkeypatch):
    old = tmp_path / "QuickTranslate.vbs"
    new = tmp_path / "ZipRead.vbs"
    old.write_text("old", encoding="utf-8")
    monkeypatch.setattr(
        win_platform,
        "LEGACY_STARTUP_FILES",
        (tmp_path / "PeekRead.vbs", old),
    )
    monkeypatch.setattr(win_platform, "STARTUP_FILE", new)

    assert win_platform.migrate_legacy_startup() is True
    assert new.read_text(encoding="utf-8") == "old"
    assert not old.exists()
