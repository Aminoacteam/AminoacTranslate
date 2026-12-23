import json
import os
import re
import sys
import unicodedata

import jieba
from pypinyin import Style, pinyin

# Determine project root (AminoacTranslate)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ToneStyle:
    def __init__(self, name, pypinyin_style, description=""):
        self.name = name
        self.pypinyin_style = pypinyin_style
        self.description = description


TONE_STYLES = [
    ToneStyle("古韵", Style.TONE, "保留声调符号，如 nǐ"),
    ToneStyle("音韵", Style.TONE2, "用数字表示声调，如 ni3"),
    ToneStyle("无声调", Style.NORMAL, "移除所有声调符号，如 ni"),
]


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

DEFAULT_TRANSLATION_OPTIONS = {
    "reverse_word_order": True,
    "reverse_sentence_order": True,
    "keep_ascii": False,
    "auto_capitalize": True,
}

_PUNCT_ONLY_RE = re.compile(r"^[\s，,。\.！!？?；;：:、（）()\[\]【】“”\"'‘’—…·\-]+$")
_ASCII_ONLY_RE = re.compile(r"^[A-Za-z0-9_@#%&+\-*/=<>'\"`~^|]+$")
_SENTENCE_SPLIT_RE = re.compile(r"[^。！？!?\n]+(?:[。！？!?]+|$)")
_SENTENCE_TAIL_RE = re.compile(r"^(.*?)([。！？!?]*)$")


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
    capitalize_next = True
    for i, c in enumerate(chars):
        if c.isalpha() and capitalize_next:
            chars[i] = c.upper()
            capitalize_next = False
        elif c in ("。", ".", "！", "!", "？", "?"):
            capitalize_next = True
    return "".join(chars)


def reverse_pinyin_translation(
    chinese_text: str, tone_style: ToneStyle, custom_dict=None, options=None
) -> str:
    if not chinese_text:
        return ""
    opts = _normalize_options(options)
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    if chinese_text in active_dict:
        return str(active_dict[chinese_text])

    words = [w for w in jieba.cut(chinese_text, cut_all=False) if w.strip()]
    translated_parts = [
        _translate_token(word, tone_style, active_dict, keep_ascii=opts["keep_ascii"])
        for word in words
    ]
    if opts["reverse_word_order"]:
        translated_parts.reverse()
    out = " ".join(translated_parts).strip()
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

    matches = _SENTENCE_SPLIT_RE.findall(text)
    sentences = [match.strip() for match in matches if match.strip()]
    if not sentences:
        return reverse_pinyin_translation(text.strip(), tone_style, active_dict, options=opts)

    processed_sentences = []
    for sentence in sentences:
        tail_match = _SENTENCE_TAIL_RE.match(sentence)
        if tail_match:
            content, delimiter = tail_match.group(1), tail_match.group(2)
        else:
            content, delimiter = sentence, ""

        words = [w for w in jieba.cut(content) if w != ""]
        ordered_words = words[::-1] if opts["reverse_word_order"] else words
        tokens = [
            _translate_token(word, tone_style, active_dict, keep_ascii=opts["keep_ascii"])
            for word in ordered_words
            if not word.isspace()
        ]
        # 避免标点前出现多余空格
        parts = []
        for tok in tokens:
            if not parts:
                parts.append(tok)
            elif _PUNCT_ONLY_RE.match(tok):
                parts.append(tok)
            else:
                parts.append(" " + tok)
        sentence_text = "".join(parts).strip()
        processed_sentences.append(sentence_text + delimiter)

    if opts["reverse_sentence_order"]:
        processed_sentences.reverse()
    result = " ".join(s for s in processed_sentences if s).strip()
    return _capitalize_sentences(result) if opts["auto_capitalize"] else result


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
    if re.search(r"[。！？!?.,，]", text):
        return translate_with_punctuation(text, tone_style, active_dict, options=opts)
    return reverse_pinyin_translation(text.strip(), tone_style, active_dict, options=opts)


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
