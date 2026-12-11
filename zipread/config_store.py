# -*- coding: utf-8 -*-
"""配置、历史与缓存存储：路径常量、DPAPI 加密、配置合并与迁移。"""

import base64
import ctypes
import ctypes.wintypes as wt
import datetime as _dt
import json
import os
import shutil
import sys
import time
from pathlib import Path

APP_NAME = "ZipRead"
LEGACY_APP_NAMES = ("PeekRead", "QuickTranslate")
APP_VERSION = "2.3.0"
WINDOW_W = 520
HOTKEY_ID = 0x51A7
SELECTION_HOTKEY_ID = 0x51A8
SHOT_HOTKEY_ID = 0x51A9
CHAT_HOTKEY_ID = 0x51AA
SERVER_NAME = "ZipRead-" + (os.environ.get("USERNAME") or "user")

_data_override = os.environ.get("QT_DATA_DIR")
DATA_DIR = (
    Path(_data_override)
    if _data_override
    else Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
)
LEGACY_DATA_DIRS = tuple(
    Path(os.environ.get("APPDATA") or Path.home()) / name
    for name in LEGACY_APP_NAMES
)
CONFIG_PATH = DATA_DIR / "config.json"
HISTORY_PATH = DATA_DIR / "history.jsonl"
CHAT_HISTORY_PATH = DATA_DIR / "chat_history.jsonl"
CACHE_PATH = DATA_DIR / "detail_cache.json"
TRANSLATE_CACHE_PATH = DATA_DIR / "translate_cache.json"
SHOT_CACHE_PATH = DATA_DIR / "shot_cache.json"
LOG_PATH = DATA_DIR / "app.log"
CACHE_MAX_ITEMS = 500
CACHE_TTL = 7 * 86400
STARTUP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "Microsoft/Windows/Start Menu/Programs/Startup"
STARTUP_FILE = STARTUP_DIR / (APP_NAME + ".vbs")
LEGACY_STARTUP_FILES = tuple(
    STARTUP_DIR / (name + ".vbs") for name in LEGACY_APP_NAMES
)
BASE_DIR = Path(__file__).resolve().parents[1]
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else BASE_DIR


def migrate_legacy_data():
    """首次启动把旧 PeekRead/QuickTranslate 数据复制到 ZipRead 目录。

    优先 PeekRead，再回退 QuickTranslate；旧目录保留，用户可自行删除。
    已存在新目录或设置了 QT_DATA_DIR 时跳过。先复制到临时目录再改名，
    避免半成品新目录阻断下次迁移。
    """
    if _data_override or DATA_DIR.exists():
        return False
    sources = [p for p in LEGACY_DATA_DIRS if p.is_dir()]
    if not sources:
        return False
    staging = DATA_DIR.with_name(DATA_DIR.name + ".migrating")
    for legacy in sources:
        try:
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(parents=True)
            for name in ("config.json", "history.jsonl", "chat_history.jsonl",
                         "detail_cache.json", "translate_cache.json", "shot_cache.json"):
                src = legacy / name
                if src.is_file():
                    shutil.copy2(src, staging / name)
            models = legacy / "ocr_models"
            if models.is_dir():
                shutil.copytree(models, staging / "ocr_models")
            staging.rename(DATA_DIR)
            return True
        except (OSError, shutil.Error):
            shutil.rmtree(staging, ignore_errors=True)
    return False


PROVIDER_PRESETS = {
    "dashscope": {
        "label": "DashScope（qwen）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen3.8-flash",
        "params": {"enable_thinking": False},
    },
    "opencode": {
        "label": "OpenCode（deepseek）",
        "base_url": "https://opencode.ai/zen/go/v1",
        "model": "deepseek-v4.1-flash",
        "params": {"reasoning_effort": "none"},
    },
    "custom": {"label": "自定义", "base_url": "", "model": "", "params": {}},
}

# 自定义模型列表的内置直连预设（F16），可在设置「高级 → 模型列表」里一键插入
MODEL_PRESETS = (
    {"name": "Ollama 本地", "provider": "ollama", "params": {},
     "base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b"},
    {"name": "OpenAI", "provider": "openai", "params": {},
     "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    {"name": "DeepSeek", "provider": "deepseek", "params": {},
     "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
)

# 输入框右侧模型菜单的可选项（只列当前 provider 下验证过的）
MODEL_CHOICES = {
    "dashscope": [
        ("qwen4-35b-a3b", "qwen4-35b-a3b · 推荐"),
        ("qwen3.7-flash", "qwen3.7-flash · 最省"),
        ("qwen3.8-flash", "qwen3.8-flash"),
        ("qwen-flash", "qwen-flash"),
        ("qwen3.5-flash", "qwen3.5-flash"),
    ],
    "opencode": [
        ("deepseek-v4.1-flash", "deepseek-v4.1-flash"),
    ],
    "custom": [],
}

DEFAULT_CONFIG = {
    "version": 1,
    "appearance": "system",
    "provider": "dashscope",
    "api_key": "",
    "base_url": PROVIDER_PRESETS["dashscope"]["base_url"],
    "model": PROVIDER_PRESETS["dashscope"]["model"],
    "default_model": "",
    "params": {"enable_thinking": False},
    "extra_headers": {},
    "hotkey": "Alt+Q",
    "hotkey_selection": "Alt+W",
    "hotkey_screenshot": "Alt+S",
    "hotkey_chat": "Alt+C",
    "shot_ocr_lang": "auto",
    "shot_ocr_engine": "rapid",
    "shot_upscale_small": True,
    "shot_max_lines": 60,
    "custom_models": [],
    "max_candidates": 3,
    "timeout": 15,
    "fallback": {
        "enabled": False,
        "provider": "opencode",
        "api_key": "",
        "base_url": PROVIDER_PRESETS["opencode"]["base_url"],
        "model": PROVIDER_PRESETS["opencode"]["model"],
        "params": {"reasoning_effort": "none"},
        "extra_headers": {},
    },
    "chat": {
        "provider": "opencode",
        "api_key": "",
        "base_url": PROVIDER_PRESETS["opencode"]["base_url"],
        "model": PROVIDER_PRESETS["opencode"]["model"],
        "params": {"reasoning_effort": "none"},
        "extra_headers": {},
        "reuse_opencode_auth": True,
        "system_prompt": "",
        "timeout": 60,
        "max_tokens": 2048,
        "max_image_edge": 1600,
        "context_turns": 10,
    },
}

# ---------------------------------------------------------------- 基础工具

def log(msg):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (_dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass

# ---------------------------------------------------------------- 配置

# API Key 用 Windows DPAPI 加密后存为 dpapi:<base64>。
# DPAPI 绑定当前用户 + 当前机器：换机/换用户解密失败时降级为「未配置」，
# 绝不抛异常，也绝不回落成明文。

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _blob_from_bytes(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _dpapi_protect(data):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    blob_in, _keep = _blob_from_bytes(data)
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(blob_in), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(data):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    blob_in, _keep = _blob_from_bytes(data)
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def is_encrypted_secret(value):
    return isinstance(value, str) and value.startswith("dpapi:")


def encrypt_secret(plain):
    """明文 → dpapi:<base64>；已经是密文则原样返回；空值返回空串。"""
    if not plain:
        return ""
    if is_encrypted_secret(plain):
        return plain
    token = base64.b64encode(_dpapi_protect(plain.encode("utf-8"))).decode("ascii")
    return "dpapi:" + token


def decrypt_secret(value):
    """密文 → 明文；明文原样返回；解密失败返回 None（调用方降级为未配置）。"""
    if not value:
        return ""
    if not is_encrypted_secret(value):
        return value
    try:
        raw = base64.b64decode(value[len("dpapi:"):], validate=True)
        return _dpapi_unprotect(raw).decode("utf-8")
    except Exception as e:
        log("API Key 解密失败（可能换机或换用户）：%s" % e)
        return None

def _public_config(cfg):
    """去掉运行时私有字段（下划线开头），只写用户配置。"""
    return {k: v for k, v in cfg.items() if not str(k).startswith("_")}


def _needs_key_migration(raw):
    if not isinstance(raw, dict):
        return False
    if raw.get("api_key") and not is_encrypted_secret(raw.get("api_key")):
        return True
    fb = raw.get("fallback")
    if isinstance(fb, dict) and fb.get("api_key") and not is_encrypted_secret(fb.get("api_key")):
        return True
    chat_cfg = raw.get("chat")
    return bool(isinstance(chat_cfg, dict) and chat_cfg.get("api_key")
                and not is_encrypted_secret(chat_cfg.get("api_key")))


def _clean_model_entry(raw, index):
    if not isinstance(raw, dict):
        return None, "模型列表第 %d 项不是对象" % index
    model = str(raw.get("model") or "").strip()
    if not model:
        return None, "模型列表第 %d 项缺少 model" % index
    name = str(raw.get("name") or model).strip() or model
    provider = str(raw.get("provider") or "custom").strip() or "custom"
    base_url = str(raw.get("base_url") or "").strip()
    params = raw.get("params")
    if not isinstance(params, dict):
        params = {}
    return ({"name": name, "provider": provider, "base_url": base_url,
             "model": model, "params": params}, "")


def normalize_models(raw):
    """把 config 里的 models 规整成 [{name,provider,base_url,model,params}]。

    返回 (列表, 错误)。错误只用于设置界面提示；配置文件里的坏项会被拒绝。
    """
    if raw is None:
        return [], ""
    if not isinstance(raw, list):
        return [], "models 必须是数组"
    out = []
    seen = set()
    for index, item in enumerate(raw, 1):
        entry, err = _clean_model_entry(item, index)
        if err:
            return [], err
        name = entry["name"]
        base = name
        n = 2
        while name.casefold() in seen:
            name = "%s (%d)" % (base, n)
            n += 1
        entry["name"] = name
        seen.add(name.casefold())
        out.append(entry)
    return out, ""


def migrate_models(cfg):
    """F16 迁移：models 优先；旧配置从 custom_models / 当前模型 / 内置候选生成。"""
    models, _ = normalize_models(cfg.get("models"))
    if models:
        return models
    provider = (cfg.get("provider") or "dashscope").strip() or "dashscope"
    preset = PROVIDER_PRESETS.get(provider) or {}
    base_url = (cfg.get("base_url") or "").strip() or preset.get("base_url", "")
    params = dict(preset.get("params") or {})
    seeds = []

    def add(model):
        model = (model or "").strip()
        if model and model not in [m["model"] for m in seeds]:
            seeds.append({"name": model, "provider": provider,
                          "base_url": base_url, "model": model,
                          "params": dict(params)})

    for model in cfg.get("custom_models") or []:
        if isinstance(model, str):
            add(model)
    add(cfg.get("model"))
    add(cfg.get("default_model"))
    for model, _label in MODEL_CHOICES.get(provider, []):
        add(model)
    return seeds


def parse_models_text(text):
    """解析设置里「模型列表」的 JSON 文本，返回 (列表, 错误)。"""
    raw = (text or "").strip()
    if not raw:
        return [], ""
    try:
        data = json.loads(raw)
    except Exception as e:
        return [], "模型列表不是合法 JSON：%s" % e
    return normalize_models(data)


def _merge_config(raw):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in ("fallback", "chat") and isinstance(v, dict):
                merged = dict(cfg[k])
                merged.update(v)
                cfg[k] = merged
            else:
                cfg[k] = v
    for key in ("params", "extra_headers"):
        if not isinstance(cfg.get(key), dict):
            cfg[key] = {}
    for section in ("fallback", "chat"):
        sub = cfg.get(section)
        if not isinstance(sub, dict):
            cfg[section] = json.loads(json.dumps(DEFAULT_CONFIG[section]))
            sub = cfg[section]
        for key in ("params", "extra_headers"):
            if not isinstance(sub.get(key), dict):
                sub[key] = {}
    return cfg


def load_config():
    raw = {}
    try:
        if CONFIG_PATH.exists():
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        log("读取配置失败：%s" % e)
    cfg = _merge_config(raw)
    # 兼容旧配置：没有默认模型时，把当前模型当作默认
    if not (cfg.get("default_model") or "").strip():
        cfg["default_model"] = (cfg.get("model") or "").strip()
    # F16：模型列表统一成 models 数组；旧配置无感迁移
    cfg["models"] = migrate_models(cfg)

    # 密文解密；失败则置空并打标记，由 GUI/CLI 提示重填
    lost = []
    plain = decrypt_secret(cfg.get("api_key") or "")
    if plain is None:
        cfg["api_key"] = ""
        lost.append("主服务商")
    else:
        cfg["api_key"] = plain
    fb = cfg.get("fallback") or {}
    if isinstance(fb, dict) and fb.get("api_key"):
        plain = decrypt_secret(fb["api_key"])
        if plain is None:
            fb["api_key"] = ""
            lost.append("备用服务商")
        else:
            fb["api_key"] = plain
    chat_cfg = cfg.get("chat") or {}
    if isinstance(chat_cfg, dict) and chat_cfg.get("api_key"):
        plain = decrypt_secret(chat_cfg["api_key"])
        if plain is None:
            chat_cfg["api_key"] = ""
            lost.append("对话服务商")
        else:
            chat_cfg["api_key"] = plain

    if _needs_key_migration(raw):
        try:
            save_config(cfg)
            log("已将明文 API Key 迁移为 DPAPI 密文")
        except Exception as e:
            log("API Key 迁移失败：%s" % e)

    env_map = {
        "QT_API_KEY": "api_key",
        "QT_BASE_URL": "base_url",
        "QT_MODEL": "model",
        "QT_PROVIDER": "provider",
        "QT_HOTKEY": "hotkey",
        "QT_TIMEOUT": "timeout",
    }
    for env, key in env_map.items():
        val = os.environ.get(env)
        if val:
            if key == "timeout":
                try:
                    cfg[key] = int(val)
                except ValueError:
                    pass
            else:
                cfg[key] = val
    if os.environ.get("QT_EXTRA_HEADERS"):
        try:
            cfg["extra_headers"] = json.loads(os.environ["QT_EXTRA_HEADERS"])
        except Exception:
            pass
    if os.environ.get("QT_CHAT_API_KEY"):
        cfg["chat"]["api_key"] = os.environ["QT_CHAT_API_KEY"]
        lost = [x for x in lost if x != "对话服务商"]
    if os.environ.get("QT_CHAT_BASE_URL"):
        cfg["chat"]["base_url"] = os.environ["QT_CHAT_BASE_URL"]
    if os.environ.get("QT_CHAT_MODEL"):
        cfg["chat"]["model"] = os.environ["QT_CHAT_MODEL"]
    if os.environ.get("QT_API_KEY"):
        lost = [x for x in lost if x != "主服务商"]
    if lost:
        cfg["_key_error"] = "API Key 需重新填写（原 Key 可能来自另一台电脑）：%s" % "、".join(lost)
    else:
        cfg.pop("_key_error", None)
    return cfg


def save_config(cfg):
    """写配置：API Key 一律 DPAPI 加密，运行时私有字段不落盘。"""
    data = json.loads(json.dumps(_public_config(cfg)))
    data["api_key"] = encrypt_secret(data.get("api_key") or "")
    fb = data.get("fallback")
    if isinstance(fb, dict):
        fb["api_key"] = encrypt_secret(fb.get("api_key") or "")
    chat_cfg = data.get("chat")
    if isinstance(chat_cfg, dict):
        chat_cfg["api_key"] = encrypt_secret(chat_cfg.get("api_key") or "")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(CONFIG_PATH))

# ---------------------------------------------------------------- 历史与缓存

def load_history(limit=500):
    if not HISTORY_PATH.exists():
        return []
    out = []
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if isinstance(rec, dict) and rec.get("q"):
                        out.append(rec)
                except Exception:
                    continue
    except Exception as e:
        log("读取历史失败：%s" % e)
        return []
    return out[-limit:]


def append_history(q, results):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "q": q,
            "r": list(results)[:5],
        }
        with open(HISTORY_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        log("写历史失败：%s" % e)
        return
    compact_history()


def compact_history(limit=500, threshold=256 * 1024):
    """history.jsonl 只追加不删；超过阈值时按查询去重重写，避免无限膨胀。"""
    try:
        if not HISTORY_PATH.exists() or HISTORY_PATH.stat().st_size < threshold:
            return
        seen = set()
        out = []
        for rec in reversed(load_history(limit)):
            q = rec.get("q")
            if q in seen:
                continue
            seen.add(q)
            out.append(rec)
        out.reverse()
        tmp = HISTORY_PATH.with_name(HISTORY_PATH.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for rec in out:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        os.replace(tmp, HISTORY_PATH)
    except Exception as e:
        log("压缩历史失败：%s" % e)


def clear_history():
    try:
        if HISTORY_PATH.exists():
            HISTORY_PATH.unlink()
    except Exception as e:
        log("清空历史失败：%s" % e)


def load_chat_history(limit=200):
    """读取持久化对话文本记录（仅文本与附件计数，不含任何图像像素）。"""
    if not CHAT_HISTORY_PATH.exists():
        return []
    out = []
    try:
        with open(CHAT_HISTORY_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if (isinstance(rec, dict)
                            and rec.get("role") in ("user", "assistant")):
                        out.append(rec)
                except Exception:
                    continue
    except Exception as e:
        log("读取对话历史失败：%s" % e)
        return []
    return out[-limit:]


def append_chat_message(role, content, image_count=0, model=""):
    """追加一条对话记录到 chat_history.jsonl；截图仅记张数不落盘。"""
    if role not in ("user", "assistant"):
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "role": role,
            "content": str(content or ""),
        }
        if int(image_count or 0) > 0:
            rec["image_count"] = int(image_count)
        if model:
            rec["model"] = str(model)
        with open(CHAT_HISTORY_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        log("写对话历史失败：%s" % e)
        return
    compact_chat_history()


def compact_chat_history(limit=200, threshold=512 * 1024):
    """对话历史超阈值时按最近 limit 条截断重写，避免无限膨胀。"""
    try:
        if (not CHAT_HISTORY_PATH.exists()
                or CHAT_HISTORY_PATH.stat().st_size < threshold):
            return
        items = load_chat_history(limit)
        tmp = CHAT_HISTORY_PATH.with_name(CHAT_HISTORY_PATH.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for rec in items:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        os.replace(tmp, CHAT_HISTORY_PATH)
    except Exception as e:
        log("压缩对话历史失败：%s" % e)


def clear_chat_history():
    try:
        if CHAT_HISTORY_PATH.exists():
            CHAT_HISTORY_PATH.unlink()
    except Exception as e:
        log("清空对话历史失败：%s" % e)


def load_cache(path):
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception as e:
        # 缓存损坏不致命：静默重建，下次保存会覆盖
        log("读取缓存失败(%s)：%s" % (path.name, e))
    return {}


def save_cache(path, cache, ttl=CACHE_TTL, limit=CACHE_MAX_ITEMS):
    """统一落盘：保留最后 limit 条、丢弃超过 ttl 的条目；失败只记日志。"""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        now = time.time()
        pruned = {}
        for k, v in list(cache.items())[-limit:]:
            if isinstance(v, dict) and now - float(v.get("ts", 0)) < ttl:
                pruned[k] = v
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(pruned, ensure_ascii=False), encoding="utf-8")
        os.replace(str(tmp), str(path))
        return pruned
    except Exception as e:
        log("写缓存失败(%s)：%s" % (path.name, e))
        return cache


def cache_get(cache, key, ttl=CACHE_TTL):
    item = cache.get(key)
    if not isinstance(item, dict):
        return None
    try:
        age = time.time() - float(item.get("ts", 0))
    except (TypeError, ValueError):
        return None
    if age > ttl:
        return None
    return item.get("data")


def translate_cache_key(cfg, text, domain="general"):
    """模型与领域都进 key：换模型、换领域不能串缓存。"""
    return "%s|%s|%s" % ((cfg.get("model") or "").strip(), domain, text)


def load_detail_cache():
    return load_cache(CACHE_PATH)


def save_detail_cache(cache):
    return save_cache(CACHE_PATH, cache)


def get_cached_detail(cache, key, ttl=86400):
    data = cache_get(cache, key, ttl)
    return data if isinstance(data, dict) else None
