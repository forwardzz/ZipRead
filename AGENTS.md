# AGENTS.md

Windows 10/11 托盘常驻的中文 ↔ 英文速查翻译（PyQt6）。`Alt+Q` 光标旁弹窗，直连
OpenAI 兼容端点；无后端、无遥测，配置与历史只留在本机。

## 平台与依赖

- 仅 Windows：DPAPI 加密、全局热键、剪贴板、自启动、WinRT OCR 都依赖
  `ctypes` / `pywinrt`。不要加 `pywin32`、`openai`、`requests`——HTTP 统一用 `urllib`。
- PyQt6 是主线，PyQt5 只是兼容回退（`.venv`）。应用代码一律从 `qt_compat` 导入
  Qt 和枚举别名，不要直接 `from PyQt5/PyQt6 ...`，否则另一分支直接崩。
- `.venv` = Python 3.13 + PyQt5；`.venv6` = PyQt6（打包主线）。两者都不是源码的一部分。

## 模块边界

- `qt.py` 只是 facade：实现全在下面各模块，再统一 re-export 成 `qt.<name>`。
  测试按 `qt.<name>` 断言；新增公开符号要同步加进 `qt.py` 的导入清单。
- 入口：`qt.py`（facade + CLI/GUI）；CLI/GUI 逻辑：`quicktranslate/app.py`。
  配置、DPAPI、历史、缓存：`quicktranslate/config_store.py`；提示词、HTTP、候选解析、
  翻译缓存：`quicktranslate/llm.py`；剪贴板/热键/自启动/TTS：`quicktranslate/win_platform.py`；
  主题/QSS：`quicktranslate/theme.py`；主窗/设置/控件/线程：
  `quicktranslate/ui/main_window.py`、`quicktranslate/ui/dialogs.py`、
  `quicktranslate/ui/widgets.py`、`quicktranslate/workers.py`、`quicktranslate/ui/ui_utils.py`。
- 截图翻译链：`quicktranslate/shot/screenshot_capture.py`（GDI 截屏 + 框选）→
  `quicktranslate/ocr/ocr_winrt.py`（本地 OCR）→ `quicktranslate/shot/shot_pipeline.py`
  （QThread 流水线）→ `quicktranslate/ui/shot_window.py`（结果卡片）。截图和 OCR
  全程在内存，不落盘；只有识别出的文本会发给所配端点。
- 网络请求和 OCR 必须放在 `quicktranslate/workers.py` / `quicktranslate/shot/shot_pipeline.py`
  的 QThread 里，UI 线程不阻塞。
- 颜色、QSS、深色判断集中在 `quicktranslate/theme.py`；新控件不要写死颜色值。

## 常用命令

从仓库根目录执行（`conftest.py` 靠根目录注入 `sys.path`）：

```bat
pythonw qt.py                     :: GUI（无控制台）
python qt.py 刚度                 :: CLI；另有 --copy / --force / --version
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe -m pytest tests/test_core.py::test_name -q
python tests/selftest.py          :: 额外离线自检（不联网、不碰真实配置）
.venv6\Scripts\pyinstaller.exe --noconfirm --clean QuickTranslate.spec
```

GUI 测试走 offscreen：`conftest.py` 已设置 `QT_QPA_PLATFORM=offscreen`；在 pytest
之外临时建 `QApplication` 时要自己设。

## 测试约定

- 测试必须离线：不联网、不注册真实全局热键、不写真实 `%APPDATA%`、不调用真实 OCR。
  沿用 `tests/conftest.py` 的 `data_dir` / `fake_chat` / `qapp` fixture。
- `QT_DATA_DIR` 在 `config_store` 导入时读取一次；任何重定向都必须在 `import qt` 之前设置。
- `data_dir` fixture 同时 monkeypatch `config_store.X` 和 `qt.X`（facade 是独立绑定）。
  新增路径常量时两处都要 patch，只改 `config_store` 会导致测试写真实目录。
- GUI 测试文件用 `pytest.importorskip("qt")` 开头，避免无 Qt 环境拖垮整轮收集。
- 现状：`tests/test_shot_capture.py` 直接 `import PyQt5`，所以 `.venv6`（PyQt6）
  跑全量会在收集期失败。全量以 `.venv` 为准；改动该文件时顺手换成 `qt_compat`
  （CI 只装 PyQt6，提交前必须能过）。
- 当前没有 lint / formatter 配置；CI 只做 `python -m compileall -q qt.py quicktranslate` + pytest，
  不要擅自引入新的格式化工具。

## 配置与数据

- 运行时数据在 `%APPDATA%\QuickTranslate\`：`config.json`、`history.jsonl`、
  `detail_cache.json`、`translate_cache.json`、`shot_cache.json`、`app.log`。
- API Key 用 DPAPI 加密保存；换机后解不开时降级为 `cfg["_key_error"]` 并让用户重填，
  不要改成抛异常。
- 环境变量覆盖（优先级最高）：`QT_API_KEY`、`QT_PROVIDER`、`QT_BASE_URL`、`QT_MODEL`、
  `QT_TIMEOUT`、`QT_HOTKEY`、`QT_EXTRA_HEADERS`（JSON）、`QT_DATA_DIR`。
- 缓存口径：翻译 7 天 / 500 条（`CACHE_TTL`），详情与截图翻译 24 小时，历史 500 条、
  超过 256 KB 按 query 压缩。
- 版本号单一来源是 `config_store.APP_VERSION`；改用户可见行为时同步
  `README.md` 和 `README_EN.md` 两份文档。

## 发布

- CI（`.github/workflows/ci.yml`）：windows-latest + Python 3.11/3.12，装
  `requirements-dev.txt`（含 PyQt6），跑 compileall + pytest。
- 推 `v*` 标签触发 `release.yml`：跑测试 → PyInstaller 打包 → 改名
  `QuickTranslate-<ver>-win64.exe` → `SHA256SUMS.txt` → winget/Scoop 清单 →
  `--version` 冒烟 → 发布 GitHub Release。发版前先改 `APP_VERSION` 并让测试全绿。
- 不要用 Anaconda/conda 环境打包：其 PyQt 的 `Qt6Core_conda.dll` 被改名，
  PyInstaller 检测不到，产物会在 `import QtCore` 时报 DLL 加载失败。

## 其他坑

- `start.vbs` 优先用硬编码的 `C:\ProgramData\anaconda3\pythonw.exe`，不走 `.venv`；
  调试用 `start_debug.bat` 或显式指定 venv 解释器。
- `docs/` 已被 `.gitignore` 忽略，里面的设计/验收文档只在本地（截图翻译的模块契约见
  `docs/截图翻译接口契约.md`）；`_agent_tmp/` 是可丢弃的草稿区，别提交。
- 单实例通过 `QLocalServer`（服务名含用户名），第二实例只唤起已有窗口。
- 文案与注释以中文为主，代码里已有中文 docstring，保持一致。
