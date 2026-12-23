"""AminoacTranslate Flet 桌面客户端 (适配 Flet 0.85.3)。"""
import asyncio
import os
import sys
import threading

import flet as ft

# 确保项目根目录可被导入
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.audio import TTS_AVAILABLE, speak_text_in_thread
from core.file_io import process_file, supported_extensions
from core.history import HISTORY_DIR, HistoryRecord, load_history, save_history
from core.translate import TONE_STYLES, detect_and_translate

MAX_HISTORY = 20
TEMP_AUDIO = os.path.join(HISTORY_DIR, "temp_audio.wav")

BG_COLOR = "#F1F3F4"
SURFACE_COLOR = "#FFFFFF"
PRIMARY_COLOR = "#1A73E8"
TEXT_COLOR = "#202124"
MUTED_TEXT_COLOR = "#5F6368"
BORDER_COLOR = "#DADCE0"
DIVIDER_COLOR = "#E8EAED"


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
    allowed_exts = supported_extensions()
    ext_label = " / ".join(ext.upper() for ext in allowed_exts)
    tts_enabled = TTS_AVAILABLE and not is_mobile

    page.title = "AminoacTranslate V2.3"
    if not is_mobile:
        page.window.width = 1100
        page.window.height = 800
        page.window.min_width = 900
        page.window.min_height = 640
    page.bgcolor = BG_COLOR
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 14 if is_mobile else 28
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    style_map = {style.name: style for style in TONE_STYLES}
    style_names = [style.name for style in TONE_STYLES]
    history_records = load_history()
    audio_lock = threading.Lock()
    is_speaking = False

    # Flet 0.85+：FilePicker 作为 Service 注册到 page.services
    file_picker = ft.FilePicker()
    page.services.append(file_picker)

    # --- UI 控件 ---
    tone_desc_text = ft.Text(
        value=TONE_STYLES[0].description,
        size=12,
        color=MUTED_TEXT_COLOR,
    )
    selected_file_text = ft.Text(
        value="",
        size=12,
        color=PRIMARY_COLOR,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
    )
    char_count_text = ft.Text(value="0 字符", size=12, color=MUTED_TEXT_COLOR)
    status_text = ft.Text(value="就绪", size=12, color=MUTED_TEXT_COLOR)
    progress_ring = ft.ProgressRing(width=14, height=14, stroke_width=2, visible=False)
    history_count_text = ft.Text(value="历史记录", size=15, weight=ft.FontWeight.W_600, color=TEXT_COLOR)

    def notify(message: str, is_error: bool = False):
        status_text.value = message
        status_text.color = "#D93025" if is_error else MUTED_TEXT_COLOR
        page.show_dialog(
            ft.SnackBar(
                content=ft.Text(message, color=SURFACE_COLOR),
                bgcolor="#D93025" if is_error else "#323232",
                duration=2200,
            )
        )
        page.update()

    def set_busy(busy: bool, message: str = ""):
        progress_ring.visible = busy
        if message:
            status_text.value = message
            status_text.color = PRIMARY_COLOR if busy else MUTED_TEXT_COLOR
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

    def record_history(source: str, target: str, style):
        history_records.insert(0, HistoryRecord(source, target, style))
        if len(history_records) > MAX_HISTORY:
            del history_records[MAX_HISTORY:]
        try:
            save_history(history_records)
        except Exception as exc:
            notify(f"历史记录保存失败：{exc}", is_error=True)
        refresh_history()

    # --- 输入 / 输出控件 ---
    def on_input_change(e):
        char_count_text.value = f"{len(input_field.value or '')} 字符"
        page.update()

    input_field = ft.TextField(
        multiline=True,
        min_lines=5 if is_mobile else 10,
        max_lines=10 if is_mobile else 16,
        expand=True,
        autofocus=not is_mobile,
        border=ft.InputBorder.NONE,
        filled=False,
        hint_text=f"输入中文内容，或点击左下角导入 {ext_label} 文档...",
        text_size=16 if is_mobile else 17,
        color=TEXT_COLOR,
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
        hint_text="翻译结果",
        text_size=16 if is_mobile else 17,
        color=PRIMARY_COLOR,
    )

    def on_tone_select(e):
        style = current_style()
        tone_desc_text.value = style.description
        source_text = (input_field.value or "").strip()
        if source_text and (output_field.value or "").strip():
            try:
                translated = detect_and_translate(source_text, style)
                output_field.value = translated
                status_text.value = f"已切换为「{style.name}」并重新翻译"
                status_text.color = MUTED_TEXT_COLOR
            except Exception as exc:
                status_text.value = f"翻译失败：{exc}"
                status_text.color = "#D93025"
        page.update()

    tone_dropdown = ft.Dropdown(
        value=style_names[0],
        options=[ft.dropdown.Option(name) for name in style_names],
        width=140,
        dense=True,
        border=ft.InputBorder.NONE,
        text_size=15,
        color=PRIMARY_COLOR,
        text_style=ft.TextStyle(weight=ft.FontWeight.W_600, color=PRIMARY_COLOR),
        on_select=on_tone_select,
    )

    # --- 事件处理 ---
    def translate_click(e):
        source_text = (input_field.value or "").strip()
        if not source_text:
            notify("请输入要翻译的中文内容")
            return
        try:
            style = current_style()
            translated = detect_and_translate(source_text, style)
            output_field.value = translated
            status_text.value = "翻译完成"
            status_text.color = MUTED_TEXT_COLOR
            record_history(source_text, translated, style)
        except Exception as exc:
            output_field.value = ""
            notify(f"翻译失败：{exc}", is_error=True)
        page.update()

    def clear_click(e):
        input_field.value = ""
        output_field.value = ""
        selected_file_text.value = ""
        char_count_text.value = "0 字符"
        status_text.value = "已清空"
        status_text.color = MUTED_TEXT_COLOR
        page.update()

    async def copy_click(e):
        await copy_to_clipboard(output_field.value or "")

    async def translate_file_click(e):
        files = await file_picker.pick_files(
            dialog_title="选择要翻译的文档",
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
        selected_file_text.value = f"已选：{file_name}"
        style = current_style()
        set_busy(True, f"正在翻译 {file_name}...")
        try:
            translated_lines = await asyncio.to_thread(process_file, file_path, style)
            result_text = "\n\n".join(line for line in translated_lines if line)
            output_field.value = result_text
            record_history(f"[文档] {file_name}", result_text, style)
            notify(f"文档翻译完成：{file_name}")
        except Exception as exc:
            notify(f"文档翻译失败：{exc}", is_error=True)
        finally:
            set_busy(False)

    async def save_result_click(e):
        content = (output_field.value or "").strip()
        if not content:
            notify("没有可保存的翻译结果")
            return
        save_path = await file_picker.save_file(
            dialog_title="保存翻译结果",
            file_name="translated.txt",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["txt"],
        )
        if not save_path:
            return
        try:
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(content)
            notify(f"已保存至：{os.path.basename(save_path)}")
        except Exception as exc:
            notify(f"保存失败：{exc}", is_error=True)

    async def speak_click(e):
        nonlocal is_speaking
        if not tts_enabled:
            notify("当前平台/环境暂不支持倒放朗读")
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
        set_busy(True, "正在生成并倒放朗读...")

        def _run_tts():
            with audio_lock:
                speak_text_in_thread(text, TEMP_AUDIO, HISTORY_DIR)

        try:
            await asyncio.to_thread(_run_tts)
            status_text.value = "朗读完成"
            status_text.color = MUTED_TEXT_COLOR
        except Exception as exc:
            notify(f"朗读失败：{exc}", is_error=True)
        finally:
            is_speaking = False
            speak_button.disabled = False
            set_busy(False)

    speak_button = ft.IconButton(
        icon=ft.Icons.VOLUME_UP,
        icon_color=MUTED_TEXT_COLOR if tts_enabled else "#BDBDBD",
        tooltip="倒放朗读（将原文语音倒放）" if tts_enabled else "当前平台暂不支持倒放朗读",
        disabled=not tts_enabled,
        on_click=speak_click,
    )

    # --- 历史记录 ---
    history_view = ft.ListView(expand=True, spacing=8, padding=0)

    def clear_history_click(e):
        if not history_records:
            return
        history_records.clear()
        try:
            save_history(history_records)
        except Exception as exc:
            notify(f"清空历史失败：{exc}", is_error=True)
            return
        refresh_history()
        notify("历史记录已清空")

    def restore_record(rec: HistoryRecord):
        if not rec.input.startswith("[文档] "):
            input_field.value = rec.input
            char_count_text.value = f"{len(rec.input)} 字符"
        output_field.value = rec.output
        if rec.style in style_map:
            tone_dropdown.value = rec.style
            tone_desc_text.value = style_map[rec.style].description
        status_text.value = f"已恢复 {rec.timestamp} 的记录"
        status_text.color = MUTED_TEXT_COLOR
        page.update()

    def refresh_history():
        history_count_text.value = f"历史记录（{len(history_records)}）"
        history_view.controls.clear()

        if not history_records:
            history_view.controls.append(
                ft.Container(
                    content=ft.Text("暂无翻译历史", color=MUTED_TEXT_COLOR, size=13),
                    padding=20,
                    alignment=ft.Alignment(0, 0),
                )
            )
            return

        for rec in history_records:
            async def _on_copy(_, output=rec.output):
                await copy_to_clipboard(output, "已复制该条译文")

            def _on_restore(_, record=rec):
                restore_record(record)

            card = ft.Container(
                bgcolor=SURFACE_COLOR,
                border=ft.Border.all(1, BORDER_COLOR),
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
                                                color=PRIMARY_COLOR,
                                                weight=ft.FontWeight.W_600,
                                            ),
                                            bgcolor="#E8F0FE",
                                            border_radius=4,
                                            padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                                        ),
                                        ft.Text(rec.timestamp, size=11, color=MUTED_TEXT_COLOR),
                                    ],
                                    spacing=8,
                                ),
                                ft.Text(_preview(rec.input, 50), size=13, color=TEXT_COLOR, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Text(_preview(rec.output, 60), size=13, color=MUTED_TEXT_COLOR, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                            ],
                            spacing=4,
                            expand=True,
                        ),
                        ft.Row(
                            [
                                ft.IconButton(
                                    icon=ft.Icons.RESTORE,
                                    icon_size=18,
                                    icon_color=MUTED_TEXT_COLOR,
                                    tooltip="恢复到编辑区",
                                    on_click=_on_restore,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.CONTENT_COPY,
                                    icon_size=18,
                                    icon_color=MUTED_TEXT_COLOR,
                                    tooltip="复制译文",
                                    on_click=_on_copy,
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
    source_pane = ft.Container(
        expand=True,
        padding=16,
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("中文 / 原文", size=15, weight=ft.FontWeight.W_600, color=PRIMARY_COLOR),
                        ft.Container(selected_file_text, expand=True, padding=ft.Padding.only(left=8)),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Divider(height=1, color=DIVIDER_COLOR),
                ft.Container(input_field, expand=True),
                ft.Row(
                    [
                        ft.IconButton(
                            icon=ft.Icons.UPLOAD_FILE,
                            icon_color=MUTED_TEXT_COLOR,
                            tooltip=f"导入并翻译文档 ({ext_label})",
                            on_click=translate_file_click,
                        ),
                        ft.IconButton(
                            icon=ft.Icons.CLEAR,
                            icon_color=MUTED_TEXT_COLOR,
                            tooltip="清空",
                            on_click=clear_click,
                        ),
                        ft.Container(expand=True),
                        char_count_text,
                        ft.Button(
                            content="翻译",
                            bgcolor=PRIMARY_COLOR,
                            color=SURFACE_COLOR,
                            height=38,
                            width=96,
                            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6)),
                            on_click=translate_click,
                        ),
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
                ft.Row(
                    [
                        tone_dropdown,
                        ft.Container(tone_desc_text, expand=True),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=8,
                ),
                ft.Divider(height=1, color=DIVIDER_COLOR),
                ft.Container(output_field, expand=True),
                ft.Row(
                    [
                        ft.IconButton(
                            icon=ft.Icons.CONTENT_COPY,
                            icon_color=MUTED_TEXT_COLOR,
                            tooltip="复制译文",
                            on_click=copy_click,
                        ),
                        speak_button,
                        ft.IconButton(
                            icon=ft.Icons.SAVE_ALT,
                            icon_color=MUTED_TEXT_COLOR,
                            tooltip="保存译文为 TXT",
                            on_click=save_result_click,
                        ),
                        ft.Container(expand=True),
                        progress_ring,
                        status_text,
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=6,
                ),
            ],
            spacing=8,
            expand=True,
        ),
    )

    translation_card = ft.Container(
        bgcolor=SURFACE_COLOR,
        border=ft.Border.all(1, BORDER_COLOR),
        border_radius=12,
        height=440 if is_mobile else 370,
        content=(
            ft.Column(
                [
                    source_pane,
                    ft.Divider(height=1, color=BORDER_COLOR),
                    target_pane,
                ],
                spacing=0,
                expand=True,
            )
            if is_mobile
            else ft.Row(
                [
                    source_pane,
                    ft.VerticalDivider(width=1, color=BORDER_COLOR),
                    target_pane,
                ],
                spacing=0,
                expand=True,
            )
        ),
    )

    header = ft.Row(
        [
            ft.Icon(ft.Icons.TRANSLATE, color=PRIMARY_COLOR, size=28),
            ft.Text("Aminoac 翻译", size=22, weight=ft.FontWeight.W_500, color=TEXT_COLOR),
            ft.Container(
                content=ft.Text("Flet V2.3", size=11, color=MUTED_TEXT_COLOR),
                bgcolor=DIVIDER_COLOR,
                border_radius=4,
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
            ),
        ],
        spacing=10,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    history_header = ft.Row(
        [
            ft.Icon(ft.Icons.HISTORY, size=18, color=MUTED_TEXT_COLOR),
            history_count_text,
            ft.Container(expand=True),
            ft.TextButton(
                content="清空历史",
                icon=ft.Icons.DELETE_OUTLINE,
                on_click=clear_history_click,
            ),
        ],
        spacing=6,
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
