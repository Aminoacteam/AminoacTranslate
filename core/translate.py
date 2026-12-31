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
    get_saloye_pos,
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
            words = [w for w in jieba.cut(content) if w != ""]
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
    r"[，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"'‘’—…·]+|[^\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"'‘’—…·]+"
)
_SALOYE_REVERSE_TOKEN_RE = re.compile(
    r"\.\.\.|[A-Za-z][A-Za-z']*|[0-9]+(?:\.[0-9]+)?|[，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"‘’—…·]+|[^\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"‘’—…·]+"
)
_SALOYE_MULTI_WORDS = sorted(
    {sl for sl, _, _ in SALOYE_LEXICON.values() if " " in sl},
    key=len,
    reverse=True,
)
_SALOYE_MULTI_RE = (
    re.compile(
        "|".join(re.escape(w) for w in _SALOYE_MULTI_WORDS),
        flags=re.IGNORECASE,
    )
    if _SALOYE_MULTI_WORDS
    else None
)


def _tokenize_saloye_reverse(content: str) -> list[str]:
    if not content:
        return []
    if _SALOYE_MULTI_RE is None:
        return _SALOYE_REVERSE_TOKEN_RE.findall(content)
    tokens = []
    pos = 0
    for m in _SALOYE_MULTI_RE.finditer(content):
        s, e = m.span()
        if s > pos:
            tokens.extend(_SALOYE_REVERSE_TOKEN_RE.findall(content[pos:s]))
        tokens.append(m.group(0))
        pos = e
    if pos < len(content):
        tokens.extend(_SALOYE_REVERSE_TOKEN_RE.findall(content[pos:]))
    return tokens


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
    text: str, tone_style: ToneStyle = None, custom_dict=None, options=None
) -> str:
    """将阿米诺斯语或撒罗耶语逆向还原为正常词序/句序的拼音/原文，命中词典时反查原文。"""
    if not text or not text.strip():
        return ""
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    saloye_mode = is_saloye_style(tone_style)
    inverse_dict = {
        str(val).strip().lower(): str(key)
        for key, val in active_dict.items()
        if str(val).strip()
    }

    def _restore_line(line: str) -> str:
        split_re = _SALOYE_REV_SENTENCE_SPLIT_RE if saloye_mode else _SENTENCE_SPLIT_RE
        tail_re = _SALOYE_REV_SENTENCE_TAIL_RE if saloye_mode else _SENTENCE_TAIL_RE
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
                        tokens = _tokenize_saloye_reverse(clause_body)
                        restored_tokens = restore_saloye_clause(
                            tokens,
                            inverse_custom=inverse_dict,
                            reverse_word_order=opts["reverse_word_order"],
                            bracket_swapper=_swap_paired_brackets,
                        )
                        rendered = _join_tokens_smart(restored_tokens)
                    else:
                        rendered = ""
                    if rendered or clause_delim:
                        clause_out.append(rendered + clause_delim)
                restored_sentences.append(" ".join(c for c in clause_out if c).strip() + delimiter)
            else:
                tokens = _REVERSE_TOKEN_RE.findall(content)
                ordered = tokens[::-1] if opts["reverse_word_order"] else tokens
                restored_tokens = []
                for tok in ordered:
                    low = tok.lower()
                    if _PUNCT_ONLY_RE.match(tok):
                        restored = _swap_paired_brackets(tok) if opts["reverse_word_order"] else tok
                    elif low in inverse_dict:
                        restored = inverse_dict[low]
                    elif opts["keep_ascii"] and _ASCII_ONLY_RE.match(tok):
                        restored = tok
                    else:
                        restored = low[::-1]
                    restored_tokens.append(restored)
                restored_sentences.append(_join_tokens_smart(restored_tokens) + delimiter)

        if opts["reverse_sentence_order"] and not saloye_mode:
            restored_sentences.reverse()
        restored_line = " ".join(s for s in restored_sentences if s).strip()
        return _apply_punct_options(restored_line, opts)

    if "\n" in text.strip():
        return "\n".join(_restore_line(p.strip()) for p in text.splitlines() if p.strip())
    return _restore_line(text.strip())


_SOURCE_LABELS = {
    "dict": "词典",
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
