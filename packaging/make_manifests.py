# -*- coding: utf-8 -*-
"""生成 winget / Scoop 清单：发布后一条命令得到可直接提 PR 的文件。

用法（在仓库根目录，发布资产已生成后）：

    python packaging/make_manifests.py --version 1.3.0 --sha256sums SHA256SUMS.txt
    python packaging/make_manifests.py --version 1.3.0 --sha256 <64 位十六进制>

输出：

    packaging/out/winget/forwardzz.QuickTranslate.yaml
    packaging/out/winget/forwardzz.QuickTranslate.installer.yaml
    packaging/out/winget/forwardzz.QuickTranslate.locale.en-US.yaml
    packaging/out/scoop/quick-translate.json

为什么要生成而不是手写：版本号与 SHA256 是手工复制最容易错的两处，且一错就是
“安装成功但文件被篡改”级别的信任事故。这里从 SHA256SUMS.txt 直接取值，
URL 由版本号拼出，生成后可用 `winget validate` 与 JSON 解析双重校验。
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - 提示比 ImportError 更有用
    sys.exit("缺少 PyYAML：pip install -r requirements-dev.txt")

REPO = "https://github.com/forwardzz/quick-translate"
PACKAGE_ID = "forwardzz.QuickTranslate"
ASSET = "QuickTranslate-{version}-win64.exe"
SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")


def normalize_version(raw):
    version = str(raw).strip()
    if version.lower().startswith("v"):
        version = version[1:]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("版本号需形如 1.3.0（可带 v 前缀）：%r" % raw)
    return version


def asset_url(version):
    return "%s/releases/download/v%s/%s" % (REPO, version, ASSET.format(version=version))


def read_hash_from_sums(path, version):
    """从 SHA256SUMS.txt 里取目标 exe 的哈希；找不到就报错，不猜。"""
    target = ASSET.format(version=version)
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].lstrip("*") == target:
            digest = parts[0].lower()
            if not SHA256_RE.match(digest):
                raise ValueError("SHA256SUMS 中的哈希格式不对：%r" % digest)
            return digest
    raise ValueError("SHA256SUMS 里没有 %s" % target)


def _dump_yaml(data, path):
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000),
        encoding="utf-8",
        newline="\n",
    )


def build_winget(version, sha256):
    version_manifest = {
        "PackageIdentifier": PACKAGE_ID,
        "PackageVersion": version,
        "DefaultLocale": "en-US",
        "ManifestType": "version",
        "ManifestVersion": "1.6.0",
    }
    installer_manifest = {
        "PackageIdentifier": PACKAGE_ID,
        "PackageVersion": version,
        "Installers": [
            {
                "Architecture": "x64",
                "InstallerUrl": asset_url(version),
                "InstallerSha256": sha256.upper(),
                "InstallerType": "portable",
                "Commands": ["QuickTranslate"],
            }
        ],
        "ManifestType": "installer",
        "ManifestVersion": "1.6.0",
    }
    locale_manifest = {
        "PackageIdentifier": PACKAGE_ID,
        "PackageVersion": version,
        "PackageLocale": "en-US",
        "Publisher": "forwardzz",
        "PublisherUrl": REPO,
        "PublisherSupportUrl": REPO + "/issues",
        "PackageName": "QuickTranslate",
        "PackageUrl": REPO,
        "License": "MIT",
        "LicenseUrl": REPO + "/blob/main/LICENSE",
        "ShortDescription": "Global-hotkey Chinese/English lookup popup: Alt+Q, three candidates, number keys copy.",
        "Description": (
            "QuickTranslate is a tray-resident lookup window for Windows. Press Alt+Q to "
            "open it beside the cursor, type a Chinese or English word, and get up to five "
            "candidates with phonetics, senses, collocations and examples. Press 1/2/3 to "
            "copy a candidate and hide the window. It talks directly to the OpenAI-compatible "
            "endpoint you configure; queries are never sent anywhere else."
        ),
        "Moniker": "quicktranslate",
        "Tags": ["translator", "dictionary", "chinese", "english", "productivity"],
        "ManifestType": "defaultLocale",
        "ManifestVersion": "1.6.0",
    }
    return {
        "forwardzz.QuickTranslate.yaml": version_manifest,
        "forwardzz.QuickTranslate.installer.yaml": installer_manifest,
        "forwardzz.QuickTranslate.locale.en-US.yaml": locale_manifest,
    }


def build_scoop(version, sha256):
    url = asset_url(version) + "#/QuickTranslate.exe"
    return {
        "version": version,
        "description": (
            "Windows 全局热键中英速查翻译：Alt+Q 出候选，数字键复制，详情带音标与例句"
        ),
        "homepage": REPO,
        "license": "MIT",
        "url": url,
        "hash": sha256,
        "shortcuts": [["QuickTranslate.exe", "QuickTranslate"]],
        "checkver": {"github": REPO},
        "autoupdate": {
            "url": "%s/releases/download/v$version/QuickTranslate-$version-win64.exe#/QuickTranslate.exe" % REPO,
            "hash": {
                "url": "%s/releases/download/v$version/SHA256SUMS.txt" % REPO,
                "regex": r"(?m)^([a-f0-9]{64})\s+QuickTranslate-.*-win64\.exe$",
            },
        },
    }


def write_manifests(version, sha256, out):
    version = normalize_version(version)
    sha256 = sha256.lower()
    if not SHA256_RE.match(sha256):
        raise ValueError("SHA256 需为 64 位十六进制：%r" % sha256)

    out = Path(out)
    winget_dir = out / "winget"
    scoop_dir = out / "scoop"
    winget_dir.mkdir(parents=True, exist_ok=True)
    scoop_dir.mkdir(parents=True, exist_ok=True)

    for name, data in build_winget(version, sha256).items():
        _dump_yaml(data, winget_dir / name)
    (scoop_dir / "quick-translate.json").write_text(
        json.dumps(build_scoop(version, sha256), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return winget_dir, scoop_dir / "quick-translate.json"


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成 winget / Scoop 清单")
    parser.add_argument("--version", required=True, help="发布版本，如 1.3.0 或 v1.3.0")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--sha256sums", help="发布资产中的 SHA256SUMS.txt")
    group.add_argument("--sha256", help="直接给 64 位 SHA256")
    group.add_argument("--exe", help="本地 exe，现场计算 SHA256（自测用）")
    parser.add_argument("--out", default="packaging/out", help="输出目录")
    args = parser.parse_args(argv)

    version = normalize_version(args.version)
    if args.sha256sums:
        sha256 = read_hash_from_sums(args.sha256sums, version)
    elif args.sha256:
        sha256 = args.sha256
    elif args.exe:
        sha256 = file_sha256(args.exe)
    else:
        parser.error("需要 --sha256sums / --sha256 / --exe 之一")

    winget_dir, scoop_file = write_manifests(version, sha256, args.out)
    print("winget: %s" % winget_dir)
    print("scoop : %s" % scoop_file)
    print("sha256: %s" % sha256)
    print("url   : %s" % asset_url(version))


if __name__ == "__main__":
    main()
