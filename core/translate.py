import csv
import json
import os
import re
import sys
import unicodedata

import jieba
from pypinyin import Style, pinyin

from .saloye import (
    SALOYE_LEXICON,
    SALOYE_POS_LABELS,
    SALOYE_SOURCE_LABELS,
    _PURE_NUMERIC_RE,
    _SALOYE_ATOMIC_RE,
    get_saloye_inverse_info,
    get_saloye_pos,
    is_valid_mandarin_pinyin,
    restore_saloye_clause,
    reverse_saloye_token,
    saloye_to_ipa,
    tokenize_for_saloye,
    translate_saloye_clause,
    translate_saloye_token,
)

# Determine project root (AminoacTranslate)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ToneStyle:
    def __init__(self, name, pypinyin_style, description="", is_saloye: bool = False):
        self.name = name
        self.pypinyin_style = pypinyin_style
        self.description = description
        self.is_saloye = is_saloye


def is_saloye_style(style) -> bool:
    """判断给定风格是否为撒罗耶语模式。"""
    return bool(getattr(style, "is_saloye", False))


TONE_STYLES = [
    ToneStyle("古韵", Style.TONE, "保留声调符号，如 nǐ"),
    ToneStyle("音韵", Style.TONE2, "用数字表示声调，如 ni3"),
    ToneStyle("无声调", Style.NORMAL, "移除所有声调符号，如 ni"),
    ToneStyle("撒罗耶语", Style.NORMAL, "古波斯/突厥/汉唐层累词典 + 归正正字法与宽式 IPA", is_saloye=True),
]

AMINOAC_TONE_STYLES = [s for s in TONE_STYLES if not s.is_saloye]
SALOYE_STYLE = next(s for s in TONE_STYLES if s.is_saloye)


def _bundled_custom_dict_path() -> str:
    candidates = [
        os.path.join(PROJECT_ROOT, "Aminoac", "custom_dict.json"),
        os.path.join(PROJECT_ROOT, "custom_dict.json"),
    ]
    return next((p for p in candidates if os.path.exists(p)), candidates[0])


def get_custom_dict_path(file_path=None) -> str:
    """返回自定义词典的读写路径（移动端/打包 EXE 使用可写目录，源码使用 Aminoac/custom_dict.json）。"""
    if file_path is not None:
        return file_path
    app_storage = os.environ.get("FLET_APP_STORAGE_DATA")
    if app_storage:
        return os.path.join(app_storage, "custom_dict.json")
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "custom_dict.json")
    return _bundled_custom_dict_path()


def load_custom_dict(file_path=None):
    """加载自定义翻译字典并更新 jieba 词典。"""
    resolved = get_custom_dict_path(file_path)
    if file_path is None and not os.path.exists(resolved):
        resolved = _bundled_custom_dict_path()

    try:
        if os.path.exists(resolved):
            with open(resolved, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return {}
            for word in data.keys():
                if isinstance(word, str) and word.strip():
                    jieba.add_word(word)
            return data
        return {}
    except Exception:
        return {}


CUSTOM_TRANSLATION_DICT = load_custom_dict()


def save_custom_dict(custom_dict: dict, file_path=None) -> str:
    """保存自定义词典到 JSON 文件并同步更新内存词典与 jieba 分词词库。"""
    cleaned = {
        str(k).strip(): str(v).strip()
        for k, v in custom_dict.items()
        if str(k).strip()
    }
    target = get_custom_dict_path(file_path)
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=4)

    # 仅在修改默认词典路径时原地同步全局 CUSTOM_TRANSLATION_DICT
    if file_path is None:
        removed_words = set(CUSTOM_TRANSLATION_DICT.keys()) - set(cleaned.keys())
        for word in removed_words:
            try:
                jieba.del_word(word)
            except Exception:
                pass
        CUSTOM_TRANSLATION_DICT.clear()
        CUSTOM_TRANSLATION_DICT.update(cleaned)

    for word in cleaned.keys():
        jieba.add_word(word)
    return target


def reload_custom_dict(file_path=None) -> dict:
    """重新从磁盘加载自定义词典；默认路径下原地更新全局字典。"""
    fresh = load_custom_dict(file_path)
    if file_path is None:
        CUSTOM_TRANSLATION_DICT.clear()
        CUSTOM_TRANSLATION_DICT.update(fresh)
        return CUSTOM_TRANSLATION_DICT
    return fresh


def export_custom_dict(output_path: str, custom_dict: dict = None) -> str:
    """导出自定义词典为 JSON 或 CSV（UTF-8-SIG 兼容 Excel）。"""
    active = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    ext = os.path.splitext(output_path)[1].lower()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    if ext == ".csv":
        with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["关键词", "译文"])
            for k, v in active.items():
                writer.writerow([k, v])
    else:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(active, f, ensure_ascii=False, indent=4)
    return output_path


def import_custom_dict(file_path: str, merge: bool = True, target_path=None) -> dict:
    """从 JSON 或 CSV 导入自定义词典（支持合并或覆盖），返回最终词典。"""
    ext = os.path.splitext(file_path)[1].lower()
    incoming = {}
    if ext == ".csv":
        with open(file_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            for row_idx, row in enumerate(reader):
                if len(row) < 2:
                    continue
                key, val = row[0].strip(), row[1].strip()
                if not key:
                    continue
                if row_idx == 0 and key.lower() in ("关键词", "key", "word", "source"):
                    continue
                incoming[key] = val
    else:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("词典 JSON 必须是键值对对象")
        incoming = {str(k).strip(): str(v).strip() for k, v in data.items() if str(k).strip()}

    base = dict(CUSTOM_TRANSLATION_DICT) if (merge and target_path is None) else (
        load_custom_dict(target_path) if merge else {}
    )
    base.update(incoming)
    save_custom_dict(base, file_path=target_path)
    return base

DEFAULT_TRANSLATION_OPTIONS = {
    "reverse_word_order": True,
    "reverse_sentence_order": True,
    "keep_ascii": False,
    "auto_capitalize": True,
    "trim_punct_space": False,
    "normalize_ascii_punct": False,
    "pinyin_to_hanzi": True,
}

_PUNCT_ONLY_RE = re.compile(r"^[\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"'‘’—…·\-]+$")
_ASCII_ONLY_RE = re.compile(r"^[A-Za-z0-9_@#%&+\-*/=<>'\"`~^|]+$")
_SENTENCE_SPLIT_RE = re.compile(r"[^。！？!?\n]+(?:[。！？!?]+|$)")
_SENTENCE_TAIL_RE = re.compile(r"^(.*?)([。！？!?]*)$")
_SALOYE_CLAUSE_SPLIT_RE = re.compile(r"((?:[，,；;：、]|(?<!\d):(?!\d))+)")
_SALOYE_REV_SENTENCE_SPLIT_RE = re.compile(
    r"(?:[^。！？!?.\n]|\.(?=\d)|(?<!\w)\.(?=[a-z]{2,5}\b)|\.\.\.|(?<=\bSt)\.)+(?:[。！？!?]+|(?<!\bSt)\.(?!\d|\.|(?<!\w\.)[a-z]{2,5}\b)|$)"
)
_SALOYE_REV_SENTENCE_TAIL_RE = re.compile(r"^(.*?)([。！？!?]+|(?<!\bSt)\.(?!\d|\.|[a-z]{2,5}\b)|)$")
_CN_TO_ASCII_PUNCT = str.maketrans(
    {
        "，": ",",
        "。": ".",
        "！": "!",
        "？": "?",
        "；": ";",
        "：": ":",
        "、": ",",
        "（": "(",
        "）": ")",
        "【": "[",
        "】": "]",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
    }
)
_SPACE_AFTER_CN_PUNCT_RE = re.compile(r"([，；：、。！？（）【】])\s+")


_BRACKET_SWAP_MAP = str.maketrans(
    {
        "（": "）",
        "）": "（",
        "(": ")",
        ")": "(",
        "[": "]",
        "]": "[",
        "【": "】",
        "】": "【",
        "{": "}",
        "}": "{",
        "《": "》",
        "》": "《",
        "〈": "〉",
        "〉": "〈",
        "「": "」",
        "」": "「",
        "『": "』",
        "』": "『",
        "“": "”",
        "”": "“",
        "‘": "’",
        "’": "‘",
    }
)
_OPEN_BRACKETS = set("（([【{《〈「『“‘")
_CLOSE_BRACKETS = set("）)]】}》〉」』”’")


def _swap_paired_brackets(token: str) -> str:
    """反转词序时同步翻转成对的括号与引号方向，避免出现 ）内容（。"""
    return token.translate(_BRACKET_SWAP_MAP)


def _join_tokens_smart(tokens) -> str:
    """智能拼接分词与标点：不在左括号后、右括号前或常规标点前插入多余空格。"""
    parts = []
    prev_tok = ""
    for tok in tokens:
        if not parts:
            parts.append(tok)
        elif _PUNCT_ONLY_RE.match(tok) and not (tok and tok[0] in _OPEN_BRACKETS):
            parts.append(tok)
        elif prev_tok and prev_tok[-1] in _OPEN_BRACKETS:
            parts.append(tok)
        else:
            parts.append(" " + tok)
        prev_tok = tok
    return "".join(parts).strip()


def _apply_punct_options(text: str, opts: dict) -> str:
    if opts.get("trim_punct_space"):
        text = _SPACE_AFTER_CN_PUNCT_RE.sub(r"\1", text)
    if opts.get("normalize_ascii_punct"):
        text = text.translate(_CN_TO_ASCII_PUNCT)
    return text


def _normalize_options(options=None) -> dict:
    merged = dict(DEFAULT_TRANSLATION_OPTIONS)
    if options:
        merged.update(options)
    return merged


def clean_pinyin(pinyin_str: str, style: ToneStyle) -> str:
    """按拼音风格标准化拼音文本。"""
    if style.pypinyin_style == Style.NORMAL:
        cleaned = []
        for char in pinyin_str:
            if char == " ":
                cleaned.append(char)
                continue
            normalized = unicodedata.normalize("NFD", char)
            for c in normalized:
                if not unicodedata.combining(c):
                    cleaned.append(c)
        return "".join(cleaned).lower().replace("ü", "v")
    if style.pypinyin_style == Style.TONE2:
        return re.sub(r"\s+", " ", pinyin_str.lower()).strip().replace("ü", "v")
    return pinyin_str.replace("ü", "v")


def _translate_token(word: str, tone_style: ToneStyle, custom_dict: dict, keep_ascii: bool = False) -> str:
    """翻译单个分词：自定义词典直接命中返回，标点（及可选英文/数字）原样保留，其余转拼音并倒序。"""
    if word in custom_dict:
        return str(custom_dict[word])
    if _PUNCT_ONLY_RE.match(word):
        return word
    if keep_ascii and _ASCII_ONLY_RE.match(word):
        return word
    pys = pinyin(word, style=tone_style.pypinyin_style)
    py_str = "".join(p[0] for p in pys)
    cleaned = clean_pinyin(py_str, tone_style)
    return cleaned[::-1]


def _capitalize_sentences(text: str) -> str:
    if not text:
        return ""
    chars = list(text)
    n = len(chars)
    capitalize_next = True
    in_html_tag = False
    for i, c in enumerate(chars):
        if c == "<" and i + 1 < n and (chars[i + 1].isalpha() or chars[i + 1] == "/"):
            in_html_tag = True
            continue
        if c == ">":
            in_html_tag = False
            continue
        if in_html_tag:
            continue
        if c.isalpha() and capitalize_next:
            chars[i] = c.upper()
            capitalize_next = False
        elif c in ("。", "！", "!", "？", "?"):
            capitalize_next = True
        elif c == ".":
            prev_is_digit = i > 0 and chars[i - 1].isdigit()
            next_is_digit = i + 1 < n and chars[i + 1].isdigit()
            is_ellipsis = (i > 0 and chars[i - 1] == ".") or (i + 1 < n and chars[i + 1] == ".")
            is_file_ext = (
                (i == 0 or chars[i - 1].isspace())
                and i + 1 < n
                and chars[i + 1].islower()
            )
            if not (prev_is_digit and next_is_digit) and not is_ellipsis and not is_file_ext:
                capitalize_next = True
    return "".join(chars)


def _tokenize_with_custom_dict(text: str, active_dict: dict) -> list:
    """分词并优先按最长匹配切出自定义词典中的多字词条（兼容含间隔号 `·` 的人名专名）。"""
    multi_keys = sorted(
        (k for k in active_dict.keys() if isinstance(k, str) and len(k) >= 2),
        key=len,
        reverse=True,
    )
    if not multi_keys:
        return [w for w in jieba.cut(text, cut_all=False) if w.strip()]
    pattern = re.compile("(" + "|".join(re.escape(k) for k in multi_keys) + ")")
    tokens = []
    for part in pattern.split(text):
        if not part:
            continue
        if part in active_dict:
            tokens.append(part)
        else:
            tokens.extend(w for w in jieba.cut(part, cut_all=False) if w.strip())
    return tokens


def reverse_pinyin_translation(
    chinese_text: str, tone_style: ToneStyle, custom_dict=None, options=None
) -> str:
    if not chinese_text:
        return ""
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    if chinese_text in active_dict:
        return str(active_dict[chinese_text])

    if is_saloye_style(tone_style):
        if chinese_text in SALOYE_LEXICON:
            word_out = SALOYE_LEXICON[chinese_text][0]
            if opts["auto_capitalize"] and word_out:
                return word_out[0].upper() + word_out[1:]
            return word_out
        trailing_ellipsis = ""
        body = chinese_text
        if body.endswith("……"):
            body = body[:-2].rstrip()
            trailing_ellipsis = "..."
        elif body.endswith("..."):
            body = body[:-3].rstrip()
            trailing_ellipsis = "..."
        words = tokenize_for_saloye(body, active_dict)
        translated_parts = translate_saloye_clause(
            words,
            custom_dict=active_dict,
            keep_ascii=opts["keep_ascii"],
            reverse_word_order=opts["reverse_word_order"],
            bracket_swapper=_swap_paired_brackets,
        )
        out = _join_tokens_smart(translated_parts) + trailing_ellipsis
        out = out.translate(_CN_TO_ASCII_PUNCT)
        if opts["auto_capitalize"] and out:
            return out[0].upper() + out[1:]
        return out
    else:
        words = _tokenize_with_custom_dict(chinese_text, active_dict)
        translated_parts = [
            _translate_token(word, tone_style, active_dict, keep_ascii=opts["keep_ascii"])
            for word in words
        ]
    if opts["reverse_word_order"]:
        translated_parts = [_swap_paired_brackets(tok) for tok in translated_parts[::-1]]
    out = _join_tokens_smart(translated_parts)
    if opts["auto_capitalize"] and out:
        return out[0].upper() + out[1:]
    return out


def translate_with_punctuation(
    text: str, tone_style: ToneStyle, custom_dict=None, options=None
) -> str:
    if not text or not text.strip():
        return ""
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    saloye_mode = is_saloye_style(tone_style)

    split_re = _SALOYE_REV_SENTENCE_SPLIT_RE if saloye_mode else _SENTENCE_SPLIT_RE
    tail_re = _SALOYE_REV_SENTENCE_TAIL_RE if saloye_mode else _SENTENCE_TAIL_RE
    matches = split_re.findall(text)
    sentences = [match.strip() for match in matches if match.strip()]
    if not sentences:
        return reverse_pinyin_translation(text.strip(), tone_style, active_dict, options=opts)

    processed_sentences = []
    for sentence in sentences:
        tail_match = tail_re.match(sentence)
        if tail_match:
            content, delimiter = tail_match.group(1), tail_match.group(2)
        else:
            content, delimiter = sentence, ""

        if saloye_mode:
            # 撒罗耶语按分句（逗号/分号/冒号/顿号）保持句序，仅在分句内部执行 OVS 倒序
            clause_pieces = _SALOYE_CLAUSE_SPLIT_RE.split(content)
            clause_out = []
            idx = 0
            while idx < len(clause_pieces):
                clause_body = clause_pieces[idx].strip()
                clause_delim = (
                    clause_pieces[idx + 1] if idx + 1 < len(clause_pieces) else ""
                )
                idx += 2
                if clause_body:
                    words = tokenize_for_saloye(clause_body, active_dict)
                    tokens = translate_saloye_clause(
                        words,
                        custom_dict=active_dict,
                        keep_ascii=opts["keep_ascii"],
                        reverse_word_order=opts["reverse_word_order"],
                        bracket_swapper=_swap_paired_brackets,
                    )
                    rendered = _join_tokens_smart(tokens).translate(_CN_TO_ASCII_PUNCT)
                else:
                    rendered = ""
                norm_delim = clause_delim.replace("……", "...").translate(_CN_TO_ASCII_PUNCT)
                if rendered or norm_delim:
                    clause_out.append(rendered + norm_delim)
            sentence_text = " ".join(c for c in clause_out if c).strip()
            delimiter = delimiter.replace("……", "...").translate(_CN_TO_ASCII_PUNCT)
        else:
            words = _tokenize_with_custom_dict(content, active_dict)
            ordered_words = words[::-1] if opts["reverse_word_order"] else words
            tokens = [
                _swap_paired_brackets(
                    _translate_token(word, tone_style, active_dict, keep_ascii=opts["keep_ascii"])
                )
                if opts["reverse_word_order"]
                else _translate_token(word, tone_style, active_dict, keep_ascii=opts["keep_ascii"])
                for word in ordered_words
                if not word.isspace()
            ]
            sentence_text = _join_tokens_smart(tokens)
        processed_sentences.append(sentence_text + delimiter)

    if opts["reverse_sentence_order"] and not saloye_mode:
        processed_sentences.reverse()
    result = " ".join(s for s in processed_sentences if s).strip()
    if opts["auto_capitalize"]:
        result = _capitalize_sentences(result)
    return _apply_punct_options(result, opts)


def translate_paragraphs(
    text: str, tone_style: ToneStyle, custom_dict=None, options=None
) -> str:
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    paragraphs = text.split("\n")
    translated_paragraphs = []
    for paragraph in paragraphs:
        stripped = paragraph.strip()
        if stripped:
            translated_paragraphs.append(
                translate_with_punctuation(stripped, tone_style, active_dict, options=opts)
            )
    return "\n".join(translated_paragraphs)


def detect_and_translate(
    text: str, tone_style: ToneStyle, custom_dict=None, options=None
) -> str:
    if not text or not text.strip():
        return ""
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    if "\n" in text.strip():
        return translate_paragraphs(text, tone_style, active_dict, options=opts)
    if re.search(r"[。！？!?.,，；;：:、]", text):
        return translate_with_punctuation(text, tone_style, active_dict, options=opts)
    return reverse_pinyin_translation(text.strip(), tone_style, active_dict, options=opts)


_REVERSE_TOKEN_RE = re.compile(
    _SALOYE_ATOMIC_RE.pattern
    + r"|\.\.\.|[，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"'‘’—…·]+|[^\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"'‘’—…·]+"
)
_SALOYE_REVERSE_TOKEN_RE = re.compile(
    _SALOYE_ATOMIC_RE.pattern
    + r"|\.\.\.|[A-Za-z][A-Za-z']*|[0-9]+(?:\.[0-9]+)?|[，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"‘’—…·]+|[^\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"‘’—…·]+"
)

# 按文件 mtime 缓存内置阿米诺斯核心词典（dicts/aminoac.json），UI 增删后自动热生效
_AMINOAC_CORE_CACHE = {"path": None, "mtime": None, "data": {}}
_SPECIAL_MULTI_CACHE = {"key": None, "regex": None}


def _get_bundled_aminoac_dict() -> dict:
    """读取内置阿米诺斯核心词典 dicts/aminoac.json（带 mtime 自动热更新缓存）。"""
    candidates = [os.path.join(PROJECT_ROOT, "dicts", "aminoac.json")]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "dicts", "aminoac.json"))
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "dicts", "aminoac.json"))
    path = next((p for p in candidates if os.path.exists(p)), None)
    if not path:
        return {}
    try:
        mtime = os.path.getmtime(path)
        if _AMINOAC_CORE_CACHE["path"] == path and _AMINOAC_CORE_CACHE["mtime"] == mtime:
            return _AMINOAC_CORE_CACHE["data"]
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        cleaned = (
            {str(k).strip(): str(v).strip() for k, v in raw.items() if str(k).strip() and str(v).strip()}
            if isinstance(raw, dict)
            else {}
        )
        _AMINOAC_CORE_CACHE.update({"path": path, "mtime": mtime, "data": cleaned})
        return cleaned
    except (OSError, json.JSONDecodeError):
        return {}


def _build_inverse_dict(source_dict: dict, base_dict: dict = None) -> dict:
    """构建 {外文小写: 中文} 逆向映射：同译文多词条优先保留更短的规范核心名，且自定义词典优先级最高。"""
    inv: dict[str, str] = {}
    if base_dict:
        grouped: dict[str, list[str]] = {}
        for key, val in base_dict.items():
            low = str(val).strip().lower()
            k_str = str(key).strip()
            if low and k_str:
                grouped.setdefault(low, []).append(k_str)
        for low, keys in grouped.items():
            inv[low] = min(keys, key=len)
    if source_dict:
        grouped_custom: dict[str, list[str]] = {}
        for key, val in source_dict.items():
            low = str(val).strip().lower()
            k_str = str(key).strip()
            if low and k_str:
                grouped_custom.setdefault(low, []).append(k_str)
        for low, keys in grouped_custom.items():
            inv[low] = min(keys, key=len)
    return inv


def _compile_special_token_regex(terms) -> re.Pattern | None:
    """为含空格/连字符/点号/撇号的多词或特殊专名词条编译边界安全的最长匹配正则。"""
    specials = sorted(
        {t for t in terms if isinstance(t, str) and any(ch in t for ch in (" ", "-", ".", "'"))},
        key=len,
        reverse=True,
    )
    if not specials:
        return None
    cache_key = tuple(specials)
    if _SPECIAL_MULTI_CACHE["key"] == cache_key:
        return _SPECIAL_MULTI_CACHE["regex"]
    pattern = re.compile(
        "(?<![A-Za-z0-9'])(" + "|".join(re.escape(w) for w in specials) + ")(?![A-Za-z0-9'])",
        flags=re.IGNORECASE,
    )
    _SPECIAL_MULTI_CACHE["key"] = cache_key
    _SPECIAL_MULTI_CACHE["regex"] = pattern
    return pattern


def _tokenize_with_special_terms(content: str, fallback_re: re.Pattern, special_terms) -> list[str]:
    if not content:
        return []
    multi_re = _compile_special_token_regex(special_terms)
    if multi_re is None:
        return fallback_re.findall(content)
    tokens = []
    pos = 0
    for m in multi_re.finditer(content):
        s, e = m.span()
        if s > pos:
            tokens.extend(fallback_re.findall(content[pos:s]))
        tokens.append(m.group(0))
        pos = e
    if pos < len(content):
        tokens.extend(fallback_re.findall(content[pos:]))
    return tokens


def _tokenize_saloye_reverse(content: str, inverse_custom: dict = None) -> list[str]:
    specials = [sl for sl, _, _ in SALOYE_LEXICON.values() if any(ch in sl for ch in (" ", "-", "."))]
    if inverse_custom:
        specials.extend(k for k in inverse_custom.keys() if any(ch in k for ch in (" ", "-", ".", "'")))
    return _tokenize_with_special_terms(content, _SALOYE_REVERSE_TOKEN_RE, specials)


def _reverse_unicode_graphemes(text: str) -> str:
    """按 NFC 规范化并保持基字符与组合音标绑定后再反转，防止 NFD 声调错位。"""
    nfc = unicodedata.normalize("NFC", text)
    clusters: list[str] = []
    for ch in nfc:
        if clusters and unicodedata.combining(ch):
            clusters[-1] += ch
        else:
            clusters.append(ch)
    return "".join(reversed(clusters))


def _strip_tones_for_lookup(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    no_marks = "".join(c for c in nfd if not unicodedata.combining(c)).lower()
    return re.sub(r"[1-5]", "", no_marks)


def _should_keep_ascii_in_aminoac_reverse(tok: str) -> bool:
    """当 keep_ascii=True 时，区分应保留的英文/数字/代码与应反转的阿米诺斯语倒写拼音词。"""
    if _PURE_NUMERIC_RE.match(tok) or _SALOYE_ATOMIC_RE.fullmatch(tok):
        return True
    if len(tok) >= 2 and tok.isupper() and tok.isalpha():
        return True
    if not _ASCII_ONLY_RE.match(tok):
        return False
    low = tok.lower()
    # 含下划线、符号或 0/6/7/8/9 等非声调数字时视为英文/标识符保留
    if not re.fullmatch(r"[a-z1-5]+", low) or not any(c.isalpha() for c in low):
        return True
    rev_plain = re.sub(r"[1-5]", "", low[::-1])
    if is_valid_mandarin_pinyin(rev_plain):
        return False
    return True


def translate_breakdown(
    text: str, tone_style: ToneStyle, custom_dict=None, options=None
):
    """生成逐词对照表：原文分词、拼音（撒罗耶语为宽式 IPA）、转换结果与来源标记。"""
    if not text or not text.strip():
        return []
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict

    if is_saloye_style(tone_style):
        rows = []
        for word in tokenize_for_saloye(text.strip(), active_dict):
            if not word or word.isspace():
                continue
            res, ipa, src = translate_saloye_token(word, active_dict, keep_ascii=opts["keep_ascii"])
            pos = get_saloye_pos(word)
            rows.append(
                {
                    "word": word,
                    "pinyin": ipa,
                    "result": res,
                    "source": src,
                    "pos": pos,
                    "pos_label": SALOYE_POS_LABELS.get(pos, ""),
                }
            )
        return rows

    rows = []
    for word in _tokenize_with_custom_dict(text.strip(), active_dict):
        if not word or word.isspace():
            continue
        if word in active_dict:
            rows.append(
                {
                    "word": word,
                    "pinyin": "-",
                    "result": str(active_dict[word]),
                    "source": "dict",
                }
            )
        elif _PUNCT_ONLY_RE.match(word):
            rows.append({"word": word, "pinyin": "-", "result": word, "source": "punct"})
        elif opts["keep_ascii"] and _ASCII_ONLY_RE.match(word):
            rows.append({"word": word, "pinyin": "-", "result": word, "source": "ascii"})
        else:
            pys = pinyin(word, style=tone_style.pypinyin_style)
            py_str = clean_pinyin("".join(p[0] for p in pys), tone_style)
            rows.append(
                {
                    "word": word,
                    "pinyin": py_str,
                    "result": py_str[::-1],
                    "source": "pinyin",
                }
            )
    return rows


def reverse_aminoac_to_pinyin(
    text: str,
    tone_style: ToneStyle = None,
    custom_dict=None,
    options=None,
    include_core_dict: bool = None,
) -> str:
    """将阿米诺斯语或撒罗耶语逆向还原为正常词序/句序的拼音/原文，命中词典时反查原文。"""
    if not text or not text.strip():
        return ""
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    saloye_mode = is_saloye_style(tone_style)
    use_am_core = (custom_dict is None) if include_core_dict is None else bool(include_core_dict)
    if saloye_mode:
        inverse_dict = _build_inverse_dict(active_dict)
    else:
        base_am = _get_bundled_aminoac_dict() if use_am_core else None
        inverse_dict = _build_inverse_dict(active_dict, base_dict=base_am)

    def _restore_line(line: str) -> str:
        split_re = _SALOYE_REV_SENTENCE_SPLIT_RE
        tail_re = _SALOYE_REV_SENTENCE_TAIL_RE
        matches = split_re.findall(line)
        sentences = [m.strip() for m in matches if m.strip()]
        if not sentences:
            return ""
        restored_sentences = []
        for sentence in sentences:
            tail_match = tail_re.match(sentence)
            content, delimiter = (
                (tail_match.group(1), tail_match.group(2)) if tail_match else (sentence, "")
            )
            if saloye_mode:
                clause_pieces = _SALOYE_CLAUSE_SPLIT_RE.split(content)
                clause_out = []
                idx = 0
                while idx < len(clause_pieces):
                    clause_body = clause_pieces[idx].strip()
                    clause_delim = (
                        clause_pieces[idx + 1] if idx + 1 < len(clause_pieces) else ""
                    )
                    idx += 2
                    if clause_body:
                        tokens = _tokenize_saloye_reverse(clause_body, inverse_dict)
                        restored_tokens = restore_saloye_clause(
                            tokens,
                            inverse_custom=inverse_dict,
                            reverse_word_order=opts["reverse_word_order"],
                            bracket_swapper=_swap_paired_brackets,
                            pinyin_to_hanzi=opts["pinyin_to_hanzi"],
                        )
                        rendered = _join_tokens_smart(restored_tokens)
                    else:
                        rendered = ""
                    if rendered or clause_delim:
                        clause_out.append(rendered + clause_delim)
                restored_sentences.append(" ".join(c for c in clause_out if c).strip() + delimiter)
            else:
                tokens = _tokenize_with_special_terms(
                    content, _REVERSE_TOKEN_RE, inverse_dict.keys()
                )
                ordered = tokens[::-1] if opts["reverse_word_order"] else tokens
                if opts["pinyin_to_hanzi"]:
                    from .p2c import decode_clause_with_anchors, join_chinese_tokens_smart

                    p2c_items = []
                    for tok in ordered:
                        low = tok.lower()
                        plain_key = _strip_tones_for_lookup(tok)
                        if _PUNCT_ONLY_RE.match(tok):
                            p_txt = _swap_paired_brackets(tok) if opts["reverse_word_order"] else tok
                            p2c_items.append({"text": p_txt, "kind": "literal"})
                        elif low in inverse_dict:
                            zh_hit = inverse_dict[low]
                            has_cjk = bool(re.search(r"[\u4e00-\u9fff]", zh_hit))
                            p2c_items.append({"text": zh_hit, "kind": "anchor" if has_cjk else "literal"})
                        elif plain_key and plain_key in inverse_dict:
                            zh_hit = inverse_dict[plain_key]
                            has_cjk = bool(re.search(r"[\u4e00-\u9fff]", zh_hit))
                            p2c_items.append({"text": zh_hit, "kind": "anchor" if has_cjk else "literal"})
                        elif opts["keep_ascii"] and _should_keep_ascii_in_aminoac_reverse(tok):
                            p2c_items.append({"text": tok, "kind": "literal"})
                        else:
                            rev_py = _reverse_unicode_graphemes(low)
                            p2c_items.append({"text": rev_py, "kind": "pinyin"})
                    decoded_tokens = decode_clause_with_anchors(p2c_items)
                    restored_sentences.append(join_chinese_tokens_smart(decoded_tokens) + delimiter)
                else:
                    restored_tokens = []
                    for tok in ordered:
                        low = tok.lower()
                        plain_key = _strip_tones_for_lookup(tok)
                        if _PUNCT_ONLY_RE.match(tok):
                            restored = _swap_paired_brackets(tok) if opts["reverse_word_order"] else tok
                        elif low in inverse_dict:
                            restored = inverse_dict[low]
                        elif plain_key and plain_key in inverse_dict:
                            restored = inverse_dict[plain_key]
                        elif opts["keep_ascii"] and _should_keep_ascii_in_aminoac_reverse(tok):
                            restored = tok
                        else:
                            restored = _reverse_unicode_graphemes(low)
                        restored_tokens.append(restored)
                    restored_sentences.append(_join_tokens_smart(restored_tokens) + delimiter)

        if opts["reverse_sentence_order"] and not saloye_mode:
            restored_sentences.reverse()
        if not saloye_mode and opts["pinyin_to_hanzi"]:
            joined_parts = []
            for s in restored_sentences:
                if not s:
                    continue
                if (
                    joined_parts
                    and joined_parts[-1][-1] in "。！？"
                    and re.search(r"[\u4e00-\u9fff（《「『“‘]", s[0])
                ):
                    joined_parts.append(s)
                elif joined_parts:
                    joined_parts.append(" " + s)
                else:
                    joined_parts.append(s)
            restored_line = "".join(joined_parts).strip()
        else:
            restored_line = " ".join(s for s in restored_sentences if s).strip()
        return _apply_punct_options(restored_line, opts)

    if "\n" in text.strip():
        return "\n".join(_restore_line(p.strip()) for p in text.splitlines() if p.strip())
    return _restore_line(text.strip())


def _build_inverse_candidates(source_dict: dict, base_dict: dict = None) -> dict[str, list[str]]:
    """构建 {外文小写: [首选中文, 备选中文...]} 多候选逆向映射表。"""
    grouped: dict[str, list[str]] = {}
    if base_dict:
        base_grouped: dict[str, list[str]] = {}
        for key, val in base_dict.items():
            low = str(val).strip().lower()
            k_str = str(key).strip()
            if low and k_str:
                base_grouped.setdefault(low, []).append(k_str)
        for low, keys in base_grouped.items():
            ordered = sorted(dict.fromkeys(keys), key=len)
            grouped[low] = ordered
    if source_dict:
        custom_grouped: dict[str, list[str]] = {}
        for key, val in source_dict.items():
            low = str(val).strip().lower()
            k_str = str(key).strip()
            if low and k_str:
                custom_grouped.setdefault(low, []).append(k_str)
        for low, keys in custom_grouped.items():
            ordered = sorted(dict.fromkeys(keys), key=len)
            prev = grouped.get(low, [])
            grouped[low] = list(dict.fromkeys(ordered + prev))
    return grouped


def reverse_breakdown(
    text: str,
    tone_style: ToneStyle = None,
    custom_dict=None,
    options=None,
    include_core_dict: bool = None,
    top_k: int = 5,
) -> list[dict]:
    """生成「阿米诺斯语 / 撒罗耶语 → 中文」的逆向逐词对照表（含 Top-K 多候选译词供交互式替换）。"""
    if not text or not text.strip():
        return []
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    saloye_mode = is_saloye_style(tone_style)
    use_am_core = (custom_dict is None) if include_core_dict is None else bool(include_core_dict)

    if saloye_mode:
        inverse_dict = _build_inverse_dict(active_dict)
        inverse_cands = _build_inverse_candidates(active_dict)
        base_am_inv = {}
    else:
        base_am = _get_bundled_aminoac_dict() if use_am_core else None
        inverse_dict = _build_inverse_dict(active_dict, base_dict=base_am)
        inverse_cands = _build_inverse_candidates(active_dict, base_dict=base_am)
        base_am_inv = _build_inverse_dict(base_am) if base_am else {}
    custom_only_inv = _build_inverse_dict(active_dict)

    rows: list[dict] = []
    lines = [p.strip() for p in text.splitlines() if p.strip()]

    for line_idx, line in enumerate(lines):
        if line_idx > 0:
            rows.append(
                {
                    "word": "↵",
                    "pinyin": "-",
                    "result": "\n",
                    "source": "punct",
                    "pos": "",
                    "pos_label": "",
                    "candidates": ["\n"],
                    "is_newline": True,
                }
            )
        matches = _SALOYE_REV_SENTENCE_SPLIT_RE.findall(line)
        sentences = [m.strip() for m in matches if m.strip()]
        if not sentences:
            continue

        sentence_row_groups: list[list[dict]] = []
        for sentence in sentences:
            tail_match = _SALOYE_REV_SENTENCE_TAIL_RE.match(sentence)
            content, delimiter = (
                (tail_match.group(1), tail_match.group(2)) if tail_match else (sentence, "")
            )
            sent_rows: list[dict] = []

            if saloye_mode:
                clause_pieces = _SALOYE_CLAUSE_SPLIT_RE.split(content)
                idx = 0
                while idx < len(clause_pieces):
                    clause_body = clause_pieces[idx].strip()
                    clause_delim = clause_pieces[idx + 1] if idx + 1 < len(clause_pieces) else ""
                    idx += 2
                    if clause_body:
                        tokens = _tokenize_saloye_reverse(clause_body, inverse_dict)
                        ordered = tokens[::-1] if opts["reverse_word_order"] else tokens
                        clause_infos = [
                            get_saloye_inverse_info(
                                tok,
                                inverse_custom=inverse_dict,
                                top_k=top_k,
                                pinyin_to_hanzi=opts["pinyin_to_hanzi"],
                            )
                            for tok in ordered
                        ]
                        # 用句级锚点 Viterbi 选出与正文译文一致的最优候选项并置顶
                        if opts["pinyin_to_hanzi"] and any(inf["source"] == "p2c" for inf in clause_infos):
                            from .p2c import decode_clause_with_anchors

                            p2c_items = []
                            for inf in clause_infos:
                                if inf["source"] == "p2c":
                                    py_stem = inf["pinyin"].split(" · ")[-1]
                                    p2c_items.append(
                                        {
                                            "text": py_stem,
                                            "kind": "pinyin",
                                            "syllables": inf.get("syllables"),
                                        }
                                    )
                                elif inf["source"] in ("punct", "ascii"):
                                    p2c_items.append({"text": inf["result"], "kind": "literal"})
                                else:
                                    p2c_items.append({"text": inf["result"], "kind": "anchor"})
                            decoded = decode_clause_with_anchors(p2c_items, top_k=max(top_k, 6))
                            for inf, best_zh in zip(clause_infos, decoded):
                                if inf["source"] == "p2c" and best_zh:
                                    inf["result"] = best_zh
                                    inf["candidates"] = list(
                                        dict.fromkeys([best_zh] + inf["candidates"])
                                    )[:top_k]
                        for inf in clause_infos:
                            if inf["source"] == "punct" and opts["reverse_word_order"]:
                                swapped = _swap_paired_brackets(inf["result"])
                                inf["result"] = swapped
                                inf["candidates"] = [swapped]
                            sent_rows.append(inf)
                    if clause_delim:
                        sent_rows.append(
                            {
                                "word": clause_delim,
                                "pinyin": "-",
                                "result": clause_delim,
                                "source": "punct",
                                "pos": "",
                                "pos_label": "",
                                "candidates": [clause_delim],
                            }
                        )
            else:
                tokens = _tokenize_with_special_terms(content, _REVERSE_TOKEN_RE, inverse_dict.keys())
                ordered = tokens[::-1] if opts["reverse_word_order"] else tokens
                p2c_items = []
                am_meta: list[dict] = []

                for tok in ordered:
                    low = tok.lower()
                    plain_key = _strip_tones_for_lookup(tok)
                    if _PUNCT_ONLY_RE.match(tok):
                        p_txt = _swap_paired_brackets(tok) if opts["reverse_word_order"] else tok
                        am_meta.append(
                            {
                                "word": tok,
                                "pinyin": "-",
                                "result": p_txt,
                                "source": "punct",
                                "pos": "",
                                "pos_label": "",
                                "candidates": [p_txt],
                            }
                        )
                        p2c_items.append({"text": p_txt, "kind": "literal"})
                    elif low in inverse_dict or (plain_key and plain_key in inverse_dict):
                        hit_key = low if low in inverse_dict else plain_key
                        zh_hit = inverse_dict[hit_key]
                        src_tag = "dict" if hit_key in custom_only_inv else ("am_core" if hit_key in base_am_inv else "dict")
                        cands = inverse_cands.get(hit_key, [zh_hit])[:top_k]
                        am_meta.append(
                            {
                                "word": tok,
                                "pinyin": "-",
                                "result": zh_hit,
                                "source": src_tag,
                                "pos": "",
                                "pos_label": "",
                                "candidates": cands,
                            }
                        )
                        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", zh_hit))
                        p2c_items.append({"text": zh_hit, "kind": "anchor" if has_cjk else "literal"})
                    elif opts["keep_ascii"] and _should_keep_ascii_in_aminoac_reverse(tok):
                        am_meta.append(
                            {
                                "word": tok,
                                "pinyin": "-",
                                "result": tok,
                                "source": "ascii",
                                "pos": "",
                                "pos_label": "",
                                "candidates": [tok],
                            }
                        )
                        p2c_items.append({"text": tok, "kind": "literal"})
                    else:
                        rev_py = _reverse_unicode_graphemes(low)
                        am_meta.append(
                            {
                                "word": tok,
                                "pinyin": rev_py,
                                "result": rev_py,
                                "source": "p2c" if opts["pinyin_to_hanzi"] else "pinyin",
                                "pos": "",
                                "pos_label": "",
                                "candidates": [rev_py],
                            }
                        )
                        p2c_items.append({"text": rev_py, "kind": "pinyin"})

                if opts["pinyin_to_hanzi"] and any(m["source"] == "p2c" for m in am_meta):
                    from .p2c import decode_clause_with_anchors, pinyin_to_hanzi_candidates

                    decoded = decode_clause_with_anchors(p2c_items, top_k=max(top_k, 6))
                    for meta, best_zh in zip(am_meta, decoded):
                        if meta["source"] == "p2c":
                            raw_py = meta["pinyin"]
                            cands = [w for w, _, _ in pinyin_to_hanzi_candidates(raw_py, top_k=top_k)]
                            meta["result"] = best_zh
                            meta["candidates"] = list(dict.fromkeys([best_zh] + cands + [raw_py]))[:top_k]
                sent_rows.extend(am_meta)

            if delimiter:
                sent_rows.append(
                    {
                        "word": delimiter,
                        "pinyin": "-",
                        "result": delimiter,
                        "source": "punct",
                        "pos": "",
                        "pos_label": "",
                        "candidates": [delimiter],
                    }
                )
            sentence_row_groups.append(sent_rows)

        if opts["reverse_sentence_order"] and not saloye_mode:
            sentence_row_groups.reverse()
        for grp in sentence_row_groups:
            rows.extend(grp)

    return rows


def reassemble_reverse_breakdown(
    rows: list[dict], tone_style: ToneStyle = None, options=None
) -> str:
    """将用户选定候选词后的逆向逐词对照行重新拼接为完整中文译文。"""
    if not rows:
        return ""
    opts = _normalize_options(options)
    saloye_mode = is_saloye_style(tone_style)
    lines: list[list[str]] = [[]]
    for row in rows:
        if row.get("is_newline") or row.get("result") == "\n":
            lines.append([])
        else:
            res = str(row.get("result", "")).strip()
            if res:
                lines[-1].append(res)

    rendered_lines: list[str] = []
    if not saloye_mode and opts["pinyin_to_hanzi"]:
        from .p2c import join_chinese_tokens_smart

        for line_toks in lines:
            if line_toks:
                rendered_lines.append(join_chinese_tokens_smart(line_toks))
    else:
        for line_toks in lines:
            if line_toks:
                rendered_lines.append(_join_tokens_smart(line_toks))

    return _apply_punct_options("\n".join(rendered_lines), opts)


_SOURCE_LABELS = {
    "dict": "词典",
    "am_core": "阿语词典",
    "sl_derived": "撒语派生",
    "p2c": "离线转汉字",
    "punct": "标点",
    "ascii": "保留",
    "pinyin": "拼音",
    **SALOYE_SOURCE_LABELS,
}


def format_breakdown(rows, fmt: str = "md") -> str:
    """将逐词对照结果格式化为 Markdown 表格或纯文本 TXT。"""
    if fmt == "md":
        lines = [
            "| 分词 | 拼音 | 结果 | 来源 |",
            "| :--- | :--- | :--- | :--- |",
        ]
        for row in rows:
            src = _SOURCE_LABELS.get(row.get("source", ""), row.get("source", ""))
            word = str(row.get("word", "")).replace("|", "\\|")
            py = str(row.get("pinyin", "")).replace("|", "\\|")
            res = str(row.get("result", "")).replace("|", "\\|")
            lines.append(f"| {word} | {py} | {res} | {src} |")
        return "\n".join(lines) + "\n"

    lines = ["分词\t拼音\t结果\t来源"]
    for row in rows:
        src = _SOURCE_LABELS.get(row.get("source", ""), row.get("source", ""))
        lines.append(f"{row.get('word', '')}\t{row.get('pinyin', '')}\t{row.get('result', '')}\t{src}")
    return "\n".join(lines) + "\n"


def export_breakdown(rows, output_path: str) -> str:
    """导出逐词对照表为 Markdown（.md）或纯文本（.txt）。"""
    ext = os.path.splitext(output_path)[1].lower()
    fmt = "md" if ext == ".md" else "txt"
    content = format_breakdown(rows, fmt=fmt)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(content)
    return output_path


def split_long_text(text: str, max_length: int = 50):
    """将长文本按标点符号或固定长度分段，避免生成空片段。"""
    if not text:
        return []
    tokens = re.split(r"(。|！|!|？|\?)", text)
    segments = []
    current_segment = ""
    for token in tokens:
        if not token:
            continue
        if len(current_segment) + len(token) <= max_length:
            current_segment += token
        else:
            if current_segment:
                segments.append(current_segment)
            if len(token) > max_length:
                for i in range(0, len(token), max_length):
                    segments.append(token[i : i + max_length])
                current_segment = ""
            else:
                current_segment = token
    if current_segment:
        segments.append(current_segment)
    return segments


# 兼容旧引用：文档读取相关函数转发自 core.file_io（延迟导入避免循环依赖）
def read_pdf(file_path):
    from .file_io import read_pdf as _read_pdf

    return _read_pdf(file_path)


def read_word(file_path):
    from .file_io import read_word as _read_word

    return _read_word(file_path)


def translate_docx(input_path: str, output_path: str, tone_style: ToneStyle, custom_dict=None):
    from .file_io import translate_docx as _translate_docx

    return _translate_docx(input_path, output_path, tone_style, custom_dict)
