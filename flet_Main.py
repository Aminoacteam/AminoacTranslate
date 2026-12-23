"""AminoacTranslate Flet 桌面/移动端客户端 (适配 Flet 0.85.3)。"""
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
    list_tts_voices,
    speak_android_native,
    speak_text_in_thread,
    synthesize_android_wav,
    synthesize_audio,
    synthesize_gtts_mp3,
)
from core.mobile_audio import play_with_flet_audio
from core.file_io import (
    DOCX_SUPPORT,
    batch_translate_files,
    create_zip_from_files,
    export_docx,
    process_file_to_text,
    supported_extensions,
    translate_docx_to_docx,
)
from core.history import (
    HISTORY_DIR,
    HistoryRecord,
    export_history,
    load_history,
    prune_history,
    save_history,
)
from core.settings import load_settings, save_settings
from core.subtitle import is_subtitle_file
from core.translate import (
    CUSTOM_TRANSLATION_DICT,
    TONE_STYLES,
    detect_and_translate,
    export_custom_dict,
    import_custom_dict,
    reverse_aminoac_to_pinyin,
    save_custom_dict,
    translate_breakdown,
)
from core.version import APP_VERSION

TEMP_AUDIO = os.path.join(HISTORY_DIR, "temp_audio.wav")

LIGHT_PALETTE = {
    "bg": "#F1F3F4",
    "surface": "#FFFFFF",
    "primary": "#1A73E8",
    "primary_soft": "#E8F0FE",
    "text": "#202124",
    "muted": "#5F6368",
    "border": "#DADCE0",
    "divider": "#E8EAED",
    "disabled": "#BDBDBD",
    "error": "#D93025",
    "snack_bg": "#323232",
}

DARK_PALETTE = {
    "bg": "#18191A",
    "surface": "#242526",
    "primary": "#669DF6",
    "primary_soft": "#1F3354",
    "text": "#E4E6EB",
    "muted": "#B0B3B8",
    "border": "#3A3B3C",
    "divider": "#3E4042",
    "disabled": "#606266",
    "error": "#F28B82",
    "snack_bg": "#3A3B3C",
}


def _preview(text: str, limit: int = 40) -> str:
    single = (text or "").replace("\r", " ").replace("\n", " ").strip()
    return f"{single[:limit]}..." if len(single) > limit else single


def main(page: ft.Page):
    # 平台判定与窗口/主题配置
    is_mobile = getattr(page, "platform", None) in (
        ft.PagePlatform.ANDROID,
        ft.PagePlatform.IOS,
        ft.PagePlatform.ANDROID_TV,
    )
    is_macos = getattr(page, "platform", None) == ft.PagePlatform.MACOS
    shortcut_label = "⌘+Enter" if is_macos else "Ctrl+Enter"
    allowed_exts = supported_extensions()
    ext_label = " / ".join(ext.upper() for ext in allowed_exts)
    audio_backend = get_audio_backend()
    if is_mobile and audio_backend == "desktop":
        audio_backend = "none"
    tts_enabled = audio_backend != "none"

    user_settings = load_settings()
    is_dark = user_settings["theme_mode"] == "dark"
    palette = dict(DARK_PALETTE if is_dark else LIGHT_PALETTE)
    app_state = {
        "mode": user_settings["mode"],
        "max_history": user_settings["max_history"],
    }

    icon_png = os.path.join(PROJECT_ROOT, "assets", "icon.png")
    icon_ico = os.path.join(PROJECT_ROOT, "assets", "icon.ico")
    page.title = f"AminoacTranslate V{APP_VERSION}"
    if not is_mobile:
        page.window.width = 1120
        page.window.height = 820
        page.window.min_width = 920
        page.window.min_height = 660
        if os.path.exists(icon_ico) and sys.platform == "win32":
            page.window.icon = icon_ico
        elif os.path.exists(icon_png):
            page.window.icon = icon_png
    page.bgcolor = palette["bg"]
    page.theme_mode = ft.ThemeMode.DARK if is_dark else ft.ThemeMode.LIGHT
    page.padding = 14 if is_mobile else 28
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    style_map = {style.name: style for style in TONE_STYLES}
    style_names = [style.name for style in TONE_STYLES]
    initial_style_name = (
        user_settings["tone_style"]
        if user_settings["tone_style"] in style_map
        else style_names[0]
    )
    history_records = load_history()
    audio_lock = threading.Lock()
    is_speaking = False
    tts_settings = {
        "voice_id": user_settings["tts_voice_id"],
        "rate": user_settings["tts_rate"],
        "reverse": user_settings["tts_reverse"],
        "voices_loaded": False,
    }
    translation_options = dict(user_settings["options"])
    export_state = {"name": "translated.txt", "ext": "txt", "source_path": None}

    def persist_settings():
        try:
            save_settings(
                {
                    "tone_style": tone_dropdown.value or initial_style_name,
                    "theme_mode": "dark" if is_dark else "light",
                    "mode": app_state["mode"],
                    "max_history": app_state["max_history"],
                    "options": dict(translation_options),
                    "tts_voice_id": tts_settings["voice_id"],
                    "tts_rate": tts_settings["rate"],
                    "tts_reverse": tts_settings["reverse"],
                }
            )
        except Exception:
            pass

    # Flet 0.85+：FilePicker 作为 Service 注册到 page.services
    file_picker = ft.FilePicker()
    page.services.append(file_picker)

    # --- 顶部与状态控件 ---
    app_logo = (
        ft.Image(src=icon_png, width=32, height=32, border_radius=6)
        if os.path.exists(icon_png)
        else ft.Icon(ft.Icons.TRANSLATE, color=palette["primary"], size=28)
    )
    app_title = ft.Text("Aminoac 翻译", size=22, weight=ft.FontWeight.W_500, color=palette["text"])
    version_text = ft.Text(f"Flet V{APP_VERSION}", size=11, color=palette["muted"])
    version_badge = ft.Container(
        content=version_text,
        bgcolor=palette["divider"],
        border_radius=4,
        padding=ft.Padding.symmetric(horizontal=6, vertical=2),
    )

    tone_desc_text = ft.Text(
        value=style_map[initial_style_name].description,
        size=12,
        color=palette["muted"],
    )
    selected_file_text = ft.Text(
        value="",
        size=12,
        color=palette["primary"],
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
    )
    source_label = ft.Text(
        "中文 / 原文",
        size=15,
        weight=ft.FontWeight.W_600,
        color=palette["primary"],
    )
    restored_label = ft.Text(
        "拼音 / 词典还原",
        size=15,
        weight=ft.FontWeight.W_600,
        color=palette["primary"],
    )
    char_count_text = ft.Text(value="0 字符", size=12, color=palette["muted"])
    status_text = ft.Text(
        value=f"就绪（{shortcut_label} 快速翻译）" if not is_mobile else "就绪",
        size=12,
        color=palette["muted"],
    )
    progress_ring = ft.ProgressRing(width=14, height=14, stroke_width=2, visible=False)
    history_icon = ft.Icon(ft.Icons.HISTORY, size=18, color=palette["muted"])
    history_count_text = ft.Text(value="历史记录", size=15, weight=ft.FontWeight.W_600, color=palette["text"])

    def notify(message: str, is_error: bool = False):
        status_text.value = message
        status_text.color = palette["error"] if is_error else palette["muted"]
        page.show_dialog(
            ft.SnackBar(
                content=ft.Text(message, color="#FFFFFF"),
                bgcolor=palette["error"] if is_error else palette["snack_bg"],
                duration=2200,
            )
        )
        page.update()

    def set_busy(busy: bool, message: str = ""):
        progress_ring.visible = busy
        if message:
            status_text.value = message
            status_text.color = palette["primary"] if busy else palette["muted"]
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
        if app_state["mode"] == "to_pinyin":
            return reverse_aminoac_to_pinyin(source_text, style, options=translation_options)
        return detect_and_translate(source_text, style, options=translation_options)

    def retranslate_if_present(reason: str):
        source_text = (input_field.value or "").strip()
        if source_text and (output_field.value or "").strip() and not export_state["name"].endswith((".srt", ".vtt")):
            try:
                output_field.value = translate_by_mode(source_text, current_style())
                status_text.value = reason
                status_text.color = palette["muted"]
            except Exception as exc:
                status_text.value = f"翻译失败：{exc}"
                status_text.color = palette["error"]

    def record_history(source: str, target: str, style):
        history_records.insert(0, HistoryRecord(source, target, style))
        history_records[:] = prune_history(history_records, app_state["max_history"])
        try:
            save_history(history_records)
        except Exception as exc:
            notify(f"历史记录保存失败：{exc}", is_error=True)
        refresh_history()

    # --- 翻译规则与偏好弹窗 ---
    def _make_option_switch(key: str, label: str):
        def _on_change(e):
            translation_options[key] = bool(e.control.value)
            persist_settings()
            retranslate_if_present("已更新翻译规则并重新翻译")
            page.update()

        return ft.Switch(
            label=label,
            value=translation_options[key],
            on_change=_on_change,
        )

    def on_max_history_change(e):
        try:
            app_state["max_history"] = int(max_history_dropdown.value)
        except (TypeError, ValueError):
            return
        persist_settings()
        pruned = prune_history(history_records, app_state["max_history"])
        if len(pruned) != len(history_records):
            history_records[:] = pruned
            try:
                save_history(history_records)
            except Exception:
                pass
            refresh_history()
        page.update()

    max_history_dropdown = ft.Dropdown(
        label="历史保留上限",
        value=str(app_state["max_history"]) if app_state["max_history"] in (20, 50, 100, 200) else "20",
        options=[ft.dropdown.Option(v) for v in ("20", "50", "100", "200")],
        width=140,
        dense=True,
        on_select=on_max_history_change,
    )

    rules_dialog = ft.AlertDialog(
        modal=False,
        title=ft.Row(
            [
                ft.Icon(ft.Icons.SETTINGS, color=palette["primary"], size=20),
                ft.Text("翻译规则与偏好", size=18, weight=ft.FontWeight.W_600),
            ],
            spacing=8,
        ),
        content=ft.Container(
            width=380,
            content=ft.Column(
                [
                    ft.Text("设置会自动记住，调整规则后立即重译当前文本。", size=12, color=palette["muted"]),
                    _make_option_switch("reverse_word_order", "反转词语顺序"),
                    _make_option_switch("reverse_sentence_order", "反转句子顺序"),
                    _make_option_switch("keep_ascii", "保留英文与数字原样（不倒序）"),
                    _make_option_switch("auto_capitalize", "句首字母自动大写"),
                    _make_option_switch("trim_punct_space", "去掉中文标点后的多余空格"),
                    _make_option_switch("normalize_ascii_punct", "中文标点转为英文标点"),
                    ft.Divider(height=1, color=palette["divider"]),
                    max_history_dropdown,
                ],
                spacing=6,
                tight=True,
            ),
        ),
        actions=[ft.TextButton(content="关闭", on_click=lambda e: page.pop_dialog())],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    rules_button = ft.IconButton(
        icon=ft.Icons.SETTINGS,
        icon_color=palette["muted"],
        tooltip="翻译规则设置",
        on_click=lambda e: page.show_dialog(rules_dialog),
    )

    # --- 自定义词典弹窗 ---
    dict_list_view = ft.ListView(height=240, spacing=6, padding=0)
    dict_key_field = ft.TextField(
        label="原文关键词",
        hint_text="例如：阿弥诺斯",
        dense=True,
        expand=True,
    )
    dict_val_field = ft.TextField(
        label="目标译文",
        hint_text="例如：Aminoac",
        dense=True,
        expand=True,
    )
    dict_count_badge = ft.TextButton(
        content=f"词典（{len(CUSTOM_TRANSLATION_DICT)}）",
        icon=ft.Icons.BOOK,
    )

    def update_dict_button_label():
        dict_count_badge.content = f"词典（{len(CUSTOM_TRANSLATION_DICT)}）"

    def refresh_dict_list():
        dict_list_view.controls.clear()
        if not CUSTOM_TRANSLATION_DICT:
            dict_list_view.controls.append(
                ft.Container(
                    content=ft.Text("暂无自定义词条", color=palette["muted"], size=13),
                    padding=16,
                    alignment=ft.Alignment(0, 0),
                )
            )
            return

        for word, replacement in CUSTOM_TRANSLATION_DICT.items():
            def _delete_entry(_, w=word):
                updated = dict(CUSTOM_TRANSLATION_DICT)
                updated.pop(w, None)
                try:
                    save_custom_dict(updated)
                except Exception as exc:
                    notify(f"词典保存失败：{exc}", is_error=True)
                    return
                update_dict_button_label()
                refresh_dict_list()
                retranslate_if_present(f"已删除词条「{w}」并重新翻译")
                page.update()

            dict_list_view.controls.append(
                ft.Container(
                    bgcolor=palette["bg"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                    content=ft.Row(
                        [
                            ft.Text(word, size=13, weight=ft.FontWeight.W_600, color=palette["text"], expand=True),
                            ft.Text("→", size=13, color=palette["muted"]),
                            ft.Text(str(replacement), size=13, color=palette["primary"], expand=True),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE,
                                icon_size=18,
                                icon_color=palette["muted"],
                                tooltip="删除词条",
                                on_click=_delete_entry,
                            ),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

    def add_dict_entry(e):
        key = (dict_key_field.value or "").strip()
        val = (dict_val_field.value or "").strip()
        if not key or not val:
            notify("请同时填写原文关键词与目标译文", is_error=True)
            return
        updated = dict(CUSTOM_TRANSLATION_DICT)
        updated[key] = val
        try:
            save_custom_dict(updated)
        except Exception as exc:
            notify(f"词典保存失败：{exc}", is_error=True)
            return
        dict_key_field.value = ""
        dict_val_field.value = ""
        update_dict_button_label()
        refresh_dict_list()
        retranslate_if_present(f"已保存词条「{key}」并重新翻译")
        page.update()

    def close_dict_dialog(e):
        page.pop_dialog()

    async def export_dict_click(e):
        if not CUSTOM_TRANSLATION_DICT:
            notify("当前没有可导出的词典词条")
            return
        save_path = await file_picker.save_file(
            dialog_title="导出自定义词典",
            file_name="custom_dict.json",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json", "csv"],
        )
        if not save_path:
            return
        try:
            export_custom_dict(save_path)
            notify(f"词典已导出：{os.path.basename(save_path)}")
        except Exception as exc:
            notify(f"导出词典失败：{exc}", is_error=True)

    async def _do_import_dict(merge: bool):
        files = await file_picker.pick_files(
            dialog_title="选择词典文件（合并导入）" if merge else "选择词典文件（覆盖导入）",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json", "csv"],
            allow_multiple=False,
        )
        if not files or not files[0].path:
            return
        try:
            result = import_custom_dict(files[0].path, merge=merge)
            update_dict_button_label()
            refresh_dict_list()
            retranslate_if_present("已导入词典并重新翻译")
            notify(f"词典{'合并' if merge else '覆盖'}导入成功，共 {len(result)} 条")
        except Exception as exc:
            notify(f"导入词典失败：{exc}", is_error=True)

    async def import_dict_merge_click(e):
        await _do_import_dict(merge=True)

    async def import_dict_replace_click(e):
        await _do_import_dict(merge=False)

    dict_dialog = ft.AlertDialog(
        modal=False,
        title=ft.Row(
            [
                ft.Icon(ft.Icons.BOOK, color=palette["primary"], size=20),
                ft.Text("自定义词典", size=18, weight=ft.FontWeight.W_600),
            ],
            spacing=8,
        ),
        content=ft.Container(
            width=480,
            content=ft.Column(
                [
                    ft.Text("命中的词条将直接替换为目标译文，保存后立即生效。", size=12, color=palette["muted"]),
                    ft.Row(
                        [
                            dict_key_field,
                            dict_val_field,
                            ft.IconButton(
                                icon=ft.Icons.ADD,
                                icon_color=palette["primary"],
                                tooltip="添加 / 更新词条",
                                on_click=add_dict_entry,
                            ),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Divider(height=1, color=palette["divider"]),
                    dict_list_view,
                    ft.Row(
                        [
                            ft.TextButton(
                                content="合并导入",
                                icon=ft.Icons.FILE_UPLOAD,
                                on_click=import_dict_merge_click,
                            ),
                            ft.TextButton(
                                content="覆盖导入",
                                icon=ft.Icons.SWAP_VERT,
                                on_click=import_dict_replace_click,
                            ),
                            ft.Container(expand=True),
                            ft.TextButton(
                                content="导出词典",
                                icon=ft.Icons.FILE_DOWNLOAD,
                                on_click=export_dict_click,
                            ),
                        ],
                        spacing=4,
                    ),
                ],
                spacing=10,
                tight=True,
            ),
        ),
        actions=[ft.TextButton(content="关闭", on_click=close_dict_dialog)],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def open_dict_dialog(e):
        refresh_dict_list()
        page.show_dialog(dict_dialog)

    dict_count_badge.on_click = open_dict_dialog

    # --- 输入 / 输出控件 ---
    def on_input_change(e):
        char_count_text.value = f"{len(input_field.value or '')} 字符"
        page.update()

    def _source_hint_text():
        if app_state["mode"] == "to_pinyin":
            return "粘贴阿弥诺斯语文本，还原为正常词序的拼音或词典原文..."
        return f"输入中文内容，或导入 {ext_label} 文档/字幕..."

    input_field = ft.TextField(
        multiline=True,
        min_lines=5 if is_mobile else 10,
        max_lines=10 if is_mobile else 16,
        expand=True,
        autofocus=not is_mobile,
        border=ft.InputBorder.NONE,
        filled=False,
        hint_text=_source_hint_text(),
        text_size=16 if is_mobile else 17,
        color=palette["text"],
        on_change=on_input_change,
    )

    output_field = ft.TextField(
        multiline=True,
        min_lines=5 if is_mobile else 10,
        max_lines=10 if is_mobile else 16,
        expand=True,
        read_only=True,
        border=ft.InputBorder.NONE,
        filled=False,
        hint_text="还原结果" if app_state["mode"] == "to_pinyin" else "翻译结果",
        text_size=16 if is_mobile else 17,
        color=palette["primary"],
    )

    def toggle_mode_click(e):
        app_state["mode"] = "to_pinyin" if app_state["mode"] == "to_aminoac" else "to_aminoac"
        sync_mode_headers()
        input_field.hint_text = _source_hint_text()
        output_field.hint_text = "还原结果" if app_state["mode"] == "to_pinyin" else "翻译结果"
        if (output_field.value or "").strip():
            # 将上次结果填入输入框，方便一键正反互转
            input_field.value = output_field.value
            char_count_text.value = f"{len(input_field.value or '')} 字符"
            output_field.value = translate_by_mode(input_field.value.strip(), current_style())
        persist_settings()
        status_text.value = (
            "已切换为：阿弥诺斯语 → 拼音还原"
            if app_state["mode"] == "to_pinyin"
            else "已切换为：中文 → 阿弥诺斯语"
        )
        status_text.color = palette["muted"]
        page.update()

    mode_toggle_button = ft.IconButton(
        icon=ft.Icons.SWAP_HORIZ,
        icon_size=20,
        icon_color=palette["primary"],
        tooltip="切换方向：中文→阿弥诺斯语 / 阿弥诺斯语→拼音还原",
        on_click=toggle_mode_click,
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
        color=palette["primary"],
        text_style=ft.TextStyle(weight=ft.FontWeight.W_600, color=palette["primary"]),
        on_select=on_tone_select,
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
            export_state["name"] = "translated.txt"
            export_state["ext"] = "txt"
            export_state["source_path"] = None
            status_text.value = "还原完成" if app_state["mode"] == "to_pinyin" else "翻译完成"
            status_text.color = palette["muted"]
            hist_style = f"{style.name}·还原" if app_state["mode"] == "to_pinyin" else style.name
            record_history(source_text, translated, hist_style)
        except Exception as exc:
            output_field.value = ""
            notify(f"翻译失败：{exc}", is_error=True)
        page.update()

    def clear_click(e):
        input_field.value = ""
        output_field.value = ""
        selected_file_text.value = ""
        char_count_text.value = "0 字符"
        export_state["name"] = "translated.txt"
        export_state["ext"] = "txt"
        export_state["source_path"] = None
        status_text.value = "已清空"
        status_text.color = palette["muted"]
        page.update()

    async def copy_click(e):
        await copy_to_clipboard(output_field.value or "")

    async def translate_file_click(e):
        files = await file_picker.pick_files(
            dialog_title="选择要翻译的文档或字幕",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=allowed_exts,
            allow_multiple=False,
        )
        if not files:
            return

        file_path = files[0].path
        if not file_path:
            notify("无法获取所选文件路径", is_error=True)
            return

        file_name = os.path.basename(file_path)
        stem, raw_ext = os.path.splitext(file_name)
        ext = raw_ext.lstrip(".").lower()
        selected_file_text.value = f"已选：{file_name}"
        style = current_style()
        is_sub = is_subtitle_file(file_path)
        set_busy(True, f"正在翻译{'字幕' if is_sub else '文档'} {file_name}...")
        try:
            result_text = await asyncio.to_thread(
                process_file_to_text, file_path, style, None, translation_options
            )
            output_field.value = result_text
            if is_sub:
                export_state["name"] = f"{stem}_aminoac.{ext}"
                export_state["ext"] = ext
                export_state["source_path"] = file_path
                tag = "[字幕]"
            elif ext == "docx" and DOCX_SUPPORT:
                export_state["name"] = f"{stem}_aminoac.docx"
                export_state["ext"] = "docx"
                export_state["source_path"] = file_path
                tag = "[文档]"
            else:
                export_state["name"] = f"{stem}_aminoac.txt"
                export_state["ext"] = "txt"
                export_state["source_path"] = file_path
                tag = "[文档]"
            record_history(f"{tag} {file_name}", result_text, style)
            notify(f"{'字幕' if is_sub else '文档'}翻译完成：{file_name}")
        except Exception as exc:
            notify(f"文件翻译失败：{exc}", is_error=True)
        finally:
            set_busy(False)

    async def batch_translate_click(e):
        files = await file_picker.pick_files(
            dialog_title="选择要批量翻译的文件",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=allowed_exts,
            allow_multiple=True,
        )
        if not files:
            return

        file_paths = [f.path for f in files if f.path]
        if not file_paths:
            notify("无法获取所选文件路径", is_error=True)
            return

        output_dir = await file_picker.get_directory_path(
            dialog_title="选择批量翻译输出目录"
        )
        if not output_dir:
            return

        style = current_style()
        opts_snapshot = dict(translation_options)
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
                opts_snapshot,
                _on_progress,
            )
            ok_list = summary["succeeded"]
            err_list = summary["failed"]
            lines = [f"成功：{len(ok_list)} 个，失败：{len(err_list)} 个", f"输出目录：{output_dir}", ""]
            for _, dst in ok_list:
                lines.append(f"✔ {os.path.basename(dst)}")
            for src, err in err_list:
                lines.append(f"✘ {os.path.basename(src)}：{err}")

            result_summary = "\n".join(lines)
            record_history(
                f"[批量] {len(file_paths)} 个文件",
                f"成功 {len(ok_list)} / 失败 {len(err_list)} → {output_dir}",
                style,
            )

            async def _export_batch_zip(_):
                dst_paths = [dst for _, dst in ok_list]
                if not dst_paths:
                    notify("没有可打包的输出文件")
                    return
                zip_path = await file_picker.save_file(
                    dialog_title="打包批量翻译结果为 ZIP",
                    file_name="aminoac_batch_results.zip",
                    file_type=ft.FilePickerFileType.CUSTOM,
                    allowed_extensions=["zip"],
                )
                if not zip_path:
                    return
                try:
                    await asyncio.to_thread(create_zip_from_files, dst_paths, zip_path)
                    notify(f"已打包 ZIP：{os.path.basename(zip_path)}")
                except Exception as zip_exc:
                    notify(f"打包 ZIP 失败：{zip_exc}", is_error=True)

            dialog_actions = [
                ft.TextButton(content="关闭", on_click=lambda _: page.pop_dialog()),
            ]
            if ok_list:
                dialog_actions.insert(
                    0,
                    ft.TextButton(
                        content="打包为 ZIP",
                        icon=ft.Icons.FOLDER_ZIP,
                        on_click=_export_batch_zip,
                    ),
                )

            page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("批量翻译完成", size=18, weight=ft.FontWeight.W_600),
                    content=ft.Container(
                        width=480,
                        content=ft.Column(
                            [ft.Text(result_summary, size=13, selectable=True)],
                            scroll=ft.ScrollMode.AUTO,
                            tight=True,
                        ),
                    ),
                    actions=dialog_actions,
                    actions_alignment=ft.MainAxisAlignment.END,
                )
            )
            status_text.value = f"批量完成：成功 {len(ok_list)}，失败 {len(err_list)}"
            status_text.color = palette["muted"] if not err_list else palette["error"]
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
        elif ext == "txt" and DOCX_SUPPORT:
            allowed.append("docx")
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
            else:
                with open(save_path, "w", encoding="utf-8") as f:
                    f.write(content + ("\n" if save_ext in (".srt", ".vtt") else ""))
            notify(f"已保存至：{os.path.basename(save_path)}")
        except Exception as exc:
            notify(f"保存失败：{exc}", is_error=True)

    async def speak_click(e):
        nonlocal is_speaking
        if not tts_enabled:
            notify("当前平台/环境暂不支持朗读")
            return
        text = (input_field.value or "").strip() or (output_field.value or "").strip()
        if not text:
            notify("没有可朗读的内容")
            return
        if is_speaking:
            notify("正在朗读中，请稍候")
            return

        is_speaking = True
        speak_button.disabled = True
        mode_label = (
            "倒放朗读" if (tts_settings["reverse"] and audio_backend != "gtts") else "原音朗读"
        )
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
                    await asyncio.to_thread(
                        synthesize_android_wav,
                        text,
                        wav_path,
                        tts_settings["rate"],
                        True,
                    )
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
            status_text.color = palette["muted"]
        except Exception as exc:
            notify(f"朗读失败：{exc}", is_error=True)
        finally:
            is_speaking = False
            speak_button.disabled = False
            set_busy(False)

    # --- 朗读设置弹窗（语音 / 语速 / 原音或倒放 / 导出 WAV） ---
    def _update_tts_tooltips():
        if not tts_enabled:
            speak_button.tooltip = "当前平台暂不支持朗读"
        elif tts_settings["reverse"]:
            speak_button.tooltip = f"倒放朗读（语速 {tts_settings['rate']}）"
        else:
            speak_button.tooltip = f"原音朗读（语速 {tts_settings['rate']}）"

    def _on_voice_select(e):
        tts_settings["voice_id"] = tts_voice_dropdown.value or None
        persist_settings()

    tts_voice_dropdown = ft.Dropdown(
        label="系统语音",
        hint_text="自动选择中文语音",
        options=[],
        dense=True,
        on_select=_on_voice_select,
    )
    tts_rate_label = ft.Text(f"语速：{tts_settings['rate']}", size=13, color=palette["text"])

    def on_rate_change(e):
        rate_val = int(round(tts_rate_slider.value))
        tts_settings["rate"] = rate_val
        tts_rate_label.value = f"语速：{rate_val}"
        persist_settings()
        _update_tts_tooltips()
        page.update()

    tts_rate_slider = ft.Slider(
        min=100,
        max=260,
        divisions=16,
        value=tts_settings["rate"],
        label="{value}",
        on_change=on_rate_change,
    )

    def on_reverse_change(e):
        tts_settings["reverse"] = bool(tts_reverse_switch.value)
        persist_settings()
        _update_tts_tooltips()
        page.update()

    tts_reverse_switch = ft.Switch(
        label="倒放音频（阿弥诺斯语效果）",
        value=tts_settings["reverse"],
        on_change=on_reverse_change,
    )

    async def export_wav_click(e):
        if not tts_enabled:
            notify("当前平台/环境暂不支持导出音频")
            return
        text = (input_field.value or "").strip() or (output_field.value or "").strip()
        if not text:
            notify("没有可导出语音的内容")
            return
        is_mp3 = audio_backend == "gtts"
        ext = "mp3" if is_mp3 else "wav"
        default_name = (
            "aminoac_gtts.mp3"
            if is_mp3
            else ("aminoac_reversed.wav" if tts_settings["reverse"] else "aminoac_original.wav")
        )
        save_path = await file_picker.save_file(
            dialog_title=f"导出 {ext.upper()} 音频",
            file_name=default_name,
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=[ext],
        )
        if not save_path:
            return
        set_busy(True, f"正在合成并导出 {ext.upper()}...")

        def _export():
            with audio_lock:
                if audio_backend == "desktop":
                    synthesize_audio(
                        text,
                        save_path,
                        voice_id=tts_settings["voice_id"],
                        rate=tts_settings["rate"],
                        reverse=tts_settings["reverse"],
                    )
                elif audio_backend == "android_tts":
                    synthesize_android_wav(
                        text,
                        save_path,
                        rate=tts_settings["rate"],
                        reverse=tts_settings["reverse"],
                    )
                elif audio_backend == "gtts":
                    synthesize_gtts_mp3(text, save_path)

        try:
            await asyncio.to_thread(_export)
            notify(f"音频已导出：{os.path.basename(save_path)}")
        except Exception as exc:
            notify(f"导出音频失败：{exc}", is_error=True)
        finally:
            set_busy(False)

    tts_dialog = ft.AlertDialog(
        modal=False,
        title=ft.Row(
            [
                ft.Icon(ft.Icons.RECORD_VOICE_OVER, color=palette["primary"], size=20),
                ft.Text("朗读设置", size=18, weight=ft.FontWeight.W_600),
            ],
            spacing=8,
        ),
        content=ft.Container(
            width=420,
            content=ft.Column(
                [
                    tts_voice_dropdown,
                    tts_rate_label,
                    tts_rate_slider,
                    tts_reverse_switch,
                    ft.Divider(height=1, color=palette["divider"]),
                    ft.OutlinedButton(
                        content="导出当前内容为 WAV",
                        icon=ft.Icons.AUDIO_FILE,
                        on_click=export_wav_click,
                    ),
                ],
                spacing=10,
                tight=True,
            ),
        ),
        actions=[ft.TextButton(content="关闭", on_click=lambda e: page.pop_dialog())],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    async def open_tts_dialog(e):
        if not tts_enabled:
            notify("当前平台/环境暂不支持朗读设置")
            return
        page.show_dialog(tts_dialog)
        if not tts_settings["voices_loaded"]:
            voices = await asyncio.to_thread(list_tts_voices)
            tts_voice_dropdown.options = [
                ft.dropdown.Option(
                    key=v["id"],
                    text=f"[中文] {v['name']}" if v["is_chinese"] else v["name"],
                )
                for v in voices
            ]
            if voices and not tts_settings["voice_id"]:
                tts_voice_dropdown.value = voices[0]["id"]
                tts_settings["voice_id"] = voices[0]["id"]
            tts_settings["voices_loaded"] = True
            page.update()

    tts_settings_button = ft.IconButton(
        icon=ft.Icons.TUNE,
        icon_color=palette["muted"] if tts_enabled else palette["disabled"],
        tooltip="朗读设置（语音 / 语速 / 倒放 / 导出 WAV）" if tts_enabled else "当前平台暂不支持朗读",
        disabled=not tts_enabled,
        on_click=open_tts_dialog,
    )

    # --- 逐词对照弹窗 ---
    breakdown_list_view = ft.ListView(height=300, spacing=6, padding=0)
    _SOURCE_BADGE_MAP = {
        "dict": "词典",
        "punct": "标点",
        "ascii": "保留",
        "pinyin": "拼音",
    }

    def open_breakdown_dialog(e):
        source_text = (input_field.value or "").strip()
        if not source_text:
            notify("请先输入要拆解的中文内容")
            return
        rows = translate_breakdown(source_text, current_style(), options=translation_options)
        breakdown_list_view.controls.clear()
        for row in rows:
            src_tag = _SOURCE_BADGE_MAP.get(row["source"], row["source"])

            def _add_to_dict(_, word=row["word"]):
                page.pop_dialog()
                dict_key_field.value = word
                dict_val_field.value = ""
                refresh_dict_list()
                page.show_dialog(dict_dialog)

            breakdown_list_view.controls.append(
                ft.Container(
                    bgcolor=palette["bg"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                    content=ft.Row(
                        [
                            ft.Text(row["word"], size=13, weight=ft.FontWeight.W_600, color=palette["text"], expand=2),
                            ft.Text(row["pinyin"], size=12, color=palette["muted"], expand=2),
                            ft.Text(row["result"], size=13, color=palette["primary"], expand=2),
                            ft.Container(
                                content=ft.Text(src_tag, size=11, color=palette["primary"]),
                                bgcolor=palette["primary_soft"],
                                border_radius=4,
                                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                                icon_size=18,
                                icon_color=palette["muted"],
                                tooltip="添加到自定义词典",
                                visible=row["source"] != "punct",
                                on_click=_add_to_dict,
                            ),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        page.show_dialog(
            ft.AlertDialog(
                title=ft.Row(
                    [
                        ft.Icon(ft.Icons.FORMAT_LIST_BULLETED, color=palette["primary"], size=20),
                        ft.Text(f"逐词对照（{len(rows)} 项）", size=18, weight=ft.FontWeight.W_600),
                    ],
                    spacing=8,
                ),
                content=ft.Container(
                    width=520,
                    content=ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text("分词", size=12, weight=ft.FontWeight.W_600, color=palette["muted"], expand=2),
                                    ft.Text("拼音", size=12, weight=ft.FontWeight.W_600, color=palette["muted"], expand=2),
                                    ft.Text("结果", size=12, weight=ft.FontWeight.W_600, color=palette["muted"], expand=2),
                                    ft.Text("来源", size=12, weight=ft.FontWeight.W_600, color=palette["muted"]),
                                    ft.Container(width=32),
                                ],
                                spacing=6,
                            ),
                            ft.Divider(height=1, color=palette["divider"]),
                            breakdown_list_view,
                        ],
                        spacing=8,
                        tight=True,
                    ),
                ),
                actions=[ft.TextButton(content="关闭", on_click=lambda _: page.pop_dialog())],
                actions_alignment=ft.MainAxisAlignment.END,
            )
        )

    breakdown_button = ft.IconButton(
        icon=ft.Icons.FORMAT_LIST_BULLETED,
        icon_color=palette["muted"],
        tooltip="查看逐词对照（分词 → 拼音 → 倒序结果）",
        on_click=open_breakdown_dialog,
    )

    upload_button = ft.IconButton(
        icon=ft.Icons.UPLOAD_FILE,
        icon_color=palette["muted"],
        tooltip=f"导入并翻译单个文档/字幕 ({ext_label})",
        on_click=translate_file_click,
    )
    batch_button = ft.IconButton(
        icon=ft.Icons.LIBRARY_BOOKS,
        icon_color=palette["muted"],
        tooltip="批量翻译多个文件（DOCX 原格式导出，字幕保留时间轴）",
        on_click=batch_translate_click,
    )
    clear_button = ft.IconButton(
        icon=ft.Icons.CLEAR,
        icon_color=palette["muted"],
        tooltip="清空",
        on_click=clear_click,
    )
    copy_button = ft.IconButton(
        icon=ft.Icons.CONTENT_COPY,
        icon_color=palette["muted"],
        tooltip="复制译文",
        on_click=copy_click,
    )
    speak_button = ft.IconButton(
        icon=ft.Icons.VOLUME_UP,
        icon_color=palette["muted"] if tts_enabled else palette["disabled"],
        tooltip="倒放朗读（将原文语音倒放）" if tts_enabled else "当前平台暂不支持倒放朗读",
        disabled=not tts_enabled,
        on_click=speak_click,
    )
    save_button = ft.IconButton(
        icon=ft.Icons.SAVE_ALT,
        icon_color=palette["muted"],
        tooltip="保存译文（文档为 TXT，字幕保留原格式）",
        on_click=save_result_click,
    )
    translate_button = ft.Button(
        content="翻译",
        bgcolor=palette["primary"],
        color="#FFFFFF",
        height=38,
        width=96,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6)),
        on_click=translate_click,
    )

    # --- 历史记录（搜索 + 单条删除） ---
    history_view = ft.ListView(expand=True, spacing=8, padding=0)

    def on_history_search_change(e):
        refresh_history()
        page.update()

    history_search_field = ft.TextField(
        hint_text="搜索历史...",
        prefix_icon=ft.Icons.SEARCH,
        dense=True,
        width=180 if is_mobile else 220,
        height=36,
        text_size=13,
        content_padding=ft.Padding.symmetric(horizontal=8, vertical=4),
        border_color=palette["border"],
        on_change=on_history_search_change,
    )

    async def export_history_click(e):
        if not history_records:
            notify("暂无可导出的历史记录")
            return
        save_path = await file_picker.save_file(
            dialog_title="导出历史记录",
            file_name="translation_history.csv",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["csv", "json", "txt"],
        )
        if not save_path:
            return
        try:
            await asyncio.to_thread(export_history, history_records, save_path)
            notify(f"历史已导出：{os.path.basename(save_path)}")
        except Exception as exc:
            notify(f"导出历史失败：{exc}", is_error=True)

    export_history_button = ft.IconButton(
        icon=ft.Icons.FILE_DOWNLOAD,
        icon_size=19,
        icon_color=palette["muted"],
        tooltip="导出历史记录（CSV / JSON / TXT）",
        on_click=export_history_click,
    )

    def clear_history_click(e):
        if not history_records:
            return
        pinned_only = [r for r in history_records if r.pinned]
        if len(pinned_only) == len(history_records):
            notify("当前记录均已置顶收藏，如需清空请先取消置顶")
            return
        history_records[:] = pinned_only
        try:
            save_history(history_records)
        except Exception as exc:
            notify(f"清空历史失败：{exc}", is_error=True)
            return
        refresh_history()
        notify("已清空未置顶的历史记录" if pinned_only else "历史记录已清空")

    def toggle_pin_record(record: HistoryRecord):
        if record in history_records:
            record.pinned = not record.pinned
            history_records[:] = prune_history(history_records, max(app_state["max_history"], len(history_records)))
            try:
                save_history(history_records)
            except Exception as exc:
                notify(f"更新置顶状态失败：{exc}", is_error=True)
                return
            refresh_history()
            page.update()

    def delete_record(record: HistoryRecord):
        if record in history_records:
            history_records.remove(record)
            try:
                save_history(history_records)
            except Exception as exc:
                notify(f"删除记录失败：{exc}", is_error=True)
                return
            refresh_history()
            page.update()

    def restore_record(rec: HistoryRecord):
        if not rec.input.startswith(("[文档] ", "[字幕] ", "[批量] ")):
            input_field.value = rec.input
            char_count_text.value = f"{len(rec.input)} 字符"
        output_field.value = rec.output
        if rec.style in style_map:
            tone_dropdown.value = rec.style
            tone_desc_text.value = style_map[rec.style].description
        status_text.value = f"已恢复 {rec.timestamp} 的记录"
        status_text.color = palette["muted"]
        page.update()

    def refresh_history():
        query = (history_search_field.value or "").strip().lower()
        filtered = [
            rec
            for rec in history_records
            if not query
            or query in (rec.input or "").lower()
            or query in (rec.output or "").lower()
            or query in (rec.style or "").lower()
        ]
        if query:
            history_count_text.value = f"历史记录（{len(filtered)}/{len(history_records)}）"
        else:
            history_count_text.value = f"历史记录（{len(history_records)}）"

        history_view.controls.clear()
        if not filtered:
            history_view.controls.append(
                ft.Container(
                    content=ft.Text(
                        "未找到匹配的历史记录" if query else "暂无翻译历史",
                        color=palette["muted"],
                        size=13,
                    ),
                    padding=20,
                    alignment=ft.Alignment(0, 0),
                )
            )
            return

        for rec in filtered:
            async def _on_copy(_, output=rec.output):
                await copy_to_clipboard(output, "已复制该条译文")

            def _on_restore(_, record=rec):
                restore_record(record)

            def _on_delete(_, record=rec):
                delete_record(record)

            def _on_pin(_, record=rec):
                toggle_pin_record(record)

            card = ft.Container(
                bgcolor=palette["surface"],
                border=ft.Border.all(1, "#F59E0B" if rec.pinned else palette["border"]),
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                content=ft.Row(
                    [
                        ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Container(
                                            content=ft.Text(
                                                rec.style or "未知",
                                                size=11,
                                                color=palette["primary"],
                                                weight=ft.FontWeight.W_600,
                                            ),
                                            bgcolor=palette["primary_soft"],
                                            border_radius=4,
                                            padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                                        ),
                                        ft.Text(rec.timestamp, size=11, color=palette["muted"]),
                                    ],
                                    spacing=8,
                                ),
                                ft.Text(_preview(rec.input, 50), size=13, color=palette["text"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Text(_preview(rec.output, 60), size=13, color=palette["muted"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                            ],
                            spacing=4,
                            expand=True,
                        ),
                        ft.Row(
                            [
                                ft.IconButton(
                                    icon=ft.Icons.STAR if rec.pinned else ft.Icons.STAR_BORDER,
                                    icon_size=18,
                                    icon_color="#F59E0B" if rec.pinned else palette["muted"],
                                    tooltip="取消置顶收藏" if rec.pinned else "置顶收藏（不受上限裁剪）",
                                    on_click=_on_pin,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.RESTORE,
                                    icon_size=18,
                                    icon_color=palette["muted"],
                                    tooltip="恢复到编辑区",
                                    on_click=_on_restore,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.CONTENT_COPY,
                                    icon_size=18,
                                    icon_color=palette["muted"],
                                    tooltip="复制译文",
                                    on_click=_on_copy,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.CLOSE,
                                    icon_size=18,
                                    icon_color=palette["muted"],
                                    tooltip="删除该条记录",
                                    on_click=_on_delete,
                                ),
                            ],
                            spacing=0,
                        ),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )
            history_view.controls.append(card)

    refresh_history()

    # --- 布局组装 ---
    source_divider = ft.Divider(height=1, color=palette["divider"])
    target_divider = ft.Divider(height=1, color=palette["divider"])
    pane_divider = (
        ft.Divider(height=1, color=palette["border"])
        if is_mobile
        else ft.VerticalDivider(width=1, color=palette["border"])
    )

    source_header_row = ft.Row(
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=6,
    )
    target_header_row = ft.Row(
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=8,
    )
    selected_file_box = ft.Container(selected_file_text, expand=True, padding=ft.Padding.only(left=4))
    tone_desc_box = ft.Container(tone_desc_text, expand=True)

    def sync_mode_headers():
        if app_state["mode"] == "to_pinyin":
            # 逆向还原模式：阿弥诺斯语风格选择放在左侧输入栏，还原目标放在右侧输出栏
            source_header_row.controls = [
                tone_dropdown,
                tone_desc_box,
                selected_file_box,
                mode_toggle_button,
            ]
            target_header_row.controls = [
                restored_label,
            ]
        else:
            # 正向翻译模式：中文在左侧输入栏，目标风格选择在右侧输出栏
            source_header_row.controls = [
                source_label,
                selected_file_box,
                mode_toggle_button,
            ]
            target_header_row.controls = [
                tone_dropdown,
                tone_desc_box,
            ]

    sync_mode_headers()

    source_pane = ft.Container(
        expand=True,
        padding=16,
        content=ft.Column(
            [
                source_header_row,
                source_divider,
                ft.Container(input_field, expand=True),
                ft.Row(
                    [
                        upload_button,
                        batch_button,
                        clear_button,
                        ft.Container(expand=True),
                        char_count_text,
                        translate_button,
                    ],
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
                    [
                        copy_button,
                        speak_button,
                        tts_settings_button,
                        breakdown_button,
                        save_button,
                        ft.Container(expand=True),
                        progress_ring,
                        status_text,
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=2,
                ),
            ],
            spacing=8,
            expand=True,
        ),
    )

    translation_card = ft.Container(
        bgcolor=palette["surface"],
        border=ft.Border.all(1, palette["border"]),
        border_radius=12,
        height=440 if is_mobile else 370,
        content=(
            ft.Column([source_pane, pane_divider, target_pane], spacing=0, expand=True)
            if is_mobile
            else ft.Row([source_pane, pane_divider, target_pane], spacing=0, expand=True)
        ),
    )

    # --- 主题切换 ---
    def apply_theme():
        page.theme_mode = ft.ThemeMode.DARK if is_dark else ft.ThemeMode.LIGHT
        page.bgcolor = palette["bg"]
        if isinstance(app_logo, ft.Icon):
            app_logo.color = palette["primary"]
        app_title.color = palette["text"]
        version_text.color = palette["muted"]
        version_badge.bgcolor = palette["divider"]
        source_label.color = palette["primary"]
        restored_label.color = palette["primary"]
        selected_file_text.color = palette["primary"]
        tone_desc_text.color = palette["muted"]
        char_count_text.color = palette["muted"]
        status_text.color = palette["muted"]
        history_icon.color = palette["muted"]
        history_count_text.color = palette["text"]
        input_field.color = palette["text"]
        output_field.color = palette["primary"]
        tone_dropdown.color = palette["primary"]
        tone_dropdown.text_style = ft.TextStyle(weight=ft.FontWeight.W_600, color=palette["primary"])
        translate_button.bgcolor = palette["primary"]
        source_divider.color = palette["divider"]
        target_divider.color = palette["divider"]
        pane_divider.color = palette["border"]
        translation_card.bgcolor = palette["surface"]
        translation_card.border = ft.Border.all(1, palette["border"])
        history_search_field.border_color = palette["border"]
        for btn in (upload_button, batch_button, clear_button, copy_button, breakdown_button, save_button, rules_button, export_history_button, theme_button):
            btn.icon_color = palette["muted"]
        mode_toggle_button.icon_color = palette["primary"]
        speak_button.icon_color = palette["muted"] if tts_enabled else palette["disabled"]
        tts_settings_button.icon_color = palette["muted"] if tts_enabled else palette["disabled"]
        tts_rate_label.color = palette["text"]
        theme_button.icon = ft.Icons.LIGHT_MODE if is_dark else ft.Icons.DARK_MODE
        theme_button.tooltip = "切换浅色模式" if is_dark else "切换深色模式"
        refresh_history()
        page.update()

    def toggle_theme_click(e):
        nonlocal is_dark, palette
        is_dark = not is_dark
        palette = dict(DARK_PALETTE if is_dark else LIGHT_PALETTE)
        persist_settings()
        apply_theme()

    theme_button = ft.IconButton(
        icon=ft.Icons.LIGHT_MODE if is_dark else ft.Icons.DARK_MODE,
        icon_color=palette["muted"],
        tooltip="切换浅色模式" if is_dark else "切换深色模式",
        on_click=toggle_theme_click,
    )

    # --- 快捷键 Ctrl+Enter / Cmd+Enter 翻译 ---
    def on_keyboard(e: ft.KeyboardEvent):
        if (e.ctrl or e.meta) and e.key == "Enter":
            translate_click()

    page.on_keyboard_event = on_keyboard

    header = ft.Row(
        [
            app_logo,
            app_title,
            version_badge,
            ft.Container(expand=True),
            dict_count_badge,
            rules_button,
            theme_button,
        ],
        spacing=4,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    history_header = ft.Row(
        [
            history_icon,
            history_count_text,
            ft.Container(expand=True),
            history_search_field,
            export_history_button,
            ft.TextButton(
                content="清空",
                icon=ft.Icons.DELETE_OUTLINE,
                on_click=clear_history_click,
            ),
        ],
        spacing=4,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    root_layout = ft.Column(
        [
            header,
            translation_card,
            ft.Container(height=6),
            history_header,
            ft.Container(content=history_view, expand=True),
        ],
        spacing=10 if is_mobile else 12,
        width=None if is_mobile else 1020,
        expand=True,
    )
    page.add(ft.SafeArea(root_layout, expand=True) if is_mobile else root_layout)


if __name__ == "__main__":
    ft.run(main)
