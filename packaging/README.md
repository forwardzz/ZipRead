# 发布清单（winget / Scoop）

Release 流水线在打包后自动运行 `make_manifests.py`，把 `quick-translate-manifests.zip`
作为 Release 资产上传；本地也可在发布后单独生成，用于提 PR。

## 生成

```bat
python packaging/make_manifests.py --version 1.3.0 --sha256sums SHA256SUMS.txt
```

三种哈希来源任选其一：

- `--sha256sums SHA256SUMS.txt`：发布资产里的校验文件（推荐）
- `--sha256 <64 位十六进制>`：已有哈希
- `--exe dist\\QuickTranslate.exe`：本地现场计算，自测用

输出：

```
packaging/out/winget/forwardzz.QuickTranslate.yaml
packaging/out/winget/forwardzz.QuickTranslate.installer.yaml
packaging/out/winget/forwardzz.QuickTranslate.locale.en-US.yaml
packaging/out/scoop/quick-translate.json
```

`packaging/out/` 已加入 `.gitignore`，不随仓库提交；清单内容由版本号 + 哈希决定，可随时重建。

## 本机实测（2026-12-08）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| winget 结构校验 | `winget validate --manifest packaging/out/winget` | 清单验证成功，无警告 |
| winget 渲染 | `winget show --manifest packaging/out/winget` | 正确显示 1.3.0 / forwardzz / portable / URL / SHA256 |
| winget 安装 | `winget install --manifest ...` | 被本机策略拦截：`LocalManifestFiles` 未启用，需管理员执行 `winget settings --enable LocalManifestFiles`；未改动系统设置 |
| Scoop 安装 | 本地 HTTP 提供 exe，`scoop install <manifest>` | 成功：下载 24.9 MB、hash 校验通过、创建开始菜单快捷方式 |
| Scoop 卸载 | `scoop uninstall quicktranslate` | 干净：`scoop/apps/quicktranslate` 与快捷方式均被移除；清单无 `bin`，本就不生成 shim |

结论：清单本身结构正确、Scoop 端到端可用；winget 的真实 `install` 需等包进入 `microsoft/winget-pkgs` 后才能验证，属外部依赖，不是清单缺陷。

## winget PR

1. Fork [microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs)。
2. 新建目录 `manifests/f/forwardzz/QuickTranslate/<version>/`，放入生成的 3 个 YAML。
3. 本地 `winget validate --manifest <目录>` 必须通过。
4. 提交 PR，标题：`[New package] forwardzz.QuickTranslate version <version>`。
5. 首次提交需满足：包可公开下载、URL 稳定、哈希与 `SHA256SUMS.txt` 一致、License 明确（MIT）。

## Scoop PR

1. Fork [ScoopInstaller/Extras](https://github.com/ScoopInstaller/Extras)（或自建 bucket）。
2. 把 `quick-translate.json` 放到 `bucket/quicktranslate.json`。
3. `scoop install .\bucket\quicktranslate.json` 本地验一遍（或按上面的本地 HTTP 法）。
4. `checkver` / `autoupdate` 已内置，后续发版由 Scoop 自动跟进；PR 标题：`quicktranslate: Add version <version>`。

## 注意

- 清单里的 URL 固定为 `https://github.com/forwardzz/quick-translate/releases/download/v<version>/QuickTranslate-<version>-win64.exe`，与 `.github/workflows/release.yml` 的命名一致；改资产名必须同步改 `make_manifests.py`。
- winget 的 `InstallerSha256` 用大写（校验器接受大小写，但与官方习惯一致）；Scoop 用小写。
- 版本号只接受 `X.Y.Z`（可带 `v` 前缀），预发布版本不支持——预发布阶段用 `--version` 生成清单会被拒绝，这是刻意的。
