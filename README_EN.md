# QuickTranslate · 快译

> Stuck on a Chinese word? Hit `Alt+Q`, type it, and get three English candidates with phonetics and examples. Number keys copy and dismiss.

**English** | [简体中文](README.md)

[![Release](https://img.shields.io/github/v/release/forwardzz/quick-translate)](https://github.com/forwardzz/quick-translate/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/forwardzz/quick-translate/total)](https://github.com/forwardzz/quick-translate/releases)
[![License](https://img.shields.io/github/license/forwardzz/quick-translate)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)](https://github.com/forwardzz/quick-translate/releases/latest)

Writing English and stuck on a Chinese concept — 刚度 (stiffness), 防抖 (debounce) — switching to a browser breaks your flow, yet a full dictionary app is overkill. QuickTranslate is a tray-resident lookup popup: `Alt+Q` shows it beside the cursor, type Chinese, press Enter, pick from up to three common English equivalents, and copy one with a number key.

It talks directly to any OpenAI-compatible endpoint (Alibaba DashScope `qwen3.8-flash` by default; DeepSeek or a custom endpoint also work) with your own API key. **Queries go only to the endpoint you configure**; the key and history stay on your machine.

![Demo: Alt+Q, type 节流, press 1 to paste throttling into the editor](assets/demo.gif)

## Download (portable)

Grab `QuickTranslate-<version>-win64.exe` from [Releases](https://github.com/forwardzz/quick-translate/releases/latest). Double-click to run — **no Python needed**. Config lives in `%APPDATA%\QuickTranslate\config.json`; the API key is stored locally and never bundled.

Verify the download if you like:

```bat
certutil -hashfile QuickTranslate-<version>-win64.exe SHA256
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

## Requirements

- Windows 10/11, Python 3.10+ (the bundled `.venv` is 3.13; system Python is only for creating the environment and packaging).
- The only runtime dependency is `PyQt6` — the source keeps a PyQt5 compatibility fallback; HTTP uses `urllib`, Win32 calls use `ctypes` (no `pywin32`, no `openai`).
- An OpenAI-compatible endpoint; DashScope is the default and needs your own key.

```bat
pip install -r requirements.txt
```

## Run

Double-click `start.vbs` (no console), or:

```bat
pythonw qt.py
```

On first launch without a key, the settings window opens automatically; you can also use the tray icon → Settings:

- Provider: `dashscope` / `opencode` / `custom`
- API key, base URL, model
- Changes apply immediately; config is written to `%APPDATA%\QuickTranslate\config.json`

Environment variables override the config (highest priority): `QT_API_KEY`, `QT_PROVIDER`, `QT_BASE_URL`, `QT_MODEL`, `QT_TIMEOUT`.

## Shortcuts

| Key | Action |
| --- | --- |
| `Alt+Q` | Show / hide |
| `Alt+W` | Translate selection (configurable via `hotkey_selection`) |
| `Enter` | Unchanged input: copy selection and hide; changed input: translate again |
| `Ctrl+Enter` | Force a new translation |
| `Alt+Enter` | Copy all candidates (one per line) |
| `Shift+Enter` | Copy without hiding |
| `↑` / `↓` | Move through history or candidates |
| `Esc` | Hide |
| `1` / `2` / `3` | Copy candidate 1/2/3 while results are visible; ignored when the input has a text selection |

## Config and data

Everything lives in `%APPDATA%\QuickTranslate\`:

- `config.json`: provider, key, model, hotkeys (`hotkey` / `hotkey_selection`), appearance (`system`/`light`/`dark`), timeout, candidate count, startup, fallback provider (`fallback`), model list (`models`)
- `history.jsonl`: search history, one entry per line, 500 max; compacted by query once over 256 KB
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
pyinstaller --noconfirm --clean QuickTranslate.spec
```

Packaging flags live in `QuickTranslate.spec`, which excludes unused Qt modules (Qml/Quick/Svg/ANGLE), producing a ~27 MB binary. `dist\QuickTranslate.exe` runs on double-click; when launched with arguments from a terminal (`QuickTranslate.exe --version`) it attaches back to the parent console. In the packaged build, "run at startup" points at the exe itself, so re-check it after moving the file.

> **conda users**: Anaconda's PyQt ships renamed `Qt6Core_conda.dll` files that PyInstaller cannot detect, producing an exe that fails with `ImportError: DLL load failed while importing QtCore`. Create a clean `python -m venv .venv`, `pip install PyQt6 pyinstaller`, and build there — that is how this repo's releases are built.

## Troubleshooting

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
├─ qt.py                 # app (GUI + translation + details + CLI)
├─ QuickTranslate.spec   # PyInstaller recipe
├─ start.vbs / start_debug.bat
├─ packaging/            # winget / Scoop manifests and release notes
├─ tools/                # icon, demo GIF and social preview generators
├─ .github/workflows/    # CI and release
├─ tests/                # core/task/GUI tests plus offline self-test
├─ README.md / README_EN.md / REVIEW.md / CHANGELOG.md
└─ assets/               # icons, demo.gif, social-preview.png
```

## License

[MIT](LICENSE) © 2026 forwardzz. Modify, use commercially, redistribute — just keep the copyright notice.
