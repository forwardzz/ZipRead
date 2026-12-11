# -*- coding: utf-8 -*-
"""大模型调用与提示词：翻译、候选解析、详情生成。"""

import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import quicktranslate.config_store as config_store
from quicktranslate.config_store import translate_cache_key

# ---------------------------------------------------------------- 提示词层（G1）
# 方向 × 领域 组合成 system prompt，避免以后每个领域复制一段提示词。

TRANSLATE_DIRECTIONS = ("zh2en", "en2zh")
DOMAINS = {"general": "通用", "dev": "编程", "academic": "学术"}

# 输入框领域前缀：只认「斜杠 + dev/ac + 空格」，避免 /etc、/tmp 被误判。
_DOMAIN_PREFIX_RE = re.compile(r"^/(dev|ac)[ \t]+(.*)$", re.IGNORECASE | re.DOTALL)


def parse_domain_prefix(text):
    """解析 /dev、/ac 前缀，返回 (领域, 去掉前缀的正文, 是否命中)。

    前缀后必须有空格；不命中时领域为 general，正文原样返回。
    """
    raw = text or ""
    m = _DOMAIN_PREFIX_RE.match(raw)
    if not m:
        return "general", raw, False
    return ("academic" if m.group(1).lower() == "ac" else "dev",
            m.group(2).strip(), True)

_DOMAIN_HINTS = {
    "general": "",
    "dev": "按软件开发语境理解，优先给编程与计算机领域里最常用的译法。",
    "academic": "按学术与工程技术语境理解，优先给论文、机械/材料等专业领域里最常用的术语。",
}

_TRANSLATE_TEMPLATES = {
    "zh2en": (
        "你是中英词典。把用户输入的中文词或短句翻译成最自然、最常用的英文。"
        "只输出英文译文本身：单词返回 1-3 个最常用对应词，每行一个，按常用度排序；"
        "短语或句子只返回一行译文。不要编号、不要解释、不要加引号或标点以外的内容。%s"
    ),
    "en2zh": (
        "你是英汉词典。把用户输入的英文单词或短语翻译成最自然、最常用的中文。"
        "只输出中文译文本身：单词返回 1-3 个最常用对应词，每行一个，按常用度排序；"
        "短语或句子只返回一行译文。不要编号、不要解释、不要加引号或标点以外的内容。%s"
    ),
}


def has_cjk(text):
    """是否含汉字（含扩展 A 区与兼容区，够覆盖日常输入）。"""
    return any("\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf" for ch in (text or ""))


def detect_direction(text):
    """含汉字按中→英，否则按英→中。"""
    return "zh2en" if has_cjk(text) else "en2zh"


def is_translatable(text):
    """至少含一个字母或汉字才值得发请求；纯数字、符号直接拦掉。"""
    return any(ch.isalpha() or has_cjk(ch) for ch in (text or ""))


def build_translate_system(direction="zh2en", domain="general"):
    if direction not in TRANSLATE_DIRECTIONS:
        raise ValueError("未知翻译方向：%s" % direction)
    if domain not in DOMAINS:
        raise ValueError("未知领域：%s" % domain)
    return _TRANSLATE_TEMPLATES[direction] % _DOMAIN_HINTS[domain]


# 兼容旧调用：默认中→英、通用领域
TRANSLATE_SYSTEM = build_translate_system("zh2en", "general")

DETAIL_SYSTEM = "你是词典编辑。只输出严格 JSON，不要 Markdown 代码块，不要任何解释。"

DETAIL_USER = (
    '为中文词「%s」生成词典信息，输出 JSON：\n'
    '{"ipa":"英文音标，没有就空字符串","pos":["n.","v."],'
    '"senses":["中文义项1","中文义项2"],'
    '"collocations":["英文搭配1","英文搭配2"],'
    '"examples":[{"en":"英文例句","zh":"中文翻译"}]}\n'
    "要求：senses 2-3 条，collocations 3-5 条，examples 2 条。只输出 JSON。"
)

class LLMError(Exception):
    pass


class ChatCanceledError(LLMError):
    pass

def is_local_endpoint(base_url):
    """本地 Ollama / LM Studio 等端点允许不填 API Key。"""
    try:
        host = (urllib.parse.urlparse(base_url or "").hostname or "").lower()
    except Exception:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def provider_chain(cfg):
    chain = []
    key = cfg.get("api_key") or ""
    if (key or is_local_endpoint(cfg.get("base_url"))) \
            and cfg.get("base_url") and cfg.get("model"):
        chain.append({
            "provider": cfg.get("provider", "custom"),
            "api_key": cfg["api_key"],
            "base_url": cfg["base_url"],
            "model": cfg["model"],
            "params": cfg.get("params") or {},
            "extra_headers": cfg.get("extra_headers") or {},
        })
    fb = cfg.get("fallback") or {}
    if fb.get("enabled") and fb.get("api_key") and fb.get("base_url") and fb.get("model"):
        chain.append({
            "provider": fb.get("provider", "fallback"),
            "api_key": fb["api_key"],
            "base_url": fb["base_url"],
            "model": fb["model"],
            "params": fb.get("params") or {},
            "extra_headers": fb.get("extra_headers") or {},
        })
    return chain


def new_opencode_session():
    """生成符合 OpenCode Go 路由要求的客户端会话 ID。"""
    return "ses_" + uuid.uuid4().hex[:24]


_DEFAULT_OPENCODE_SESSION = new_opencode_session()


def resolve_chat_provider(cfg, session_id=""):
    """解析 Chat 对话端点；OpenCode 自动复用凭据并兜底补齐 x-opencode-session。"""
    cfg = cfg or {}
    chat_cfg = dict(cfg.get("chat") or {})
    provider = (chat_cfg.get("provider") or "opencode").strip() or "opencode"
    preset = config_store.PROVIDER_PRESETS.get(provider) or {}
    base_url = (chat_cfg.get("base_url") or "").strip() or preset.get("base_url", "")
    model = (chat_cfg.get("model") or "").strip() or preset.get("model", "")
    raw_params = chat_cfg.get("params")
    params = dict(raw_params) if isinstance(raw_params, dict) and raw_params else dict(preset.get("params") or {})
    extra_headers = dict(chat_cfg.get("extra_headers") or {})
    api_key = (chat_cfg.get("api_key") or "").strip()

    is_opencode = provider == "opencode" or "opencode.ai" in base_url.lower()
    if is_opencode and chat_cfg.get("reuse_opencode_auth", True):
        sources = [cfg, cfg.get("fallback") or {}]
        for src in sources:
            if not isinstance(src, dict):
                continue
            src_provider = (src.get("provider") or "").strip()
            src_url = (src.get("base_url") or "").strip().lower()
            if src_provider != "opencode" and "opencode.ai" not in src_url:
                continue
            if not api_key and (src.get("api_key") or "").strip():
                api_key = (src.get("api_key") or "").strip()
            src_headers = src.get("extra_headers") or {}
            if (not extra_headers.get("x-opencode-session")
                    and isinstance(src_headers, dict)
                    and src_headers.get("x-opencode-session")):
                extra_headers["x-opencode-session"] = src_headers["x-opencode-session"]

    if is_opencode and not extra_headers.get("x-opencode-session"):
        extra_headers["x-opencode-session"] = (session_id or "").strip() or _DEFAULT_OPENCODE_SESSION

    if not ((api_key or is_local_endpoint(base_url)) and base_url and model):
        return None
    return {
        "provider": provider,
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "params": params,
        "extra_headers": extra_headers,
    }


# ---------------------------------------------------------------- 模型调用

def _build_chat_request(p, messages, max_tokens, temperature=0, stream=False):
    url = p["base_url"].rstrip("/") + "/chat/completions"
    body = {
        "model": p["model"],
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if stream:
        body["stream"] = True
    body.update(p.get("params") or {})
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "OpenAI/Python 1.0",
    }
    if p.get("api_key"):
        headers["Authorization"] = "Bearer " + p["api_key"]
    headers.update(p.get("extra_headers") or {})
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    return urllib.request.Request(url, data=data, headers=headers, method="POST")


def _raise_http_error(e):
    snippet = ""
    try:
        snippet = e.read()[:300].decode("utf-8", "replace")
    except Exception:
        pass
    if e.code == 401:
        raise LLMError("API Key 无效或未授权（401）")
    if e.code == 403:
        raise LLMError("请求被拒绝（403），可能是 Key 或请求头不对")
    if e.code == 429:
        raise LLMError("请求过于频繁（429）")
    lower = snippet.lower()
    if e.code in (400, 422) and any(
        tok in lower for tok in ("image", "vision", "multimodal", "unsupported")
    ):
        raise LLMError("HTTP %s：%s（当前模型可能不支持图片输入，请切换支持视觉的模型）"
                       % (e.code, snippet or e.reason))
    raise LLMError("HTTP %s：%s" % (e.code, snippet or e.reason))


def _raise_url_error(e):
    reason = getattr(e, "reason", e)
    if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
        raise LLMError("请求超时")
    raise LLMError("网络错误：%s" % (reason,))


def _chat_one(p, messages, max_tokens, timeout):
    req = _build_chat_request(p, messages, max_tokens, temperature=0, stream=False)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        _raise_http_error(e)
    except urllib.error.URLError as e:
        _raise_url_error(e)
    except TimeoutError:
        raise LLMError("请求超时")
    try:
        payload = json.loads(raw)
    except Exception:
        raise LLMError("接口返回非 JSON：%s" % raw[:120])
    try:
        return payload["choices"][0]["message"]["content"] or ""
    except Exception:
        raise LLMError("模型返回格式异常：%s" % str(payload)[:200])


def png_bytes_to_data_url(png_bytes):
    """PNG 字节流转 OpenAI image_url 可用的 data URI（纯内存）。"""
    b64 = base64.b64encode(png_bytes).decode("ascii")
    return "data:image/png;base64," + b64


def build_chat_messages(turns, system_prompt="", max_image_turns=2):
    """把会话轮次规整成 OpenAI 多模态 messages；仅保留最近 N 轮附图载荷。"""
    messages = []
    sys_text = (system_prompt or "").strip()
    if sys_text:
        messages.append({"role": "system", "content": sys_text})

    turns = list(turns or [])
    image_indices = [
        idx for idx, turn in enumerate(turns)
        if turn.get("role") == "user" and (turn.get("image_urls") or [])
    ]
    keep_images = set(image_indices[-max(0, int(max_image_turns)):]) if max_image_turns else set()

    for idx, turn in enumerate(turns):
        role = turn.get("role")
        if role not in ("user", "assistant"):
            continue
        text = str(turn.get("text") or turn.get("content") or "")
        urls = list(turn.get("image_urls") or []) if role == "user" else []
        if urls and idx in keep_images:
            parts = [{"type": "text", "text": text.strip() or "请结合截图内容回答"}]
            for url in urls:
                parts.append({"type": "image_url", "image_url": {"url": url}})
            messages.append({"role": "user", "content": parts})
        else:
            if (urls or turn.get("image_count")) and not text.strip():
                cnt = len(urls) or int(turn.get("image_count") or 0)
                text = "[附图 ×%d]" % cnt
            messages.append({"role": role, "content": text})
    return messages


def _extract_stream_delta(chunk):
    if isinstance(chunk, dict) and chunk.get("error"):
        err = chunk["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise LLMError("模型返回错误：%s" % (msg or chunk))
    choices = (chunk or {}).get("choices") or []
    if not choices:
        return ""
    choice = choices[0] or {}
    delta = choice.get("delta")
    if isinstance(delta, dict):
        return delta.get("content") or ""
    msg = choice.get("message")
    if isinstance(msg, dict):
        return msg.get("content") or ""
    return ""


def chat_stream(cfg, messages, max_tokens=None, timeout=None, temperature=0.4,
                cancel_event=None, on_delta=None, session_id=""):
    """流式多模态对话：纯 urllib 读取 SSE，支持中途取消。"""
    p = resolve_chat_provider(cfg, session_id=session_id)
    if not p:
        raise LLMError("未配置对话 API Key（可在设置中填写，或配置 OpenCode 服务商）")
    chat_cfg = (cfg or {}).get("chat") or {}
    max_tokens = int(max_tokens or chat_cfg.get("max_tokens") or 2048)
    timeout = int(timeout or chat_cfg.get("timeout") or 60)
    req = _build_chat_request(
        p, messages, max_tokens=max_tokens, temperature=temperature, stream=True)

    chunks = []
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = ""
            try:
                ctype = (resp.headers.get("Content-Type") or "").lower()
            except Exception:
                ctype = ""
            if "application/json" in ctype:
                raw = resp.read().decode("utf-8", "replace")
                try:
                    payload = json.loads(raw)
                except Exception:
                    raise LLMError("接口返回非 JSON：%s" % raw[:120])
                if isinstance(payload, dict) and payload.get("error"):
                    err = payload["error"]
                    msg = err.get("message") if isinstance(err, dict) else str(err)
                    raise LLMError("模型返回错误：%s" % (msg or payload))
                try:
                    text = payload["choices"][0]["message"]["content"] or ""
                except Exception:
                    raise LLMError("模型返回格式异常：%s" % str(payload)[:200])
                if text and on_delta is not None:
                    on_delta(text)
                return text

            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise ChatCanceledError("已停止生成")
                raw_line = resp.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", "replace").strip()
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                payload_str = line[5:].strip()
                if payload_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload_str)
                except Exception:
                    continue
                piece = _extract_stream_delta(chunk)
                if piece:
                    chunks.append(piece)
                    if on_delta is not None:
                        on_delta(piece)
    except ChatCanceledError:
        raise
    except urllib.error.HTTPError as e:
        _raise_http_error(e)
    except urllib.error.URLError as e:
        _raise_url_error(e)
    except TimeoutError:
        raise LLMError("请求超时")

    if cancel_event is not None and cancel_event.is_set():
        raise ChatCanceledError("已停止生成")
    full = "".join(chunks)
    if not full.strip():
        raise LLMError("模型返回为空")
    return full


def chat(cfg, messages, max_tokens, timeout=None):
    chain = provider_chain(cfg)
    if not chain:
        raise LLMError("未配置 API Key（本地服务可留空）")
    timeout = timeout or cfg.get("timeout") or 15
    errors = []
    for p in chain:
        try:
            return _chat_one(p, messages, max_tokens, timeout)
        except LLMError as e:
            errors.append("%s：%s" % (p.get("provider"), e))
    raise LLMError("；".join(errors))


def parse_candidates(content, limit=3):
    if not content:
        return []
    text = content.strip()
    text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    lines = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        s = re.sub(r"^\s*(?:[-*•·]|\d+[.)、])\s*", "", s)
        s = s.strip().strip('"“”\'‘’`').strip()
        s = s.strip("*").strip()
        if not s:
            continue
        s = re.sub(r"^(?:translation|english|answer|译文|英文|翻译)\s*[:：]\s*", "", s, flags=re.I)
        if s:
            lines.append(s)
    out, seen = [], set()
    for s in lines:
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def translate_text(cfg, text, domain="general", force=False):
    """翻译并落本地缓存。force=True（Ctrl+Enter）跳过缓存重新请求。"""
    key = translate_cache_key(cfg, text, domain)
    cache = config_store.load_cache(config_store.TRANSLATE_CACHE_PATH)
    if not force:
        hit = config_store.cache_get(cache, key, config_store.CACHE_TTL)
        if isinstance(hit, list) and hit:
            return list(hit)
    messages = [
        {"role": "system", "content": build_translate_system(detect_direction(text), domain)},
        {"role": "user", "content": text},
    ]
    content = chat(cfg, messages, max_tokens=256)
    cands = parse_candidates(content, int(cfg.get("max_candidates") or 3))
    if not cands:
        raise LLMError("模型返回为空")
    cache[key] = {"ts": time.time(), "data": list(cands)}
    config_store.save_cache(config_store.TRANSLATE_CACHE_PATH, cache)
    return cands


def _normalize_detail(d):
    def strings(v):
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        return []

    examples = []
    for ex in d.get("examples") or []:
        if isinstance(ex, dict):
            en = str(ex.get("en") or "").strip()
            zh = str(ex.get("zh") or "").strip()
            if en or zh:
                examples.append({"en": en, "zh": zh})
        elif isinstance(ex, str) and ex.strip():
            examples.append({"en": ex.strip(), "zh": ""})
    return {
        "ipa": str(d.get("ipa") or "").strip(),
        "pos": strings(d.get("pos")),
        "senses": strings(d.get("senses")),
        "collocations": strings(d.get("collocations")),
        "examples": examples,
    }


def fetch_detail(cfg, word):
    content = chat(cfg, [
        {"role": "system", "content": DETAIL_SYSTEM},
        {"role": "user", "content": DETAIL_USER % word},
    ], max_tokens=700)
    s = content.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*```$", "", s)
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b <= a:
        raise LLMError("详情返回不是 JSON")
    try:
        data = json.loads(s[a:b + 1])
    except Exception:
        raise LLMError("详情 JSON 解析失败")
    if not isinstance(data, dict):
        raise LLMError("详情 JSON 结构异常")
    return _normalize_detail(data)


# ---------------------------------------------------------------- 截图逐行翻译
# 截图场景：一次请求翻译多行 OCR 文本，要求等长 JSON 数组；失败降级逐行。
# 只追加代码，不改动上面的既有函数。

SHOT_CACHE_TTL = 24 * 3600
SHOT_CACHE_LIMIT = 100
SHOT_CHUNK_SIZE = 8
_SHOT_CACHE_PREFIX = "shot"
_SHOT_LINES_RULE = (
    "本次是屏幕截图逐行翻译：输入是 JSON 对象 {\"lines\": [...]}，lines 是要翻译的文本行。"
    "请忽略上面关于单词返回多行候选的说明，改为：逐行翻译，只输出一个 JSON 字符串数组，"
    "数组长度必须与输入行数完全一致；不要合并、拆分、增删行；纯数字或纯符号行原样返回；"
    "不要输出解释、编号、代码块或任何数组之外的内容。"
    "中文单字若是量词或表格标签（如“行”“位”“个”“条”“页”“列”），"
    "必须结合上下文译成对应英文（如 行→rows、位→items/positions），不要原样保留汉字。"
)


class UnalignedError(LLMError):
    """批量译文与原文行数不一致，且逐行降级仍然失败。

    text 保存模型返回的整段译文，UI 可在标红的「未对齐」卡片里直接展示。
    """

    def __init__(self, message, text=""):
        super(UnalignedError, self).__init__(message)
        self.text = text or ""


def _line_text(value):
    text = getattr(value, "text", value)
    return str(text or "")


def _strip_fence(content):
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_json_array(content):
    """尽量把模型输出解析成字符串数组；失败返回 None。"""
    text = _strip_fence(content)
    if not text:
        return None
    decoder = json.JSONDecoder()
    pos = text.find("[")
    while pos >= 0:
        try:
            candidate, _ = decoder.raw_decode(text, pos)
        except Exception:
            candidate = None
        if (isinstance(candidate, list) and candidate
                and all(isinstance(item, (str, int, float, bool)) for item in candidate)):
            return [str(item).strip() for item in candidate]
        pos = text.find("[", pos + 1)
    return None


def _unaligned_text(content):
    parsed = _parse_json_array(content)
    if parsed:
        return "\n".join(parsed)
    return _strip_fence(content)


# 模型偶尔会把“原文似乎被截断 / 以下是译文”这类自述塞进数组元素。
# 这类文本不是译文，绘图时会盖在原文上造成串字，识别到就回退原文。
_META_TRANSLATION_MARKERS = (
    "the text appears",
    "based on what's given",
    "based on the given",
    "here's the translation",
    "here is the translation",
    "the provided text appears",
    "the provided url",
    "as an ai",
    "i only translate",
    "以下是翻译",
    "以下是译文",
    "这段文字似乎",
)


def _is_meta_translation(source, value):
    """判断 value 是否是模型自述而非译文；是则调用方应回退原文。"""
    text = str(value or "").strip()
    if not text:
        return False
    head = text.casefold()[:200]
    source_text = str(source or "").casefold()
    for marker in _META_TRANSLATION_MARKERS:
        if marker in head and marker not in source_text:
            return True
    return False


def _clean_shot_values(sources, values):
    """把混进译文数组的模型自述替换回原文，保持数组等长。"""
    cleaned = []
    for source, value in zip(sources, values):
        text = str(value or "")
        if _is_meta_translation(source, text):
            text = source
        cleaned.append(text)
    return cleaned


def _translate_one_line(cfg, text, direction, domain):
    system = build_translate_system(direction, domain) + (
        "\n本次只翻译一行屏幕文本，只输出这一行的译文，不要 JSON、不要编号、不要解释；"
        "如果原文是纯数字或符号，原样输出。"
    )
    content = chat(cfg, [
        {"role": "system", "content": system},
        {"role": "user", "content": text},
    ], max_tokens=256)
    value = _strip_fence(content)
    lines = [row.strip() for row in value.splitlines() if row.strip()]
    if not lines:
        return ""
    return " / ".join(lines)


def _translate_each_line(cfg, texts, direction, domain, cancel_event=None):
    """逐行并发（2 路）降级翻译；任何一行失败或被取消返回 None。"""
    from concurrent.futures import ThreadPoolExecutor

    def work(item):
        if cancel_event is not None and cancel_event.is_set():
            return ""
        try:
            return _translate_one_line(cfg, item, direction, domain)
        except LLMError:
            raise
        except Exception as e:
            raise LLMError("逐行翻译失败：%s" % e)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(work, texts))
    if cancel_event is not None and cancel_event.is_set():
        return None
    if len(results) != len(texts) or any(not item for item in results):
        return None
    return results


def _is_fatal_llm_error(err):
    """鉴权/配置缺失等致命错误无需切小块重试。"""
    msg = str(err or "")
    return any(tag in msg for tag in ("未配置 API Key", "（401）", "（403）"))


def _request_batch_json(cfg, payload, direction, domain, cancel_event=None):
    """请求整批等长 JSON 数组；解析或行数不齐时重试一次，返回 (list|None, last_content, error|None)。"""
    system = build_translate_system(direction, domain) + "\n" + _SHOT_LINES_RULE
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps({"lines": payload}, ensure_ascii=False)},
    ]
    last_content = ""
    for attempt in range(2):
        if cancel_event is not None and cancel_event.is_set():
            return None, last_content, None
        try:
            last_content = chat(cfg, messages, max_tokens=min(4096, max(256, 64 * len(payload))))
        except LLMError as err:
            if _is_fatal_llm_error(err):
                raise
            return None, last_content, err
        parsed = _parse_json_array(last_content)
        if parsed is not None and len(parsed) == len(payload):
            return parsed, last_content, None
        if attempt == 0:
            messages = messages + [
                {"role": "assistant", "content": last_content[:2000]},
                {"role": "user", "content":
                    "输出不是与输入等长的 JSON 字符串数组。请只输出 JSON 数组，"
                    "元素个数必须为 %d。" % len(payload)},
            ]
    return None, last_content, None


def _translate_chunk_fallback(cfg, payload, direction, domain, cancel_event=None):
    """大批量失败后按 SHOT_CHUNK_SIZE 分块，仅失败的块再降级逐行。"""
    out = []
    for start in range(0, len(payload), SHOT_CHUNK_SIZE):
        if cancel_event is not None and cancel_event.is_set():
            return None
        chunk = payload[start:start + SHOT_CHUNK_SIZE]
        translated, last_content, err = _request_batch_json(
            cfg, chunk, direction, domain, cancel_event=cancel_event)
        if cancel_event is not None and cancel_event.is_set():
            return None
        if translated is None:
            if err is not None:
                raise err
            translated = _translate_each_line(
                cfg, chunk, direction, domain, cancel_event=cancel_event)
            if cancel_event is not None and cancel_event.is_set():
                return None
            if translated is None:
                raise UnalignedError(
                    "译文与原文行数不一致，请重试", text=_unaligned_text(last_content))
        out.extend(translated)
    return out


def translate_lines(cfg, lines, direction="auto", domain="general", force=False,
                    cancel_event=None) -> list[str]:
    """把多行 OCR 文本翻译成等长译文列表。

    - 纯数字 / 纯符号行不请求模型，原样回填；
    - 先请求等长 JSON 数组，解析失败重试一次；大批量失败先按 8 行分块，仍不符再逐行降级（并发 2）；
    - 逐行仍失败抛 UnalignedError，text 为最后一次批量返回的整段译文；
    - 成功结果按 shot|<model>|<domain>|<direction>|<拼接文本> 缓存到独立 shot_cache.json（24h / 100 条）。
    """
    texts = [_line_text(item) for item in (lines or [])]
    if not texts:
        return []
    cfg = cfg or {}
    direction = (direction or "auto").strip()
    if direction == "auto":
        direction = detect_direction("\n".join(texts))
    if direction not in TRANSLATE_DIRECTIONS:
        raise ValueError("未知翻译方向：%s" % direction)
    domain = domain or "general"

    result = list(texts)
    pending = [index for index, text in enumerate(texts) if is_translatable(text)]
    if not pending:
        return result
    payload = [texts[index] for index in pending]

    cache_key = "%s|%s|%s|%s|%s" % (
        _SHOT_CACHE_PREFIX,
        cfg.get("model") or "",
        domain,
        direction,
        "\n".join(payload),
    )
    cache = config_store.load_cache(config_store.SHOT_CACHE_PATH)
    if not force:
        hit = config_store.cache_get(cache, cache_key, SHOT_CACHE_TTL)
        if isinstance(hit, list) and len(hit) == len(payload):
            for index, value in zip(pending, _clean_shot_values(payload, hit)):
                result[index] = str(value)
            return result

    translated, last_content, err = _request_batch_json(
        cfg, payload, direction, domain, cancel_event=cancel_event)
    if cancel_event is not None and cancel_event.is_set():
        return result

    if translated is None:
        if len(payload) > SHOT_CHUNK_SIZE:
            translated = _translate_chunk_fallback(
                cfg, payload, direction, domain, cancel_event=cancel_event)
        else:
            if err is not None:
                raise err
            translated = _translate_each_line(
                cfg, payload, direction, domain, cancel_event=cancel_event)
        if cancel_event is not None and cancel_event.is_set():
            return result
        if translated is None:
            raise UnalignedError("译文与原文行数不一致，请重试", text=_unaligned_text(last_content))

    translated = _clean_shot_values(payload, translated)
    for index, value in zip(pending, translated):
        result[index] = value
    cache[cache_key] = {"ts": time.time(), "data": list(translated)}
    config_store.save_cache(config_store.SHOT_CACHE_PATH, cache,
                            ttl=SHOT_CACHE_TTL, limit=SHOT_CACHE_LIMIT)
    return result
