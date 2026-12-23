"""Flet 各类弹窗与控制器（规则偏好、自定义词典、朗读设置、逐词对照、批量汇总）。"""
import asyncio
import os

import flet as ft

from core.audio import (
    list_tts_voices,
    synthesize_android_wav,
    synthesize_audio,
    synthesize_gtts_mp3,
)
from core.community_dict import (
    DICT_SUBMISSION_URL,
    fetch_community_dict,
    fetch_community_index,
    merge_community_dict_entries,
)
from core.file_io import create_zip_from_files
from core.translate import (
    CUSTOM_TRANSLATION_DICT,
    export_breakdown,
    export_custom_dict,
    format_breakdown,
    import_custom_dict,
    save_custom_dict,
    translate_breakdown,
)

_SOURCE_BADGE_MAP = {
    "dict": "词典",
    "punct": "标点",
    "ascii": "保留",
    "pinyin": "拼音",
}


def build_rules_dialog(
    page: ft.Page,
    get_palette,
    translation_options: dict,
    initial_max_history: int,
    on_option_changed,
    on_max_history_changed,
) -> ft.AlertDialog:
    palette = get_palette()

    def _make_option_switch(key: str, label: str):
        def _on_change(e):
            translation_options[key] = bool(e.control.value)
            on_option_changed()

        return ft.Switch(
            label=label,
            value=translation_options[key],
            on_change=_on_change,
        )

    max_history_dropdown = ft.Dropdown(
        label="历史保留上限",
        value=str(initial_max_history) if initial_max_history in (20, 50, 100, 200) else "20",
        options=[ft.dropdown.Option(v) for v in ("20", "50", "100", "200")],
        width=140,
        dense=True,
        on_select=lambda e: on_max_history_changed(max_history_dropdown.value),
    )

    return ft.AlertDialog(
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


class DictDialogController:
    def __init__(
        self,
        page: ft.Page,
        file_picker: ft.FilePicker,
        get_palette,
        notify,
        on_dict_updated,
    ):
        self.page = page
        self.file_picker = file_picker
        self.get_palette = get_palette
        self.notify = notify
        self.on_dict_updated = on_dict_updated

        palette = self.get_palette()
        self.list_view = ft.ListView(height=240, spacing=6, padding=0)
        self.search_field = ft.TextField(
            hint_text="搜索关键词或译文...",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            height=38,
            text_size=13,
            content_padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            on_change=lambda e: (self.refresh(), self.page.update()),
        )
        self.key_field = ft.TextField(
            label="原文关键词",
            hint_text="例如：阿米诺斯",
            dense=True,
            expand=True,
        )
        self.val_field = ft.TextField(
            label="目标译文",
            hint_text="例如：Aminoac",
            dense=True,
            expand=True,
        )
        self.button = ft.TextButton(
            content=f"词典（{len(CUSTOM_TRANSLATION_DICT)}）",
            icon=ft.Icons.BOOK,
            on_click=lambda e: self.open(),
        )
        self.dialog = ft.AlertDialog(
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
                                self.key_field,
                                self.val_field,
                                ft.IconButton(
                                    icon=ft.Icons.ADD,
                                    icon_color=palette["primary"],
                                    tooltip="添加 / 更新词条",
                                    on_click=self._add_entry,
                                ),
                            ],
                            spacing=6,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Divider(height=1, color=palette["divider"]),
                        self.search_field,
                        self.list_view,
                        ft.Row(
                            [
                                ft.TextButton(
                                    content="合并导入",
                                    icon=ft.Icons.FILE_UPLOAD,
                                    on_click=self._import_merge,
                                ),
                                ft.TextButton(
                                    content="覆盖导入",
                                    icon=ft.Icons.SWAP_VERT,
                                    on_click=self._import_replace,
                                ),
                                ft.Container(expand=True),
                                ft.TextButton(
                                    content="导出词典",
                                    icon=ft.Icons.FILE_DOWNLOAD,
                                    on_click=self._export_dict,
                                ),
                            ],
                            spacing=4,
                        ),
                        ft.Row(
                            [
                                ft.TextButton(
                                    content="在线词库",
                                    icon=ft.Icons.CLOUD_DOWNLOAD,
                                    on_click=self._open_community_dict,
                                ),
                                ft.TextButton(
                                    content="投稿词库",
                                    icon=ft.Icons.OPEN_IN_NEW,
                                    on_click=self._open_submission_page,
                                ),
                                ft.Container(expand=True),
                            ],
                            spacing=4,
                        ),
                    ],
                    spacing=8,
                    tight=True,
                ),
            ),
            actions=[ft.TextButton(content="关闭", on_click=lambda e: self.page.pop_dialog())],
            actions_alignment=ft.MainAxisAlignment.END,
        )

    def update_label(self):
        self.button.content = f"词典（{len(CUSTOM_TRANSLATION_DICT)}）"

    def open(self, prefill_word: str = None):
        if prefill_word is not None:
            self.key_field.value = prefill_word
            self.val_field.value = ""
        self.refresh()
        self.page.show_dialog(self.dialog)

    def refresh(self):
        palette = self.get_palette()
        self.list_view.controls.clear()
        query = (self.search_field.value or "").strip().lower()
        items = [
            (word, replacement)
            for word, replacement in CUSTOM_TRANSLATION_DICT.items()
            if not query
            or query in str(word).lower()
            or query in str(replacement).lower()
        ]
        if not items:
            empty_msg = "未找到匹配的词条" if (CUSTOM_TRANSLATION_DICT and query) else "暂无自定义词条"
            self.list_view.controls.append(
                ft.Container(
                    content=ft.Text(empty_msg, color=palette["muted"], size=13),
                    padding=16,
                    alignment=ft.Alignment(0, 0),
                )
            )
            return

        for word, replacement in items:
            def _delete_entry(_, w=word):
                updated = dict(CUSTOM_TRANSLATION_DICT)
                updated.pop(w, None)
                try:
                    save_custom_dict(updated)
                except Exception as exc:
                    self.notify(f"词典保存失败：{exc}", is_error=True)
                    return
                self.update_label()
                self.refresh()
                self.on_dict_updated(f"已删除词条「{w}」并重新翻译")
                self.page.update()

            self.list_view.controls.append(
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

    def _add_entry(self, e):
        key = (self.key_field.value or "").strip()
        val = (self.val_field.value or "").strip()
        if not key or not val:
            self.notify("请同时填写原文关键词与目标译文", is_error=True)
            return
        updated = dict(CUSTOM_TRANSLATION_DICT)
        updated[key] = val
        try:
            save_custom_dict(updated)
        except Exception as exc:
            self.notify(f"词典保存失败：{exc}", is_error=True)
            return
        self.key_field.value = ""
        self.val_field.value = ""
        self.update_label()
        self.refresh()
        self.on_dict_updated(f"已保存词条「{key}」并重新翻译")
        self.page.update()

    async def _export_dict(self, e):
        if not CUSTOM_TRANSLATION_DICT:
            self.notify("当前没有可导出的词典词条")
            return
        save_path = await self.file_picker.save_file(
            dialog_title="导出自定义词典",
            file_name="custom_dict.json",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json", "csv"],
        )
        if not save_path:
            return
        try:
            export_custom_dict(save_path)
            self.notify(f"词典已导出：{os.path.basename(save_path)}")
        except Exception as exc:
            self.notify(f"导出词典失败：{exc}", is_error=True)

    async def _do_import(self, merge: bool):
        files = await self.file_picker.pick_files(
            dialog_title="选择词典文件（合并导入）" if merge else "选择词典文件（覆盖导入）",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json", "csv"],
            allow_multiple=False,
        )
        if not files or not files[0].path:
            return
        try:
            result = import_custom_dict(files[0].path, merge=merge)
            self.update_label()
            self.refresh()
            self.on_dict_updated("已导入词典并重新翻译")
            self.notify(f"词典{'合并' if merge else '覆盖'}导入成功，共 {len(result)} 条")
        except Exception as exc:
            self.notify(f"导入词典失败：{exc}", is_error=True)

    async def _import_merge(self, e):
        await self._do_import(merge=True)

    async def _import_replace(self, e):
        await self._do_import(merge=False)

    def _open_submission_page(self, e):
        try:
            self.page.launch_url(DICT_SUBMISSION_URL)
            self.notify("已在浏览器打开社区词库投稿页")
        except Exception:
            try:
                import webbrowser

                webbrowser.open(DICT_SUBMISSION_URL)
                self.notify("已在浏览器打开社区词库投稿页")
            except Exception as exc:
                self.notify(f"无法打开投稿页：{exc}", is_error=True)

    async def _open_community_dict(self, e):
        palette = self.get_palette()
        list_view = ft.ListView(height=240, spacing=8, padding=0)
        status_label = ft.Text("正在拉取社区词库列表...", size=12, color=palette["muted"])
        progress = ft.ProgressRing(width=14, height=14, stroke_width=2, visible=True)

        community_dialog = ft.AlertDialog(
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.CLOUD_DOWNLOAD, color=palette["primary"], size=20),
                    ft.Text("在线社区词库", size=18, weight=ft.FontWeight.W_600),
                ],
                spacing=8,
            ),
            content=ft.Container(
                width=460,
                content=ft.Column(
                    [
                        ft.Row([progress, status_label], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        ft.Divider(height=1, color=palette["divider"]),
                        list_view,
                    ],
                    spacing=8,
                    tight=True,
                ),
            ),
            actions=[ft.TextButton(content="关闭", on_click=lambda _: self.page.pop_dialog())],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.show_dialog(community_dialog)

        try:
            packs = await asyncio.to_thread(fetch_community_index)
            progress.visible = False
            if not packs:
                status_label.value = "暂无可用社区词库"
                self.page.update()
                return
            status_label.value = f"共找到 {len(packs)} 个社区词库（点击即可合并导入）"
            list_view.controls.clear()
            for pack in packs:
                pack_name = str(pack.get("name", pack.get("id", "未命名词库")))
                pack_desc = str(pack.get("description", ""))
                pack_file = str(pack.get("file", ""))
                pack_count = pack.get("count", "?")

                async def _install_pack(_, fname=pack_file, pname=pack_name):
                    progress.visible = True
                    status_label.value = f"正在下载「{pname}」..."
                    self.page.update()
                    try:
                        entries = await asyncio.to_thread(fetch_community_dict, fname)
                        result = merge_community_dict_entries(entries)
                        self.update_label()
                        self.refresh()
                        self.on_dict_updated(f"已合并社区词库「{pname}」并重新翻译")
                        status_label.value = f"已合并「{pname}」（新增/更新 {len(entries)} 条，当前共 {len(result)} 条）"
                        self.notify(f"已导入社区词库：{pname}")
                    except Exception as err:
                        status_label.value = f"导入失败：{err}"
                        status_label.color = palette["error"]
                    finally:
                        progress.visible = False
                        self.page.update()

                list_view.controls.append(
                    ft.Container(
                        bgcolor=palette["bg"],
                        border=ft.Border.all(1, palette["border"]),
                        border_radius=8,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                        content=ft.Row(
                            [
                                ft.Column(
                                    [
                                        ft.Row(
                                            [
                                                ft.Text(pack_name, size=14, weight=ft.FontWeight.W_600, color=palette["text"]),
                                                ft.Text(f"{pack_count} 条", size=11, color=palette["primary"]),
                                            ],
                                            spacing=8,
                                        ),
                                        ft.Text(pack_desc, size=12, color=palette["muted"]),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                                ft.OutlinedButton(
                                    content="合并导入",
                                    on_click=_install_pack,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )
            self.page.update()
        except Exception as exc:
            progress.visible = False
            status_label.value = str(exc)
            status_label.color = palette["error"]
            self.page.update()


class TtsDialogController:
    def __init__(
        self,
        page: ft.Page,
        file_picker: ft.FilePicker,
        audio_backend: str,
        tts_enabled: bool,
        tts_settings: dict,
        audio_lock,
        get_palette,
        get_text_to_speak,
        persist_settings,
        set_busy,
        notify,
        update_speak_tooltip,
    ):
        self.page = page
        self.file_picker = file_picker
        self.audio_backend = audio_backend
        self.tts_enabled = tts_enabled
        self.tts_settings = tts_settings
        self.audio_lock = audio_lock
        self.get_palette = get_palette
        self.get_text_to_speak = get_text_to_speak
        self.persist_settings = persist_settings
        self.set_busy = set_busy
        self.notify = notify
        self.update_speak_tooltip = update_speak_tooltip

        palette = self.get_palette()
        self.voice_dropdown = ft.Dropdown(
            label="系统语音",
            hint_text="自动选择中文语音",
            options=[],
            dense=True,
            on_select=self._on_voice_select,
        )
        self.rate_label = ft.Text(f"语速：{tts_settings['rate']}", size=13, color=palette["text"])
        self.rate_slider = ft.Slider(
            min=100,
            max=260,
            divisions=16,
            value=tts_settings["rate"],
            label="{value}",
            on_change=self._on_rate_change,
        )
        self.reverse_switch = ft.Switch(
            label="倒放音频（阿米诺斯语效果）",
            value=tts_settings["reverse"],
            on_change=self._on_reverse_change,
        )
        self.dialog = ft.AlertDialog(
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
                        self.voice_dropdown,
                        self.rate_label,
                        self.rate_slider,
                        self.reverse_switch,
                        ft.Divider(height=1, color=palette["divider"]),
                        ft.OutlinedButton(
                            content="导出当前内容为音频",
                            icon=ft.Icons.AUDIO_FILE,
                            on_click=self._export_audio_click,
                        ),
                    ],
                    spacing=10,
                    tight=True,
                ),
            ),
            actions=[ft.TextButton(content="关闭", on_click=lambda e: self.page.pop_dialog())],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.button = ft.IconButton(
            icon=ft.Icons.TUNE,
            icon_color=palette["muted"] if tts_enabled else palette["disabled"],
            tooltip="朗读设置（语音 / 语速 / 倒放 / 导出音频）" if tts_enabled else "当前平台暂不支持朗读",
            disabled=not tts_enabled,
            on_click=self.open,
        )

    def _on_voice_select(self, e):
        self.tts_settings["voice_id"] = self.voice_dropdown.value or None
        self.persist_settings()

    def _on_rate_change(self, e):
        rate_val = int(round(self.rate_slider.value))
        self.tts_settings["rate"] = rate_val
        self.rate_label.value = f"语速：{rate_val}"
        self.persist_settings()
        self.update_speak_tooltip()
        self.page.update()

    def _on_reverse_change(self, e):
        self.tts_settings["reverse"] = bool(self.reverse_switch.value)
        self.persist_settings()
        self.update_speak_tooltip()
        self.page.update()

    async def _export_audio_click(self, e):
        if not self.tts_enabled:
            self.notify("当前平台/环境暂不支持导出音频")
            return
        text = self.get_text_to_speak()
        if not text:
            self.notify("没有可导出语音的内容")
            return
        is_mp3 = self.audio_backend == "gtts"
        ext = "mp3" if is_mp3 else "wav"
        default_name = (
            "aminoac_gtts.mp3"
            if is_mp3
            else ("aminoac_reversed.wav" if self.tts_settings["reverse"] else "aminoac_original.wav")
        )
        save_path = await self.file_picker.save_file(
            dialog_title=f"导出 {ext.upper()} 音频",
            file_name=default_name,
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=[ext],
        )
        if not save_path:
            return
        self.set_busy(True, f"正在合成并导出 {ext.upper()}...")

        def _export():
            with self.audio_lock:
                if self.audio_backend == "desktop":
                    synthesize_audio(
                        text,
                        save_path,
                        voice_id=self.tts_settings["voice_id"],
                        rate=self.tts_settings["rate"],
                        reverse=self.tts_settings["reverse"],
                    )
                elif self.audio_backend == "android_tts":
                    synthesize_android_wav(
                        text,
                        save_path,
                        rate=self.tts_settings["rate"],
                        reverse=self.tts_settings["reverse"],
                    )
                elif self.audio_backend == "gtts":
                    synthesize_gtts_mp3(text, save_path)

        try:
            await asyncio.to_thread(_export)
            self.notify(f"音频已导出：{os.path.basename(save_path)}")
        except Exception as exc:
            self.notify(f"导出音频失败：{exc}", is_error=True)
        finally:
            self.set_busy(False)

    async def open(self, e):
        if not self.tts_enabled:
            self.notify("当前平台/环境暂不支持朗读设置")
            return
        self.page.show_dialog(self.dialog)
        if self.audio_backend == "desktop" and not self.tts_settings["voices_loaded"]:
            voices = await asyncio.to_thread(list_tts_voices)
            self.voice_dropdown.options = [
                ft.dropdown.Option(
                    key=v["id"],
                    text=f"[中文] {v['name']}" if v["is_chinese"] else v["name"],
                )
                for v in voices
            ]
            if voices and not self.tts_settings["voice_id"]:
                self.voice_dropdown.value = voices[0]["id"]
                self.tts_settings["voice_id"] = voices[0]["id"]
            self.tts_settings["voices_loaded"] = True
            self.page.update()

    def apply_theme(self):
        palette = self.get_palette()
        self.button.icon_color = palette["muted"] if self.tts_enabled else palette["disabled"]
        self.rate_label.color = palette["text"]


def show_breakdown_dialog(
    page: ft.Page,
    file_picker: ft.FilePicker,
    source_text: str,
    style,
    translation_options: dict,
    get_palette,
    on_add_to_dict,
    copy_to_clipboard,
    notify,
):
    palette = get_palette()
    rows = translate_breakdown(source_text, style, options=translation_options)
    list_view = ft.ListView(height=300, spacing=6, padding=0)

    async def _copy_md(_):
        if not rows:
            notify("暂无可复制的对照内容")
            return
        await copy_to_clipboard(format_breakdown(rows, fmt="md"), "已复制 Markdown 对照表")

    async def _export_click(_):
        if not rows:
            notify("暂无可导出的对照内容")
            return
        save_path = await file_picker.save_file(
            dialog_title="导出逐词对照表",
            file_name="aminoac_breakdown.md",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["md", "txt"],
        )
        if not save_path:
            return
        try:
            await asyncio.to_thread(export_breakdown, rows, save_path)
            notify(f"对照表已导出：{os.path.basename(save_path)}")
        except Exception as exc:
            notify(f"导出对照表失败：{exc}", is_error=True)
    for row in rows:
        src_tag = _SOURCE_BADGE_MAP.get(row["source"], row["source"])

        def _add(_, word=row["word"]):
            page.pop_dialog()
            on_add_to_dict(word)

        list_view.controls.append(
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
                            on_click=_add,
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
                        list_view,
                    ],
                    spacing=8,
                    tight=True,
                ),
            ),
            actions=[
                ft.TextButton(
                    content="复制表格",
                    icon=ft.Icons.CONTENT_COPY,
                    on_click=_copy_md,
                ),
                ft.TextButton(
                    content="导出对照表",
                    icon=ft.Icons.FILE_DOWNLOAD,
                    on_click=_export_click,
                ),
                ft.TextButton(content="关闭", on_click=lambda _: page.pop_dialog()),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
    )


def show_batch_summary_dialog(
    page: ft.Page,
    file_picker: ft.FilePicker,
    output_dir: str,
    summary: dict,
    notify,
):
    ok_list = summary["succeeded"]
    err_list = summary["failed"]
    lines = [f"成功：{len(ok_list)} 个，失败：{len(err_list)} 个", f"输出目录：{output_dir}", ""]
    for _, dst in ok_list:
        lines.append(f"✔ {os.path.basename(dst)}")
    for src, err in err_list:
        lines.append(f"✘ {os.path.basename(src)}：{err}")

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

    actions = [ft.TextButton(content="关闭", on_click=lambda _: page.pop_dialog())]
    if ok_list:
        actions.insert(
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
                    [ft.Text("\n".join(lines), size=13, selectable=True)],
                    scroll=ft.ScrollMode.AUTO,
                    tight=True,
                ),
            ),
            actions=actions,
            actions_alignment=ft.MainAxisAlignment.END,
        )
    )
