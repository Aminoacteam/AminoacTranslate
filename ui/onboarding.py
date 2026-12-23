"""初次启动交互式功能引导弹窗（使用 Flet AnimatedSwitcher 实现平滑过渡动画）。"""
import flet as ft

TOUR_STEPS = [
    {
        "icon": ft.Icons.SWAP_HORIZ,
        "badge": "⇄ 方向切换",
        "title": "正反双向翻译",
        "desc": "点击输入栏右侧的 ⇄ 按钮，可在「中文 → 阿米诺斯语」与「阿米诺斯语 → 拼音/词典还原」之间一键切换；已有内容会自动填入并反向处理。",
        "tip": "快捷键：桌面端按 Ctrl+Enter（macOS 为 ⌘+Enter）可立即执行。",
    },
    {
        "icon": ft.Icons.STYLE,
        "badge": "古韵 / 音韵 / 无声调",
        "title": "三种拼音风格",
        "desc": "正向翻译时风格菜单在右侧输出栏，切换后自动重译；切换到逆向还原模式时，它会自动移动到左侧输入栏，方便指定输入文本的风格。",
        "tip": "古韵保留声调符号（nǐ），音韵使用数字标调（ni3），无声调仅保留字母（ni）。",
    },
    {
        "icon": ft.Icons.LIBRARY_BOOKS,
        "badge": "导入 / 批量 / ZIP",
        "title": "文档、字幕与批量翻译",
        "desc": "左下角支持单个导入 TXT / PDF / DOCX / SRT / VTT；点击批量按钮可多选文件输出到目录，并在完成后一键打包为 ZIP。",
        "tip": "桌面端 DOCX 保留样式与表格，PDF 需 reportlab 才能导出为 PDF（否则导出 TXT/DOCX）；网页版请勿使用 PDF/DOCX/批量目录与 TTS。",
    },
    {
        "icon": ft.Icons.VOLUME_UP,
        "badge": "朗读与设置",
        "title": "原音 / 倒放朗读与导出",
        "desc": "输出栏的喇叭按钮可朗读内容；旁边的调节按钮可选择系统语音、调整语速、切换原音/倒放效果，并将音频导出为 WAV（或在线 MP3）。",
        "tip": "桌面端使用系统离线 TTS；Android 已启用离线原生 TTS 与纯 Python 倒放方案。",
    },
    {
        "icon": ft.Icons.FORMAT_LIST_BULLETED,
        "badge": "逐词对照",
        "title": "查看拆解与一键加词典",
        "desc": "点击逐词对照图标可查看每个分词的「分词 | 拼音 | 结果 | 来源」表格，支持复制 Markdown 表格、导出 .md/.txt，或点 + 一键加入自定义词典。",
        "tip": "非常适合检查 jieba 分词是否符合预期，及时修正专有名词。",
    },
    {
        "icon": ft.Icons.SETTINGS,
        "badge": "词典 / 规则 / 历史",
        "title": "高度自定义与自动记忆",
        "desc": "顶栏可管理自定义词典（搜索、JSON/CSV 导入导出）、调整翻译与标点排版规则、切换浅/深色主题；历史记录支持搜索、星标置顶收藏与导出。",
        "tip": "以后随时可以点击顶栏右侧的「?」按钮重新观看本引导。",
    },
]


def show_onboarding_dialog(
    page: ft.Page,
    get_palette,
    on_complete,
):
    """弹出带平滑淡入淡出切换动画的新手按钮引导。"""
    step_state = {"index": 0}
    total = len(TOUR_STEPS)

    def _finish(_=None):
        page.pop_dialog()
        on_complete()

    def _build_step_content(idx: int) -> ft.Control:
        palette = get_palette()
        step = TOUR_STEPS[idx]
        return ft.Column(
            key=f"onboarding_step_{idx}",
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
            controls=[
                ft.Container(
                    content=ft.Icon(step["icon"], size=36, color=palette["primary"]),
                    width=76,
                    height=76,
                    border_radius=38,
                    bgcolor=palette["primary_soft"],
                    alignment=ft.Alignment(0, 0),
                ),
                ft.Container(
                    content=ft.Text(
                        step["badge"],
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=palette["primary"],
                    ),
                    bgcolor=palette["bg"],
                    border=ft.Border.all(1, palette["border"]),
                    border_radius=12,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                ),
                ft.Text(
                    step["title"],
                    size=19,
                    weight=ft.FontWeight.W_600,
                    color=palette["text"],
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    step["desc"],
                    size=13,
                    color=palette["text"],
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Container(
                    content=ft.Text(
                        step["tip"],
                        size=12,
                        color=palette["muted"],
                        text_align=ft.TextAlign.CENTER,
                    ),
                    bgcolor=palette["bg"],
                    border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                ),
            ],
        )

    def _build_dots(idx: int) -> list:
        palette = get_palette()
        dots = []
        for i in range(total):
            active = i == idx
            dots.append(
                ft.Container(
                    width=20 if active else 8,
                    height=8,
                    border_radius=4,
                    bgcolor=palette["primary"] if active else palette["border"],
                    animate=ft.Animation(220, ft.AnimationCurve.EASE_OUT),
                )
            )
        return dots

    palette0 = get_palette()
    switcher = ft.AnimatedSwitcher(
        content=_build_step_content(0),
        duration=260,
        reverse_duration=180,
        switch_in_curve=ft.AnimationCurve.EASE_OUT,
        switch_out_curve=ft.AnimationCurve.EASE_IN,
        transition=ft.AnimatedSwitcherTransition.FADE,
    )
    progress_bar = ft.ProgressBar(
        value=1 / total,
        color=palette0["primary"],
        bgcolor=palette0["divider"],
        height=4,
    )
    dots_row = ft.Row(
        controls=_build_dots(0),
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=6,
    )
    skip_btn = ft.TextButton(content="跳过", on_click=_finish)
    prev_btn = ft.OutlinedButton(content="上一步", disabled=True)
    next_btn = ft.Button(
        content="下一步",
        bgcolor=palette0["primary"],
        color="#FFFFFF",
    )

    def _update_step(new_idx: int):
        step_state["index"] = max(0, min(total - 1, new_idx))
        idx = step_state["index"]
        switcher.content = _build_step_content(idx)
        progress_bar.value = (idx + 1) / total
        dots_row.controls = _build_dots(idx)
        prev_btn.disabled = idx == 0
        if idx == total - 1:
            next_btn.content = "开始使用"
        else:
            next_btn.content = "下一步"
        page.update()

    def _on_prev(_):
        _update_step(step_state["index"] - 1)

    def _on_next(_):
        if step_state["index"] >= total - 1:
            _finish()
        else:
            _update_step(step_state["index"] + 1)

    prev_btn.on_click = _on_prev
    next_btn.on_click = _on_next

    dialog = ft.AlertDialog(
        modal=False,
        title=ft.Row(
            [
                ft.Icon(ft.Icons.AUTO_AWESOME, color=palette0["primary"], size=20),
                ft.Text("功能快速引导", size=18, weight=ft.FontWeight.W_600),
            ],
            spacing=8,
        ),
        content=ft.Container(
            width=460,
            content=ft.Column(
                [
                    progress_bar,
                    ft.Container(content=switcher, height=250, alignment=ft.Alignment(0, 0)),
                    dots_row,
                ],
                spacing=12,
                tight=True,
            ),
        ),
        actions=[skip_btn, prev_btn, next_btn],
        actions_alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )
    page.show_dialog(dialog)
