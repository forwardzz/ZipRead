# PeekRead

> Stuck on a Chinese word? Hit `Alt+Q`, type it, and get three English candidates with phonetics and examples. Number keys copy and dismiss.

**English** | [简体中文](README.md)

[![Release](https://img.shields.io/github/v/release/forwardzz/quick-translate)](https://github.com/forwardzz/quick-translate/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/forwardzz/quick-translate/total)](https://github.com/forwardzz/quick-translate/releases)
[![License](https://img.shields.io/github/license/forwardzz/quick-translate)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)](https://github.com/forwardzz/quick-translate/releases/latest)

Writing English and stuck on a Chinese concept — 刚度 (stiffness), 防抖 (debounce) — switching to a browser breaks your flow, yet a full dictionary app is overkill. PeekRead is a tray-resident lookup popup: `Alt+Q` shows it beside the cursor, type Chinese, press Enter, pick from up to three common English equivalents, and copy one with a number key.

It talks directly to any OpenAI-compatible endpoint (Alibaba DashScope `qwen3.8-flash` by default; DeepSeek or a custom endpoint also work) with your own API key. **Queries go only to the endpoint you configure**; the key and history stay on your machine.

![Demo: Alt+Q, type 节流, press 1 to paste throttling into the editor](assets/demo.gif)

## Download (portable)

Grab `PeekRead-<version>-win64.exe` from [Releases](https://github.com/forwardzz/quick-translate/releases/latest). Double-click to run — **no Python needed**. Config lives in `%APPDATA%\PeekRead\config.json`; the API key is stored locally and never bundled.

> The app is now PeekRead (the GitHub repository is still forwardzz/quick-translate). The v2.3.0 installer is still published as `QuickTranslate-2.3.0-win64.exe`; downloads switch to `PeekRead-3.0.0-win64.exe` with 3.0.0.
> On first launch, config/history/caches are copied from `%APPDATA%\QuickTranslate` to `%APPDATA%\PeekRead`; the old folder is kept and the old `QuickTranslate.vbs` startup entry becomes `PeekRead.vbs`.

Verify the download if you like:

```bat
certutil -hashfile PeekRead-<version>-win64.exe SHA256
```

Compare it with `SHA256SUMS.txt` from the same release.

## Features

- Global `Alt+Q` hotkey; the popup follows the cursor, stays on top, and hides on focus loss. The hotkey is configurable.
- Select any text and press `Alt+W` (configurable) to translate it: the selection is copied, translated, and shown directly.
- Input prefixes: `/dev word` asks only for software/engineering terms; `/ac word` returns autocomplete-style candidates (spaces, tokenization, terminology).
- Chinese input → 1–5 English candidates (3 by default), one per line; `Enter` copies the selected row, `1/2/3` copies that row, click works too.
- Detail view asks a second time for phonetics, part of speech, senses, collocations, and bilingual examples. The 🔊 button reads the word with Windows SAPI; details are cached for 24 hours.
- The model name in the composer opens a model menu: click a row to switch, or pin the current model as the default baseline. The list is editable as JSON under Settings → Advanced, with one-click presets for Ollama, OpenAI and DeepSeek; local endpoints work without an API key.
- Optional fallback provider: when the primary endpoint times out or is rate-limited, requests retry on a second endpoint. **Off by default**; enable and fill in a second key in settings.
- Appearance follows the system, or force light/dark. Three palettes cover the main window, settings, history, details, and tray icon, switching live.
- Advanced settings: hotkey, timeout (3–120 s), candidate count (1–5), and fallback provider, all in the GUI. Fallback fields stay disabled until enabled.
- Browser-style search history in the empty input: `↑/↓` to pick, `Enter` to fill and translate; 500 entries max, auto-deduplicated once the file exceeds 256 KB.
- Tray menu: open, search history, settings, run at startup, quit. Single instance.
- CLI: `python qt.py 刚度` prints results; `python qt.py --copy 苹果` translates and copies to the clipboard.

## LLM Chat (`Alt+C`) & OCR-Free Screenshot Injection

Press `Alt+C` (configurable via `hotkey_chat` in Advanced settings) to toggle a standalone multimodal chat window, defaulting to OpenCode Go API's `deepseek-v4.1-flash` (when the chat API key is left blank, it automatically reuses the OpenCode key and `x-opencode-session` configured on the primary or fallback provider).

- **OCR-free screenshot injection**: While the chat window is active, pressing `Alt+S` (or clicking the `📷 截图` button in the composer) hides the chat window briefly, lets you drag a region on the frozen screen overlay, and **skips the 1-second delay and local OCR**, injecting the cropped in-memory image directly into the chat attachment strip (`Ctrl+V` image paste is also supported).
- **Retained OCR screenshot translation**: A dedicated `🔍 截图翻译` button remains in the chat composer to launch the OCR translation card manually without injecting into chat; when the chat window is inactive or hidden, `Alt+S` continues to perform normal OCR screenshot translation.
- **Privacy & persistence**: Text chat history is saved to `%APPDATA%\PeekRead\chat_history.jsonl`, while screenshots stay strictly in memory and are never written to disk.

## Screenshot translation (`Alt+S`)

Press `Alt+S` to freeze the screen, drag a box over the text, and release; the red frame locks and, after the selection stays unchanged for 1 second, the area is OCR'd and translated line by line (click empty space to reselect). Reselecting collapses the old card into a compact waiting state instead of leaving the previous large-selection result on screen; when OCR line boxes overlap heavily only one translation is drawn, and model self-talk such as "here's the translation" is replaced with the original text. The result card defaults to the original screenshot as a backdrop and replaces each OCR line with its translation, preserving table/dashboard layouts; long translations expand into the next cell on the same row instead of stacking vertically. **A normal result uses exactly the selection size** (limited to the available screen area), and is placed right/below/left/above without covering the selection; when none of the four sides can hold it, the card covers the selection in place instead of shrinking the content. Waiting and error states collapse to a compact card. The title and the Text/Original, `⇄` direction, Copy, Retranslate, and Close controls live in a separate toolbar outside the content; the toolbar has no fill, only an accent-colored outline, follows the card, and tries below → above → right → left. Drag from the content area (the whole original view, or empty space in text view). Text view scrolls inside the card when needed; Copy still yields the full text. `Esc` closes the card, toolbar, and frame; original mode copies the full translation, text mode copies the tab-separated table text. The bottom "recognizing…" hint is cleared once translation finishes or fails, and `Tab` toggles between the translation overlay and the untouched screenshot (the toolbar Text/Original switch remains for the table view).

- Recognition uses RapidOCR by default (PP-OCRv6 tiny, onnxruntime CPU): **local, offline, nothing written to disk**. Only the recognized text is sent to the translation endpoint you configured. The tiny models (~6.9 MB) ship with the app, so the first run downloads nothing; switch to the Windows built-in OCR or `auto` in Advanced settings.
- Requires Windows 10/11 64-bit. RapidOCR needs no system OCR language pack; only the Windows OCR fallback (`shot_ocr_engine=winrt`) requires one (Settings → Time & language → Language & region → Add a language, tick "Optical character recognition"), and shows a hint instead of crashing when it is missing.
- Up to 60 lines / 4000 characters per batch by default (`shot_max_lines` adjusts only the line cap, 1–240; the per-batch character cap stays 4000); larger selections are split into batches automatically. A single selection is capped at 240 lines / 16000 characters, and only then asks you to narrow it. OCR failures, translation failures, and oversized selections now appear in a result card instead of only a tray hint.
- Table-like selections use the original-image view by default to preserve the layout; switch to Text to rebuild rows and columns (translation above the original in each cell, widths following the source layout), where Copy all yields tab-separated text.
- Settings → Advanced: shortcut (`hotkey_screenshot`, default `Alt+S`), OCR engine (`shot_ocr_engine`: `rapid` default / `winrt` / `auto`), OCR language (`shot_ocr_lang`, Windows OCR only: `auto` / `zh-Hans-CN` / `en-US`), upscale small images (`shot_upscale_small`, on by default). The per-batch character cap is fixed at 4000.

## Requirements

- Windows 10/11, Python 3.10+ (the bundled `.venv` is 3.13; system Python is only for creating the environment and packaging).
- Runtime dependencies: `PyQt6` plus `rapidocr>=3.10` / `onnxruntime` (the default screenshot OCR); the source keeps a PyQt5 compatibility fallback, HTTP uses `urllib`, Win32 calls use `ctypes` (no `pywin32`, no `openai`).
  - Note: this requires the `rapidocr` (`>=3.10`) package (imported as `rapidocr`), **not** the older `rapidocr-onnxruntime` package (`rapidocr_onnxruntime`).
  - If installing into an existing conda environment that already has `opencv-python`, prefer a clean venv, or install `omegaconf` followed by `pip install --no-deps "rapidocr>=3.10"` to avoid `opencv-python-headless` overwriting `cv2`.
- An OpenAI-compatible endpoint; DashScope is the default and needs your own key.

```bat
pip install -r requirements.txt
```

## Run

Double-click `start.vbs` (no console), or:

```bat
pythonw qt.py
```

> **Interpreter note**: `start.vbs` checks `C:\ProgramData\anaconda3\pythonw.exe` first and then falls back to `pythonw.exe` on `PATH` (it does **not** use `.venv`), whereas `start_debug.bat` prefers `.venv\Scripts\python.exe`. Make sure dependencies are installed in the Python environment actually launching `qt.py`, launch via `.venv\Scripts\pythonw.exe qt.py`, or use the portable Release `.exe`.

On first launch without a key, the settings window opens automatically; you can also use the tray icon → Settings:

- Provider: `dashscope` / `opencode` / `custom`
- API key, base URL, model
- Changes apply immediately; config is written to `%APPDATA%\PeekRead\config.json`

Environment variables override the config (highest priority): `QT_API_KEY`, `QT_PROVIDER`, `QT_BASE_URL`, `QT_MODEL`, `QT_TIMEOUT` (and `QT_CHAT_API_KEY`, `QT_CHAT_BASE_URL`, `QT_CHAT_MODEL` for chat).

## Shortcuts

| Key | Action |
| --- | --- |
| `Alt+Q` | Show / hide |
| `Alt+W` | Translate selection (configurable via `hotkey_selection`) |
| `Alt+S` | Screenshot translation (injects cropped image into chat when the chat window is active; configurable via `hotkey_screenshot`) |
| `Alt+C` | Toggle LLM chat window (configurable via `hotkey_chat`) |
| `Tab` | Screenshot translation: toggle translation overlay / original screenshot |
| `Enter` | Unchanged input: copy selection and hide; changed input: translate again |
| `Ctrl+Enter` | Force a new translation |
| `Alt+Enter` | Copy all candidates (one per line) |
| `Shift+Enter` | Copy without hiding |
| `↑` / `↓` | Move through history or candidates |
| `Esc` | Hide |
| `1` / `2` / `3` | Copy candidate 1/2/3 while results are visible; ignored when the input has a text selection |

## Config and data

Everything lives in `%APPDATA%\PeekRead\`:

- `config.json`: provider, key, model, hotkeys (`hotkey` / `hotkey_selection` / `hotkey_chat`), appearance (`system`/`light`/`dark`), timeout, candidate count, startup, fallback provider (`fallback`), chat config (`chat`), model list (`models`), screenshot OCR (`hotkey_screenshot` / `shot_ocr_engine` / `shot_ocr_lang`)
- `history.jsonl`: search history, one entry per line, 500 max; compacted by query once over 256 KB
- `chat_history.jsonl`: text-only chat history (screenshot counts only; images never touch disk)
- `detail_cache.json`: detail cache, 24-hour expiry
- `app.log`: error log (exceptions only, never the key)

To move to another machine, copy `config.json`.

To alternate between models (or use a local Ollama), write `models` in `config.json`; the legacy `custom_models` key is still accepted and migrated on first run:

```json
"models": [
  {"name": "Ollama local", "model": "qwen2.5:7b",
   "provider": "custom", "base_url": "http://127.0.0.1:11434/v1", "params": {}},
  {"name": "OpenAI", "model": "gpt-4o-mini",
   "provider": "openai", "base_url": "https://api.openai.com/v1", "params": {}},
  {"name": "DeepSeek", "model": "deepseek-chat",
   "provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "params": {}}
]
```

The menu shows `name`; switching applies `provider` / `base_url` / `params` and keeps the top-level `api_key`. Local endpoints (`127.0.0.1`, `localhost`, `::1`) may omit the key.

## Tests

```bat
pip install -r requirements-dev.txt
python -m pytest tests -q
```

Unit/interface tests that never hit the network or `%APPDATA%`: bidirectional detection, candidate parsing, DPAPI config read/write and migration, cache expiry/model/domain isolation, history compaction, CLI, theme resolution, hotkey parsing, text capture, plus offscreen GUI tests for the settings and main windows. All pass offline.

Extra offline self-checks (startup path, clipboard writing):

```bat
python tests/selftest.py
```

## Build (optional)

The source tree needs no build. For a single-file exe:

```bat
pip install -r requirements-dev.txt
pyinstaller --noconfirm --clean PeekRead.spec
```

Packaging flags live in `PeekRead.spec`, which excludes unused Qt modules (Qml/Quick/Svg/ANGLE) and bundles the RapidOCR models plus onnxruntime, producing a **~103 MB** binary (27 MB for the WinOCR-only build; the extra size is cv2, onnxruntime and the 6.9 MB models). Onefile extracts about 245 MB of runtime on every launch, so `--version` cold start is **~2.8 s** (the old build took ~1.4 s); OCR engine warm-up is ~0.36 s. `dist\PeekRead.exe` runs on double-click; when launched with arguments from a terminal (`PeekRead.exe --version`) it attaches back to the parent console. In the packaged build, "run at startup" points at the exe itself, so re-check it after moving the file.

> **conda users**: Anaconda's PyQt ships renamed `Qt6Core_conda.dll` files that PyInstaller cannot detect, producing an exe that fails with `ImportError: DLL load failed while importing QtCore`. Create a clean `python -m venv .venv`, `pip install PyQt6 pyinstaller`, and build there — that is how this repo's releases are built.

## Troubleshooting

- **Screenshot translation shows "系统未安装 WinRT OCR 组件：No module named 'winrt'"**: when the default `RapidOCR` engine is unavailable (e.g., `rapidocr>=3.10` is missing in the Python environment running `qt.py`, or only the legacy `rapidocr-onnxruntime` is installed), PeekRead falls back to Windows OCR (`winrt`), which raises this error if the `winrt` packages are also missing (the same happens if `shot_ocr_engine` is set to `winrt` without `winrt` installed). Fix:
  1. Run `pip install -r requirements.txt` in the **exact** Python environment launching `qt.py` (note that `start.vbs` uses `PATH`/conda `pythonw.exe`, not `.venv`);
  2. **Quit and restart** the running PeekRead tray process after installing dependencies;
  3. Keep Settings → Advanced → OCR engine on `RapidOCR` (default) or `auto` (if you specifically want `Windows OCR`, install `winrt-runtime` / `winrt-Windows.Media.Ocr` etc. plus the Windows OCR language pack);
  4. Or use the portable Release `PeekRead-<ver>-win64.exe`, which bundles all OCR dependencies and models.
- **"Invalid or unauthorized API key (401)"**: wrong/expired key, or a base URL that does not match the provider.
- **Timeouts**: the default is 15 s; switch models in settings or check `HTTP_PROXY` / `HTTPS_PROXY`.
- **Hotkey does nothing**: `Alt+Q` / `Alt+W` may be taken; change them in Advanced settings or edit `hotkey` / `hotkey_selection` in `config.json` (e.g. `ctrl+alt+q`).
- **Blurry window**: high-DPI support is enabled; after changing display scaling, sign out and back in so Qt can re-read the DPI.
- **No phonetics**: the model occasionally omits IPA; known limitation, other fields still work.
- **No speech**: `🔊` depends on Windows SAPI and `comtypes` (included in `requirements.txt`); missing it only disables the button.
- **Some dialogs stay light in dark mode**: native system dialogs (file pickers) ignore QSS; the main window, settings, history, details, and model menu all follow the theme.
- **Startup entry not working**: the packaged build writes a launcher pointing at the exe; re-check it after moving or renaming the file.

## Layout

```
quick-translate/
├─ qt.py                 # single entry (GUI + CLI; facade still exports qt.<name>)
├─ peekread/             # implementation package: app/config_store/llm/theme/win_platform/workers/qt_compat
│  ├─ ui/                # main window, settings, widgets, chat, shot card/controller
│  ├─ shot/              # capture, layout and OCR pipeline
│  └─ ocr/               # OCR dispatcher, RapidOCR, WinRT OCR
├─ PeekRead.spec         # PyInstaller recipe
├─ start.vbs / start_debug.bat
├─ packaging/            # winget / Scoop manifests and release notes
├─ tools/                # icon, demo GIF and social preview generators
├─ .github/workflows/    # CI and release
├─ tests/                # core/task/GUI tests plus offline self-test
├─ README.md / README_EN.md / REVIEW.md / CHANGELOG.md
└─ assets/               # icons, demo GIFs, social preview, ocr_models/ (RapidOCR tiny models)
```

## License

[MIT](LICENSE) © 2026 forwardzz. Modify, use commercially, redistribute — just keep the copyright notice.
