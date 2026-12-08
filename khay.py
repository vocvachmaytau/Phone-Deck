# -*- coding: utf-8 -*-
"""Biểu tượng ◆ ở khay hệ thống (góc phải thanh tác vụ)."""
import ctypes
import os
import struct
import zlib
from ctypes import wintypes as W

user32, shell32, kernel32 = ctypes.windll.user32, ctypes.windll.shell32, ctypes.windll.kernel32
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT), ("uCallbackMessage", W.UINT),
                ("hIcon", W.HICON), ("szTip", W.WCHAR * 128), ("dwState", W.DWORD), ("dwStateMask", W.DWORD),
                ("szInfo", W.WCHAR * 256), ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", W.HICON)]


user32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
user32.CreateWindowExW.restype = W.HWND
user32.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT]
user32.LoadImageW.restype = W.HANDLE
user32.CreatePopupMenu.restype = W.HMENU
user32.AppendMenuW.argtypes = [W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR]
user32.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.LPVOID]
user32.TrackPopupMenu.restype = ctypes.c_int
user32.SetTimer.argtypes = [W.HWND, ctypes.c_size_t, W.UINT, W.LPVOID]
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.DestroyMenu.argtypes = [W.HMENU]
user32.SetForegroundWindow.argtypes = [W.HWND]
user32.RegisterWindowMessageW.argtypes = [W.LPCWSTR]
shell32.Shell_NotifyIconW.argtypes = [W.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
kernel32.GetModuleHandleW.restype = W.HMODULE
user32.LoadIconW.argtypes = [W.HINSTANCE, W.LPVOID]
user32.LoadIconW.restype = W.HICON


def diamond_ico(path, n=32):
    """Tạo biểu tượng hình thoi trắng trên nền đen (giống Claude Meter) thành tệp .ico."""
    ink, bg = bytes([0xef, 0xee, 0xe8, 0xff]), bytes([0x0f, 0x0f, 0x0f, 0xff])
    c = (n - 1) / 2.0
    rows = b"".join(bytes([0]) + b"".join(ink if abs(x - c) + abs(y - c) <= n * 0.36 else bg for x in range(n)) for y in range(n))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(png), 22) + png)


def run_tray(ico_path, tip_fn, menu_fn, on_click):
    """menu_fn() -> [(id, chữ, đánh_dấu) | None]; trả về hàm xử lý chọn: menu_fn.pick(id).
    Chạy vòng lặp tin nhắn Windows, gọi trong một luồng riêng."""
    WM_APP_TRAY, WM_TIMER, WM_LBUTTONUP, WM_RBUTTONUP = 0x8000 + 21, 0x113, 0x202, 0x205
    NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
    try:
        diamond_ico(ico_path)
    except Exception:
        pass
    hicon = user32.LoadImageW(None, ico_path, 1, 0, 0, 0x10 | 0x40) or user32.LoadIconW(None, ctypes.c_void_p(32512))
    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.uID = 1
    nid.uFlags = 1 | 2 | 4  # NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_APP_TRAY
    nid.hIcon = hicon
    nid.szTip = "Bàn điều khiển"
    taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")

    def show_menu(hwnd):
        hm = user32.CreatePopupMenu()
        for item in menu_fn():
            if item is None:
                user32.AppendMenuW(hm, 0x800, 0, None)
            else:
                i, text, checked = item
                user32.AppendMenuW(hm, 0x8 if checked else 0, i, text)  # MF_CHECKED
        pt = W.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        cmd = user32.TrackPopupMenu(hm, 0x100 | 0x80, pt.x, pt.y, 0, hwnd, None)
        user32.PostMessageW(hwnd, 0, 0, 0)
        user32.DestroyMenu(hm)
        if cmd == 99:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            os._exit(0)
        if cmd:
            menu_fn.pick(cmd)

    def proc(hwnd, msg, wp, lp):
        if msg == WM_APP_TRAY:
            if lp == WM_RBUTTONUP:
                show_menu(hwnd)
            elif lp == WM_LBUTTONUP:
                on_click()
            return 0
        if msg == WM_TIMER:
            try:
                nid.szTip = tip_fn()[:127]
                shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
            except Exception:
                pass
            return 0
        if msg == taskbar_created:  # Explorer khởi động lại -> gắn lại biểu tượng
            shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    wndproc = WNDPROC(proc)
    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW()
    wc.lpfnWndProc = wndproc
    wc.hInstance = hinst
    wc.lpszClassName = "BanDieuKhienTray"
    user32.RegisterClassW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(0, "BanDieuKhienTray", "Bàn điều khiển", 0, 0, 0, 0, 0, None, None, hinst, None)
    nid.hWnd = hwnd
    try:
        nid.szTip = tip_fn()[:127]
    except Exception:
        pass
    shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
    user32.SetTimer(hwnd, 1, 10000, None)
    run_tray._keep = (wndproc, wc, nid)
    msg = W.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
