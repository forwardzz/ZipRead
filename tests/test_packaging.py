# -*- coding: utf-8 -*-
"""发布清单生成器测试：版本/哈希/URL/结构，避免手工改清单引入信任事故。"""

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
