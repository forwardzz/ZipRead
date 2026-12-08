# 快译 QuickTranslate

> 想到一个中文词、不确定英文对应哪个词时，按 `Alt+Q` 即查即走：三个候选，附音标与例句，数字键直接复制。

Windows 桌面查词小工具：按 `Alt+Q` 呼出小窗，输入中文，回车得到英文对应词，再回车复制。底层调用 OpenAI 兼容接口（默认阿里云百炼 `qwen3.8-flash`，可切 DeepSeek）。

## 下载（免安装）

到 [Releases](https://github.com/forwardzz/quick-translate/releases/latest) 下载 `QuickTranslate-1.0.0-win64.exe`，双击即用，**不需要装 Python**。配置同样写在 `%APPDATA%\QuickTranslate\config.json`，API Key 只存本地、不写进程序。

```bat
certutil -hashfile QuickTranslate-1.0.0-win64.exe SHA256
```
与 Release 里的 `SHA256SUMS.txt` 对照即可确认没被篡改。

## 功能

- 全局热键 `Alt+Q`，窗口跟随鼠标出现，置顶、无边框、失焦自动隐藏。
- 输入中文 → 最多 3 个英文候选，每行一个；`Enter` 复制选中项，数字键 `1/2/3` 直接复制对应行，点击也行。
- 输入框右侧显示当前模型，点击弹出模型菜单：点模型行即切换（立即保存并决定下次启动），菜单右侧一列「设为默认」按钮把当前模型钉为默认基准；默认模型带「（默认）」后缀，不改「重启沿用上次模型」的规则。
- 详情按钮二次请求：音标、词性、中文义项、常见搭配、中英例句；结果缓存 24 小时。
- 搜索历史（浏览器式下拉）：空输入时显示历史，`↑/↓` 选择，`Enter` 填入并翻译；最多保留 500 条。
- 空输入直接按 `↑/↓` 也会唤出历史栏；历史栏右上角「清空」一键删除全部历史。
- 托盘菜单：打开、搜索历史、设置、开机自启、退出；单实例运行。
- 命令行：`python qt.py 刚度` 直接打印；`python qt.py --copy 苹果` 翻译并写入剪贴板（供脚本调用）。

## 环境

- Windows 10/11，Python 3.10+（本机用 `C:\ProgramData\anaconda3\python.exe`，3.13）。
- 依赖：`PyQt5`、`pywin32`、`openai`。
- 有可用的 OpenAI 兼容翻译接口；默认走 DashScope，需要自己的 API Key。

```bat
pip install -r requirements.txt
```

## 启动

双击 `start.vbs`（无控制台窗口），或：

```bat
pythonw qt.py
```

首次启动若没有 Key，会弹出设置窗；也可以右键托盘图标 →「设置」：

- 服务商：`dashscope` / `opencode` / `custom`
- API Key、Base URL、模型名
- 保存后立即生效，配置写在 `%APPDATA%\QuickTranslate\config.json`

环境变量可临时覆盖（优先级最高）：`QT_API_KEY`、`QT_PROVIDER`、`QT_BASE_URL`、`QT_MODEL`、`QT_TIMEOUT`。

## 快捷键

| 按键 | 行为 |
| --- | --- |
| `Alt+Q` | 呼出 / 隐藏 |
| `Enter` | 输入未改：复制选中候选并隐藏；输入改过：重新翻译 |
| `Ctrl+Enter` | 强制重新翻译 |
| `Alt+Enter` | 复制全部候选（每行一个） |
| `Shift+Enter` | 复制但不隐藏 |
| `↑` / `↓` | 在历史或候选间移动 |
| `Esc` | 隐藏 |
| `1` / `2` / `3` | 复制第 1/2/3 个候选（输入框为空时） |

## 配置与数据

全部在 `%APPDATA%\QuickTranslate\`：

- `config.json`：服务商、Key、模型、热键、开机自启
- `history.jsonl`：搜索历史，一行一条，最多 500 条
- `detail_cache.json`：详情缓存，24 小时过期
- `app.log`：错误日志（仅记录异常，不记录 Key）

换电脑或重装，复制 `config.json` 即可。

## 打包 exe（可选）

源码形态不依赖打包。若要单文件 exe：

```bat
pip install pyinstaller
pyinstaller -F -w --add-data "assets;assets" -i assets\icon.ico -n QuickTranslate qt.py
```

`-w` 去掉控制台；生成的 `dist\QuickTranslate.exe` 可直接双击，开机自启里指向它即可。

> **conda 用户注意**：anaconda 自带的 PyQt5 用的是改名后的 `Qt5Core_conda.dll`，PyInstaller 认不出来，打出的 exe 会报 `ImportError: DLL load failed while importing QtCore`。先 `python -m venv .venv` 建干净环境、`pip install PyQt5 pywin32 openai pyinstaller` 再打包即可——本仓库的 Release 就是这么打的。

## 常见问题

- **提示「API Key 无效或未授权（401）」**：Key 填错、过期，或 Base URL 与服务商不匹配。
- **请求超时**：默认 25 秒；代理不稳定时在设置里换模型或检查 `HTTP_PROXY` / `HTTPS_PROXY`。
- **热键没反应**：`Alt+Q` 被其他软件占用时，改 `config.json` 里的 `hotkey`（如 `ctrl+alt+q`），重启程序。
- **窗口模糊**：程序已开启高 DPI 适配；若外接屏缩放不同，注销重进一次让 Qt 重新取 DPI。
- **详情没有音标**：模型偶尔不返回 IPA，属已知限制，不影响其他字段。

## 文件

```
quick-translate/
├─ qt.py            # 主程序（GUI + 翻译 + 详情 + CLI）
├─ start.vbs        # 无控制台启动
├─ start_debug.bat  # 带控制台启动，便于看报错
├─ requirements.txt
├─ README.md
├─ LICENSE
└─ assets/
   ├─ icon.ico
   └─ icon.png
```

## 许可

[MIT](LICENSE) © 2026 forwardzz。修改、商用、再分发都行，保留版权声明即可。
