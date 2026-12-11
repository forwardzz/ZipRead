import pytest

pytest.importorskip("qt")

from peekread import config_store, win_platform


def test_migrate_legacy_data_copies_files_and_models(tmp_path, monkeypatch):
    legacy = tmp_path / "QuickTranslate"
    new = tmp_path / "PeekRead"
    legacy.mkdir()
    (legacy / "config.json").write_text('{"hotkey": "alt+q"}', encoding="utf-8")
    (legacy / "history.jsonl").write_text('{"q": "x"}\n', encoding="utf-8")
    models = legacy / "ocr_models"
    models.mkdir()
    (models / "model.onnx").write_bytes(b"model")
    monkeypatch.setattr(config_store, "LEGACY_DATA_DIR", legacy)
    monkeypatch.setattr(config_store, "DATA_DIR", new)
    monkeypatch.setattr(config_store, "_data_override", None)

    assert config_store.migrate_legacy_data() is True
    assert (new / "config.json").read_text(encoding="utf-8") == '{"hotkey": "alt+q"}'
    assert (new / "history.jsonl").read_text(encoding="utf-8") == '{"q": "x"}\n'
    assert (new / "ocr_models" / "model.onnx").read_bytes() == b"model"
    assert config_store.migrate_legacy_data() is False


def test_migrate_legacy_startup_moves_vbs(tmp_path, monkeypatch):
    old = tmp_path / "QuickTranslate.vbs"
    new = tmp_path / "PeekRead.vbs"
    old.write_text("old", encoding="utf-8")
    monkeypatch.setattr(win_platform, "LEGACY_STARTUP_FILE", old)
    monkeypatch.setattr(win_platform, "STARTUP_FILE", new)

    assert win_platform.migrate_legacy_startup() is True
    assert new.read_text(encoding="utf-8") == "old"
    assert not old.exists()
