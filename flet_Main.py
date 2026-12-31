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

from core.ai_postedit import postedit_translation
from core.audio import (
    EDGE_TTS_AVAILABLE,
    FLET_AUDIO_AVAILABLE,
    get_audio_backend,
    speak_android_native,
    speak_saloye_neural_or_fallback,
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
from core.saloye import (
    aminoac_to_saloye,
    saloye_to_aminoac,
    saloye_to_ipa,
    saloye_to_sapi_xml,
    saloye_to_speech_text,
)
from core.settings import load_settings, save_settings
from core.subtitle import is_subtitle_file
from core.translate import (
    AMINOAC_TONE_STYLES,
    SALOYE_STYLE,
    detect_and_translate,
    is_saloye_style,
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
    LANG_OPTIONS = (
        ("zh", "中文 / 汉语"),
        ("am", "阿米诺斯语"),
        ("sl", "撒罗耶语"),
    )
    LANG_NAME_MAP = dict(LANG_OPTIONS)
    LANG_SHORT_MAP = {"zh": "中", "am": "阿", "sl": "撒"}

    am_style_map = {style.name: style for style in AMINOAC_TONE_STYLES}
    am_style_names = [style.name for style in AMINOAC_TONE_STYLES]
    initial_am_tone = (
        user_settings["tone_style"]
        if user_settings["tone_style"] in am_style_map
        else am_style_names[0]
    )

    state = {
        "is_dark": user_settings["theme_mode"] == "dark",
        "palette": get_palette(user_settings["theme_mode"] == "dark"),
        "source_lang": user_settings["source_lang"],
        "target_lang": user_settings["target_lang"],
        "am_tone": initial_am_tone,
        "mode": "to_pinyin" if user_settings["target_lang"] == "zh" else "to_aminoac",
        "max_history": user_settings["max_history"],
        "onboarding_completed": user_settings["onboarding_completed"],
        "is_speaking": False,
    }
    translation_options = dict(user_settings["options"])
    ai_config = dict(user_settings["ai_config"])
    tts_settings = {
        "voice_id": user_settings["tts_voice_id"],
        "rate": user_settings["tts_rate"],
        "reverse": user_settings["tts_reverse"],
        "saloye_voice": user_settings.get("saloye_voice", "tr-TR-AhmetNeural"),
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
    if not is_mobile:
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

    file_picker = ft.FilePicker()
    page.services.append(file_picker)

    # --- 通用辅助函数 ---
    def persist_settings():
        try:
            save_settings(
                {
                    "source_lang": state["source_lang"],
                    "target_lang": state["target_lang"],
                    "tone_style": state["am_tone"],
                    "theme_mode": "dark" if state["is_dark"] else "light",
                    "mode": "to_pinyin" if state["target_lang"] == "zh" else "to_aminoac",
                    "max_history": state["max_history"],
                    "options": dict(translation_options),
                    "ai_config": dict(ai_config),
                    "tts_voice_id": tts_settings["voice_id"],
                    "tts_rate": tts_settings["rate"],
                    "tts_reverse": tts_settings["reverse"],
                    "saloye_voice": tts_settings["saloye_voice"],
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

    def active_am_style():
        return am_style_map.get(state["am_tone"], AMINOAC_TONE_STYLES[0])

    def current_style():
        """返回当前语言对生效的 ToneStyle（撒罗耶语默认无声调 SALOYE_STYLE）。"""
        if state["target_lang"] == "sl" or (state["source_lang"] == "sl" and state["target_lang"] == "zh"):
            return SALOYE_STYLE
        return active_am_style()

    def is_saloye_output() -> bool:
        return state["target_lang"] == "sl"

    def is_saloye_audio() -> bool:
        return state["target_lang"] == "sl" or (
            state["source_lang"] == "sl" and state["target_lang"] == "zh"
        )

    def update_saloye_ipa_bar():
        if state["target_lang"] == "sl":
            sl_text = (output_field.value or "").strip()
        elif state["source_lang"] == "sl":
            sl_text = (input_field.value or "").strip()
        else:
            sl_text = ""
        if sl_text and not export_state["name"].endswith((".srt", ".vtt")):
            ipa_text = saloye_to_ipa(sl_text)
            saloye_ipa_text.value = f"IPA  {ipa_text}"
            saloye_ipa_bar.visible = bool(ipa_text)
        else:
            saloye_ipa_text.value = ""
            saloye_ipa_bar.visible = False

    def translate_by_mode(source_text: str, style=None):
        src, dst = state["source_lang"], state["target_lang"]
        if src == "zh" and dst == "am":
            return detect_and_translate(source_text, active_am_style(), options=translation_options)
        if src == "zh" and dst == "sl":
            return detect_and_translate(source_text, SALOYE_STYLE, options=translation_options)
        if src == "am" and dst == "zh":
            return reverse_aminoac_to_pinyin(source_text, active_am_style(), options=translation_options)
        if src == "sl" and dst == "zh":
            return reverse_aminoac_to_pinyin(source_text, SALOYE_STYLE, options=translation_options)
        if src == "am" and dst == "sl":
            return aminoac_to_saloye(source_text)
        if src == "sl" and dst == "am":
            return saloye_to_aminoac(source_text, active_am_style(), options=translation_options)
        return source_text

    def history_style_label() -> str:
        src, dst = state["source_lang"], state["target_lang"]
        if src == "zh" and dst == "am":
            return state["am_tone"]
        if src == "zh" and dst == "sl":
            return "撒罗耶语"
        if dst == "am":
            return f"{LANG_SHORT_MAP[src]}→{LANG_SHORT_MAP[dst]}·{state['am_tone']}"
        return f"{LANG_SHORT_MAP[src]}→{LANG_SHORT_MAP[dst]}"

    def retranslate_if_present(reason: str):
        p = palette()
        source_text = (input_field.value or "").strip()
        if source_text and (output_field.value or "").strip() and not export_state["name"].endswith((".srt", ".vtt")):
            try:
                output_field.value = translate_by_mode(source_text)
                status_text.value = reason
                status_text.color = p["muted"]
            except Exception as exc:
                status_text.value = f"翻译失败：{exc}"
                status_text.color = p["error"]
        update_saloye_ipa_bar()

    def get_text_to_speak() -> str:
        if is_saloye_audio():
            if state["source_lang"] == "sl" and state["target_lang"] == "zh":
                return (input_field.value or "").strip()
            out = (output_field.value or "").strip()
            if out:
                return out
            src = (input_field.value or "").strip()
            return translate_by_mode(src) if src else ""
        if state["source_lang"] == "zh":
            return (input_field.value or "").strip() or (output_field.value or "").strip()
        return (output_field.value or "").strip() or (input_field.value or "").strip()

    def source_hint_text() -> str:
        src = state["source_lang"]
        if src == "am":
            return "粘贴阿米诺斯语文本..."
        if src == "sl":
            return "粘贴撒罗耶语文本..."
        return f"输入中文内容，或导入 {ext_label} 文档/字幕..."

    def target_hint_text() -> str:
        dst = state["target_lang"]
        if dst == "zh":
            return "还原结果"
        if dst == "sl":
            return "撒罗耶语译文（默认无声调）"
        return "阿米诺斯语译文"

    def target_sub_hint() -> str:
        dst = state["target_lang"]
        if dst == "am":
            return active_am_style().description
        if dst == "sl":
            return "默认无声调 · 宽式 IPA"
        return "词典 / 离线拼音转汉字" if translation_options.get("pinyin_to_hanzi", True) else "词典 / 拼音还原"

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

    tone_desc_text = ft.Text(value=target_sub_hint(), size=11, color=p0["muted"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    selected_file_text = ft.Text(value="", size=12, color=p0["primary"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    char_count_text = ft.Text(value="0 字符", size=12, color=p0["muted"])
    status_text = ft.Text(
        value=f"就绪（{shortcut_label} 快速翻译）" if not is_mobile else "就绪",
        size=12,
        color=p0["muted"],
    )
    progress_ring = ft.ProgressRing(width=14, height=14, stroke_width=2, visible=False)

    def on_input_text_change(e):
        char_count_text.value = f"{len(input_field.value or '')} 字符"
        if state["source_lang"] == "sl":
            update_saloye_ipa_bar()
        page.update()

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
        on_change=on_input_text_change,
    )
    output_field = ft.TextField(
        multiline=True,
        min_lines=5 if is_mobile else 10,
        max_lines=10 if is_mobile else 16,
        expand=True,
        read_only=True,
        border=ft.InputBorder.NONE,
        filled=False,
        hint_text=target_hint_text(),
        text_size=16 if is_mobile else 17,
        color=p0["primary"],
    )

    # --- 谷歌翻译式语言下拉抽屉 + 阿米诺斯语三声调切换胶囊 ---
    am_tone_pills = {}

    def refresh_am_tone_pills():
        p = palette()
        active_name = state["am_tone"]
        for name, (pill_box, pill_label) in am_tone_pills.items():
            is_active = name == active_name
            pill_box.bgcolor = p["primary_soft"] if is_active else ft.Colors.TRANSPARENT
            pill_box.border = ft.Border.all(1, p["primary"] if is_active else p["border"])
            pill_label.color = p["primary"] if is_active else p["muted"]
            pill_label.weight = ft.FontWeight.W_600 if is_active else ft.FontWeight.W_400

    def on_am_tone_click(tone_name: str):
        if state["am_tone"] == tone_name:
            return
        state["am_tone"] = tone_name
        refresh_am_tone_pills()
        tone_desc_text.value = target_sub_hint()
        persist_settings()
        retranslate_if_present(f"已切换为「{tone_name}」并重新翻译")
        page.update()

    tone_pill_controls = []
    for style in AMINOAC_TONE_STYLES:
        pill_label = ft.Text(style.name, size=12)
        pill_box = ft.Container(
            content=pill_label,
            border_radius=14,
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            tooltip=style.description,
            ink=True,
            on_click=lambda e, n=style.name: on_am_tone_click(n),
        )
        am_tone_pills[style.name] = (pill_box, pill_label)
        tone_pill_controls.append(pill_box)
    refresh_am_tone_pills()

    am_tone_row = ft.Row(
        controls=tone_pill_controls,
        spacing=4,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        visible=(state["target_lang"] == "am"),
    )

    def sync_language_ui(reason: str = None, retranslate: bool = True):
        state["mode"] = "to_pinyin" if state["target_lang"] == "zh" else "to_aminoac"
        source_lang_dropdown.value = state["source_lang"]
        target_lang_dropdown.value = state["target_lang"]
        am_tone_row.visible = state["target_lang"] == "am"
        source_speak_button.visible = state["source_lang"] == "sl"
        ai_polish_button.visible = state["target_lang"] == "zh"
        breakdown_button.tooltip = (
            "逆向逐词对照与多候选切换（点击备选词可一键替换）"
            if state["target_lang"] == "zh"
            else "查看逐词对照（分词 → 拼音/IPA → 译文）"
        )
        refresh_am_tone_pills()
        tone_desc_text.value = target_sub_hint()
        input_field.hint_text = source_hint_text()
        output_field.hint_text = target_hint_text()
        update_speak_tooltip()
        persist_settings()
        if retranslate:
            retranslate_if_present(
                reason
                or f"已切换：{LANG_NAME_MAP[state['source_lang']]} → {LANG_NAME_MAP[state['target_lang']]}"
            )
        else:
            update_saloye_ipa_bar()
            if reason:
                status_text.value = reason
                status_text.color = palette()["muted"]
        page.update()

    def on_source_lang_select(e):
        new_src = source_lang_dropdown.value
        if not new_src or new_src == state["source_lang"]:
            return
        old_src = state["source_lang"]
        state["source_lang"] = new_src
        if state["target_lang"] == new_src:
            state["target_lang"] = old_src
        sync_language_ui()

    def on_target_lang_select(e):
        new_dst = target_lang_dropdown.value
        if not new_dst or new_dst == state["target_lang"]:
            return
        old_dst = state["target_lang"]
        state["target_lang"] = new_dst
        if state["source_lang"] == new_dst:
            state["source_lang"] = old_dst
        sync_language_ui()

    source_lang_dropdown = ft.Dropdown(
        value=state["source_lang"],
        options=[ft.dropdown.Option(key=k, text=v) for k, v in LANG_OPTIONS],
        width=142,
        dense=True,
        border=ft.InputBorder.NONE,
        text_size=15,
        color=p0["primary"],
        text_style=ft.TextStyle(weight=ft.FontWeight.W_600, color=p0["primary"]),
        on_select=on_source_lang_select,
    )
    target_lang_dropdown = ft.Dropdown(
        value=state["target_lang"],
        options=[ft.dropdown.Option(key=k, text=v) for k, v in LANG_OPTIONS],
        width=142,
        dense=True,
        border=ft.InputBorder.NONE,
        text_size=15,
        color=p0["primary"],
        text_style=ft.TextStyle(weight=ft.FontWeight.W_600, color=p0["primary"]),
        on_select=on_target_lang_select,
    )

    saloye_ipa_text = ft.Text(
        value="",
        size=12,
        color=p0["muted"],
        selectable=True,
        max_lines=2,
        overflow=ft.TextOverflow.ELLIPSIS,
        expand=True,
    )
    copy_ipa_button = ft.IconButton(
        icon=ft.Icons.RECORD_VOICE_OVER,
        icon_size=16,
        icon_color=p0["muted"],
        tooltip="复制宽式 IPA 拟音",
        on_click=lambda e: copy_to_clipboard(
            (saloye_ipa_text.value or "").removeprefix("IPA  ").strip(),
            "已复制宽式 IPA",
        ),
    )
    saloye_ipa_bar = ft.Container(
        visible=False,
        bgcolor=p0["bg"],
        border=ft.Border.all(1, p0["divider"]),
        border_radius=6,
        padding=ft.Padding.symmetric(horizontal=8, vertical=2),
        content=ft.Row(
            [saloye_ipa_text, copy_ipa_button],
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )

    # --- 历史面板与弹窗控制器 ---
    def restore_record(rec):
        if not rec.input.startswith(("[文档] ", "[字幕] ", "[批量] ")):
            input_field.value = rec.input
            char_count_text.value = f"{len(rec.input)} 字符"
        output_field.value = rec.output
        rec_style = rec.style or ""
        if rec_style in am_style_map:
            state["source_lang"], state["target_lang"], state["am_tone"] = "zh", "am", rec_style
        elif rec_style == "撒罗耶语":
            state["source_lang"], state["target_lang"] = "zh", "sl"
        elif rec_style.startswith("阿→撒"):
            state["source_lang"], state["target_lang"] = "am", "sl"
        elif rec_style.startswith("撒→阿"):
            state["source_lang"], state["target_lang"] = "sl", "am"
            parts = rec_style.split("·")
            if len(parts) > 1 and parts[1] in am_style_map:
                state["am_tone"] = parts[1]
        elif rec_style.startswith("撒→中") or rec_style.startswith("撒罗耶语·还原"):
            state["source_lang"], state["target_lang"] = "sl", "zh"
        elif rec_style.startswith("阿→中") or rec_style.endswith("·还原"):
            state["source_lang"], state["target_lang"] = "am", "zh"
        sync_language_ui(reason=f"已恢复 {rec.timestamp} 的记录", retranslate=False)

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
        tone_desc_text.value = target_sub_hint()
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

    def on_ai_config_changed():
        p = palette()
        ai_polish_button.icon_color = p["primary"] if ai_config.get("enabled") else p["muted"]
        ai_polish_button.tooltip = (
            f"AI 语境润色（{ai_config.get('model') or '已启用'}，词典锚点防幻觉）"
            if ai_config.get("enabled")
            else "AI 语境润色（点击前往设置启用，支持 Ollama / OpenAI / DeepSeek）"
        )
        persist_settings()
        page.update()

    rules_dialog = build_rules_dialog(
        page=page,
        get_palette=palette,
        translation_options=translation_options,
        initial_max_history=state["max_history"],
        on_option_changed=on_option_changed,
        on_max_history_changed=on_max_history_changed,
        ai_config=ai_config,
        on_ai_config_changed=on_ai_config_changed,
        notify=notify,
    )
    rules_button = ft.IconButton(
        icon=ft.Icons.SETTINGS,
        icon_color=p0["muted"],
        tooltip="翻译规则与偏好",
        on_click=lambda e: page.show_dialog(rules_dialog),
    )

    async def speak_saloye_word(sl_text: str):
        """在词典与派生器中一键试听任意撒罗耶语词条（正向 IPA 拟音）。"""
        if not tts_enabled:
            notify("当前平台/环境暂不支持朗读")
            return
        word = (sl_text or "").strip()
        if not word:
            return
        if state["is_speaking"]:
            notify("正在朗读中，请稍候")
            return
        state["is_speaking"] = True
        try:
            if audio_backend == "desktop":
                def _run():
                    with audio_lock:
                        speak_saloye_neural_or_fallback(
                            word,
                            TEMP_AUDIO,
                            HISTORY_DIR,
                            saloye_voice=tts_settings["saloye_voice"],
                            sapi_voice_id=tts_settings["voice_id"],
                            rate=tts_settings["rate"],
                        )
                await asyncio.to_thread(_run)
            elif audio_backend == "android_tts":
                await asyncio.to_thread(speak_android_native, saloye_to_speech_text(word), tts_settings["rate"])
            elif audio_backend == "gtts" and FLET_AUDIO_AVAILABLE:
                os.makedirs(HISTORY_DIR, exist_ok=True)
                mp3_path = os.path.join(HISTORY_DIR, "saloye_preview.mp3")
                await asyncio.to_thread(synthesize_gtts_mp3, saloye_to_speech_text(word), mp3_path, "en")
                await play_with_flet_audio(page, mp3_path)
        except Exception as exc:
            notify(f"试听失败：{exc}", is_error=True)
        finally:
            state["is_speaking"] = False

    dict_ctrl = DictDialogController(
        page=page,
        file_picker=file_picker,
        get_palette=palette,
        notify=notify,
        on_dict_updated=retranslate_if_present,
        copy_to_clipboard=copy_to_clipboard,
        speak_saloye=speak_saloye_word,
    )

    def update_speak_tooltip():
        if not tts_enabled:
            speak_button.tooltip = "当前平台暂不支持朗读"
        elif is_saloye_audio():
            sv = tts_settings.get("saloye_voice", "tr-TR-AhmetNeural")
            label = "离线 SAPI5 韵律" if sv == "offline_sapi" or not EDGE_TTS_AVAILABLE else f"丝路神经语音 {sv}"
            speak_button.tooltip = f"撒罗耶语朗读（{label}，语速 {tts_settings['rate']}）"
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
        is_saloye_active=is_saloye_audio,
    )

    # --- 核心事件处理 ---
    def translate_click(e=None):
        source_text = (input_field.value or "").strip()
        if not source_text:
            notify("请输入要处理的内容")
            return
        try:
            translated = translate_by_mode(source_text)
            output_field.value = translated
            export_state.update({"name": "translated.txt", "ext": "txt", "source_path": None})
            update_saloye_ipa_bar()
            status_text.value = "还原完成" if state["target_lang"] == "zh" else "翻译完成"
            status_text.color = palette()["muted"]
            history_panel.add_record(source_text, translated, history_style_label())
        except Exception as exc:
            output_field.value = ""
            update_saloye_ipa_bar()
            notify(f"翻译失败：{exc}", is_error=True)
        page.update()

    def clear_click(e):
        input_field.value = ""
        output_field.value = ""
        selected_file_text.value = ""
        char_count_text.value = "0 字符"
        export_state.update({"name": "translated.txt", "ext": "txt", "source_path": None})
        update_saloye_ipa_bar()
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
            file_suffix = "saloye" if is_saloye_style(style) else "aminoac"
            if is_sub:
                export_state.update({"name": f"{stem}_{file_suffix}.{ext}", "ext": ext, "source_path": file_path})
                tag = "[字幕]"
            elif ext == "docx" and DOCX_SUPPORT:
                export_state.update({"name": f"{stem}_{file_suffix}.docx", "ext": "docx", "source_path": file_path})
                tag = "[文档]"
            elif ext == "pdf" and PDF_EXPORT_SUPPORT:
                export_state.update({"name": f"{stem}_{file_suffix}.pdf", "ext": "pdf", "source_path": file_path})
                tag = "[文档]"
            else:
                export_state.update({"name": f"{stem}_{file_suffix}.txt", "ext": "txt", "source_path": file_path})
                tag = "[文档]"
            update_saloye_ipa_bar()
            history_panel.add_record(f"{tag} {file_name}", result_text, style)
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
        saloye_mode = is_saloye_audio()
        mode_label = (
            "撒罗耶语拟音朗读"
            if saloye_mode
            else ("倒放朗读" if (tts_settings["reverse"] and audio_backend != "gtts") else "原音朗读")
        )
        set_busy(True, f"正在生成并{mode_label}...")
        try:
            if audio_backend == "desktop":
                def _run_tts():
                    with audio_lock:
                        if saloye_mode:
                            speak_saloye_neural_or_fallback(
                                text,
                                TEMP_AUDIO,
                                HISTORY_DIR,
                                saloye_voice=tts_settings["saloye_voice"],
                                sapi_voice_id=tts_settings["voice_id"],
                                rate=tts_settings["rate"],
                            )
                        else:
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
                spoken = saloye_to_speech_text(text) if saloye_mode else text
                use_reverse = False if saloye_mode else tts_settings["reverse"]
                if not use_reverse:
                    await asyncio.to_thread(speak_android_native, spoken, tts_settings["rate"])
                elif FLET_AUDIO_AVAILABLE:
                    os.makedirs(HISTORY_DIR, exist_ok=True)
                    wav_path = os.path.join(HISTORY_DIR, "android_reversed.wav")
                    await asyncio.to_thread(synthesize_android_wav, spoken, wav_path, tts_settings["rate"], True)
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
                spoken = saloye_to_speech_text(text) if saloye_mode else text
                await asyncio.to_thread(
                    synthesize_gtts_mp3, spoken, mp3_path, "en" if saloye_mode else "zh-CN"
                )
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
        is_reverse = state["target_lang"] == "zh"
        if not source_text:
            notify("请先输入要拆解的内容")
            return

        def _apply_candidate_result(new_text: str):
            output_field.value = new_text
            status_text.value = "已应用多候选校对结果"
            status_text.color = palette()["muted"]
            history_panel.add_record(source_text, new_text, f"{history_style_label()}·校对")
            page.update()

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
            reverse_mode=is_reverse,
            on_apply_text=_apply_candidate_result if is_reverse else None,
        )

    async def ai_polish_click(e):
        if state["target_lang"] != "zh":
            notify("AI 语境润色仅用于「阿米诺斯语 / 撒罗耶语 → 中文」方向")
            return
        if not ai_config.get("enabled"):
            page.show_dialog(rules_dialog)
            notify("请先启用并配置 AI 润色接口（支持本地 Ollama / OpenAI / DeepSeek）")
            return
        source_text = (input_field.value or "").strip()
        if not source_text:
            notify("请先输入要润色的外文内容")
            return
        draft = (output_field.value or "").strip() or translate_by_mode(source_text)
        set_busy(True, f"正在 AI 语境润色（{ai_config.get('model') or 'LLM'}）...")
        try:
            polished = await asyncio.to_thread(
                postedit_translation,
                source_text,
                draft,
                current_style(),
                dict(ai_config),
                None,
                dict(translation_options),
            )
            output_field.value = polished
            history_panel.add_record(source_text, polished, f"{history_style_label()}·AI")
            notify("AI 语境润色完成")
        except Exception as exc:
            notify(f"AI 润色失败：{exc}", is_error=True)
        finally:
            set_busy(False)

    # --- 工具栏按钮 ---
    upload_button = ft.IconButton(
        icon=ft.Icons.UPLOAD_FILE,
        icon_color=p0["muted"],
        tooltip=f"导入并翻译单个文档/字幕 ({ext_label})",
        on_click=translate_file_click,
    )
    batch_button = ft.IconButton(
        icon=ft.Icons.LIBRARY_BOOKS,
        icon_color=p0["muted"],
        tooltip="批量翻译多个文件（DOCX/PDF 保留对应格式，字幕保留时间轴）",
        on_click=batch_translate_click,
    )
    clear_button = ft.IconButton(icon=ft.Icons.CLEAR, icon_color=p0["muted"], tooltip="清空", on_click=clear_click)
    async def speak_source_saloye_click(e):
        text = (input_field.value or "").strip()
        if not text:
            notify("请先在左侧粘贴或输入撒罗耶语文本")
            return
        await speak_saloye_word(text)

    source_speak_button = ft.IconButton(
        icon=ft.Icons.VOLUME_UP,
        icon_color=p0["primary"] if tts_enabled else p0["disabled"],
        disabled=not tts_enabled,
        visible=(state["source_lang"] == "sl"),
        tooltip="直接朗读左侧撒罗耶语（正向 IPA 拟音）",
        on_click=speak_source_saloye_click,
    )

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
        tooltip=(
            "逆向逐词对照与多候选切换（点击备选词可一键替换）"
            if state["target_lang"] == "zh"
            else "查看逐词对照（分词 → 拼音/IPA → 译文）"
        ),
        on_click=open_breakdown_click,
    )
    ai_polish_button = ft.IconButton(
        icon=ft.Icons.AUTO_AWESOME,
        icon_color=p0["primary"] if ai_config.get("enabled") else p0["muted"],
        visible=(state["target_lang"] == "zh"),
        tooltip=(
            f"AI 语境润色（{ai_config.get('model') or '已启用'}，词典锚点防幻觉）"
            if ai_config.get("enabled")
            else "AI 语境润色（点击前往设置启用，支持 Ollama / OpenAI / DeepSeek）"
        ),
        on_click=ai_polish_click,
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

    # --- 方向切换与两栏头部同步（谷歌翻译式双向语言下拉抽屉） ---
    tone_desc_box = ft.Container(tone_desc_text, expand=True)
    selected_file_box = ft.Container(selected_file_text, expand=True, padding=ft.Padding.only(left=4))

    def toggle_mode_click(e):
        state["source_lang"], state["target_lang"] = state["target_lang"], state["source_lang"]
        if (output_field.value or "").strip():
            input_field.value = output_field.value
            char_count_text.value = f"{len(input_field.value or '')} 字符"
            output_field.value = translate_by_mode(input_field.value.strip())
        sync_language_ui(
            reason=f"已互换语言：{LANG_NAME_MAP[state['source_lang']]} → {LANG_NAME_MAP[state['target_lang']]}",
            retranslate=False,
        )

    mode_toggle_button = ft.IconButton(
        icon=ft.Icons.SWAP_HORIZ,
        icon_size=20,
        icon_color=p0["primary"],
        tooltip="互换源语言与目标语言",
        on_click=toggle_mode_click,
    )

    source_header_row = ft.Row(
        controls=[source_lang_dropdown, selected_file_box, mode_toggle_button],
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=6,
    )
    target_header_row = ft.Row(
        controls=[target_lang_dropdown, am_tone_row, tone_desc_box],
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=8,
    )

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
                    [upload_button, batch_button, clear_button, source_speak_button, ft.Container(expand=True), char_count_text, translate_button],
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
                saloye_ipa_bar,
                ft.Row(
                    [copy_button, speak_button, tts_ctrl.button, breakdown_button, ai_polish_button, save_button, ft.Container(expand=True), progress_ring, status_text],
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
        selected_file_text.color = p["primary"]
        tone_desc_text.color = p["muted"]
        char_count_text.color = p["muted"]
        status_text.color = p["muted"]
        input_field.color = p["text"]
        output_field.color = p["primary"]
        for dd in (source_lang_dropdown, target_lang_dropdown):
            dd.color = p["primary"]
            dd.text_style = ft.TextStyle(weight=ft.FontWeight.W_600, color=p["primary"])
        refresh_am_tone_pills()
        source_speak_button.icon_color = p["primary"] if tts_enabled else p["disabled"]
        saloye_ipa_text.color = p["muted"]
        copy_ipa_button.icon_color = p["muted"]
        saloye_ipa_bar.bgcolor = p["bg"]
        saloye_ipa_bar.border = ft.Border.all(1, p["divider"])
        translate_button.bgcolor = p["primary"]
        source_divider.color = p["divider"]
        target_divider.color = p["divider"]
        pane_divider.color = p["border"]
        translation_card.bgcolor = p["surface"]
        translation_card.border = ft.Border.all(1, p["border"])
        for btn in (upload_button, batch_button, clear_button, copy_button, breakdown_button, save_button, rules_button, help_button, theme_button):
            btn.icon_color = p["muted"]
        ai_polish_button.icon_color = p["primary"] if ai_config.get("enabled") else p["muted"]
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
    root_layout = ft.Column(
        [header, translation_card, ft.Container(height=6), history_panel.header, history_panel.container],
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
