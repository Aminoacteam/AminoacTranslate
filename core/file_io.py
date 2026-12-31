"""File IO utilities for reading documents and preparing text for translation."""
import importlib.util
import os
import zipfile

from .subtitle import is_subtitle_file, translate_srt, translate_vtt
from .translate import (
    CUSTOM_TRANSLATION_DICT,
    detect_and_translate,
    is_saloye_style,
    load_custom_dict,
    split_long_text,
    translate_with_punctuation,
)

PDF_SUPPORT = importlib.util.find_spec("pdfplumber") is not None
PDF_EXPORT_SUPPORT = importlib.util.find_spec("reportlab") is not None
DOCX_SUPPORT = importlib.util.find_spec("docx") is not None

__all__ = [
    "PDF_SUPPORT",
    "PDF_EXPORT_SUPPORT",
    "DOCX_SUPPORT",
    "supported_extensions",
    "read_pdf",
    "read_pdf_pages",
    "read_word",
    "read_text",
    "load_custom_dict",
    "translate_docx",
    "export_docx",
    "export_pdf",
    "translate_docx_to_docx",
    "translate_pdf_to_pdf",
    "process_file",
    "process_file_to_text",
    "batch_translate_files",
    "create_zip_from_files",
]


def supported_extensions():
    """返回当前环境支持导入翻译的文件扩展名（不含点号）。"""
    exts = ["txt", "srt", "vtt"]
    if DOCX_SUPPORT:
        exts.insert(0, "docx")
    if PDF_SUPPORT:
        exts.insert(0, "pdf")
    return exts


def read_pdf_pages(file_path: str):
    """按页读取 PDF 文件内容，返回每页非空文本行的二维列表。"""
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 pdfplumber，暂不支持 PDF 文件") from exc

    pages = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            lines = [line.strip() for line in text.split("\n") if line.strip()] if text else []
            pages.append(lines)
    return pages


def read_pdf(file_path: str):
    """读取 PDF 文件内容。"""
    return [line for lines in read_pdf_pages(file_path) for line in lines]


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


def _find_cjk_font():
    """查找系统可用的中文/拼音声调 TrueType 字体路径。"""
    candidates = [
        # Windows
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        # macOS
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        # Linux
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def _find_latin_font():
    """查找完整覆盖拼音声调大小写字母（如 Ǎ Ī Ǐ Ǒ Ǔ Ǖ Ǘ Ǚ Ǜ）的拉丁字体。"""
    candidates = [
        # Windows
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        # macOS
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def _register_pdf_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    cjk_name = "Helvetica"
    cjk_cmap = None
    cjk_path = _find_cjk_font()
    if cjk_path:
        cjk_name = "AminoacCJK"
        if cjk_name not in pdfmetrics.getRegisteredFontNames():
            tt = (
                TTFont(cjk_name, cjk_path, subfontIndex=0)
                if cjk_path.lower().endswith(".ttc")
                else TTFont(cjk_name, cjk_path)
            )
            pdfmetrics.registerFont(tt)
        cjk_cmap = pdfmetrics.getFont(cjk_name).face.charToGlyph

    latin_name = None
    latin_path = _find_latin_font()
    if latin_path:
        latin_name = "AminoacLatin"
        if latin_name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(latin_name, latin_path))
    return cjk_name, cjk_cmap, latin_name


def _escape_pdf_text(text: str, cjk_cmap, latin_name) -> str:
    """对 HTML 特殊字符转义，并将 CJK 字体缺失的拼音声调字形自动回退至拉丁字体。"""
    parts = []
    for ch in text:
        if ch == "\n":
            parts.append("<br/>")
            continue
        escaped = (
            "&amp;" if ch == "&" else "&lt;" if ch == "<" else "&gt;" if ch == ">" else ch
        )
        if latin_name and cjk_cmap is not None and ord(ch) > 127 and ord(ch) not in cjk_cmap:
            parts.append(f'<font name="{latin_name}">{escaped}</font>')
        else:
            parts.append(escaped)
    return "".join(parts)


def _write_pdf_pages(pages_paragraphs, output_path: str) -> str:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

    cjk_name, cjk_cmap, latin_name = _register_pdf_fonts()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )
    style = ParagraphStyle(
        "AminoacBody",
        fontName=cjk_name,
        fontSize=11,
        leading=17,
        wordWrap="CJK",
    )

    story = []
    for page_idx, paragraphs in enumerate(pages_paragraphs):
        if page_idx > 0:
            story.append(PageBreak())
        if not paragraphs:
            story.append(Spacer(1, 6))
            continue
        for para in paragraphs:
            stripped = para.strip()
            if not stripped:
                story.append(Spacer(1, 6))
                continue
            safe_html = _escape_pdf_text(stripped, cjk_cmap, latin_name)
            story.append(Paragraph(safe_html, style))
            story.append(Spacer(1, 8))

    if not story:
        story.append(Paragraph("", style))
    doc.build(story)
    return output_path


def export_pdf(text: str, output_path: str) -> str:
    """将译文导出为支持中文与全部拼音声调的 PDF 文件（需可选依赖 reportlab）。"""
    try:
        import reportlab  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "当前环境未安装 reportlab，暂不支持导出 PDF（可改为导出 TXT/DOCX，或安装 reportlab）"
        ) from exc

    paragraphs = (text or "").replace("\r\n", "\n").split("\n\n")
    return _write_pdf_pages([paragraphs], output_path)


def translate_pdf_to_pdf(
    input_path: str, output_path: str, tone_style, custom_dict=None, options=None
) -> str:
    """按原 PDF 分页逐页翻译并导出为新 PDF，保留页数与分页结构。"""
    try:
        import reportlab  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "当前环境未安装 reportlab，暂不支持导出 PDF（可改为导出 TXT/DOCX，或安装 reportlab）"
        ) from exc

    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    raw_pages = read_pdf_pages(input_path)
    translated_pages = []
    for page_lines in raw_pages:
        page_paras = []
        for line in page_lines:
            if line.strip():
                segments = split_long_text(line)
                for segment in segments:
                    page_paras.append(
                        detect_and_translate(segment, tone_style, active_dict, options=options)
                    )
        translated_pages.append(page_paras)
    return _write_pdf_pages(translated_pages, output_path)


def _replace_paragraph_preserving_style(para, new_text: str):
    """替换段落文本，尽量保留第一个有效 run 的字体/加粗/颜色/字号样式。"""
    if para.runs:
        para.runs[0].text = new_text
        for run in para.runs[1:]:
            run.text = ""
    else:
        para.text = new_text


def translate_docx_to_docx(
    input_path: str, output_path: str, tone_style, custom_dict=None, options=None
):
    """翻译 Word 文档并保留段落样式与表格结构，导出为新的 .docx 文件。"""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 python-docx，暂不支持 Word 文档") from exc

    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    doc = Document(input_path)

    for para in doc.paragraphs:
        if para.text.strip():
            translated = detect_and_translate(
                para.text, tone_style, active_dict, options=options
            )
            _replace_paragraph_preserving_style(para, translated)

    seen_cells = set()
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                # 合并单元格会重复引用同一底层 _tc 元素，需去重避免重复翻译
                cell_id = id(cell._tc)
                if cell_id in seen_cells:
                    continue
                seen_cells.add(cell_id)
                for para in cell.paragraphs:
                    if para.text.strip():
                        translated = detect_and_translate(
                            para.text, tone_style, active_dict, options=options
                        )
                        _replace_paragraph_preserving_style(para, translated)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc.save(output_path)


def _find_cjk_font():
    """查找系统可用的中文/拼音声调 TrueType 字体路径。"""
    candidates = [
        # Windows
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        # macOS
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        # Linux
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def _find_latin_font():
    """查找完整覆盖拼音声调大小写字母（如 Ǎ Ī Ǐ Ǒ Ǔ Ǖ Ǘ Ǚ Ǜ）的拉丁字体。"""
    candidates = [
        # Windows
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        # macOS
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def _register_pdf_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    cjk_name = "Helvetica"
    cjk_cmap = None
    cjk_path = _find_cjk_font()
    if cjk_path:
        cjk_name = "AminoacCJK"
        if cjk_name not in pdfmetrics.getRegisteredFontNames():
            tt = (
                TTFont(cjk_name, cjk_path, subfontIndex=0)
                if cjk_path.lower().endswith(".ttc")
                else TTFont(cjk_name, cjk_path)
            )
            pdfmetrics.registerFont(tt)
        cjk_cmap = pdfmetrics.getFont(cjk_name).face.charToGlyph

    latin_name = None
    latin_path = _find_latin_font()
    if latin_path:
        latin_name = "AminoacLatin"
        if latin_name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(latin_name, latin_path))
    return cjk_name, cjk_cmap, latin_name


def _escape_pdf_text(text: str, cjk_cmap, latin_name) -> str:
    """对 HTML 特殊字符转义，并将 CJK 字体缺失的拼音声调字形自动回退至拉丁字体。"""
    parts = []
    for ch in text:
        if ch == "\n":
            parts.append("<br/>")
            continue
        escaped = (
            "&amp;" if ch == "&" else "&lt;" if ch == "<" else "&gt;" if ch == ">" else ch
        )
        if latin_name and cjk_cmap is not None and ord(ch) > 127 and ord(ch) not in cjk_cmap:
            parts.append(f'<font name="{latin_name}">{escaped}</font>')
        else:
            parts.append(escaped)
    return "".join(parts)


def _write_pdf_pages(pages_paragraphs, output_path: str) -> str:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

    cjk_name, cjk_cmap, latin_name = _register_pdf_fonts()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )
    style = ParagraphStyle(
        "AminoacBody",
        fontName=cjk_name,
        fontSize=11,
        leading=17,
        wordWrap="CJK",
    )

    story = []
    for page_idx, paragraphs in enumerate(pages_paragraphs):
        if page_idx > 0:
            story.append(PageBreak())
        if not paragraphs:
            story.append(Spacer(1, 6))
            continue
        for para in paragraphs:
            stripped = para.strip()
            if not stripped:
                story.append(Spacer(1, 6))
                continue
            safe_html = _escape_pdf_text(stripped, cjk_cmap, latin_name)
            story.append(Paragraph(safe_html, style))
            story.append(Spacer(1, 8))

    if not story:
        story.append(Paragraph("", style))
    doc.build(story)
    return output_path


def export_pdf(text: str, output_path: str) -> str:
    """将译文导出为支持中文与全部拼音声调的 PDF 文件（需可选依赖 reportlab）。"""
    try:
        import reportlab  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "当前环境未安装 reportlab，暂不支持导出 PDF（可改为导出 TXT/DOCX，或安装 reportlab）"
        ) from exc

    paragraphs = (text or "").replace("\r\n", "\n").split("\n\n")
    return _write_pdf_pages([paragraphs], output_path)


def translate_pdf_to_pdf(
    input_path: str, output_path: str, tone_style, custom_dict=None, options=None
) -> str:
    """按原 PDF 分页逐页翻译并导出为新 PDF，保留页数与分页结构。"""
    try:
        import reportlab  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "当前环境未安装 reportlab，暂不支持导出 PDF（可改为导出 TXT/DOCX，或安装 reportlab）"
        ) from exc

    active_dict = CUSTOM_TRANSLATION_DICT if custom_dict is None else custom_dict
    raw_pages = read_pdf_pages(input_path)
    translated_pages = []
    for page_lines in raw_pages:
        page_paras = []
        for line in page_lines:
            if line.strip():
                segments = split_long_text(line)
                for segment in segments:
                    page_paras.append(
                        detect_and_translate(segment, tone_style, active_dict, options=options)
                    )
        translated_pages.append(page_paras)
    return _write_pdf_pages(translated_pages, output_path)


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


def _unique_output_path(
    output_dir: str, stem: str, ext: str, used_paths: set, suffix: str = "aminoac"
) -> str:
    candidate = os.path.join(output_dir, f"{stem}_{suffix}.{ext}")
    counter = 2
    while candidate.lower() in used_paths or os.path.exists(candidate):
        candidate = os.path.join(output_dir, f"{stem}_{suffix}_{counter}.{ext}")
        counter += 1
    used_paths.add(candidate.lower())
    return candidate


def batch_translate_files(
    file_paths,
    output_dir: str,
    tone_style,
    custom_dict=None,
    options=None,
    progress_callback=None,
):
    """批量翻译多个文件并输出到指定目录。

    - .srt / .vtt 保留原字幕格式与时间轴
    - .docx（若安装 python-docx）保留段落样式与表格结构直接导出为 .docx
    - .pdf / .txt 导出为 .txt
    """
    os.makedirs(output_dir, exist_ok=True)
    succeeded = []
    failed = []
    used_paths = set()
    total = len(file_paths)
    suffix = "saloye" if is_saloye_style(tone_style) else "aminoac"

    for idx, src_path in enumerate(file_paths, start=1):
        file_name = os.path.basename(src_path)
        stem, raw_ext = os.path.splitext(file_name)
        ext = raw_ext.lstrip(".").lower()
        if progress_callback:
            progress_callback(idx, total, file_name)
        try:
            if ext == "docx" and DOCX_SUPPORT:
                dst_path = _unique_output_path(output_dir, stem, "docx", used_paths, suffix=suffix)
                translate_docx_to_docx(
                    src_path, dst_path, tone_style, custom_dict=custom_dict, options=options
                )
            elif ext == "pdf" and PDF_EXPORT_SUPPORT:
                dst_path = _unique_output_path(output_dir, stem, "pdf", used_paths, suffix=suffix)
                translate_pdf_to_pdf(
                    src_path, dst_path, tone_style, custom_dict=custom_dict, options=options
                )
            elif is_subtitle_file(src_path):
                dst_path = _unique_output_path(output_dir, stem, ext, used_paths, suffix=suffix)
                text = process_file_to_text(
                    src_path, tone_style, custom_dict=custom_dict, options=options
                )
                with open(dst_path, "w", encoding="utf-8") as f:
                    f.write(text)
            else:
                dst_path = _unique_output_path(output_dir, stem, "txt", used_paths, suffix=suffix)
                text = process_file_to_text(
                    src_path, tone_style, custom_dict=custom_dict, options=options
                )
                with open(dst_path, "w", encoding="utf-8") as f:
                    f.write(text)
            succeeded.append((src_path, dst_path))
        except Exception as exc:
            failed.append((src_path, str(exc)))

    return {"succeeded": succeeded, "failed": failed}


def create_zip_from_files(file_paths, zip_path: str) -> str:
    """将多个文件打包为单个 ZIP 归档（使用基础文件名，避免暴露本机路径）。"""
    os.makedirs(os.path.dirname(os.path.abspath(zip_path)), exist_ok=True)
    used_names = set()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in file_paths:
            if not path or not os.path.exists(path):
                continue
            name = os.path.basename(path)
            stem, ext = os.path.splitext(name)
            arcname = name
            counter = 2
            while arcname.lower() in used_names:
                arcname = f"{stem}_{counter}{ext}"
                counter += 1
            used_names.add(arcname.lower())
            zf.write(path, arcname=arcname)
    return zip_path
