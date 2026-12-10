# -*- coding: utf-8 -*-
"""发布清单生成器测试：版本/哈希/URL/结构，避免手工改清单引入信任事故。"""

import ast
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "make_manifests", ROOT / "packaging" / "make_manifests.py"
)
pm = importlib.util.module_from_spec(SPEC)
sys.modules.setdefault("make_manifests", pm)
SPEC.loader.exec_module(pm)

SHA = "a" * 64


def test_normalize_version_accepts_v_prefix():
    assert pm.normalize_version("v1.3.0") == "1.3.0"
    assert pm.normalize_version(" 2.0.1 ") == "2.0.1"


@pytest.mark.parametrize("bad", ["1.3", "v1.3.0-beta", "latest", ""])
def test_normalize_version_rejects_others(bad):
    with pytest.raises(ValueError):
        pm.normalize_version(bad)


def test_read_hash_from_sums_picks_exact_asset(tmp_path):
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_text(
        "%s  QuickTranslate-1.2.0-win64.exe\n%s  QuickTranslate-1.3.0-win64.exe\n"
        % ("b" * 64, SHA),
        encoding="utf-8",
    )
    assert pm.read_hash_from_sums(sums, "1.3.0") == SHA


def test_read_hash_from_sums_fails_loudly(tmp_path):
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_text("%s  other.exe\n" % SHA, encoding="utf-8")
    with pytest.raises(ValueError):
        pm.read_hash_from_sums(sums, "1.3.0")


def test_generated_manifests_are_consistent(tmp_path):
    winget_dir, scoop_file = pm.write_manifests("v1.3.0", SHA, tmp_path)

    by_type = {}
    for path in winget_dir.glob("*.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data["PackageIdentifier"] == "forwardzz.QuickTranslate"
        assert data["PackageVersion"] == "1.3.0"
        by_type[data["ManifestType"]] = data
    assert set(by_type) == {"version", "installer", "defaultLocale"}

    installer = by_type["installer"]["Installers"][0]
    assert installer["Architecture"] == "x64"
    assert installer["InstallerSha256"] == SHA.upper()
    assert installer["InstallerUrl"].endswith(
        "/v1.3.0/QuickTranslate-1.3.0-win64.exe"
    )
    assert installer["InstallerType"] == "portable"
    assert installer["Commands"] == ["QuickTranslate"]

    locale = by_type["defaultLocale"]
    assert locale["PackageLocale"] == "en-US"
    assert locale["License"] == "MIT"
    assert locale["ShortDescription"]

    scoop = json.loads(scoop_file.read_text(encoding="utf-8"))
    assert scoop["version"] == "1.3.0"
    assert scoop["hash"] == SHA
    assert scoop["url"].endswith("#/QuickTranslate.exe")
    assert scoop["shortcuts"] == [["QuickTranslate.exe", "QuickTranslate"]]
    assert scoop["checkver"] == {"github": pm.REPO}
    assert "$version" in scoop["autoupdate"]["url"]


def test_write_manifests_rejects_bad_hash(tmp_path):
    with pytest.raises(ValueError):
        pm.write_manifests("1.3.0", "not-a-hash", tmp_path)


# ---------------------------------------------------------------------------
# 截图翻译：winrt OCR 的打包配置（静态断言，不真打包）
# ---------------------------------------------------------------------------

SPEC_PATH = ROOT / "QuickTranslate.spec"
PROBE_PATH = ROOT / "tools" / "pack_ocr_probe.py"

WINRT_MODULES = (
    "winrt.system",
    "winrt.windows.media.ocr",
    "winrt.windows.graphics.imaging",
    "winrt.windows.storage",
    "winrt.windows.storage.streams",
    "winrt.windows.foundation",
    "winrt.windows.foundation.collections",
    "winrt.windows.globalization",
)


def _spec_tree():
    return ast.parse(SPEC_PATH.read_text(encoding="utf-8"))


def _assigned_list(tree, name):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            return ast.literal_eval(node.value)
    return None


def test_spec_declares_winrt_hiddenimports():
    hidden = _assigned_list(_spec_tree(), "WINRT_HIDDENIMPORTS")
    assert hidden, "QuickTranslate.spec 必须显式声明 WINRT_HIDDENIMPORTS"
    for module in WINRT_MODULES:
        assert module in hidden, "缺少 winrt hiddenimport：%s" % module


def _flatten_names(node):
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _flatten_names(node.left) + _flatten_names(node.right)
    return []


def test_spec_wires_hiddenimports_into_analysis():
    tree = _spec_tree()
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "Analysis"
    ]
    assert calls, "spec 里找不到 Analysis(...)"
    keyword = {kw.arg: kw.value for kw in calls[0].keywords}
    names = _flatten_names(keyword.get("hiddenimports"))
    assert "WINRT_HIDDENIMPORTS" in names
    assert "RAPIDOCR_HIDDENIMPORTS" in names


def test_spec_declares_rapidocr_hiddenimports():
    tree = _spec_tree()
    node = next(
        (
            n
            for n in tree.body
            if isinstance(n, ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id == "RAPIDOCR_HIDDENIMPORTS"
                for t in n.targets
            )
        ),
        None,
    )
    assert node is not None, "QuickTranslate.spec 必须声明 RAPIDOCR_HIDDENIMPORTS"
    constants = {
        n.value
        for n in ast.walk(node.value)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }
    for module in ("rapidocr", "onnxruntime", "cv2", "numpy", "yaml"):
        assert module in constants, "缺少 rapidocr hiddenimport：%s" % module
    called = {
        n.func.id
        for n in ast.walk(node.value)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    assert "collect_submodules" in called, "应用 collect_submodules('rapidocr') 收集子模块"


def test_spec_bundles_ocr_models():
    tree = _spec_tree()
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "Analysis"
    ]
    assert calls, "spec 里找不到 Analysis(...)"
    keyword = {kw.arg: kw.value for kw in calls[0].keywords}
    datas = keyword.get("datas")
    assert datas is not None, "spec 里找不到 Analysis(datas=...)"
    text = ast.dump(datas)
    assert "assets/ocr_models" in text and "'ocr_models'" in text
    assert "RAPIDOCR_DATAS" in text


def test_spec_does_not_exclude_winrt():
    excludes = _assigned_list(_spec_tree(), "excludes") or []
    assert not [item for item in excludes if str(item).lower().startswith("winrt")]


def _load_probe():
    spec = importlib.util.spec_from_file_location("pack_ocr_probe", PROBE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pack_ocr_probe_imports_without_winrt_or_qt():
    module = _load_probe()
    assert callable(module.main)

    tree = ast.parse(PROBE_PATH.read_text(encoding="utf-8"))
    top_level = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_level.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top_level.add(node.module.split(".")[0])
    leaked = top_level & {"winrt", "ocr_winrt", "PyQt5", "PyQt6"}
    assert not leaked, "探针顶层不得导入重依赖：%s" % sorted(leaked)


def test_pack_ocr_probe_requires_image_argument():
    module = _load_probe()
    with pytest.raises(SystemExit):
        module.main([])
