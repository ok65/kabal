"""Keep native Tk dialogs near their owning window."""

import ctypes
import sys
from ctypes import wintypes


def centered_native(parent, callback, *args, **kwargs):
    """Open a native dialog with the main window as its owner."""
    parent.native_dialog_open = True
    try:
        return _show_native(parent, callback, *args, **kwargs)
    finally:
        parent.native_dialog_open = False


def _show_native(parent, callback, *args, **kwargs):
    if sys.platform != "win32":
        return callback(*args, parent=parent, **kwargs)

    parent.update_idletasks()
    try:
        center = _WindowsDialogCenter(parent.winfo_id())
    except (AttributeError, OSError):
        return callback(*args, parent=parent, **kwargs)

    try:
        return callback(*args, parent=parent, **kwargs)
    finally:
        center.close()


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("bounds", wintypes.RECT),
        ("work_area", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


class _WindowsDialogCenter:
    def __init__(self, widget_handle):
        self.user32 = ctypes.WinDLL("user32")
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        kernel32.GetCurrentThreadId.argtypes = []

        result_type = ctypes.c_ssize_t
        hook_type = ctypes.WINFUNCTYPE(result_type, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        bindings = {
            "GetAncestor": (wintypes.HWND, (wintypes.HWND, wintypes.UINT)),
            "GetClassNameW": (ctypes.c_int, (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)),
            "GetMonitorInfoW": (wintypes.BOOL, (wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo))),
            "GetWindowRect": (wintypes.BOOL, (wintypes.HWND, ctypes.POINTER(wintypes.RECT))),
            "MonitorFromWindow": (wintypes.HMONITOR, (wintypes.HWND, wintypes.DWORD)),
            "SetWindowPos": (wintypes.BOOL, (wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                            ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)),
            "SetWindowsHookExW": (wintypes.HHOOK, (ctypes.c_int, hook_type,
                                                 wintypes.HINSTANCE, wintypes.DWORD)),
            "CallNextHookEx": (result_type, (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)),
            "UnhookWindowsHookEx": (wintypes.BOOL, (wintypes.HHOOK,)),
        }
        for name, (return_type, arguments) in bindings.items():
            function = getattr(self.user32, name)
            function.restype = return_type
            function.argtypes = arguments

        ga_root = 2
        wh_cbt = 5
        self.owner = self.user32.GetAncestor(widget_handle, ga_root)
        self.positioned = set()
        self.callback = hook_type(self._on_activate)
        self.hook = (
            self.user32.SetWindowsHookExW(wh_cbt, self.callback, None, kernel32.GetCurrentThreadId())
            if self.owner else None
        )

    def close(self):
        if self.hook:
            self.user32.UnhookWindowsHookEx(self.hook)

    def _on_activate(self, code, window, data):
        hcbt_activate = 5
        result = self.user32.CallNextHookEx(None, code, window, data)
        if code == hcbt_activate and not result and window not in self.positioned:
            self._center_if_owned_dialog(window)
        return result

    def _center_if_owned_dialog(self, window):
        ga_rootowner = 3
        monitor_default_to_nearest = 2
        no_resize_reorder_or_activation = 0x0001 | 0x0004 | 0x0010 | 0x0200
        if window == self.owner or self.user32.GetAncestor(window, ga_rootowner) != self.owner:
            return

        window_class = ctypes.create_unicode_buffer(32)
        if not self.user32.GetClassNameW(window, window_class, len(window_class)) or window_class.value != "#32770":
            return

        owner_rect, dialog_rect = wintypes.RECT(), wintypes.RECT()
        if not (
            self.user32.GetWindowRect(self.owner, ctypes.byref(owner_rect))
            and self.user32.GetWindowRect(window, ctypes.byref(dialog_rect))
        ):
            return
        width, height = dialog_rect.right - dialog_rect.left, dialog_rect.bottom - dialog_rect.top
        if width <= 0 or height <= 0:
            return

        x = (owner_rect.left + owner_rect.right - width) // 2
        y = (owner_rect.top + owner_rect.bottom - height) // 2
        monitor = self.user32.MonitorFromWindow(self.owner, monitor_default_to_nearest)
        info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
        if monitor and self.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            work = info.work_area
            x = max(work.left, min(x, work.right - width))
            y = max(work.top, min(y, work.bottom - height))
        # Mark it before moving because native positioning can reenter the hook.
        self.positioned.add(window)
        self.user32.SetWindowPos(window, None, x, y, 0, 0, no_resize_reorder_or_activation)
