"""纯 Python 字幕翻译模块（支持 .srt 与 .vtt，保留时间轴与结构）。"""
import os
import re

from .translate import CUSTOM_TRANSLATION_DICT, ToneStyle, detect_and_translate

_TIMESTAMP_RE = re.compile(
    r"^\s*\d{1,2}:\d{2}(?::\d{2})?[,.]\d{3}\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?[,.]\d{3}(?:.*)?$"
)
_VTT_META_PREFIXES = ("NOTE", "STYLE", "REGION")


def is_subtitle_file(file_path: str) -> bool:
    """判断文件是否为支持的字幕格式（.srt / .vtt）。"""
    return os.path.splitext(file_path)[1].lower() in (".srt", ".vtt")


def _translate_cue_lines(lines, tone_style: ToneStyle, custom_dict: dict, options=None):
    translated = []
    for line in lines:
        if line.strip():
            translated.append(detect_and_translate(line, tone_style, custom_dict, options=options))
        else:
            translated.append(line)
    return translated


def _translate_blocks(
    content: str, tone_style: ToneStyle, custom_dict=None, is_vtt: bool = False, options=None
):
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    raw_blocks = re.split(r"\n{2,}", normalized.strip("\n")) if normalized.strip() else []

    out_blocks = []
    for block_idx, block in enumerate(raw_blocks):
        lines = block.split("\n")
        if is_vtt:
            first = lines[0].strip()
            if block_idx == 0 and first.startswith("WEBVTT"):
                out_blocks.append(block)
                continue
            if any(first == prefix or first.startswith(prefix + " ") for prefix in _VTT_META_PREFIXES):
                out_blocks.append(block)
                continue

        # 查找时间轴行位置
        ts_idx = next((i for i, line in enumerate(lines) if _TIMESTAMP_RE.match(line)), None)
        if ts_idx is None:
            # 非字幕块原样保留（避免破坏头部或注释）
            out_blocks.append(block)
            continue

        header_lines = lines[: ts_idx + 1]
        text_lines = lines[ts_idx + 1 :]
        translated_text_lines = _translate_cue_lines(
            text_lines, tone_style, active_dict, options=options
        )
        out_blocks.append("\n".join(header_lines + translated_text_lines))

    return out_blocks


def translate_srt(content: str, tone_style: ToneStyle, custom_dict=None, options=None) -> str:
    """翻译 SRT 字幕文本，保留序号、时间轴与空行分隔。"""
    blocks = _translate_blocks(
        content, tone_style, custom_dict=custom_dict, is_vtt=False, options=options
    )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def translate_vtt(content: str, tone_style: ToneStyle, custom_dict=None, options=None) -> str:
    """翻译 WebVTT 字幕文本，保留 WEBVTT 头、NOTE/STYLE 块、可选 ID 与时间轴。"""
    blocks = _translate_blocks(
        content, tone_style, custom_dict=custom_dict, is_vtt=True, options=options
    )
    return "\n\n".join(blocks) + ("\n" if blocks else "")
