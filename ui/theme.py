"""Flet 主题配色与文本预览工具。"""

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


def get_palette(is_dark: bool) -> dict:
    return dict(DARK_PALETTE if is_dark else LIGHT_PALETTE)


def preview_text(text: str, limit: int = 40) -> str:
    single = (text or "").replace("\r", " ").replace("\n", " ").strip()
    return f"{single[:limit]}..." if len(single) > limit else single
