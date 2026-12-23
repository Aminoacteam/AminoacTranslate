"""File IO utilities for reading documents and preparing text for translation."""
import importlib.util
import os

from .subtitle import is_subtitle_file, translate_srt, translate_vtt
from .translate import (
    CUSTOM_TRANSLATION_DICT,
    detect_and_translate,
    load_custom_dict,
    split_long_text,
    translate_with_punctuation,
)

PDF_SUPPORT = importlib.util.find_spec("pdfplumber") is not None
DOCX_SUPPORT = importlib.util.find_spec("docx") is not None

__all__ = [
    "PDF_SUPPORT",
    "DOCX_SUPPORT",
    "supported_extensions",
    "read_pdf",
    "read_word",
    "read_text",
    "load_custom_dict",
    "translate_docx",
    "export_docx",
    "translate_docx_to_docx",
    "process_file",
    "process_file_to_text",
]


def supported_extensions():
    """返回当前环境支持导入翻译的文件扩展名（不含点号）。"""
    exts = ["txt", "srt", "vtt"]
    if DOCX_SUPPORT:
        exts.insert(0, "docx")
    if PDF_SUPPORT:
        exts.insert(0, "pdf")
    return exts


def read_pdf(file_path: str):
    """读取 PDF 文件内容。"""
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 pdfplumber，暂不支持 PDF 文件") from exc

    content = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                content.extend(text.split("\n"))
    return [line.strip() for line in content if line.strip()]


def read_word(file_path: str):
    """读取 Word 文档段落内容。"""
    try:
        import docx
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 python-docx，暂不支持 Word 文档") from exc

    content = []
    doc = docx.Document(file_path)
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            content.append(paragraph.text.strip())
    return content


def _detect_encoding(raw_data: bytes) -> str:
    """探测文本编码：优先精确匹配 BOM / UTF-8 / GB18030，再回退到自动探测。"""
    if raw_data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return "utf-32"
    if raw_data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"

    for enc in ("utf-8-sig", "utf-8"):
        try:
            raw_data.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue

    try:
        raw_data.decode("gb18030")
        return "gb18030"
    except UnicodeDecodeError:
        pass

    try:
        from charset_normalizer import from_bytes

        best = from_bytes(raw_data).best()
        if best and best.encoding:
            return best.encoding
    except Exception:
        pass

    try:
        import chardet  # type: ignore

        detected = chardet.detect(raw_data)
        if detected and detected.get("encoding"):
            return detected["encoding"]
    except Exception:
        pass

    return "utf-8"


def read_text(file_path: str):
    """读取纯文本文件并自动识别编码。"""
    with open(file_path, "rb") as f:
        raw_data = f.read()
    encoding = _detect_encoding(raw_data)
    text = raw_data.decode(encoding, errors="replace")
    return [line for line in text.splitlines() if line.strip()]


def translate_docx(input_path: str, output_path: str, tone_style, custom_dict=None, options=None):
    """翻译 Word 文档并导出为纯文本文件。"""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 python-docx，暂不支持 Word 文档") from exc

    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    doc = Document(input_path)
    with open(output_path, "w", encoding="utf-8") as f:
        for para in doc.paragraphs:
            if not para.text.strip():
                f.write("\n")
            else:
                translated = translate_with_punctuation(
                    para.text, tone_style, active_dict, options=options
                )
                f.write(translated + "\n")


def export_docx(text: str, output_path: str):
    """将译文按段落写入 .docx Word 文档。"""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 python-docx，暂不支持导出 Word 文档") from exc

    doc = Document()
    for para in (text or "").replace("\r\n", "\n").split("\n\n"):
        lines = para.splitlines()
        if not lines:
            doc.add_paragraph("")
        elif len(lines) == 1:
            doc.add_paragraph(lines[0])
        else:
            for line in lines:
                doc.add_paragraph(line)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc.save(output_path)


def translate_docx_to_docx(
    input_path: str, output_path: str, tone_style, custom_dict=None, options=None
):
    """翻译 Word 文档并保留段落结构导出为新的 .docx 文件。"""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 python-docx，暂不支持 Word 文档") from exc

    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    doc = Document(input_path)
    for para in doc.paragraphs:
        if para.text.strip():
            para.text = detect_and_translate(
                para.text, tone_style, active_dict, options=options
            )
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc.save(output_path)


def _read_raw_text(file_path: str) -> str:
    with open(file_path, "rb") as f:
        raw_data = f.read()
    encoding = _detect_encoding(raw_data)
    return raw_data.decode(encoding, errors="replace")


def process_file(file_path: str, tone_style, custom_dict=None, options=None):
    """读取 PDF/DOCX/TXT/SRT/VTT 文件并返回翻译后的文本片段列表。"""
    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    ext = os.path.splitext(file_path)[1].lower()
    if is_subtitle_file(file_path):
        raw_text = _read_raw_text(file_path)
        translated_sub = (
            translate_vtt(raw_text, tone_style, active_dict, options=options)
            if ext == ".vtt"
            else translate_srt(raw_text, tone_style, active_dict, options=options)
        )
        return [block for block in translated_sub.strip("\n").split("\n\n") if block]
    if ext == ".pdf":
        content = read_pdf(file_path)
    elif ext == ".docx":
        content = read_word(file_path)
    else:
        content = read_text(file_path)

    translated = []
    for para in content:
        if para.strip():
            segments = split_long_text(para)
            for segment in segments:
                translated.append(
                    detect_and_translate(segment, tone_style, active_dict, options=options)
                )
    return translated


def process_file_to_text(file_path: str, tone_style, custom_dict=None, options=None) -> str:
    """读取并翻译文件为可直接保存的完整字符串（保留字幕格式）。"""
    blocks = process_file(file_path, tone_style, custom_dict=custom_dict, options=options)
    joined = "\n\n".join(b for b in blocks if b)
    if is_subtitle_file(file_path) and joined:
        return joined + "\n"
    return joined
