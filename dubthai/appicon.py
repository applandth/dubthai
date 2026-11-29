"""Give our windows the DubThai icon (title bar + taskbar) instead of Python's."""
import ctypes
import os

ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "DubThai.ico")
APP_ID = "Appland.DubThai"


def set_app_id():
    """Taskbar groups our windows as DubThai (not as python)."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def set_window_icon(hwnd):
    if not hwnd or not os.path.exists(ICON):
        return
    try:
        u = ctypes.windll.user32
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        for kind, size in ((0, 16), (1, 32)):  # ICON_SMALL, ICON_BIG
            h = u.LoadImageW(None, ICON, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u.SendMessageW(ctypes.c_void_p(hwnd), 0x0080, ctypes.c_void_p(kind), ctypes.c_void_p(h))  # WM_SETICON
    except Exception:
        pass
