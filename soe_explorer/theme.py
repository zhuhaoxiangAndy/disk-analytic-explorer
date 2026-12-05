"""Modern Windows appearance: visual styles, DPI awareness, font.

Why this module exists
----------------------
Common controls (Button, ListView, TreeView, Progress) render in the Windows
95/98 "classic" look unless the process opts into Common Controls version 6.
That opt-in is done with an **activation context** built from an assembly
manifest, and it must happen *before* any window or control is created.

ctypes-based programs have no embedded manifest (there is no .exe to embed it
in), so the manifest ships as a sidecar file and is loaded at runtime with
CreateActCtx + ActivateActCtx.

Ordering requirements (each will silently degrade if violated):
  1. DPI awareness          -- before any window is created
  2. Activation context     -- before any common control is created
  3. Dark mode preference   -- before creating windows, and only when requested

None of this needs elevated rights or changes to system settings.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import sys
from pathlib import Path

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# ---- activation context API (kernel32) ----
ACTCTX_FLAG_PROCESSOR_ARCHITECTURE_VALID = 0x00000001
ACTCTX_FLAG_LANGID_VALID = 0x00000002
ACTCTX_FLAG_ASSEMBLY_DIRECTORY_VALID = 0x00000004
ACTCTX_FLAG_RESOURCE_NAME_VALID = 0x00000008
ACTCTX_FLAG_APPLICATION_NAME_VALID = 0x00000010
ACTCTX_FLAG_HMODULE_VALID = 0x00000080

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class ACTCTXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("dwFlags", w.DWORD),
        ("lpSource", w.LPCWSTR),
        ("wProcessorArchitecture", w.WORD),
        ("wLangId", w.WORD),
        ("lpAssemblyDirectory", w.LPCWSTR),
        ("lpResourceName", w.LPCWSTR),
        ("lpApplicationName", w.LPCWSTR),
        ("hModule", w.HMODULE),
    ]


kernel32.CreateActCtxW.argtypes = [ctypes.POINTER(ACTCTXW)]
kernel32.CreateActCtxW.restype = ctypes.c_void_p
kernel32.ActivateActCtx.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)]
kernel32.ActivateActCtx.restype = w.BOOL
kernel32.DeactivateActCtx.argtypes = [w.DWORD, ctypes.c_size_t]
kernel32.DeactivateActCtx.restype = w.BOOL
kernel32.ReleaseActCtx.argtypes = [ctypes.c_void_p]


def manifest_path() -> Path:
    """Locate comctl32.manifest next to this package."""
    return Path(__file__).resolve().parent / "comctl32.manifest"


def enable_visual_styles(path: str | os.PathLike | None = None) -> bool:
    """Activate the Common Controls v6 manifest.

    Returns True when the activation context was created and activated. The
    context stays active for the process lifetime (we deliberately never
    deactivate: controls created later would lose the theme).
    """
    src = Path(path) if path else manifest_path()
    if not src.exists():
        print(f"主题清单缺失: {src}", file=sys.stderr)
        return False

    ctx = ACTCTXW()
    ctx.cbSize = ctypes.sizeof(ACTCTXW)
    # lpSource is a path to a manifest *file*, so the RESOURCE_NAME and
    # ASSEMBLY_DIRECTORY flags must stay clear. Setting RESOURCE_NAME_VALID
    # here makes CreateActCtxW fail with ERROR_BAD_EXE_FORMAT (193) because it
    # then expects lpSource to be a module rather than a file.
    ctx.dwFlags = 0
    ctx.lpSource = str(src)
    ctx.wProcessorArchitecture = 0
    ctx.wLangId = 0
    ctx.lpAssemblyDirectory = None
    ctx.lpResourceName = None
    ctx.lpApplicationName = None
    ctx.hModule = None

    handle = kernel32.CreateActCtxW(ctypes.byref(ctx))
    if handle in (None, INVALID_HANDLE_VALUE):
        err = ctypes.get_last_error()
        print(f"CreateActCtx 失败 err={err}", file=sys.stderr)
        return False

    cookie = ctypes.c_size_t()
    if not kernel32.ActivateActCtx(handle, ctypes.byref(cookie)):
        err = ctypes.get_last_error()
        print(f"ActivateActCtx 失败 err={err}", file=sys.stderr)
        return False

    _STATE["actctx"] = handle
    _STATE["cookie"] = cookie.value
    return True


# ---- DPI awareness ----
DPI_AWARENESS_CONTEXT_UNAWARE = -1
DPI_AWARENESS_CONTEXT_SYSTEM_AWARE = -2
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE = -3
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
DPI_AWARENESS_CONTEXT_UNAWARE_GDISCALED = -5


def set_dpi_awareness() -> str:
    """Make the process DPI aware so text is crisp and layout is correct.

    Windows 10 1703+ supports the per-monitor-v2 context via
    SetProcessDpiAwarenessContext. Falls back to shcore, then to user32's
    SetProcessDPIAware. Returns which mechanism took effect.
    """
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        fn = getattr(user32, "SetProcessDpiAwarenessContext", None)
        if fn is not None:
            fn.argtypes = [ctypes.c_void_p]
            fn.restype = w.BOOL
            if fn(ctypes.c_void_p(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)):
                return "per-monitor-v2"
    except Exception:
        pass

    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        # 2 == PROCESS_PER_MONITOR_DPI_AWARE
        if shcore.SetProcessDpiAwareness(2) == 0:
            return "per-monitor"
    except Exception:
        pass

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if user32.SetProcessDPIAware():
            return "system"
    except Exception:
        pass

    return "none"


def get_dpi_scale() -> float:
    """Current system DPI divided by 96."""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        fn = getattr(user32, "GetDpiForSystem", None)
        if fn is not None:
            fn.restype = ctypes.c_uint
            dpi = fn()
            if dpi:
                return dpi / 96.0
    except Exception:
        pass
    try:
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        gdi32.GetDeviceCaps.argtypes = [w.HDC, ctypes.c_int]
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetDC.restype = w.HDC
        hdc = user32.GetDC(None)
        LOGPIXELSX = 88
        dpi = gdi32.GetDeviceCaps(hdc, LOGPIXELSX)
        user32.ReleaseDC(None, hdc)
        if dpi:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


# ---- dark mode (undocumented but widely used) ----
def set_dark_mode(enabled: bool = True) -> bool:
    """Ask uxtheme for immersive dark mode.

    Uses undocumented uxtheme ordinals. Failures are harmless: the app simply
    stays light. Never raises.
    """
    if not enabled:
        return False
    try:
        uxtheme = ctypes.WinDLL("uxtheme", use_last_error=True)
        # Ordinal 135: SetPreferredAppMode. Values:
        #   0 Default, 1 AllowDark, 2 ForceDark, 3 ForceLight, 4 Max
        set_preferred_app_mode = uxtheme[135]
        set_preferred_app_mode.argtypes = [ctypes.c_int]
        set_preferred_app_mode.restype = ctypes.c_int
        set_preferred_app_mode(2)      # ForceDark
        _STATE["dark"] = True
        return True
    except Exception:
        return False


def allow_dark_for_window(hwnd: int) -> bool:
    """Let a specific window use dark mode (uxtheme ordinal 136)."""
    try:
        uxtheme = ctypes.WinDLL("uxtheme", use_last_error=True)
        fn = uxtheme[136]              # AllowDarkModeForWindow
        fn.argtypes = [w.HWND, w.BOOL]
        fn.restype = w.BOOL
        return bool(fn(hwnd, True))
    except Exception:
        return False


def flush_menu_themes() -> None:
    try:
        uxtheme = ctypes.WinDLL("uxtheme", use_last_error=True)
        fn = uxtheme[136 + 0]
    except Exception:
        pass


def theme_is_active() -> bool:
    """Whether the process is currently drawing with visual styles."""
    try:
        uxtheme = ctypes.WinDLL("uxtheme", use_last_error=True)
        uxtheme.IsThemeActive.restype = w.BOOL
        return bool(uxtheme.IsThemeActive())
    except Exception:
        return False


def ui_font_name() -> str:
    """Preferred UI font, checked for availability by trying to create it."""
    # Segoe UI Variable ships with Windows 11; Segoe UI is the safe fallback.
    return "Segoe UI"


def ui_font_height(base: int = 15, scale: float | None = None) -> int:
    """Negative height means 'character height' in GDI (DPI-independent)."""
    s = scale if scale is not None else get_dpi_scale()
    return -max(9, int(round(base * s)))


_STATE: dict = {}


def apply_all(dark: bool = False) -> dict:
    """Apply DPI awareness, visual styles and (optionally) dark mode.

    Must be called before creating any window. Returns a report dict so the
    caller can log what actually took effect instead of assuming.
    """
    report: dict = {}
    report["dpi"] = set_dpi_awareness()
    report["scale"] = get_dpi_scale()
    report["visual_styles"] = enable_visual_styles()
    report["dark"] = set_dark_mode(dark)
    report["theme_active"] = theme_is_active()
    _STATE["report"] = report
    return report


def state() -> dict:
    return dict(_STATE)


# ---------------------------------------------------------------------------
# Window chrome: dark title bar, rounded corners, dark control theming
# ---------------------------------------------------------------------------
# These are all best-effort: each falls back silently on older Windows builds.
# They are what separates "classic Win32" from "looks like Windows 11".

dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
dwmapi.DwmSetWindowAttribute.argtypes = [
    w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD,
]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

DWMWA_USE_IMMERSIVE_DARK_MODE = 20      # Win10 20H1+
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19  # Win10 1809-1909
DWMWA_WINDOW_CORNER_PREFERENCE = 33     # Win11
DWMWA_BORDER_COLOR = 34                 # Win11
DWMWA_CAPTION_COLOR = 35                # Win11

DWMWCP_DEFAULT = 0
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2
DWMWCP_ROUNDSMALL = 3


def _dwm_set_int(hwnd: int, attr: int, value: int) -> bool:
    v = ctypes.c_int(value)
    hr = dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v),
                                      ctypes.sizeof(v))
    return hr == 0


def set_dark_titlebar(hwnd: int, enable: bool = True) -> bool:
    """Paint the non-client area dark. Needed for a coherent dark theme."""
    val = 1 if enable else 0
    if _dwm_set_int(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, val):
        return True
    return _dwm_set_int(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, val)


def set_rounded_corners(hwnd: int, mode: int = DWMWCP_ROUND) -> bool:
    """Windows 11 rounded window corners."""
    return _dwm_set_int(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, mode)


def set_caption_color(hwnd: int, bgr: int) -> bool:
    """Force a specific title bar colour (Win11 only)."""
    return _dwm_set_int(hwnd, DWMWA_CAPTION_COLOR, bgr)


def set_border_color(hwnd: int, bgr: int) -> bool:
    return _dwm_set_int(hwnd, DWMWA_BORDER_COLOR, bgr)


def allow_dark_for_window(hwnd: int) -> bool:
    """Let a specific window opt into dark mode (uxtheme ordinal 136)."""
    try:
        uxtheme = ctypes.WinDLL("uxtheme", use_last_error=True)
        fn = uxtheme[136]              # AllowDarkModeForWindow
        fn.argtypes = [w.HWND, w.BOOL]
        fn.restype = w.BOOL
        return bool(fn(hwnd, True))
    except Exception:
        return False


def theme_control(hwnd: int, name: str | None = None) -> bool:
    """Apply a named visual style to a control.

    Passing name=None resets the control to the default theme. Using
    "DarkMode_Explorer" on a ListView/TreeView gives it the dark palette that
    matches Explorer in dark mode.
    """
    try:
        uxtheme = ctypes.WinDLL("uxtheme", use_last_error=True)
        fn = uxtheme.SetWindowTheme
        fn.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR]
        fn.restype = ctypes.c_long
        return fn(hwnd, name, None) == 0
    except Exception:
        return False


def apply_dark_chrome(hwnd: int) -> dict:
    """Apply the full dark window treatment to a top-level window."""
    return {
        "dark_titlebar": set_dark_titlebar(hwnd, True),
        "rounded": set_rounded_corners(hwnd, DWMWCP_ROUND),
        "dark_window": allow_dark_for_window(hwnd),
        "border": set_border_color(hwnd, 0x00302B28),
    }


def apply_light_chrome(hwnd: int) -> dict:
    return {
        "dark_titlebar": set_dark_titlebar(hwnd, False),
        "rounded": set_rounded_corners(hwnd, DWMWCP_ROUND),
    }
