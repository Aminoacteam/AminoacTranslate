"""历史记录面板组件（搜索、置顶收藏、恢复、复制、单条删除、导出与清空）。"""
import asyncio
import os

import flet as ft

from core.history import (
    HistoryRecord,
    export_history,
    load_history,
    prune_history,
    save_history,
)
from .theme import preview_text


class HistoryPanel:
    def __init__(
        self,
        page: ft.Page,
        file_picker: ft.FilePicker,
        is_mobile: bool,
        get_palette,
        get_max_history,
        notify,
        copy_to_clipboard,
        on_restore,
    ):
        self.page = page
        self.file_picker = file_picker
        self.get_palette = get_palette
        self.get_max_history = get_max_history
        self.notify = notify
        self.copy_to_clipboard = copy_to_clipboard
        self.on_restore_cb = on_restore
        self.records = load_history()

        palette = self.get_palette()
        self.icon = ft.Icon(ft.Icons.HISTORY, size=18, color=palette["muted"])
        self.count_text = ft.Text(
            value="历史记录",
            size=15,
            weight=ft.FontWeight.W_600,
            color=palette["text"],
        )
        self.search_field = ft.TextField(
            hint_text="搜索历史...",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            width=180 if is_mobile else 220,
            height=36,
            text_size=13,
            content_padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            border_color=palette["border"],
            on_change=self._on_search_change,
        )
        self.export_button = ft.IconButton(
            icon=ft.Icons.FILE_DOWNLOAD,
            icon_size=19,
            icon_color=palette["muted"],
            tooltip="导出历史记录（CSV / JSON / TXT）",
            on_click=self._export_click,
        )
        self.clear_button = ft.TextButton(
            content="清空",
            icon=ft.Icons.DELETE_OUTLINE,
            on_click=self._clear_click,
        )
        self.list_view = ft.ListView(expand=True, spacing=8, padding=0)
        self.header = ft.Row(
            [
                self.icon,
                self.count_text,
                ft.Container(expand=True),
                self.search_field,
                self.export_button,
                self.clear_button,
            ],
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self.container = ft.Container(content=self.list_view, expand=True)
        self.refresh()

    def _on_search_change(self, e):
        self.refresh()
        self.page.update()

    def _save(self, error_prefix: str = "历史记录保存失败"):
        try:
            save_history(self.records)
            return True
        except Exception as exc:
            self.notify(f"{error_prefix}：{exc}", is_error=True)
            return False

    def add_record(self, source: str, target: str, style):
        self.records.insert(0, HistoryRecord(source, target, style))
        self.records[:] = prune_history(self.records, self.get_max_history())
        self._save()
        self.refresh()

    def enforce_limit(self):
        pruned = prune_history(self.records, self.get_max_history())
        if len(pruned) != len(self.records):
            self.records[:] = pruned
            self._save()
            self.refresh()

    async def _export_click(self, e):
        if not self.records:
            self.notify("暂无可导出的历史记录")
            return
        save_path = await self.file_picker.save_file(
            dialog_title="导出历史记录",
            file_name="translation_history.csv",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["csv", "json", "txt"],
        )
        if not save_path:
            return
        try:
            await asyncio.to_thread(export_history, self.records, save_path)
            self.notify(f"历史已导出：{os.path.basename(save_path)}")
        except Exception as exc:
            self.notify(f"导出历史失败：{exc}", is_error=True)

    def _clear_click(self, e):
        if not self.records:
            return
        pinned_only = [r for r in self.records if r.pinned]
        if len(pinned_only) == len(self.records):
            self.notify("当前记录均已置顶收藏，如需清空请先取消置顶")
            return
        self.records[:] = pinned_only
        if not self._save("清空历史失败"):
            return
        self.refresh()
        self.notify("已清空未置顶的历史记录" if pinned_only else "历史记录已清空")

    def _toggle_pin(self, record: HistoryRecord):
        if record in self.records:
            record.pinned = not record.pinned
            self.records[:] = prune_history(
                self.records, max(self.get_max_history(), len(self.records))
            )
            if not self._save("更新置顶状态失败"):
                return
            self.refresh()
            self.page.update()

    def _delete_record(self, record: HistoryRecord):
        if record in self.records:
            self.records.remove(record)
            if not self._save("删除记录失败"):
                return
            self.refresh()
            self.page.update()

    def apply_theme(self):
        palette = self.get_palette()
        self.icon.color = palette["muted"]
        self.count_text.color = palette["text"]
        self.search_field.border_color = palette["border"]
        self.export_button.icon_color = palette["muted"]
        self.refresh()

    def refresh(self):
        palette = self.get_palette()
        query = (self.search_field.value or "").strip().lower()
        filtered = [
            rec
            for rec in self.records
            if not query
            or query in (rec.input or "").lower()
            or query in (rec.output or "").lower()
            or query in (rec.style or "").lower()
        ]
        if query:
            self.count_text.value = f"历史记录（{len(filtered)}/{len(self.records)}）"
        else:
            self.count_text.value = f"历史记录（{len(self.records)}）"

        self.list_view.controls.clear()
        if not filtered:
            self.list_view.controls.append(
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
                await self.copy_to_clipboard(output, "已复制该条译文")

            def _on_restore(_, record=rec):
                self.on_restore_cb(record)

            def _on_delete(_, record=rec):
                self._delete_record(record)

            def _on_pin(_, record=rec):
                self._toggle_pin(record)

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
                                ft.Text(
                                    preview_text(rec.input, 50),
                                    size=13,
                                    color=palette["text"],
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.Text(
                                    preview_text(rec.output, 60),
                                    size=13,
                                    color=palette["muted"],
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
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
            self.list_view.controls.append(card)
