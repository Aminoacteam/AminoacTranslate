"""AminoacTranslate Flet 桌面/移动端主入口 (适配 Flet 0.85.3)。"""
import asyncio
import os
import sys
import threading

import flet as ft

# 确保项目根目录可被导入
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.audio import (
    FLET_AUDIO_AVAILABLE,
    get_audio_backend,
    speak_android_native,
    speak_text_in_thread,
    synthesize_android_wav,
    synthesize_gtts_mp3,
)
from core.file_io import (
    DOCX_SUPPORT,
    PDF_EXPORT_SUPPORT,
    batch_translate_files,
    export_docx,
    export_pdf,
    process_file_to_text,
    supported_extensions,
    translate_docx_to_docx,
    translate_pdf_to_pdf,
)
from core.history import HISTORY_DIR
from core.mobile_audio import play_with_flet_audio
from core.settings import load_settings, save_settings
from core.subtitle import is_subtitle_file
from core.translate import (
    TONE_STYLES,
    detect_and_translate,
    reverse_aminoac_to_pinyin,
)
from core.version import APP_VERSION
from ui.dialogs import (
    DictDialogController,
    TtsDialogController,
    build_rules_dialog,
    show_batch_summary_dialog,
    show_breakdown_dialog,
)
from ui.history_panel import HistoryPanel
from ui.onboarding import show_onboarding_dialog
from ui.theme import get_palette

TEMP_AUDIO = os.path.join(HISTORY_DIR, "temp_audio.wav")


def main(page: ft.Page):
    # --- 平台与用户偏好初始化 ---
    is_web = bool(getattr(page, "web", False)) or sys.platform == "emscripten"
    is_mobile = getattr(page, "platform", None) in (
        ft.PagePlatform.ANDROID,
        ft.PagePlatform.IOS,
        ft.PagePlatform.ANDROID_TV,
    )
    is_macos = getattr(page, "platform", None) == ft.PagePlatform.MACOS
    shortcut_label = "⌘+Enter" if is_macos else "Ctrl+Enter"
    allowed_exts = ["txt", "srt", "vtt"] if is_web else supported_extensions()
    ext_label = " / ".join(ext.upper() for ext in allowed_exts)

    audio_backend = "none" if is_web else get_audio_backend()
    if is_mobile and audio_backend == "desktop":
        audio_backend = "none"
    tts_enabled = audio_backend != "none"

    user_settings = load_settings()
    state = {
        "is_dark": user_settings["theme_mode"] == "dark",
        "palette": get_palette(user_settings["theme_mode"] == "dark"),
        "mode": user_settings["mode"],
        "max_history": user_settings["max_history"],
        "onboarding_completed": user_settings["onboarding_completed"],
        "is_speaking": False,
    }
    translation_options = dict(user_settings["options"])
    tts_settings = {
        "voice_id": user_settings["tts_voice_id"],
        "rate": user_settings["tts_rate"],
        "reverse": user_settings["tts_reverse"],
        "voices_loaded": False,
    }
    export_state = {"name": "translated.txt", "ext": "txt", "source_path": None}
    audio_lock = threading.Lock()

    def palette() -> dict:
        return state["palette"]

    # --- 窗口与页面基础配置 ---
    icon_png = os.path.join(PROJECT_ROOT, "assets", "icon.png")
    icon_ico = os.path.join(PROJECT_ROOT, "assets", "icon.ico")
    page.title = f"AminoacTranslate V{APP_VERSION}"
    if not is_mobile and not is_web:
        page.window.width = 1120
        page.window.height = 820
        page.window.min_width = 920
        page.window.min_height = 660
        if os.path.exists(icon_ico) and sys.platform == "win32":
            page.window.icon = icon_ico
        elif os.path.exists(icon_png):
            page.window.icon = icon_png
    page.bgcolor = palette()["bg"]
    page.theme_mode = ft.ThemeMode.DARK if state["is_dark"] else ft.ThemeMode.LIGHT
    page.padding = 14 if is_mobile else 28
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    style_map = {style.name: style for style in TONE_STYLES}
    style_names = [style.name for style in TONE_STYLES]
    initial_style_name = (
        user_settings["tone_style"]
        if user_settings["tone_style"] in style_map
        else style_names[0]
    )

    file_picker = ft.FilePicker()
    page.services.append(file_picker)

    # --- 通用辅助函数 ---
    def persist_settings():
        try:
            save_settings(
                {
                    "tone_style": tone_dropdown.value or initial_style_name,
                    "theme_mode": "dark" if state["is_dark"] else "light",
                    "mode": state["mode"],
                    "max_history": state["max_history"],
                    "options": dict(translation_options),
                    "tts_voice_id": tts_settings["voice_id"],
                    "tts_rate": tts_settings["rate"],
                    "tts_reverse": tts_settings["reverse"],
                    "onboarding_completed": state["onboarding_completed"],
                }
            )
        except Exception:
            pass

    def notify(message: str, is_error: bool = False):
        p = palette()
        status_text.value = message
        status_text.color = p["error"] if is_error else p["muted"]
        page.show_dialog(
            ft.SnackBar(
                content=ft.Text(message, color="#FFFFFF"),
                bgcolor=p["error"] if is_error else p["snack_bg"],
                duration=2200,
            )
        )
        page.update()

    def set_busy(busy: bool, message: str = ""):
        p = palette()
        progress_ring.visible = busy
        if message:
            status_text.value = message
            status_text.color = p["primary"] if busy else p["muted"]
        page.update()

    async def copy_to_clipboard(text: str, ok_message: str = "已复制到剪贴板"):
        if not text:
            notify("没有可复制的内容")
            return
        try:
            await page.clipboard.set(text)
        except Exception as clip_exc:
            try:
                import pyperclip

                pyperclip.copy(text)
            except Exception:
                notify(f"复制失败：{clip_exc}", is_error=True)
                return
        notify(ok_message)

    def current_style():
        return style_map.get(tone_dropdown.value, TONE_STYLES[0])

    def translate_by_mode(source_text: str, style):
        if state["mode"] == "to_pinyin":
            return reverse_aminoac_to_pinyin(source_text, style, options=translation_options)
        return detect_and_translate(source_text, style, options=translation_options)

    def retranslate_if_present(reason: str):
        p = palette()
        source_text = (input_field.value or "").strip()
        if source_text and (output_field.value or "").strip() and not export_state["name"].endswith((".srt", ".vtt")):
            try:
                output_field.value = translate_by_mode(source_text, current_style())
                status_text.value = reason
                status_text.color = p["muted"]
            except Exception as exc:
                status_text.value = f"翻译失败：{exc}"
                status_text.color = p["error"]

    def get_text_to_speak() -> str:
        return (input_field.value or "").strip() or (output_field.value or "").strip()

    def source_hint_text() -> str:
        if state["mode"] == "to_pinyin":
            return "粘贴阿米诺斯语文本，还原为正常词序的拼音或词典原文..."
        return f"输入中文内容，或导入 {ext_label} 文档/字幕..."

    # --- 顶部与输入输出控件 ---
    p0 = palette()
    app_logo = (
        ft.Image(src=icon_png, width=32, height=32, border_radius=6)
        if os.path.exists(icon_png)
        else ft.Icon(ft.Icons.TRANSLATE, color=p0["primary"], size=28)
    )
    app_title = ft.Text("Aminoac 翻译", size=22, weight=ft.FontWeight.W_500, color=p0["text"])
    version_text = ft.Text(f"Flet V{APP_VERSION}", size=11, color=p0["muted"])
    version_badge = ft.Container(
        content=version_text,
        bgcolor=p0["divider"],
        border_radius=4,
        padding=ft.Padding.symmetric(horizontal=6, vertical=2),
    )

    source_label = ft.Text("中文 / 原文", size=15, weight=ft.FontWeight.W_600, color=p0["primary"])
    restored_label = ft.Text("拼音 / 词典还原", size=15, weight=ft.FontWeight.W_600, color=p0["primary"])
    tone_desc_text = ft.Text(value=style_map[initial_style_name].description, size=12, color=p0["muted"])
    selected_file_text = ft.Text(value="", size=12, color=p0["primary"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    char_count_text = ft.Text(value="0 字符", size=12, color=p0["muted"])
    status_text = ft.Text(
        value=f"就绪（{shortcut_label} 快速翻译）" if not is_mobile else "就绪",
        size=12,
        color=p0["muted"],
    )
    progress_ring = ft.ProgressRing(width=14, height=14, stroke_width=2, visible=False)

    input_field = ft.TextField(
        multiline=True,
        min_lines=5 if is_mobile else 10,
        max_lines=10 if is_mobile else 16,
        expand=True,
        autofocus=not is_mobile,
        border=ft.InputBorder.NONE,
        filled=False,
        hint_text=source_hint_text(),
        text_size=16 if is_mobile else 17,
        color=p0["text"],
        on_change=lambda e: (setattr(char_count_text, "value", f"{len(input_field.value or '')} 字符"), page.update()),
    )
    output_field = ft.TextField(
        multiline=True,
        min_lines=5 if is_mobile else 10,
        max_lines=10 if is_mobile else 16,
        expand=True,
        read_only=True,
        border=ft.InputBorder.NONE,
        filled=False,
        hint_text="还原结果" if state["mode"] == "to_pinyin" else "翻译结果",
        text_size=16 if is_mobile else 17,
        color=p0["primary"],
    )

    def on_tone_select(e):
        style = current_style()
        tone_desc_text.value = style.description
        persist_settings()
        retranslate_if_present(f"已切换为「{style.name}」并重新翻译")
        page.update()

    tone_dropdown = ft.Dropdown(
        value=initial_style_name,
        options=[ft.dropdown.Option(name) for name in style_names],
        width=140,
        dense=True,
        border=ft.InputBorder.NONE,
        text_size=15,
        color=p0["primary"],
        text_style=ft.TextStyle(weight=ft.FontWeight.W_600, color=p0["primary"]),
        on_select=on_tone_select,
    )

    # --- 历史面板与弹窗控制器 ---
    def restore_record(rec):
        if not rec.input.startswith(("[文档] ", "[字幕] ", "[批量] ")):
            input_field.value = rec.input
            char_count_text.value = f"{len(rec.input)} 字符"
        output_field.value = rec.output
        if rec.style in style_map:
            tone_dropdown.value = rec.style
            tone_desc_text.value = style_map[rec.style].description
        status_text.value = f"已恢复 {rec.timestamp} 的记录"
        status_text.color = palette()["muted"]
        page.update()

    history_panel = HistoryPanel(
        page=page,
        file_picker=file_picker,
        is_mobile=is_mobile,
        get_palette=palette,
        get_max_history=lambda: state["max_history"],
        notify=notify,
        copy_to_clipboard=copy_to_clipboard,
        on_restore=restore_record,
    )

    def on_option_changed():
        persist_settings()
        retranslate_if_present("已更新翻译规则并重新翻译")
        page.update()

    def on_max_history_changed(value: str):
        try:
            state["max_history"] = int(value)
        except (TypeError, ValueError):
            return
        persist_settings()
        history_panel.enforce_limit()
        page.update()

    rules_dialog = build_rules_dialog(
        page=page,
        get_palette=palette,
        translation_options=translation_options,
        initial_max_history=state["max_history"],
        on_option_changed=on_option_changed,
        on_max_history_changed=on_max_history_changed,
    )
    rules_button = ft.IconButton(
        icon=ft.Icons.SETTINGS,
        icon_color=p0["muted"],
        tooltip="翻译规则与偏好",
        on_click=lambda e: page.show_dialog(rules_dialog),
    )

    dict_ctrl = DictDialogController(
        page=page,
        file_picker=file_picker,
        get_palette=palette,
        notify=notify,
        on_dict_updated=retranslate_if_present,
    )

    def update_speak_tooltip():
        if not tts_enabled:
            speak_button.tooltip = "当前平台暂不支持朗读"
        elif tts_settings["reverse"] and audio_backend != "gtts":
            speak_button.tooltip = f"倒放朗读（语速 {tts_settings['rate']}）"
        else:
            speak_button.tooltip = f"原音朗读（语速 {tts_settings['rate']}）"

    tts_ctrl = TtsDialogController(
        page=page,
        file_picker=file_picker,
        audio_backend=audio_backend,
        tts_enabled=tts_enabled,
        tts_settings=tts_settings,
        audio_lock=audio_lock,
        get_palette=palette,
        get_text_to_speak=get_text_to_speak,
        persist_settings=persist_settings,
        set_busy=set_busy,
        notify=notify,
        update_speak_tooltip=update_speak_tooltip,
    )

    # --- 核心事件处理 ---
    def translate_click(e=None):
        source_text = (input_field.value or "").strip()
        if not source_text:
            notify("请输入要处理的内容")
            return
        try:
            style = current_style()
            translated = translate_by_mode(source_text, style)
            output_field.value = translated
            export_state.update({"name": "translated.txt", "ext": "txt", "source_path": None})
            status_text.value = "还原完成" if state["mode"] == "to_pinyin" else "翻译完成"
            status_text.color = palette()["muted"]
            hist_style = f"{style.name}·还原" if state["mode"] == "to_pinyin" else style.name
            history_panel.add_record(source_text, translated, hist_style)
        except Exception as exc:
            output_field.value = ""
            notify(f"翻译失败：{exc}", is_error=True)
        page.update()

    def clear_click(e):
        input_field.value = ""
        output_field.value = ""
        selected_file_text.value = ""
        char_count_text.value = "0 字符"
        export_state.update({"name": "translated.txt", "ext": "txt", "source_path": None})
        status_text.value = "已清空"
        status_text.color = palette()["muted"]
        page.update()

    async def translate_file_click(e):
        files = await file_picker.pick_files(
            dialog_title="选择要翻译的文档或字幕",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=allowed_exts,
            allow_multiple=False,
        )
        if not files or not files[0].path:
            return
        file_path = files[0].path
        file_name = os.path.basename(file_path)
        stem, raw_ext = os.path.splitext(file_name)
        ext = raw_ext.lstrip(".").lower()
        selected_file_text.value = f"已选：{file_name}"
        style = current_style()
        is_sub = is_subtitle_file(file_path)
        set_busy(True, f"正在翻译{'字幕' if is_sub else '文档'} {file_name}...")
        try:
            result_text = await asyncio.to_thread(
                process_file_to_text, file_path, style, None, dict(translation_options)
            )
            output_field.value = result_text
            if is_sub:
                export_state.update({"name": f"{stem}_aminoac.{ext}", "ext": ext, "source_path": file_path})
                tag = "[字幕]"
            elif ext == "docx" and DOCX_SUPPORT:
                export_state.update({"name": f"{stem}_aminoac.docx", "ext": "docx", "source_path": file_path})
                tag = "[文档]"
            elif ext == "pdf" and PDF_EXPORT_SUPPORT:
                export_state.update({"name": f"{stem}_aminoac.pdf", "ext": "pdf", "source_path": file_path})
                tag = "[文档]"
            else:
                export_state.update({"name": f"{stem}_aminoac.txt", "ext": "txt", "source_path": file_path})
                tag = "[文档]"
            history_panel.add_record(f"{tag} {file_name}", result_text, style)
            notify(f"{'字幕' if is_sub else '文档'}翻译完成：{file_name}")
        except Exception as exc:
            notify(f"文件翻译失败：{exc}", is_error=True)
        finally:
            set_busy(False)

    async def batch_translate_click(e):
        if is_web:
            notify("网页版不支持本机目录批量翻译，请使用桌面版 EXE / App")
            return
        files = await file_picker.pick_files(
            dialog_title="选择要批量翻译的文件",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=allowed_exts,
            allow_multiple=True,
        )
        file_paths = [f.path for f in (files or []) if f.path]
        if not file_paths:
            return
        output_dir = await file_picker.get_directory_path(dialog_title="选择批量翻译输出目录")
        if not output_dir:
            return

        style = current_style()
        set_busy(True, f"准备批量翻译 {len(file_paths)} 个文件...")
        loop = asyncio.get_running_loop()

        def _on_progress(idx, total, name):
            def _ui():
                status_text.value = f"批量翻译 ({idx}/{total})：{name}"
                page.update()

            loop.call_soon_threadsafe(_ui)

        try:
            summary = await asyncio.to_thread(
                batch_translate_files,
                file_paths,
                output_dir,
                style,
                None,
                dict(translation_options),
                _on_progress,
            )
            ok_list, err_list = summary["succeeded"], summary["failed"]
            history_panel.add_record(
                f"[批量] {len(file_paths)} 个文件",
                f"成功 {len(ok_list)} / 失败 {len(err_list)} → {output_dir}",
                style,
            )
            show_batch_summary_dialog(page, file_picker, output_dir, summary, notify)
            status_text.value = f"批量完成：成功 {len(ok_list)}，失败 {len(err_list)}"
            status_text.color = palette()["muted"] if not err_list else palette()["error"]
            page.update()
        except Exception as exc:
            notify(f"批量翻译失败：{exc}", is_error=True)
        finally:
            set_busy(False)

    async def save_result_click(e):
        content = (output_field.value or "").strip()
        if not content:
            notify("没有可保存的翻译结果")
            return
        ext = export_state["ext"]
        allowed = [ext]
        if ext == "docx":
            allowed.append("txt")
            if PDF_EXPORT_SUPPORT:
                allowed.append("pdf")
        elif ext == "pdf":
            allowed.append("txt")
            if DOCX_SUPPORT:
                allowed.append("docx")
        elif ext == "txt":
            if DOCX_SUPPORT:
                allowed.append("docx")
            if PDF_EXPORT_SUPPORT:
                allowed.append("pdf")
        save_path = await file_picker.save_file(
            dialog_title="保存翻译结果",
            file_name=export_state["name"],
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=allowed,
        )
        if not save_path:
            return
        try:
            save_ext = os.path.splitext(save_path)[1].lower()
            src_path = export_state.get("source_path")
            if save_ext == ".docx":
                if src_path and os.path.exists(src_path) and src_path.lower().endswith(".docx"):
                    await asyncio.to_thread(
                        translate_docx_to_docx,
                        src_path,
                        save_path,
                        current_style(),
                        None,
                        dict(translation_options),
                    )
                else:
                    await asyncio.to_thread(export_docx, content, save_path)
            elif save_ext == ".pdf":
                if src_path and os.path.exists(src_path) and src_path.lower().endswith(".pdf"):
                    await asyncio.to_thread(
                        translate_pdf_to_pdf,
                        src_path,
                        save_path,
                        current_style(),
                        None,
                        dict(translation_options),
                    )
                else:
                    await asyncio.to_thread(export_pdf, content, save_path)
            else:
                with open(save_path, "w", encoding="utf-8") as f:
                    f.write(content + ("\n" if save_ext in (".srt", ".vtt") else ""))
            notify(f"已保存至：{os.path.basename(save_path)}")
        except Exception as exc:
            notify(f"保存失败：{exc}", is_error=True)

    async def speak_click(e):
        if not tts_enabled:
            notify("当前平台/环境暂不支持朗读")
            return
        text = get_text_to_speak()
        if not text:
            notify("没有可朗读的内容")
            return
        if state["is_speaking"]:
            notify("正在朗读中，请稍候")
            return

        state["is_speaking"] = True
        speak_button.disabled = True
        mode_label = "倒放朗读" if (tts_settings["reverse"] and audio_backend != "gtts") else "原音朗读"
        set_busy(True, f"正在生成并{mode_label}...")
        try:
            if audio_backend == "desktop":
                def _run_tts():
                    with audio_lock:
                        speak_text_in_thread(
                            text,
                            TEMP_AUDIO,
                            HISTORY_DIR,
                            voice_id=tts_settings["voice_id"],
                            rate=tts_settings["rate"],
                            reverse=tts_settings["reverse"],
                        )

                await asyncio.to_thread(_run_tts)
            elif audio_backend == "android_tts":
                if not tts_settings["reverse"]:
                    await asyncio.to_thread(speak_android_native, text, tts_settings["rate"])
                elif FLET_AUDIO_AVAILABLE:
                    os.makedirs(HISTORY_DIR, exist_ok=True)
                    wav_path = os.path.join(HISTORY_DIR, "android_reversed.wav")
                    await asyncio.to_thread(synthesize_android_wav, text, wav_path, tts_settings["rate"], True)
                    await play_with_flet_audio(page, wav_path)
                else:
                    notify("倒放播放需安装可选包 flet-audio；当前可先在设置中导出倒放 WAV")
                    return
            elif audio_backend == "gtts":
                if not FLET_AUDIO_AVAILABLE:
                    notify("在线朗读播放需安装可选包 flet-audio；当前可先在设置中导出 MP3")
                    return
                os.makedirs(HISTORY_DIR, exist_ok=True)
                mp3_path = os.path.join(HISTORY_DIR, "mobile_gtts.mp3")
                await asyncio.to_thread(synthesize_gtts_mp3, text, mp3_path)
                await play_with_flet_audio(page, mp3_path)

            status_text.value = "朗读完成"
            status_text.color = palette()["muted"]
        except Exception as exc:
            notify(f"朗读失败：{exc}", is_error=True)
        finally:
            state["is_speaking"] = False
            speak_button.disabled = False
            set_busy(False)

    def open_breakdown_click(e):
        source_text = (input_field.value or "").strip()
        if not source_text:
            notify("请先输入要拆解的中文内容")
            return
        show_breakdown_dialog(
            page=page,
            file_picker=file_picker,
            source_text=source_text,
            style=current_style(),
            translation_options=translation_options,
            get_palette=palette,
            on_add_to_dict=lambda word: dict_ctrl.open(prefill_word=word),
            copy_to_clipboard=copy_to_clipboard,
            notify=notify,
        )

    # --- 工具栏按钮 ---
    upload_button = ft.IconButton(
        icon=ft.Icons.UPLOAD_FILE,
        icon_color=p0["muted"],
        tooltip=(
            f"导入单个文档/字幕 ({ext_label}；网页版不支持 PDF/DOCX)"
            if is_web
            else f"导入并翻译单个文档/字幕 ({ext_label})"
        ),
        on_click=translate_file_click,
    )
    batch_button = ft.IconButton(
        icon=ft.Icons.LIBRARY_BOOKS,
        icon_color=p0["disabled"] if is_web else p0["muted"],
        disabled=is_web,
        tooltip=(
            "网页版暂不支持批量输出到本地目录"
            if is_web
            else "批量翻译多个文件（DOCX/PDF 保留对应格式，字幕保留时间轴）"
        ),
        on_click=batch_translate_click,
    )
    clear_button = ft.IconButton(icon=ft.Icons.CLEAR, icon_color=p0["muted"], tooltip="清空", on_click=clear_click)
    copy_button = ft.IconButton(
        icon=ft.Icons.CONTENT_COPY,
        icon_color=p0["muted"],
        tooltip="复制译文",
        on_click=lambda e: copy_to_clipboard(output_field.value or ""),
    )
    speak_button = ft.IconButton(
        icon=ft.Icons.VOLUME_UP,
        icon_color=p0["muted"] if tts_enabled else p0["disabled"],
        disabled=not tts_enabled,
        on_click=speak_click,
    )
    update_speak_tooltip()
    breakdown_button = ft.IconButton(
        icon=ft.Icons.FORMAT_LIST_BULLETED,
        icon_color=p0["muted"],
        tooltip="查看逐词对照（分词 → 拼音 → 倒序结果）",
        on_click=open_breakdown_click,
    )
    save_button = ft.IconButton(
        icon=ft.Icons.SAVE_ALT,
        icon_color=p0["muted"],
        tooltip="保存译文（文档为 TXT/DOCX，字幕保留原格式）",
        on_click=save_result_click,
    )
    translate_button = ft.Button(
        content="翻译",
        bgcolor=p0["primary"],
        color="#FFFFFF",
        height=38,
        width=96,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6)),
        on_click=translate_click,
    )

    # --- 方向切换与两栏头部同步 ---
    source_header_row = ft.Row(vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=6)
    target_header_row = ft.Row(vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=8)
    selected_file_box = ft.Container(selected_file_text, expand=True, padding=ft.Padding.only(left=4))
    tone_desc_box = ft.Container(tone_desc_text, expand=True)

    def sync_mode_headers():
        if state["mode"] == "to_pinyin":
            source_header_row.controls = [tone_dropdown, tone_desc_box, selected_file_box, mode_toggle_button]
            target_header_row.controls = [restored_label]
        else:
            source_header_row.controls = [source_label, selected_file_box, mode_toggle_button]
            target_header_row.controls = [tone_dropdown, tone_desc_box]

    def toggle_mode_click(e):
        state["mode"] = "to_pinyin" if state["mode"] == "to_aminoac" else "to_aminoac"
        sync_mode_headers()
        input_field.hint_text = source_hint_text()
        output_field.hint_text = "还原结果" if state["mode"] == "to_pinyin" else "翻译结果"
        if (output_field.value or "").strip():
            input_field.value = output_field.value
            char_count_text.value = f"{len(input_field.value or '')} 字符"
            output_field.value = translate_by_mode(input_field.value.strip(), current_style())
        persist_settings()
        status_text.value = "已切换为：阿米诺斯语 → 拼音还原" if state["mode"] == "to_pinyin" else "已切换为：中文 → 阿米诺斯语"
        status_text.color = palette()["muted"]
        page.update()

    mode_toggle_button = ft.IconButton(
        icon=ft.Icons.SWAP_HORIZ,
        icon_size=20,
        icon_color=p0["primary"],
        tooltip="切换方向：中文→阿米诺斯语 / 阿米诺斯语→拼音还原",
        on_click=toggle_mode_click,
    )
    sync_mode_headers()

    # --- 布局组装 ---
    source_divider = ft.Divider(height=1, color=p0["divider"])
    target_divider = ft.Divider(height=1, color=p0["divider"])
    pane_divider = (
        ft.Divider(height=1, color=p0["border"])
        if is_mobile
        else ft.VerticalDivider(width=1, color=p0["border"])
    )

    source_pane = ft.Container(
        expand=True,
        padding=16,
        content=ft.Column(
            [
                source_header_row,
                source_divider,
                ft.Container(input_field, expand=True),
                ft.Row(
                    [upload_button, batch_button, clear_button, ft.Container(expand=True), char_count_text, translate_button],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=4,
                ),
            ],
            spacing=8,
            expand=True,
        ),
    )
    target_pane = ft.Container(
        expand=True,
        padding=16,
        content=ft.Column(
            [
                target_header_row,
                target_divider,
                ft.Container(output_field, expand=True),
                ft.Row(
                    [copy_button, speak_button, tts_ctrl.button, breakdown_button, save_button, ft.Container(expand=True), progress_ring, status_text],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=2,
                ),
            ],
            spacing=8,
            expand=True,
        ),
    )
    translation_card = ft.Container(
        bgcolor=p0["surface"],
        border=ft.Border.all(1, p0["border"]),
        border_radius=12,
        height=440 if is_mobile else 370,
        content=(
            ft.Column([source_pane, pane_divider, target_pane], spacing=0, expand=True)
            if is_mobile
            else ft.Row([source_pane, pane_divider, target_pane], spacing=0, expand=True)
        ),
    )

    # --- 主题切换与快捷键 ---
    def apply_theme():
        p = palette()
        page.theme_mode = ft.ThemeMode.DARK if state["is_dark"] else ft.ThemeMode.LIGHT
        page.bgcolor = p["bg"]
        if isinstance(app_logo, ft.Icon):
            app_logo.color = p["primary"]
        app_title.color = p["text"]
        version_text.color = p["muted"]
        version_badge.bgcolor = p["divider"]
        source_label.color = p["primary"]
        restored_label.color = p["primary"]
        selected_file_text.color = p["primary"]
        tone_desc_text.color = p["muted"]
        char_count_text.color = p["muted"]
        status_text.color = p["muted"]
        input_field.color = p["text"]
        output_field.color = p["primary"]
        tone_dropdown.color = p["primary"]
        tone_dropdown.text_style = ft.TextStyle(weight=ft.FontWeight.W_600, color=p["primary"])
        translate_button.bgcolor = p["primary"]
        source_divider.color = p["divider"]
        target_divider.color = p["divider"]
        pane_divider.color = p["border"]
        translation_card.bgcolor = p["surface"]
        translation_card.border = ft.Border.all(1, p["border"])
        for btn in (upload_button, clear_button, copy_button, breakdown_button, save_button, rules_button, help_button, theme_button):
            btn.icon_color = p["muted"]
        batch_button.icon_color = p["disabled"] if is_web else p["muted"]
        mode_toggle_button.icon_color = p["primary"]
        speak_button.icon_color = p["muted"] if tts_enabled else p["disabled"]
        theme_button.icon = ft.Icons.LIGHT_MODE if state["is_dark"] else ft.Icons.DARK_MODE
        theme_button.tooltip = "切换浅色模式" if state["is_dark"] else "切换深色模式"
        tts_ctrl.apply_theme()
        history_panel.apply_theme()
        page.update()

    def toggle_theme_click(e):
        state["is_dark"] = not state["is_dark"]
        state["palette"] = get_palette(state["is_dark"])
        persist_settings()
        apply_theme()

    def mark_onboarding_done():
        state["onboarding_completed"] = True
        persist_settings()

    def open_onboarding_click(e=None):
        show_onboarding_dialog(
            page=page,
            get_palette=palette,
            on_complete=mark_onboarding_done,
        )

    help_button = ft.IconButton(
        icon=ft.Icons.HELP_OUTLINE,
        icon_color=p0["muted"],
        tooltip="查看按钮功能引导",
        on_click=open_onboarding_click,
    )

    theme_button = ft.IconButton(
        icon=ft.Icons.LIGHT_MODE if state["is_dark"] else ft.Icons.DARK_MODE,
        icon_color=p0["muted"],
        tooltip="切换浅色模式" if state["is_dark"] else "切换深色模式",
        on_click=toggle_theme_click,
    )

    page.on_keyboard_event = lambda e: translate_click() if (e.ctrl or e.meta) and e.key == "Enter" else None

    header = ft.Row(
        [app_logo, app_title, version_badge, ft.Container(expand=True), dict_ctrl.button, rules_button, help_button, theme_button],
        spacing=4,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )
    layout_items = [header]
    if is_web:
        layout_items.append(
            ft.Container(
                bgcolor="#FFF8E1" if not state["is_dark"] else "#332B00",
                border=ft.Border.all(1, "#F59E0B"),
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                content=ft.Row(
                    [
                        ft.Icon(ft.Icons.INFO_OUTLINE, size=18, color="#D97706"),
                        ft.Text(
                            "网页版提示：请勿使用 TTS 语音朗读/音频导出、PDF/DOCX 导入导出与本地批量目录翻译；分词采用轻量词典最长匹配，历史与设置仅在当前会话有效。",
                            size=12,
                            color="#92400E" if not state["is_dark"] else "#FCD34D",
                            expand=True,
                        ),
                    ],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )
        )
    layout_items.extend([translation_card, ft.Container(height=6), history_panel.header, history_panel.container])
    root_layout = ft.Column(
        layout_items,
        spacing=10 if is_mobile else 12,
        width=None if is_mobile else 1020,
        expand=True,
    )
    page.add(ft.SafeArea(root_layout, expand=True) if is_mobile else root_layout)

    # 初次启动自动展示带动画的按钮功能引导
    if not state["onboarding_completed"]:
        open_onboarding_click()


if __name__ == "__main__":
    ft.run(main)
