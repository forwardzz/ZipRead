# -*- coding: utf-8 -*-
"""大模型调用与提示词：翻译、候选解析、详情生成。"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import config_store
from config_store import translate_cache_key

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


# ---------------------------------------------------------------- 模型调用

def _chat_one(p, messages, max_tokens, timeout):
    url = p["base_url"].rstrip("/") + "/chat/completions"
    body = {
        "model": p["model"],
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
    }
    body.update(p.get("params") or {})
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "OpenAI/Python 1.0",
    }
    if p.get("api_key"):
        headers["Authorization"] = "Bearer " + p["api_key"]
    headers.update(p.get("extra_headers") or {})
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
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
        raise LLMError("HTTP %s：%s" % (e.code, snippet or e.reason))
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise LLMError("请求超时")
        raise LLMError("网络错误：%s" % (reason,))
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
