# PeekRead

**简体中文** | [English](README_EN.md)

> 想到一个中文词、不确定英文对应哪个词时，按 `Alt+Q` 即查即走：三个候选，附音标与例句，数字键直接复制。

[![Release](https://img.shields.io/github/v/release/forwardzz/quick-translate)](https://github.com/forwardzz/quick-translate/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/forwardzz/quick-translate/total)](https://github.com/forwardzz/quick-translate/releases)
[![License](https://img.shields.io/github/license/forwardzz/quick-translate)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)](https://github.com/forwardzz/quick-translate/releases/latest)

写英文时卡在一个中文词上——「刚度」「兜底」「防抖」——切浏览器查词太打断思路，装完整词典又嫌重。PeekRead 是一个常驻托盘的查词小窗：`Alt+Q` 在鼠标旁弹出，输入中文回车，拿到最多 3 个最常用的英文对应词，按数字键直接复制并收起窗口。

底层直连 OpenAI 兼容接口（默认阿里云百炼 `qwen3.8-flash`，可切 DeepSeek 或任意自定义接口），使用你自己的 API Key。**查询文本只发送给你配置的那个接口，不经过其他服务器**；Key 与历史只存在本机。

![演示：Alt+Q 输入「节流」，按 1 把 throttling 粘贴到编辑器](assets/demo.gif)

## 下载（免安装）

到 [Releases](https://github.com/forwardzz/quick-translate/releases/latest) 下载 `QuickTranslate-2.3.0-win64.exe`，双击即用，**不需要装 Python**。配置写在 `%APPDATA%\PeekRead\config.json`，API Key 只存本地、不写进程序。

> 项目已更名为 PeekRead（GitHub 仓库仍是 forwardzz/quick-translate）：v2.3.0 安装包仍是旧文件名 `QuickTranslate-2.3.0-win64.exe`，PeekRead 3.0.0 发布后切换为 `PeekRead-3.0.0-win64.exe`。
> 首次启动会把 `%APPDATA%\QuickTranslate` 的配置、历史与缓存复制到 `%APPDATA%\PeekRead`，旧目录保留；旧版 `QuickTranslate.vbs` 自启项也会迁为 `PeekRead.vbs`。

下载后建议校验完整性：

```bat
certutil -hashfile QuickTranslate-2.3.0-win64.exe SHA256
```

与 Release 里的 `SHA256SUMS.txt` 对照，一致即可确认文件没被篡改或下载不完整。

## 功能

- 全局热键 `Alt+Q`，窗口跟随鼠标出现，置顶、无边框、失焦自动隐藏。热键可在高级设置里改。
- 窗口空白处按住即可拖动；展开详情时若窗口超出屏幕，会自动上移避免内容被裁掉。
- 选中任意文本按 `Alt+W`（可改）即译：自动复制选中内容 → 翻译 → 结果直接显示，不用再敲一遍。
- 输入前缀：`/dev 词` 只求英文对应词（优先软件/工程领域表达），`/ac 词` 只出自动补全候选（空格/分词/术语场景）。
- 输入中文 → 1–5 个英文候选（默认 3），每行一个；`Enter` 复制选中项，数字键 `1/2/3` 直接复制对应行；点击某行只选中不关闭，双击才复制并关闭。
- 详情按钮二次请求：音标、词性、中文义项、常见搭配、中英例句；音标旁可点「🔊 朗读」用系统语音读单词；结果缓存 24 小时。详情跟随当前选中的候选，切换行会自动刷新。

  <img src="assets/demo-detail.gif" width="720" alt="详情面板：点击「详情」展开，音标、🔊 朗读、词性、义项、搭配与中英例句，可滚动">

- 输入框右侧显示当前模型，点击弹出模型菜单：点模型行即切换（立即保存并决定下次启动），菜单右侧一列「设为默认」按钮把当前模型钉为默认基准。
- 模型列表可自己维护：设置 → 高级设置里按 JSON 增删，内置 Ollama 本地 / OpenAI / DeepSeek 三个预设一键添加；本地端点不填 Key 也能用。
- 可配置备用服务商：主接口超时或限流时自动切换。**默认关闭**，在设置里开启并填好第二套 Key 才会生效。
- 外观跟随系统/浅色/深色，三套主题覆盖主窗、设置、历史、详情、托盘图标；切换后立即生效。
- 高级设置：热键、超时（3–120 秒）、候选数（1–5）、备用服务商都在 GUI 里配；备用未启用时字段自动置灰。
- 搜索历史（浏览器式下拉）：空输入时显示历史，`↑/↓` 选择，`Enter` 填入并翻译；最多保留 500 条，文件超过 256 KB 时自动去重压缩。
- 托盘菜单：打开、搜索历史、设置、开机自启、退出；单实例运行。
- 命令行：`python qt.py 刚度` 直接打印；`python qt.py --copy 苹果` 翻译并写入剪贴板（供脚本调用）。

## 对话助手（`Alt+C`）与无 OCR 截图注入

按 `Alt+C`（可在高级设置改 `hotkey_chat`）呼出或隐藏独立多模态对话窗口，默认使用 OpenCode Go API 的 `deepseek-v4.1-flash`（若聊天 API Key 留空，会自动复用主/备服务商里已填的 OpenCode Key 与 `x-opencode-session`）。

- **对话框内无 OCR 截图注入**：在对话窗口激活时按 `Alt+S`（或点击输入栏「📷 截图」），会先临时隐藏对话窗、复用截图框选遮罩选区，松手后**跳过 1 秒防抖与本地 OCR**，直接把内存截图注入对话附件栏随提问发送（也支持 `Ctrl+V` 直接贴图）。
- **保留截图 OCR 翻译入口**：对话输入栏旁保留「🔍 截图翻译」按钮，可随时手动拉起 OCR 翻译卡片（不注入对话）；对话窗口未激活或隐藏时，按 `Alt+S` 仍按原逻辑执行截图 OCR 翻译。
- **隐私与持久化**：文本对话历史持久化到 `%APPDATA%\PeekRead\chat_history.jsonl`（截图仅保留在内存，绝不落盘）。

## 截图翻译（`Alt+S`）

按 `Alt+S` 冻结屏幕，拖框选住要翻译的区域，松开后锁定红框；选区稳定 1 秒后自动做 OCR 并按行批量翻译，期间点空白可重新框选；重新框选时旧卡片立即收成紧凑等待态，不再把上一轮大选区结果留在屏上。原图叠译遇到 OCR 行框大面积重叠时同一区域只画一条，模型把「以下是翻译」这类自述当译文返回时回退原文。结果卡片默认以选区原图为底图，按每条 OCR 行框把原文替换成译文，保留表格/仪表盘版式；译文比原文长时向同排下一格扩展，不会把整行挤成竖排。**正常结果的内容区与选区同尺寸**（受屏幕可用区限制），先按右侧/下方/左侧/上方找不压选区且完整可见的位置；四边都放不下时直接覆盖选区原位，不再为了塞进侧边缩小内容。等待/识别失败时收成紧凑卡片。标题与「文本 / 原图」「`⇄` 方向」「复制」「重译」「关闭」都在内容区外侧的独立工具条里；工具条不填背景，只用一圈强调色边框圈住，并跟随卡片移动，位置按下方→上方→右侧→左侧寻找。卡片内容区可拖动（原图模式整块可拖，文本模式从空白处拖）。文本视图内容超出内容区时在卡片内滚动，复制仍是完整文本。`Esc` 同时关闭卡片、工具条和选框；原图视图复制完整译文，文本视图复制表格制表符文本。翻译完成或失败后底部「正在识别文字并翻译…」提示自动清除；按 `Tab` 在译文叠图与原始截图之间切换（工具条「文本 / 原图」保留，用于切回表格）。

- 识别默认用 RapidOCR（PP-OCRv6 tiny，onnxruntime CPU 推理），**本地完成、不联网、不落盘**；只有识别出的文字会发给你配置的翻译接口。tiny 模型（约 6.9 MB）随程序内置，首次运行无需下载；高级设置可切回 Windows 自带 OCR 或「自动」。
- 需要 Windows 10/11 64 位。RapidOCR 不依赖系统 OCR 语言包；只有切到 Windows OCR（`shot_ocr_engine=winrt`）时，才需要装中文/英文 OCR 语言包（设置 → 时间和语言 → 语言和区域 → 添加语言时勾选「光学字符识别」），缺语言包会给出提示，不会崩。
- 单批默认最多 60 行 / 4000 字（`shot_max_lines` 只调行数上限 1–240，单批字数仍为 4000），超出会自动拆成多批翻译；单次选区硬上限 240 行 / 16000 字，超过才提示缩小范围。识别失败、翻译失败或选区过大都会弹出结果卡片说明原因，不再只亮托盘提示。
- 表格类选区默认用原图对照保留版式；切到文本视图会按行列重建，每格译文在上、原文小字在下，列宽按原位置对齐，复制得到制表符分隔的二维文本。
- 设置 → 高级设置可改：截图热键（`hotkey_screenshot`，默认 `Alt+S`）、识别引擎（`shot_ocr_engine`：`rapid` 默认 / `winrt` / `auto`）、OCR 语言（`shot_ocr_lang`，仅 Windows OCR 生效：`auto` / `zh-Hans-CN` / `en-US`）、小图放大（`shot_upscale_small`，默认开）。单批字数上限固定 4000 字。

## 环境

- Windows 10/11，Python 3.10+（仓库自带 `.venv` 为 3.13；系统 Python 只在建环境/打包时用）。
- 依赖：`PyQt6` + `rapidocr>=3.10` / `onnxruntime`（截图翻译默认引擎；HTTP 走标准库 `urllib`，Win32 调用走 `ctypes`，不需要 `pywin32` / `openai`）。
  - 注意是新包 `rapidocr`（`>=3.10`，导入名为 `rapidocr`），**不是**旧包 `rapidocr-onnxruntime`（导入名为 `rapidocr_onnxruntime`）。
  - 若装在已含 `opencv-python` 的 conda 环境里，为避免与 `opencv-python-headless` 冲突，建议用干净 venv，或先装 `omegaconf` 再执行 `pip install --no-deps "rapidocr>=3.10"`。
- 有可用的 OpenAI 兼容翻译接口；默认走 DashScope，需要自己的 API Key。

```bat
pip install -r requirements.txt
```

## 启动

双击 `start.vbs`（无控制台窗口），或：

```bat
pythonw qt.py
```

> **解释器选择提醒**：`start.vbs` 会依次使用 `C:\ProgramData\anaconda3\pythonw.exe` 或系统 `PATH` 中的 `pythonw.exe`（**不会自动进 `.venv`**）；`start_debug.bat` 则优先使用 `.venv\Scripts\python.exe`。请确保实际启动所用的 Python 环境已安装上述依赖；若依赖装在虚拟环境里，直接用 `.venv\Scripts\pythonw.exe qt.py` 启动（或使用免装 Python 的 Release 便携 exe）。

首次启动若没有 Key，会弹出设置窗；也可以右键托盘图标 →「设置」：

- 服务商：`dashscope` / `opencode` / `custom`
- API Key、Base URL、模型名
- 保存后立即生效，配置写在 `%APPDATA%\PeekRead\config.json`

环境变量可临时覆盖（优先级最高）：`QT_API_KEY`、`QT_PROVIDER`、`QT_BASE_URL`、`QT_MODEL`、`QT_TIMEOUT`（对话段另有 `QT_CHAT_API_KEY`、`QT_CHAT_BASE_URL`、`QT_CHAT_MODEL`）。

## 快捷键

| 按键 | 行为 |
| --- | --- |
| `Alt+Q` | 呼出 / 隐藏 |
| `Alt+W` | 选中即译（高级设置可改 `hotkey_selection`） |
| `Alt+S` | 截图翻译（对话窗激活时改为框选截图注入对话，高级设置可改 `hotkey_screenshot`） |
| `Alt+C` | 呼出 / 隐藏对话助手（高级设置可改 `hotkey_chat`） |
| `Tab` | 截图翻译：译文叠图 / 原始截图切换 |
| `Enter` | 输入未改：复制选中候选并隐藏；输入改过：重新翻译 |
| `Ctrl+Enter` | 强制重新翻译 |
| `Alt+Enter` | 复制全部候选（每行一个） |
| `Shift+Enter` | 复制但不隐藏 |
| `↑` / `↓` | 在历史或候选间移动 |
| `Esc` | 隐藏 |
| `1` / `2` / `3` | 结果列表显示时复制第 1/2/3 个候选；输入框有选区时不拦截，方便直接重打新词 |

## 配置与数据

全部在 `%APPDATA%\PeekRead\`：

- `config.json`：服务商、Key、模型、热键（`hotkey` / `hotkey_selection` / `hotkey_chat`）、外观（`appearance`: `system`/`light`/`dark`）、超时、候选数、开机自启、备用服务商（`fallback`）、对话助手（`chat`）、模型列表（`models`）、截图翻译（`hotkey_screenshot` / `shot_ocr_engine` / `shot_ocr_lang`）
- `history.jsonl`：搜索历史，一行一条，最多 500 条；文件超过 256 KB 自动按查询去重压缩
- `chat_history.jsonl`：对话助手的纯文本历史（截图仅记张数，不落盘）
- `detail_cache.json`：详情缓存，24 小时过期
- `app.log`：错误日志（仅记录异常，不记录 Key）

换电脑或重装，复制 `config.json` 即可。

要交替使用多个模型（或本地 Ollama），在 `config.json` 里写 `models`；旧版 `custom_models` 仍兼容，首次运行会自动迁移：

```json
"models": [
  {"name": "Ollama 本地", "model": "qwen2.5:7b",
   "provider": "custom", "base_url": "http://127.0.0.1:11434/v1", "params": {}},
  {"name": "OpenAI", "model": "gpt-4o-mini",
   "provider": "openai", "base_url": "https://api.openai.com/v1", "params": {}},
  {"name": "DeepSeek", "model": "deepseek-chat",
   "provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "params": {}}
]
```

模型菜单按 `name` 显示；切换时自动带出 `provider` / `base_url` / `params`，密钥沿用顶层 `api_key`。`127.0.0.1` / `localhost` / `::1` 的本地端点允许不填 Key。

## 测试

```bat
pip install -r requirements-dev.txt
python -m pytest tests -q
```

单元/接口测试，不联网、不碰 `%APPDATA%`：覆盖双向识别、候选解析、DPAPI 配置读写与迁移、缓存读写/过期/换模型与领域不串、历史压缩、CLI、主题解析与配色、热键解析/取词、模型列表迁移与本地免 Key，以及设置窗/主窗的 offscreen GUI 用例。断网环境下同样全绿。

另有打包相关的离线自测（开机自启路径、剪贴板写入等）：

```bat
python tests/selftest.py
```

## 打包 exe（可选）

源码形态不依赖打包。若要单文件 exe：

```bat
pip install -r requirements-dev.txt
pyinstaller --noconfirm --clean PeekRead.spec
```

打包参数集中在 `PeekRead.spec`，会排除 Qml/Quick/Svg/ANGLE 等用不到的 Qt 组件，并内置 RapidOCR 模型与 onnxruntime，产物约 **103 MB**（纯 WinOCR 版为 27 MB，多出的体积主要是 cv2、onnxruntime 与 6.9 MB 模型）。onefile 每次启动都要解压约 245 MB 运行库，`--version` 冷启动约 **2.8 s**（旧包约 1.4 s）；OCR 引擎预热后约 0.36 s。生成的 `dist\PeekRead.exe` 可直接双击；从终端带参数运行（`PeekRead.exe --version`）会自动接回父控制台。打包版里托盘「开机自启」指向 exe 自身，移动 exe 后需要重新勾选一次。

> **conda 用户注意**：anaconda 自带的 PyQt 用的是改名后的 `Qt6Core_conda.dll`，PyInstaller 认不出来，打出的 exe 会报 `ImportError: DLL load failed while importing QtCore`。先 `python -m venv .venv` 建干净环境、`pip install PyQt6 pyinstaller` 再打包即可——本仓库的 Release 就是这么打的。

## 常见问题

- **截图翻译提示「系统未安装 WinRT OCR 组件：No module named 'winrt'」**：默认引擎 `RapidOCR` 不可用（未在当前运行的 Python 环境安装 `rapidocr>=3.10`，或只装了旧的 `rapidocr-onnxruntime`）时，程序会自动回退到 Windows OCR（`winrt`），若同时也没装 `winrt` 依赖包就会报此错（在设置里主动切到 `Windows OCR` 但缺 `winrt` 包也会同样报错）。处理方式：
  1. 确认实际运行 `qt.py` 的解释器（如 `start.vbs` 走的 `PATH` Python/conda，而非 `.venv`），在该环境中执行 `pip install -r requirements.txt`；
  2. 装完依赖后**退出并重启**托盘里的 PeekRead 进程；
  3. 保持设置 → 高级设置中的「识别引擎」为默认的 `RapidOCR` 或「自动」（若确需用 `Windows OCR`，需额外安装 `winrt-runtime` 及 `winrt-Windows.Media.Ocr` 等投影包，并在系统语言设置中勾选安装对应「光学字符识别」包）；
  4. 或直接下载运行 Release 便携版 `PeekRead-<ver>-win64.exe`（已内置全部依赖与模型）。
- **提示「API Key 无效或未授权（401）」**：Key 填错、过期，或 Base URL 与服务商不匹配。
- **请求超时**：默认 15 秒；代理不稳定时在设置里换模型，或检查 `HTTP_PROXY` / `HTTPS_PROXY`。
- **热键没反应**：`Alt+Q` / `Alt+W` 被其他软件占用时，到「高级设置」里改，或直接编辑 `config.json` 的 `hotkey` / `hotkey_selection`（如 `ctrl+alt+q`）。
- **窗口模糊**：程序已开启高 DPI 适配；若外接屏缩放不同，注销重进一次让 Qt 重新取 DPI。
- **详情没有音标**：模型偶尔不返回 IPA，属已知限制，不影响其他字段。
- **朗读没声音**：`🔊 朗读` 依赖 Windows SAPI 与 `comtypes`（`requirements.txt` 已含），缺依赖时按钮无反应但不影响查词。
- **深色切换后个别弹窗仍是浅色**：系统级原生对话框（文件选择等）不受 QSS 控制；主窗/设置/历史/详情/模型菜单都已跟随。
- **开机自启勾了但没生效**：打包版会写一个指向 exe 的启动脚本；把 exe 移走或改名后，重新勾选一次即可。

## 文件

```
quick-translate/
├─ qt.py                 # 唯一入口（GUI + CLI；facade 仍导出 qt.<name>）
├─ peekread/             # 实现包：app/config_store/llm/theme/win_platform/workers/qt_compat
│  ├─ ui/                # 主窗、设置、控件、对话、截图卡片与控制器
│  ├─ shot/              # 截屏、布局与 OCR 流水线
│  └─ ocr/               # OCR 调度、RapidOCR、WinRT OCR
├─ PeekRead.spec         # PyInstaller 打包配置
├─ start.vbs / start_debug.bat
├─ packaging/            # winget / Scoop 清单与发布说明
├─ tools/                # 图标、演示 GIF、社交预览图生成脚本
├─ tests/                # 核心/任务/GUI 测试与离线自测
├─ README.md / README_EN.md / REVIEW.md / CHANGELOG.md
└─ assets/               # 图标、demo GIF、社交预览图、ocr_models/（RapidOCR tiny 模型）
```

## 许可

[MIT](LICENSE) © 2026 forwardzz。修改、商用、再分发都行，保留版权声明即可。
