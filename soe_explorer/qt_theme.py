"""Qt theming that follows the Windows light/dark setting.

Why this exists
---------------
The Win32 build used comctl32 controls, whose chrome is drawn by the OS and
cannot be restyled. The Qt build draws everything itself, so a single stylesheet
gives a coherent Explorer-like look. This module owns that stylesheet plus the
logic to pick light or dark to match the system.

Detection
---------
`AppsUseLightTheme` under HKCU\\...\\Themes\\Personalize is what Settings writes
when the user toggles "Choose your default app mode". 0 = dark, 1 = light.
Reading it beats guessing, and Qt's own palette does not track that key.

Runtime switching
-----------------
`watch_system_theme()` polls the registry every couple of seconds; Windows sends
no notification for this value to non-UWP apps.
"""

from __future__ import annotations

import winreg

# Windows 11 Explorer-ish accents, chosen to stay readable in both modes.
DARK = {
    "bg": "#202020",
    "bg_alt": "#272727",
    "bg_hover": "#2D2D2D",
    "bg_selected": "#2D2D2D",
    "fg": "#E8E8E8",
    "fg_dim": "#9A9A9A",
    "border": "#3A3A3A",
    "accent": "#4CC2FF",
    "input_bg": "#2B2B2B",
    "sel_fg": "#FFFFFF",
}

LIGHT = {
    "bg": "#FFFFFF",
    "bg_alt": "#F7F7F7",
    "bg_hover": "#F0F0F0",
    "bg_selected": "#E8F0FE",
    "fg": "#1A1A1A",
    "fg_dim": "#6A6A6A",
    "border": "#E0E0E0",
    "accent": "#0067C0",
    "input_bg": "#F9F9F9",
    "sel_fg": "#FFFFFF",
}

_PERSONALIZE = (r"Software\Microsoft\Windows\CurrentVersion"
                r"\Themes\Personalize")


def system_prefers_dark() -> bool:
    """True when Windows is set to dark app mode."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as k:
            value, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return int(value) == 0
    except OSError:
        # Missing key means the setting was never touched; Windows defaults to
        # light mode, so mirror that rather than forcing a theme.
        return False


def palette(dark: bool) -> dict:
    return DARK if dark else LIGHT


def stylesheet(dark: bool) -> str:
    """Build the full application stylesheet for the given mode."""
    c = palette(dark)
    return f"""
    QWidget {{
        background: {c['bg']};
        color: {c['fg']};
        font-family: "Segoe UI", "Microsoft YaHei UI", sans-serif;
        font-size: 13px;
    }}
    QMainWindow, QWidget#centralRoot {{ background: {c['bg']}; }}

    /* ---- command bar ---- */
    QPushButton#cmd {{
        background: transparent;
        color: {c['fg']};
        border: none;
        border-radius: 5px;
        padding: 6px 11px;
    }}
    QPushButton#cmd:hover  {{ background: {c['bg_hover']}; }}
    QPushButton#cmd:pressed {{ background: {c['bg_selected']}; }}
    QPushButton#cmd:disabled {{ color: {c['fg_dim']}; }}

    /* ---- breadcrumb ---- */
    QPushButton#crumb {{
        background: transparent;
        color: {c['fg']};
        border: none;
        border-radius: 5px;
        padding: 5px 9px;
        text-align: left;
    }}
    QPushButton#crumb:hover {{ background: {c['bg_hover']}; }}

    /* ---- inputs ---- */
    QLineEdit {{
        background: {c['input_bg']};
        color: {c['fg']};
        border: 1px solid {c['border']};
        border-radius: 5px;
        padding: 6px 10px;
        selection-background-color: {c['accent']};
    }}
    QLineEdit:focus {{ border: 1px solid {c['accent']}; }}

    /* ---- navigation tree ---- */
    QTreeView {{
        background: {c['bg']};
        color: {c['fg']};
        border: none;
        outline: 0;
        show-decoration-selected: 1;
    }}
    QTreeView::item {{
        height: 30px;
        border-radius: 5px;
        padding-left: 2px;
    }}
    QTreeView::item:hover    {{ background: {c['bg_hover']}; }}
    QTreeView::item:selected {{ background: {c['bg_selected']}; color: {c['fg']}; }}

    /* ---- file list ---- */
    QTableView {{
        background: {c['bg']};
        alternate-background-color: {c['bg_alt']};
        color: {c['fg']};
        border: none;
        outline: 0;
        gridline-color: transparent;
        /* Selection: RowDelegate paints the band, so the view-level background
           must stay transparent, but the TEXT colour has to contrast with that
           band. Setting both to the same dark shade made selected rows look
           empty. */
        selection-background-color: transparent;
        selection-color: {c['sel_fg']};
    }}
    QTableView::item {{
        padding: 6px 8px;
        border: none;
    }}
    QTableView::item:hover {{ background: {c['bg_hover']}; }}

    QHeaderView {{ background: {c['bg']}; }}
    QHeaderView::section {{
        background: {c['bg']};
        color: {c['fg_dim']};
        border: none;
        border-bottom: 1px solid {c['border']};
        padding: 8px;
        font-weight: 400;
    }}
    QHeaderView::section:hover {{ background: {c['bg_hover']}; }}

    /* ---- scrollbars: thin, Explorer-like ---- */
    QScrollBar:vertical {{
        background: transparent; width: 12px; margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {c['border']}; border-radius: 4px; min-height: 30px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {c['fg_dim']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar:horizontal {{
        background: transparent; height: 12px; margin: 0;
    }}
    QScrollBar::handle:horizontal {{
        background: {c['border']}; border-radius: 4px; min-width: 30px;
        margin: 2px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; }}

    /* ---- status bar ---- */
    QStatusBar {{
        background: {c['bg']};
        color: {c['fg_dim']};
        border-top: 1px solid {c['border']};
    }}
    QStatusBar::item {{ border: none; }}

    QSplitter::handle {{ background: {c['border']}; width: 1px; }}

    QMenu {{
        background: {c['bg_alt']};
        color: {c['fg']};
        border: 1px solid {c['border']};
        border-radius: 6px;
        padding: 4px;
    }}
    QMenu::item {{ padding: 7px 22px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {c['bg_hover']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
    """
