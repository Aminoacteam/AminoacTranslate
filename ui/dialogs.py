"""Flet 各类弹窗与控制器（规则偏好、自定义词典、朗读设置、逐词对照、批量汇总）。"""
import asyncio
import os
import sys

import flet as ft

from core.ai_postedit import AI_PRESETS, DEFAULT_AI_CONFIG, test_ai_connection
from core.audio import (
    EDGE_TTS_AVAILABLE,
    SALOYE_NEURAL_VOICES,
    list_tts_voices,
    synthesize_android_wav,
    synthesize_audio,
    synthesize_edge_tts_mp3,
    synthesize_gtts_mp3,
)
from core.community_dict import (
    DICT_SUBMISSION_URL,
    fetch_community_dict,
    fetch_community_index,
    load_aminoac_core_dict,
    merge_community_dict_entries,
    save_aminoac_core_dict,
)
from core.file_io import create_zip_from_files
from core.saloye import (
    SALOYE_LEXICON,
    SALOYE_POS_LABELS,
    SALOYE_POS_LOOKUP,
    SALOYE_SOURCE_LABELS,
    delete_saloye_lexicon_entry,
    derive_saloye_form,
    saloye_to_ipa,
    saloye_to_neural_text,
    saloye_to_sapi_xml,
    saloye_to_speech_text,
    save_saloye_lexicon_entry,
)
from core.translate import (
    CUSTOM_TRANSLATION_DICT,
    export_breakdown,
    export_custom_dict,
    format_breakdown,
    import_custom_dict,
    is_saloye_style,
    reassemble_reverse_breakdown,
    reverse_breakdown,
    save_custom_dict,
    translate_breakdown,
)

_SOURCE_BADGE_MAP = {
    "dict": "词典",
    "am_core": "阿语词典",
    "sl_derived": "撒语派生",
    "p2c": "离线转汉字",
    "punct": "标点",
    "ascii": "保留",
    "pinyin": "拼音",
    **SALOYE_SOURCE_LABELS,
}


def build_rules_dialog(
    page: ft.Page,
    get_palette,
    translation_options: dict,
    initial_max_history: int,
    on_option_changed,
    on_max_history_changed,
    ai_config: dict = None,
    on_ai_config_changed=None,
    notify=None,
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

    body_controls = [
        ft.Text("设置会自动记住，调整规则后立即重译当前文本。", size=12, color=palette["muted"]),
        _make_option_switch("reverse_word_order", "反转词语顺序"),
        _make_option_switch("reverse_sentence_order", "反转句子顺序"),
        _make_option_switch("keep_ascii", "保留英文与数字原样（不倒序）"),
        _make_option_switch("auto_capitalize", "句首字母自动大写"),
        _make_option_switch("trim_punct_space", "去掉中文标点后的多余空格"),
        _make_option_switch("normalize_ascii_punct", "中文标点转为英文标点"),
        _make_option_switch("pinyin_to_hanzi", "逆向还原自动拼音转汉字（离线解码）"),
        ft.Divider(height=1, color=palette["divider"]),
        max_history_dropdown,
    ]

    if ai_config is not None:
        cfg = ai_config
        ai_status_text = ft.Text(value="", size=11, color=palette["muted"])

        def _notify_ai_change():
            if on_ai_config_changed is not None:
                on_ai_config_changed()

        base_url_field = ft.TextField(
            label="接口地址 (Base URL)",
            value=cfg.get("base_url", DEFAULT_AI_CONFIG["base_url"]),
            hint_text="如 http://localhost:11434/v1 或 https://api.deepseek.com/v1",
            dense=True,
            text_size=12,
        )
        model_field = ft.TextField(
            label="模型名称 (Model)",
            value=cfg.get("model", DEFAULT_AI_CONFIG["model"]),
            hint_text="如 qwen2.5:3b / deepseek-chat / gpt-4o-mini",
            dense=True,
            text_size=12,
        )
        api_key_field = ft.TextField(
            label="API Key（本地 Ollama 可留空）",
            value=cfg.get("api_key", ""),
            hint_text="也可通过环境变量 AMINOAC_AI_API_KEY 提供",
            password=True,
            can_reveal_password=True,
            dense=True,
            text_size=12,
        )

        def _sync_ai_fields(_=None):
            cfg["base_url"] = (base_url_field.value or "").strip()
            cfg["model"] = (model_field.value or "").strip()
            cfg["api_key"] = (api_key_field.value or "").strip()
            _notify_ai_change()

        base_url_field.on_change = _sync_ai_fields
        model_field.on_change = _sync_ai_fields
        api_key_field.on_change = _sync_ai_fields

        def _on_preset_select(e):
            key = preset_dropdown.value
            if key not in AI_PRESETS:
                return
            cfg["preset"] = key
            preset = AI_PRESETS[key]
            if preset["base_url"]:
                base_url_field.value = preset["base_url"]
                cfg["base_url"] = preset["base_url"]
            if preset["model"]:
                model_field.value = preset["model"]
                cfg["model"] = preset["model"]
            _notify_ai_change()
            page.update()

        preset_dropdown = ft.Dropdown(
            label="服务预设",
            value=cfg.get("preset", "ollama") if cfg.get("preset") in AI_PRESETS else "ollama",
            options=[ft.dropdown.Option(key=k, text=v["label"]) for k, v in AI_PRESETS.items()],
            dense=True,
            text_size=12,
            on_select=_on_preset_select,
        )

        async def _test_conn_click(_):
            _sync_ai_fields()
            ai_status_text.value = "正在测试连接..."
            ai_status_text.color = get_palette()["primary"]
            page.update()
            try:
                reply = await asyncio.to_thread(test_ai_connection, dict(cfg))
                ai_status_text.value = f"✔ 连接成功（响应：{reply[:24]}）"
                ai_status_text.color = get_palette()["primary"]
            except Exception as exc:
                ai_status_text.value = f"✘ {exc}"
                ai_status_text.color = get_palette()["error"]
            page.update()

        ai_fields_col = ft.Column(
            [
                preset_dropdown,
                base_url_field,
                model_field,
                api_key_field,
                ft.Row(
                    [
                        ft.TextButton(
                            content="测试连接",
                            icon=ft.Icons.WIFI_TETHERING,
                            on_click=_test_conn_click,
                        ),
                        ft.Container(ai_status_text, expand=True),
                    ],
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ],
            spacing=8,
            visible=bool(cfg.get("enabled", False)),
        )

        def _on_ai_toggle(e):
            cfg["enabled"] = bool(e.control.value)
            ai_fields_col.visible = cfg["enabled"]
            _notify_ai_change()
            page.update()

        ai_switch = ft.Switch(
            label="启用 AI 语境润色（阿/撒 → 中，OpenAI / Ollama）",
            value=bool(cfg.get("enabled", False)),
            on_change=_on_ai_toggle,
        )
        body_controls.extend(
            [
                ft.Divider(height=1, color=palette["divider"]),
                ai_switch,
                ai_fields_col,
            ]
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
            width=420,
            height=460 if ai_config is not None else None,
            content=ft.Column(
                body_controls,
                spacing=6,
                scroll=ft.ScrollMode.AUTO,
                tight=True,
            ),
        ),
        actions=[ft.TextButton(content="关闭", on_click=lambda e: page.pop_dialog())],
        actions_alignment=ft.MainAxisAlignment.END,
    )


_DERIVATION_SPECS = (
    ("plural", "复数 (-lar)", "古突厥复数，适用于名词/代词"),
    ("agent", "施事者 (-pa)", "古藏施事后缀：从事某动作/行业者"),
    ("abstract", "抽象状态 (-i/-yi)", "古波斯抽象名词化"),
    ("adj", "形容词化 (-ig)", "古波斯名词派形容词"),
    ("place", "处所馆舍 (-'xan)", "古波斯处所/场馆构词"),
    ("causative", "轻动词使动 (+ kar)", "形容词/名词转为使动或动作动词"),
    ("adverb", "方式副词 (+ La)", "古藏向格助词转方式副词"),
)


class DictDialogController:
    """四标签一体化词典与形态中心：撒罗耶词典 / 阿米诺斯词典 / 撒语派生器 / 自定义词典。"""

    def __init__(
        self,
        page: ft.Page,
        file_picker: ft.FilePicker,
        get_palette,
        notify,
        on_dict_updated,
        copy_to_clipboard=None,
        speak_saloye=None,
    ):
        self.page = page
        self.file_picker = file_picker
        self.get_palette = get_palette
        self.notify = notify
        self.on_dict_updated = on_dict_updated
        self.copy_to_clipboard = copy_to_clipboard
        self.speak_saloye = speak_saloye

        self.active_tab = "saloye"
        self.aminoac_entries = load_aminoac_core_dict()

        palette = self.get_palette()

        # --- Tab 切换栏 ---
        self.tab_bar = ft.Row(spacing=6, wrap=True)
        self.tab_body = ft.Column(spacing=8, tight=True)

        # --- Tab 1: 撒罗耶词典控件 ---
        self.sl_search = ft.TextField(
            hint_text="搜索中文、撒罗耶语或 IPA...",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            height=38,
            text_size=13,
            expand=True,
            content_padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            on_change=lambda e: (self._refresh_saloye_list(), self.page.update()),
        )
        self.sl_source_filter = ft.Dropdown(
            value="all",
            width=118,
            dense=True,
            text_size=12,
            options=[
                ft.dropdown.Option(key="all", text="全部语源"),
                *[
                    ft.dropdown.Option(key=k, text=v)
                    for k, v in SALOYE_SOURCE_LABELS.items()
                    if k not in ("sl_comp", "sl_rule")
                ],
            ],
            on_select=lambda e: (self._refresh_saloye_list(), self.page.update()),
        )
        self.sl_pos_filter = ft.Dropdown(
            value="all",
            width=108,
            dense=True,
            text_size=12,
            options=[
                ft.dropdown.Option(key="all", text="全部词性"),
                *[ft.dropdown.Option(key=k, text=v) for k, v in SALOYE_POS_LABELS.items()],
            ],
            on_select=lambda e: (self._refresh_saloye_list(), self.page.update()),
        )
        self.sl_add_zh = ft.TextField(label="中文", hint_text="如：寒风", dense=True, expand=2)
        self.sl_add_sl = ft.TextField(label="撒罗耶语", hint_text="如：Yel Grang", dense=True, expand=2)
        self.sl_add_src = ft.Dropdown(
            value="sl_lex",
            width=98,
            dense=True,
            text_size=12,
            options=[
                ft.dropdown.Option(key=k, text=v)
                for k, v in SALOYE_SOURCE_LABELS.items()
                if k not in ("sl_comp", "sl_rule")
            ],
        )
        self.sl_add_pos = ft.Dropdown(
            value="n",
            width=88,
            dense=True,
            text_size=12,
            options=[ft.dropdown.Option(key=k, text=v) for k, v in SALOYE_POS_LABELS.items()],
        )
        self.sl_count_label = ft.Text("", size=11, color=palette["muted"])
        self.sl_list_view = ft.ListView(height=250, spacing=6, padding=0)

        # --- Tab 2: 阿米诺斯词典控件 ---
        self.am_search = ft.TextField(
            hint_text="搜索中文或阿米诺斯语...",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            height=38,
            text_size=13,
            content_padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            on_change=lambda e: (self._refresh_aminoac_list(), self.page.update()),
        )
        self.am_add_zh = ft.TextField(label="中文", hint_text="如：海境", dense=True, expand=True)
        self.am_add_val = ft.TextField(label="阿米诺斯语", hint_text="如：Haimgim", dense=True, expand=True)
        self.am_list_view = ft.ListView(height=250, spacing=6, padding=0)

        # --- Tab 3: 撒语派生器控件 ---
        self.derive_input = ft.TextField(
            label="输入撒罗耶语词根或中文词条",
            hint_text="例如：Baliq / Tarik / Jang / 暗 / 书",
            value="Baliq",
            dense=True,
            expand=True,
            on_change=lambda e: (self._refresh_derive_list(), self.page.update()),
        )
        self.derive_hint = ft.Text("", size=12, color=palette["muted"])
        self.derive_list_view = ft.ListView(height=270, spacing=6, padding=0)

        # --- Tab 4: 自定义词典控件（完整保留原有功能） ---
        self.list_view = ft.ListView(height=220, spacing=6, padding=0)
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
            content=f"词典（{len(SALOYE_LEXICON)}）",
            icon=ft.Icons.BOOK,
            on_click=lambda e: self.open(),
        )
        self.dialog = ft.AlertDialog(
            modal=False,
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.BOOK, color=palette["primary"], size=20),
                    ft.Text("词典与形态中心", size=18, weight=ft.FontWeight.W_600),
                ],
                spacing=8,
            ),
            content=ft.Container(
                width=620,
                content=ft.Column(
                    [
                        self.tab_bar,
                        ft.Divider(height=1, color=palette["divider"]),
                        self.tab_body,
                    ],
                    spacing=8,
                    tight=True,
                ),
            ),
            actions=[ft.TextButton(content="关闭", on_click=lambda e: self.page.pop_dialog())],
            actions_alignment=ft.MainAxisAlignment.END,
        )

    def update_label(self):
        self.button.content = f"词典（{len(SALOYE_LEXICON)}）"

    def _switch_tab(self, tab_id: str, derive_seed: str = None):
        self.active_tab = tab_id
        if derive_seed:
            self.derive_input.value = derive_seed
        self._render_tabs()
        self.page.update()

    def open(self, prefill_word: str = None, tab: str = None):
        self.aminoac_entries = load_aminoac_core_dict()
        if prefill_word is not None:
            self.key_field.value = prefill_word
            self.val_field.value = ""
            self.active_tab = "custom"
        elif tab in ("saloye", "aminoac", "derive", "custom"):
            self.active_tab = tab
        self._render_tabs()
        self.page.show_dialog(self.dialog)

    def _render_tabs(self):
        palette = self.get_palette()
        tabs = [
            ("saloye", f"撒罗耶词典 ({len(SALOYE_LEXICON)})"),
            ("aminoac", f"阿米诺斯词典 ({len(self.aminoac_entries)})"),
            ("derive", "撒语派生器"),
            ("custom", f"自定义 ({len(CUSTOM_TRANSLATION_DICT)})"),
        ]
        self.tab_bar.controls.clear()
        for tid, label in tabs:
            active = tid == self.active_tab
            self.tab_bar.controls.append(
                ft.Container(
                    content=ft.Text(
                        label,
                        size=12,
                        weight=ft.FontWeight.W_600 if active else ft.FontWeight.W_400,
                        color=palette["primary"] if active else palette["muted"],
                    ),
                    bgcolor=palette["primary_soft"] if active else palette["bg"],
                    border=ft.Border.all(1, palette["primary"] if active else palette["border"]),
                    border_radius=16,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                    ink=True,
                    on_click=lambda e, t=tid: self._switch_tab(t),
                )
            )

        self.tab_body.controls.clear()
        if self.active_tab == "saloye":
            self.tab_body.controls.extend(
                [
                    ft.Row(
                        [
                            self.sl_add_zh,
                            self.sl_add_sl,
                            self.sl_add_src,
                            self.sl_add_pos,
                            ft.IconButton(
                                icon=ft.Icons.ADD,
                                icon_color=palette["primary"],
                                tooltip="写入 dicts/saloye.json 并立即生效",
                                on_click=self._add_saloye_entry,
                            ),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Row(
                        [self.sl_search, self.sl_source_filter, self.sl_pos_filter],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.sl_count_label,
                    self.sl_list_view,
                ]
            )
            self._refresh_saloye_list()
        elif self.active_tab == "aminoac":
            self.tab_body.controls.extend(
                [
                    ft.Row(
                        [
                            self.am_add_zh,
                            self.am_add_val,
                            ft.IconButton(
                                icon=ft.Icons.ADD,
                                icon_color=palette["primary"],
                                tooltip="写入 dicts/aminoac.json",
                                on_click=self._add_aminoac_entry,
                            ),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.am_search,
                    self.am_list_view,
                    ft.Row(
                        [
                            ft.TextButton(
                                content="全部合并到自定义词典",
                                icon=ft.Icons.LIBRARY_ADD,
                                on_click=self._merge_all_aminoac_to_custom,
                            ),
                            ft.Container(expand=True),
                        ],
                        spacing=4,
                    ),
                ]
            )
            self._refresh_aminoac_list()
        elif self.active_tab == "derive":
            self.tab_body.controls.extend(
                [
                    ft.Row(
                        [self.derive_input],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.derive_hint,
                    self.derive_list_view,
                ]
            )
            self._refresh_derive_list()
        else:
            self.tab_body.controls.extend(
                [
                    ft.Text("命中的词条将直接替换为目标译文（优先级高于内置词典），保存后立即生效。", size=12, color=palette["muted"]),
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
                ]
            )
            self.refresh()

    def _refresh_saloye_list(self):
        palette = self.get_palette()
        self.sl_list_view.controls.clear()
        query = (self.sl_search.value or "").strip().lower()
        src_filter = self.sl_source_filter.value or "all"
        pos_filter = self.sl_pos_filter.value or "all"

        matched = []
        for zh, (sl, src, ipa) in SALOYE_LEXICON.items():
            pos = SALOYE_POS_LOOKUP.get(zh, "")
            if src_filter != "all" and src != src_filter:
                continue
            if pos_filter != "all" and pos != pos_filter:
                continue
            if query and not (
                query in zh.lower() or query in sl.lower() or query in ipa.lower()
            ):
                continue
            matched.append((zh, sl, src, ipa, pos))

        total = len(matched)
        limit = 80
        shown = matched[:limit]
        self.sl_count_label.value = (
            f"共匹配 {total} / {len(SALOYE_LEXICON)} 条（当前展示前 {len(shown)} 条，输入关键词可精确筛选）"
            if total > limit
            else f"共匹配 {total} / {len(SALOYE_LEXICON)} 条"
        )
        if not shown:
            self.sl_list_view.controls.append(
                ft.Container(
                    content=ft.Text("未找到匹配的撒罗耶语词条", color=palette["muted"], size=13),
                    padding=16,
                    alignment=ft.Alignment(0, 0),
                )
            )
            return

        for zh, sl, src, ipa, pos in shown:
            src_label = SALOYE_SOURCE_LABELS.get(src, src)
            pos_label = SALOYE_POS_LABELS.get(pos, "")

            def _del_sl(_, k=zh):
                try:
                    delete_saloye_lexicon_entry(k)
                except Exception as exc:
                    self.notify(f"删除失败：{exc}", is_error=True)
                    return
                self.update_label()
                self._render_tabs()
                self.on_dict_updated(f"已从撒罗耶词典删除「{k}」并重新翻译")
                self.page.update()

            async def _speak_sl(_, text_to_say=sl):
                if self.speak_saloye:
                    await self.speak_saloye(text_to_say)

            badges = [
                ft.Container(
                    content=ft.Text(src_label, size=10, color=palette["primary"]),
                    bgcolor=palette["primary_soft"],
                    border_radius=4,
                    padding=ft.Padding.symmetric(horizontal=5, vertical=2),
                )
            ]
            if pos_label:
                badges.append(
                    ft.Container(
                        content=ft.Text(pos_label, size=10, color=palette["muted"]),
                        bgcolor=palette["surface"],
                        border=ft.Border.all(1, palette["border"]),
                        border_radius=4,
                        padding=ft.Padding.symmetric(horizontal=5, vertical=2),
                    )
                )

            action_btns = []
            if self.speak_saloye:
                action_btns.append(
                    ft.IconButton(
                        icon=ft.Icons.VOLUME_UP,
                        icon_size=16,
                        icon_color=palette["muted"],
                        tooltip="试听撒罗耶语发音",
                        on_click=_speak_sl,
                    )
                )
            action_btns.append(
                ft.IconButton(
                    icon=ft.Icons.AUTO_FIX_HIGH,
                    icon_size=16,
                    icon_color=palette["muted"],
                    tooltip="在派生器中查看变形",
                    on_click=lambda e, root=sl: self._switch_tab("derive", derive_seed=root),
                )
            )
            action_btns.append(
                ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    icon_size=16,
                    icon_color=palette["muted"],
                    tooltip="从 dicts/saloye.json 删除",
                    on_click=_del_sl,
                )
            )

            self.sl_list_view.controls.append(
                ft.Container(
                    bgcolor=palette["bg"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=5),
                    content=ft.Row(
                        [
                            ft.Text(zh, size=13, weight=ft.FontWeight.W_600, color=palette["text"], expand=2),
                            ft.Column(
                                [
                                    ft.Text(sl, size=13, color=palette["primary"], weight=ft.FontWeight.W_500),
                                    ft.Text(ipa, size=11, color=palette["muted"]),
                                ],
                                spacing=1,
                                expand=3,
                            ),
                            ft.Row(badges, spacing=4),
                            ft.Row(action_btns, spacing=0),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

    def _add_saloye_entry(self, e):
        zh = (self.sl_add_zh.value or "").strip()
        sl = (self.sl_add_sl.value or "").strip()
        if not zh or not sl:
            self.notify("请同时填写中文词条与撒罗耶语译文", is_error=True)
            return
        try:
            save_saloye_lexicon_entry(
                zh,
                sl,
                source=self.sl_add_src.value or "sl_lex",
                pos=self.sl_add_pos.value or "n",
            )
        except Exception as exc:
            self.notify(f"写入撒罗耶词典失败：{exc}", is_error=True)
            return
        self.sl_add_zh.value = ""
        self.sl_add_sl.value = ""
        self.update_label()
        self._render_tabs()
        self.on_dict_updated(f"已添加撒罗耶词条「{zh} → {sl}」并重新翻译")
        self.page.update()

    def _refresh_aminoac_list(self):
        palette = self.get_palette()
        self.am_list_view.controls.clear()
        query = (self.am_search.value or "").strip().lower()
        items = [
            (k, v)
            for k, v in self.aminoac_entries.items()
            if not query or query in k.lower() or query in v.lower()
        ]
        if not items:
            self.am_list_view.controls.append(
                ft.Container(
                    content=ft.Text("未找到匹配的阿米诺斯语词条", color=palette["muted"], size=13),
                    padding=16,
                    alignment=ft.Alignment(0, 0),
                )
            )
            return

        for zh, am in items:
            def _merge_one(_, k=zh, v=am):
                merge_community_dict_entries({k: v})
                self._render_tabs()
                self.on_dict_updated(f"已将「{k} → {v}」加入自定义词典并重新翻译")
                self.page.update()

            def _del_am(_, k=zh):
                updated = dict(self.aminoac_entries)
                updated.pop(k, None)
                try:
                    self.aminoac_entries = save_aminoac_core_dict(updated)
                except Exception as exc:
                    self.notify(f"保存失败：{exc}", is_error=True)
                    return
                self._render_tabs()
                self.notify(f"已从阿米诺斯核心词典删除「{k}」")
                self.page.update()

            self.am_list_view.controls.append(
                ft.Container(
                    bgcolor=palette["bg"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                    content=ft.Row(
                        [
                            ft.Text(zh, size=13, weight=ft.FontWeight.W_600, color=palette["text"], expand=True),
                            ft.Text("→", size=13, color=palette["muted"]),
                            ft.Text(am, size=13, color=palette["primary"], expand=True),
                            ft.IconButton(
                                icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                                icon_size=17,
                                icon_color=palette["muted"],
                                tooltip="合并到自定义词典生效",
                                on_click=_merge_one,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE,
                                icon_size=17,
                                icon_color=palette["muted"],
                                tooltip="从 dicts/aminoac.json 删除",
                                on_click=_del_am,
                            ),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

    def _add_aminoac_entry(self, e):
        zh = (self.am_add_zh.value or "").strip()
        am = (self.am_add_val.value or "").strip()
        if not zh or not am:
            self.notify("请同时填写中文与阿米诺斯语译文", is_error=True)
            return
        updated = dict(self.aminoac_entries)
        updated[zh] = am
        try:
            self.aminoac_entries = save_aminoac_core_dict(updated)
        except Exception as exc:
            self.notify(f"保存阿米诺斯词典失败：{exc}", is_error=True)
            return
        self.am_add_zh.value = ""
        self.am_add_val.value = ""
        self._render_tabs()
        self.notify(f"已写入阿米诺斯词典：「{zh} → {am}」")
        self.page.update()

    def _merge_all_aminoac_to_custom(self, e):
        if not self.aminoac_entries:
            self.notify("阿米诺斯核心词典为空")
            return
        merged = merge_community_dict_entries(self.aminoac_entries)
        self._render_tabs()
        self.on_dict_updated(f"已合并全部 {len(self.aminoac_entries)} 条阿米诺斯核心词到自定义词典（现共 {len(merged)} 条）")
        self.page.update()

    def _refresh_derive_list(self):
        palette = self.get_palette()
        self.derive_list_view.controls.clear()
        raw = (self.derive_input.value or "").strip()
        if not raw:
            self.derive_hint.value = "输入任意撒罗耶语词根（如 Baliq / Tarik）或中文词（如 暗 / 战 / 书）"
            return

        if raw in SALOYE_LEXICON:
            root_sl, src, root_ipa = SALOYE_LEXICON[raw]
            pos_label = SALOYE_POS_LABELS.get(SALOYE_POS_LOOKUP.get(raw, ""), "")
            self.derive_hint.value = (
                f"已查到词条「{raw}」→ {root_sl} {root_ipa}"
                + (f" · {pos_label}" if pos_label else "")
            )
        else:
            root_sl = raw
            self.derive_hint.value = f"当前词根：{root_sl} {saloye_to_ipa(root_sl)}"

        for kind, label, desc in _DERIVATION_SPECS:
            derived = derive_saloye_form(root_sl, kind)
            ipa = saloye_to_ipa(derived)

            async def _copy_d(_, text_val=derived):
                if self.copy_to_clipboard:
                    await self.copy_to_clipboard(text_val, f"已复制：{text_val}")

            async def _speak_d(_, text_val=derived):
                if self.speak_saloye:
                    await self.speak_saloye(text_val)

            btns = []
            if self.speak_saloye:
                btns.append(
                    ft.IconButton(
                        icon=ft.Icons.VOLUME_UP,
                        icon_size=16,
                        icon_color=palette["muted"],
                        tooltip="试听发音",
                        on_click=_speak_d,
                    )
                )
            if self.copy_to_clipboard:
                btns.append(
                    ft.IconButton(
                        icon=ft.Icons.CONTENT_COPY,
                        icon_size=16,
                        icon_color=palette["muted"],
                        tooltip="复制派生词",
                        on_click=_copy_d,
                    )
                )

            self.derive_list_view.controls.append(
                ft.Container(
                    bgcolor=palette["bg"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                    content=ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=palette["text"]),
                                    ft.Text(desc, size=10, color=palette["muted"]),
                                ],
                                spacing=1,
                                expand=3,
                            ),
                            ft.Column(
                                [
                                    ft.Text(derived, size=13, weight=ft.FontWeight.W_600, color=palette["primary"]),
                                    ft.Text(ipa, size=11, color=palette["muted"]),
                                ],
                                spacing=1,
                                expand=3,
                            ),
                            ft.Row(btns, spacing=0),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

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
                self._render_tabs()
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
        self._render_tabs()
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
        is_saloye_active=None,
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
        self.is_saloye_active = is_saloye_active or (lambda: False)

        palette = self.get_palette()
        self.saloye_voice_dropdown = ft.Dropdown(
            label="撒罗耶语声线（神经语音优先，断网自动离线）",
            value=tts_settings.get("saloye_voice", "tr-TR-AhmetNeural"),
            options=[ft.dropdown.Option(key=k, text=label) for k, label in SALOYE_NEURAL_VOICES],
            dense=True,
            on_select=self._on_saloye_voice_select,
        )
        self.voice_dropdown = ft.Dropdown(
            label="系统离线语音（阿米诺斯语 / 撒语离线兜底）",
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
                width=440,
                content=ft.Column(
                    [
                        self.saloye_voice_dropdown,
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

    def _on_saloye_voice_select(self, e):
        self.tts_settings["saloye_voice"] = self.saloye_voice_dropdown.value or "tr-TR-AhmetNeural"
        self.persist_settings()
        self.update_speak_tooltip()
        self.page.update()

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
        saloye_mode = bool(self.is_saloye_active())
        saloye_voice = self.tts_settings.get("saloye_voice", "tr-TR-AhmetNeural")
        use_neural_mp3 = (
            saloye_mode
            and EDGE_TTS_AVAILABLE
            and saloye_voice != "offline_sapi"
        )
        is_mp3 = use_neural_mp3 or self.audio_backend == "gtts"
        ext = "mp3" if is_mp3 else "wav"
        if saloye_mode:
            default_name = "saloye_neural.mp3" if is_mp3 else "saloye_ipa.wav"
        else:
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
                if use_neural_mp3:
                    adapted = saloye_to_neural_text(text, voice=saloye_voice)
                    synthesize_edge_tts_mp3(
                        adapted,
                        save_path,
                        voice=saloye_voice,
                        rate=self.tts_settings["rate"],
                    )
                    return
                if self.audio_backend == "desktop":
                    if saloye_mode:
                        plain_fb = saloye_to_speech_text(text)
                        payload = saloye_to_sapi_xml(text) if sys.platform == "win32" else plain_fb
                        synthesize_audio(
                            payload,
                            save_path,
                            voice_id=self.tts_settings["voice_id"],
                            rate=self.tts_settings["rate"],
                            reverse=False,
                            prefer_english=True,
                            fallback_text=plain_fb,
                        )
                    else:
                        synthesize_audio(
                            text,
                            save_path,
                            voice_id=self.tts_settings["voice_id"],
                            rate=self.tts_settings["rate"],
                            reverse=self.tts_settings["reverse"],
                        )
                elif self.audio_backend == "android_tts":
                    synthesize_android_wav(
                        saloye_to_speech_text(text) if saloye_mode else text,
                        save_path,
                        rate=self.tts_settings["rate"],
                        reverse=False if saloye_mode else self.tts_settings["reverse"],
                    )
                elif self.audio_backend == "gtts":
                    synthesize_gtts_mp3(
                        saloye_to_speech_text(text) if saloye_mode else text,
                        save_path,
                        lang="en" if saloye_mode else "zh-CN",
                    )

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
    reverse_mode: bool = False,
    on_apply_text=None,
):
    palette = get_palette()
    saloye_mode = is_saloye_style(style)
    if reverse_mode:
        rows = reverse_breakdown(source_text, style, options=translation_options, top_k=5)
    else:
        rows = translate_breakdown(source_text, style, options=translation_options)
    list_view = ft.ListView(height=280 if reverse_mode else 300, spacing=6, padding=0)
    preview_text = ft.Text(
        value=reassemble_reverse_breakdown(rows, style, options=translation_options) if reverse_mode else "",
        size=13,
        color=palette["primary"],
        selectable=True,
        max_lines=3,
        overflow=ft.TextOverflow.ELLIPSIS,
    )

    async def _copy_md(_):
        if not rows:
            notify("暂无可复制的对照内容")
            return
        await copy_to_clipboard(format_breakdown(rows, fmt="md"), "已复制 Markdown 对照表")

    async def _export_click(_):
        if not rows:
            notify("暂无可导出的对照内容")
            return
        prefix = "reverse_" if reverse_mode else ""
        save_path = await file_picker.save_file(
            dialog_title="导出逐词对照表",
            file_name=f"{prefix}{'saloye' if saloye_mode else 'aminoac'}_breakdown.md",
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

    def _apply_click(_):
        if on_apply_text is not None:
            assembled = reassemble_reverse_breakdown(rows, style, options=translation_options)
            page.pop_dialog()
            on_apply_text(assembled)

    for row in rows:
        if row.get("is_newline"):
            continue
        src_tag = _SOURCE_BADGE_MAP.get(row["source"], row["source"])
        pos_tag = row.get("pos_label", "") if saloye_mode else ""

        def _add(_, word=row["result"] if reverse_mode else row["word"]):
            page.pop_dialog()
            on_add_to_dict(word)

        badge_controls = [
            ft.Container(
                content=ft.Text(src_tag, size=11, color=palette["primary"]),
                bgcolor=palette["primary_soft"],
                border_radius=4,
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
            )
        ]
        if pos_tag:
            badge_controls.append(
                ft.Container(
                    content=ft.Text(pos_tag, size=10, color=palette["muted"]),
                    bgcolor=palette["surface"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=4,
                    padding=ft.Padding.symmetric(horizontal=5, vertical=2),
                )
            )

        res_text = ft.Text(row["result"], size=13, color=palette["primary"], expand=2)
        row_controls = [
            ft.Row(
                [
                    ft.Text(row["word"], size=13, weight=ft.FontWeight.W_600, color=palette["text"], expand=2),
                    ft.Text(row["pinyin"], size=12, color=palette["muted"], expand=2),
                    res_text,
                    ft.Row(badge_controls, spacing=4),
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
            )
        ]

        # 逆向模式下为存在多候选的词渲染可点击备选胶囊
        cands = row.get("candidates") or []
        if reverse_mode and len(cands) > 1:
            chip_boxes: list[tuple[str, ft.Container, ft.Text]] = []

            def _refresh_chips(active_val: str, boxes=chip_boxes, r_obj=row, r_txt=res_text):
                r_obj["result"] = active_val
                r_txt.value = active_val
                for cand_val, box, lbl in boxes:
                    is_sel = cand_val == active_val
                    box.bgcolor = palette["primary_soft"] if is_sel else palette["surface"]
                    box.border = ft.Border.all(1, palette["primary"] if is_sel else palette["border"])
                    lbl.color = palette["primary"] if is_sel else palette["text"]
                    lbl.weight = ft.FontWeight.W_600 if is_sel else ft.FontWeight.W_400
                preview_text.value = reassemble_reverse_breakdown(
                    rows, style, options=translation_options
                )
                page.update()

            chip_widgets = [ft.Text("备选：", size=11, color=palette["muted"])]
            for cand in cands:
                is_sel = cand == row["result"]
                lbl = ft.Text(
                    cand,
                    size=11,
                    color=palette["primary"] if is_sel else palette["text"],
                    weight=ft.FontWeight.W_600 if is_sel else ft.FontWeight.W_400,
                )
                box = ft.Container(
                    content=lbl,
                    bgcolor=palette["primary_soft"] if is_sel else palette["surface"],
                    border=ft.Border.all(1, palette["primary"] if is_sel else palette["border"]),
                    border_radius=10,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                    ink=True,
                    on_click=lambda e, v=cand, fn=_refresh_chips: fn(v),
                )
                chip_boxes.append((cand, box, lbl))
                chip_widgets.append(box)
            row_controls.append(ft.Row(chip_widgets, spacing=4, wrap=True))

        list_view.controls.append(
            ft.Container(
                bgcolor=palette["bg"],
                border=ft.Border.all(1, palette["border"]),
                border_radius=6,
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                content=ft.Column(row_controls, spacing=4, tight=True),
            )
        )

    col_items = [
        ft.Row(
            [
                ft.Text(
                    "外文原词" if reverse_mode else "分词",
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=palette["muted"],
                    expand=2,
                ),
                ft.Text(
                    ("IPA / 拼音" if saloye_mode else "还原拼音") if reverse_mode else ("宽式 IPA" if saloye_mode else "拼音"),
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=palette["muted"],
                    expand=2,
                ),
                ft.Text(
                    "译文" if reverse_mode else "结果",
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=palette["muted"],
                    expand=2,
                ),
                ft.Text("来源", size=12, weight=ft.FontWeight.W_600, color=palette["muted"]),
                ft.Container(width=32),
            ],
            spacing=6,
        ),
        ft.Divider(height=1, color=palette["divider"]),
        list_view,
    ]
    if reverse_mode:
        col_items.extend(
            [
                ft.Divider(height=1, color=palette["divider"]),
                ft.Container(
                    bgcolor=palette["bg"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                    content=ft.Column(
                        [
                            ft.Text(
                                "点击任意词条的备选胶囊即可替换，实时预览：",
                                size=11,
                                color=palette["muted"],
                            ),
                            preview_text,
                        ],
                        spacing=2,
                        tight=True,
                    ),
                ),
            ]
        )

    actions = [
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
    ]
    if reverse_mode and on_apply_text is not None and rows:
        actions.insert(
            0,
            ft.Button(
                content="应用到译文",
                icon=ft.Icons.CHECK,
                bgcolor=palette["primary"],
                color="#FFFFFF",
                on_click=_apply_click,
            ),
        )

    dialog_title = (
        f"逆向逐词对照与多候选（{len(rows)} 项）" if reverse_mode else f"逐词对照（{len(rows)} 项）"
    )
    page.show_dialog(
        ft.AlertDialog(
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.FORMAT_LIST_BULLETED, color=palette["primary"], size=20),
                    ft.Text(dialog_title, size=18, weight=ft.FontWeight.W_600),
                ],
                spacing=8,
            ),
            content=ft.Container(
                width=620 if reverse_mode else 580,
                content=ft.Column(col_items, spacing=8, tight=True),
            ),
            actions=actions,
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
