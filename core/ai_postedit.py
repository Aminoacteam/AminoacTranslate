"""可选 AI 语境润色后编辑模块（纯标准库 urllib.request，零额外依赖）。

采用「规则锚定 + LLM 后编辑（Grounded Post-Editing）」架构：
- 把确定性规则引擎生成的初译草稿 + 逐词词典锚点/多候选列表打包成结构化提示词；
- 强约束大模型严禁篡改专名与词典既定释义，仅负责同音词消歧、一词多义择优与汉语语序润色；
- 兼容任意 OpenAI Chat Completions 接口（本地 Ollama / LM Studio / DeepSeek / OpenAI / 通义千问等）。
"""
import json
import os
import re
import urllib.error
import urllib.request

from .translate import (
    SALOYE_STYLE,
    is_saloye_style,
    reverse_aminoac_to_pinyin,
    reverse_breakdown,
)

DEFAULT_AI_CONFIG = {
    "enabled": False,
    "preset": "ollama",
    "base_url": "http://localhost:11434/v1",
    "api_key": "",
    "model": "qwen2.5:3b",
    "timeout": 25,
}

AI_PRESETS = {
    "ollama": {
        "label": "Ollama 本地（免费离线）",
        "base_url": "http://localhost:11434/v1",
        "model": "qwen2.5:3b",
    },
    "lmstudio": {
        "label": "LM Studio 本地",
        "base_url": "http://localhost:1234/v1",
        "model": "local-model",
    },
    "deepseek": {
        "label": "DeepSeek API",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
    },
    "openai": {
        "label": "OpenAI API",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "custom": {
        "label": "自定义 OpenAI 兼容接口",
        "base_url": "",
        "model": "",
    },
}


def normalize_ai_config(raw: dict = None) -> dict:
    """规范化并兜底 AI 润色配置字典。"""
    merged = dict(DEFAULT_AI_CONFIG)
    if isinstance(raw, dict):
        if "enabled" in raw:
            merged["enabled"] = bool(raw["enabled"])
        if raw.get("preset") in AI_PRESETS:
            merged["preset"] = raw["preset"]
        for key in ("base_url", "api_key", "model"):
            if key in raw and isinstance(raw[key], str):
                merged[key] = raw[key].strip()
        if "timeout" in raw:
            try:
                merged["timeout"] = max(5, min(120, int(raw["timeout"])))
            except (TypeError, ValueError):
                pass
    return merged


def resolve_api_key(ai_config: dict) -> str:
    """优先使用配置中的 API Key，留空时自动回退环境变量 AMINOAC_AI_API_KEY / OPENAI_API_KEY。"""
    cfg_key = (ai_config or {}).get("api_key", "").strip()
    if cfg_key:
        return cfg_key
    return (
        os.environ.get("AMINOAC_AI_API_KEY", "").strip()
        or os.environ.get("OPENAI_API_KEY", "").strip()
    )


def _chat_completions_url(base_url: str) -> str:
    clean = (base_url or "").strip().rstrip("/")
    if not clean:
        raise ValueError("AI 接口地址（Base URL）不能为空")
    if not clean.startswith(("http://", "https://")):
        raise ValueError("AI 接口地址必须以 http:// 或 https:// 开头")
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def build_postedit_messages(
    source_text: str,
    draft_zh: str,
    tone_style=None,
    custom_dict: dict = None,
    options: dict = None,
) -> list[dict]:
    """构建带词典锚点与多候选约束的 AI 后编辑提示词消息列表。"""
    saloye_mode = is_saloye_style(tone_style)
    lang_name = "撒罗耶语（Saloye，OVS/SOV 层累古语）" if saloye_mode else "阿米诺斯语（Aminoac，汉语拼音倒写语）"
    rows = reverse_breakdown(
        source_text,
        tone_style=tone_style,
        custom_dict=custom_dict,
        options=options,
        top_k=5,
    )

    glossary_lines: list[str] = []
    for r in rows:
        if r.get("source") == "punct" or r.get("is_newline"):
            continue
        word = r.get("word", "")
        res = r.get("result", "")
        src = r.get("source", "")
        cands = r.get("candidates") or [res]
        alt = [c for c in cands if c != res]
        if src in ("dict", "am_core", "sl_op", "sl_ot", "sl_tb", "sl_mc", "sl_ar", "sl_loan", "sl_lex", "sl_derived"):
            lock_tag = "词典锚点"
        elif src == "ascii":
            lock_tag = "原样保留"
        else:
            lock_tag = "拼音候选"
        line = f"- {word} [{lock_tag}]: {res}"
        if alt:
            line += f"（备选: {' / '.join(alt[:4])}）"
        glossary_lines.append(line)

    glossary_block = "\n".join(glossary_lines[:60]) if glossary_lines else "（无逐词标注）"

    system_prompt = (
        "你是阿米诺斯语与撒罗耶语到现代/古典汉语的精准译文校对专家。"
        "你必须严格遵守以下规则：\n"
        "1. 所有标记为「词典锚点」和「原样保留」的专名、数字、时间、编号必须原样保留其词典义项，绝不编造或改写专名；\n"
        "2. 对标记为「拼音候选」或存在「备选」的多义词，结合上下文语义、语法搭配与文体（诗文/日常）择优选取最贴切的汉字或义项；\n"
        "3. 在忠实原意的前提下微调语序，使其成为通顺自然的汉语；\n"
        "4. 只输出最终校对后的汉语译文正文，不要输出任何解释、前缀、引号包裹或 Markdown 代码块。"
    )
    user_prompt = (
        f"源语言：{lang_name}\n"
        f"原文：{source_text.strip()}\n"
        f"规则引擎初译：{draft_zh.strip()}\n\n"
        f"逐词锚点与候选参考：\n{glossary_block}\n\n"
        "请直接输出校对后的最终汉语译文："
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _clean_llm_output(raw_text: str) -> str:
    text = (raw_text or "").strip()
    # 剥离部分思考模型偶发的 <think>...</think> 推理块
    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    # 剥离偶发 Markdown 代码块或整段首尾引号
    if text.startswith("```") and text.endswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2:
            text = "\n".join(lines[1:-1]).strip()
    if len(text) >= 2 and (
        (text[0] == '"' and text[-1] == '"')
        or (text[0] == "“" and text[-1] == "”")
    ):
        text = text[1:-1].strip()
    return text


def call_openai_compatible_chat(
    messages: list[dict],
    ai_config: dict,
    max_tokens: int = 1024,
    temperature: float = 0.15,
) -> str:
    """使用纯标准库向 OpenAI 兼容端点（含本地 Ollama）发送非流式对话请求。"""
    cfg = normalize_ai_config(ai_config)
    url = _chat_completions_url(cfg["base_url"])
    model = cfg["model"].strip()
    if not model:
        raise ValueError("AI 模型名称（Model）不能为空")

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "AminoacTranslate-Client",
    }
    api_key = resolve_api_key(cfg)
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_detail = ""
        try:
            err_detail = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        raise RuntimeError(f"AI 接口返回 HTTP {exc.code}：{err_detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接 AI 接口（请确认服务已启动或网络畅通）：{exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError(f"AI 接口请求超时（>{cfg['timeout']}s）") from exc

    try:
        data = json.loads(body)
        content = data["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"AI 接口响应格式无效：{body[:160]}") from exc

    cleaned = _clean_llm_output(content)
    if not cleaned:
        raise RuntimeError("AI 接口返回了空译文")
    return cleaned


def postedit_translation(
    source_text: str,
    draft_zh: str = None,
    tone_style=None,
    ai_config: dict = None,
    custom_dict: dict = None,
    options: dict = None,
) -> str:
    """对阿米诺斯语或撒罗耶语的规则初译执行带词典锚点约束的 AI 语境润色。"""
    if not source_text or not source_text.strip():
        return ""
    draft = (
        draft_zh.strip()
        if draft_zh and draft_zh.strip()
        else reverse_aminoac_to_pinyin(
            source_text, tone_style=tone_style, custom_dict=custom_dict, options=options
        )
    )
    messages = build_postedit_messages(
        source_text=source_text,
        draft_zh=draft,
        tone_style=tone_style,
        custom_dict=custom_dict,
        options=options,
    )
    return call_openai_compatible_chat(messages, ai_config=ai_config or DEFAULT_AI_CONFIG)


def test_ai_connection(ai_config: dict) -> str:
    """发送极简连通性测试请求，验证 Base URL / Model / API Key 是否可用。"""
    reply = call_openai_compatible_chat(
        [{"role": "user", "content": "请仅回复：OK"}],
        ai_config=ai_config,
        max_tokens=16,
        temperature=0.0,
    )
    return reply
