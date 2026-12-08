# v2.0.0 交付审查清单

> 提交都留在本地，未推送远端。审查通过后再 `git push` 并打 `v2.0.0` 标签，Release 工作流才会出包。

## 一、功能与提交对照（以 `git log` 为准）

| 提交 | 功能卡 | 内容 |
| --- | --- | --- |
| `be80f7e` | F1 | 双向自动识别：中→英、英→中，按输入语言分支提示词 |
| `d5df402` | F2 | 主翻译本地缓存：`模型\|领域\|原文` 为 key，7 天/500 条修剪 |
| `e025bcb` | F3 | API Key DPAPI 加密，换机解不开时降级为未配置 |
| `a0ccdd2` | F4 | 依赖瘦身：去掉 openai/pywin32，exe 40MB → 24MB |
| `758e054` | F5 | pytest 测试基线，断网可跑 |
| `bd9637b` | F6 | 设置窗折叠「高级设置」：热键/超时/候选数/备用服务商 |
| `473e47c` | F7 | 输入框 `/dev` `/ac` 领域前缀 |
| `0bd111c` | F8 | `Alt+W` 选中即译（保存剪贴板 → Ctrl+C → 翻译 → 还原） |
| `459d1d2` | F9 | 详情音标旁「朗读」按钮（SAPI，异步不叠音） |
| `333e78b` | F10 | 跟随 Windows 深色，三套主题覆盖全部窗口 |
| `b6717dc` + `cadb5f7` | F11 | GitHub Actions：测试、PyQt6 打包、SHA256、Release |
| `09007e4` | F12 | README 演示 GIF（真实窗口四帧） |
| `edeb9df` | F13 | winget / Scoop 清单生成与发布说明 |
| `1cd655f` | F14 | 英文 README、1280×640 社交预览图、topics 清单 |
| `bf20596` | F15 | 迁移 PyQt6，保留 PyQt5 回退；弹窗滚动不裁切 |
| `eb3c8c1` | F16 | `models` 模型列表、本地 Ollama 免 Key、版本 2.0.0 |

## 二、验收命令

```bat
:: 双环境测试（PyQt5 / PyQt6），应各 99 passed
set QT_QPA_PLATFORM=offscreen
.venv\Scripts\python.exe -m pytest tests -q
.venv6\Scripts\python.exe -m pytest tests -q

:: 版本号
.venv6\Scripts\python.exe qt.py --version   :: 2.0.0

:: PyQt6 打包冒烟
.venv6\Scripts\pyinstaller.exe --noconfirm --clean QuickTranslate.spec
dist\QuickTranslate.exe --version            :: 2.0.0

:: winget 清单结构
winget validate --manifest packaging\winget
```

## 三、需要你手动确认的外部项

1. **GUI 观感**：深色/浅色、设置窗展开高级区、历史下拉、详情窗 —— 自动化覆盖了结构与主题色，像素级观感只能人眼确认。
2. **打包版托盘**：运行 `dist\QuickTranslate.exe`，确认托盘菜单、开机自启、单实例。
3. **真实热键**：`Alt+Q` / `Alt+W` 在浏览器、VS Code、Word 里各试一次（`Alt+W` 会先模拟 Ctrl+C）。
4. **Ollama**：本机装好 Ollama 后，设置里加预设或填 `http://127.0.0.1:11434/v1`，Key 留空，确认能出候选。
5. **发布链路**：`git tag v2.0.0 && git push --tags` 后看 Actions 是否出 exe + `SHA256SUMS.txt` + Release Notes。
6. **winget 提交**：清单里的 `InstallerUrl`/`InstallerSha256` 要等真实 Release 资产出来再填；`winget validate` 已通过。
7. **GitHub 社交预览图**：仓库 Settings → Social preview 上传 `assets/social-preview.png`。
8. **Topics**：见 `packaging/GITHUB_METADATA.md` 的建议标签。

## 四、已知风险与回滚

- **PyQt6 是主线，PyQt5 仅兼容回退**：`.venv` 仍能跑测试，打包产物以 `.venv6` 为准。
- **`Alt+W` 取词**：依赖模拟 `Ctrl+C`，终端、部分游戏不响应；失败时退回空输入框，不弹错。
- **模型菜单切换会改顶层 `provider`/`base_url`/`params`**：这是「切换即生效」的设计；切回内置模型会恢复预设参数。
- **本地端点免 Key**：仅限 `127.0.0.1` / `localhost` / `::1`，局域网其他机器仍需 Key。
- 回滚：`git reset --hard <上一个提交>`；Release 资产可删除重发。

## 五、未纳入本次

- 自动更新、Microsoft Store 上架不在计划内。
- 界面多语言（除中英 README）不在本次范围。


## 六、交付后修复（2026-12-08）

- **现象**：双击 `start.vbs` 后按 `Alt+Q` 无效，进程随后消失。
- **根因**：`MainWindow` 重写了 `nativeEvent()` 并在末尾调用 `super().nativeEvent(...)`；PyQt6 6.11/6.12 在真实 Windows 平台首次 `show()` 时于 `QtCore.pyd` 触发访问违例（事件日志 `0xC0000005` / `0xC000041D`），进程直接崩溃。offscreen 测试不复现，所以此前未暴露。
- **修复**：删除该重写；系统主题监听移到已有的 `HotkeyFilter`（`WM_SETTINGCHANGE` → 延后 `apply_theme`），热键回调也改为 `QTimer.singleShot(0, ...)` 延后执行。
- **附带**：配置热键被旧实例短暂占用时会先回退，3 秒后自动重试抢回；`app.log` 现在记录实际注册的热键。
- **回归**：新增 3 个用例（禁止重写 `nativeEvent`、过滤器延后回调、回退后重试），双环境 102 passed；真实 `start.vbs` + `Alt+Q` 已验证窗口弹出并置前，`Alt+W` 不再崩溃。
