# -*- coding: utf-8 -*-
"""Độ sáng màn hình (DDC/CI qua dxva2) và Ánh sáng ban đêm của Windows."""
import ctypes
import ctypes.wintypes as W
import os
import subprocess
import threading
import time
import winreg

user32 = ctypes.WinDLL("user32")
dxva2 = ctypes.WinDLL("dxva2")


class _PM(ctypes.Structure):
    _fields_ = [("h", W.HANDLE), ("desc", ctypes.c_wchar * 128)]


_MONENUM = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)
dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [W.HMONITOR, ctypes.POINTER(W.DWORD)]
dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [W.HMONITOR, W.DWORD, ctypes.c_void_p]
dxva2.GetMonitorBrightness.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD), ctypes.POINTER(W.DWORD), ctypes.POINTER(W.DWORD)]
dxva2.SetMonitorBrightness.argtypes = [W.HANDLE, W.DWORD]
dxva2.DestroyPhysicalMonitors.argtypes = [W.DWORD, ctypes.c_void_p]
user32.EnumDisplayMonitors.argtypes = [W.HDC, ctypes.c_void_p, _MONENUM, W.LPARAM]

_lock = threading.Lock()
_cache = {"t": 0, "list": []}


def _with_monitors(fn):
    """Gọi fn(chỉ_số, handle) cho từng màn hình vật lý, theo thứ tự Windows liệt kê."""
    mons = []
    cb = _MONENUM(lambda h, dc, r, l: mons.append(h) or True)
    user32.EnumDisplayMonitors(None, None, cb, 0)
    idx = 0
    for hm in mons:
        n = W.DWORD()
        if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(W.HMONITOR(hm), ctypes.byref(n)) or not n.value:
            continue
        arr = (_PM * n.value)()
        if not dxva2.GetPhysicalMonitorsFromHMONITOR(W.HMONITOR(hm), n, arr):
            continue
        try:
            for pm in arr:
                fn(idx, pm.h)
                idx += 1
        finally:
            dxva2.DestroyPhysicalMonitors(n, arr)


# ---------------- màn hình liền của laptop: chỉnh qua Windows (WMI), giống phím Fn tăng / giảm độ sáng
LAPTOP_I = 100  # chỉ số riêng để không trùng màn hình rời
_lap = {"t": 0, "pct": None, "none_until": 0, "why": "", "via": ""}
_NOWIN = 0x08000000

# Cách 1: hỏi thẳng trình điều khiển màn hình laptop (\\.\LCD) - nhanh, không cần PowerShell.
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.restype = W.HANDLE
_k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
_k32.DeviceIoControl.argtypes = [W.HANDLE, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
IOCTL_QUERY_SUPPORTED = 0x00230498
IOCTL_QUERY_BRIGHT = 0x0023049C
IOCTL_SET_BRIGHT = 0x002304A0


class _DB(ctypes.Structure):
    _fields_ = [("policy", ctypes.c_ubyte), ("ac", ctypes.c_ubyte), ("dc", ctypes.c_ubyte)]


def _lcd(fn):
    h = _k32.CreateFileW("\\\\.\\LCD", 0xC0000000, 3, None, 3, 0, None)
    if not h or h == W.HANDLE(-1).value:
        return None
    try:
        return fn(h)
    finally:
        _k32.CloseHandle(h)


def _lcd_levels(h):
    buf = (ctypes.c_ubyte * 256)()
    n = W.DWORD()
    if _k32.DeviceIoControl(h, IOCTL_QUERY_SUPPORTED, None, 0, buf, 256, ctypes.byref(n), None) and n.value:
        return sorted(set(buf[:n.value]))
    return []


def _lcd_get():
    def f(h):
        if not _lcd_levels(h):
            return None
        d, n = _DB(), W.DWORD()
        if _k32.DeviceIoControl(h, IOCTL_QUERY_BRIGHT, None, 0, ctypes.byref(d), ctypes.sizeof(d), ctypes.byref(n), None):
            return int(d.ac if _on_ac() else d.dc)
        return None
    return _lcd(f)


def _lcd_set(pct):
    def f(h):
        lv = _lcd_levels(h)
        if not lv:
            return False
        v = min(lv, key=lambda x: abs(x - pct))  # mức gần nhất máy hỗ trợ
        d, n = _DB(3, v, v), W.DWORD()  # cả cắm sạc lẫn chạy pin
        return bool(_k32.DeviceIoControl(h, IOCTL_SET_BRIGHT, ctypes.byref(d), ctypes.sizeof(d), None, 0, ctypes.byref(n), None))
    return bool(_lcd(f))


class _SPS(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("bat", ctypes.c_ubyte), ("pct", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                ("life", W.DWORD), ("full", W.DWORD)]


def _on_ac():
    st = _SPS()
    return not _k32.GetSystemPowerStatus(ctypes.byref(st)) or st.ac != 0


def _ps(cmd, wait=True):
    import subprocess
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd]
    if not wait:
        subprocess.Popen(args, creationflags=_NOWIN, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ""
    r = subprocess.run(args, capture_output=True, timeout=20, creationflags=_NOWIN)
    return r.stdout.decode("utf-8", "ignore").strip()


def laptop_pct():
    """Độ sáng màn hình laptop (0-100), hoặc None nếu máy không có màn hình liền (máy bàn)."""
    now = time.time()
    if now < _lap["none_until"]:
        return None
    if now - _lap["t"] < 15 and _lap["pct"] is not None:
        return _lap["pct"]
    v, why = None, []
    try:
        v = _lcd_get()
        if v is not None:
            _lap["via"] = "lcd"
        else:
            why.append("trình điều khiển màn hình laptop không trả lời")
    except Exception as e:
        why.append("LCD lỗi %r" % e)
    if v is None:
        try:  # Cách 2: WMI của Windows (cách phím Fn và thanh độ sáng của Windows dùng)
            out = _ps("(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness -ErrorAction SilentlyContinue"
                      " | Select-Object -First 1).CurrentBrightness")
            last = out.splitlines()[-1].strip() if out else ""
            if last.isdigit():
                v = int(last)
                _lap["via"] = "wmi"
            else:
                why.append("WMI không có màn hình laptop")
        except Exception as e:
            why.append("WMI lỗi %r" % e)
    if v is None:
        _lap.update(none_until=now + 60, pct=None, why="; ".join(why))  # 1 phút sau hỏi lại
        return None
    _lap.update(t=now, pct=v, why="")
    return v


def laptop_info():
    """Cho trang máy tính: máy có màn hình laptop không, chỉnh bằng cách nào, vì sao không được."""
    return {"pct": laptop_pct(), "via": _lap.get("via", ""), "why": _lap.get("why", "")}


def set_laptop(pct):
    pct = max(0, min(100, int(round(pct))))
    ok = False
    if _lap.get("via") != "wmi":
        try:
            ok = _lcd_set(pct)
        except Exception:
            ok = False
    if not ok:
        _ps("Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods -ErrorAction SilentlyContinue"
            " | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=1;Brightness=%d} | Out-Null" % pct, wait=False)
    _lap.update(t=time.time(), pct=pct)


def monitors(max_age=4.0):
    """Màn hình rời (DDC/CI) + màn hình laptop (nếu có)."""
    lst = _ddc_monitors(max_age)
    lp = laptop_pct()
    if lp is not None:
        # màn hình liền của laptop không nói chuyện qua cáp: bỏ dòng "không hỗ trợ" của nó, thay bằng dòng Laptop
        lst = [m for m in lst if m["ok"]]
        lst.insert(0, {"i": LAPTOP_I, "name": "Laptop", "kind": "laptop", "ok": True, "raw": lp, "min": 0, "max": 100, "pct": lp})
    return lst


def _ddc_monitors(max_age=4.0):
    """[{i, name, pct, raw, max, ok}] - pct là phần trăm theo thang riêng của từng màn hình."""
    with _lock:
        if time.time() - _cache["t"] < max_age:
            return [dict(m) for m in _cache["list"]]
        out = []

        def read(i, h):
            mn, cur, mx = W.DWORD(), W.DWORD(), W.DWORD()
            ok = bool(dxva2.GetMonitorBrightness(h, ctypes.byref(mn), ctypes.byref(cur), ctypes.byref(mx)))
            rng = max(1, mx.value - mn.value)
            out.append({"i": i, "name": "Màn hình %d" % (i + 1), "ok": ok, "raw": cur.value, "min": mn.value, "max": mx.value,
                        "pct": round(100 * (cur.value - mn.value) / rng) if ok else None})
        try:
            _with_monitors(read)
        except Exception:
            pass
        _cache.update(t=time.time(), list=out)
        return [dict(m) for m in out]


def set_brightness(pct, which=None):
    """Đặt độ sáng theo phần trăm cho một màn hình (which=chỉ số) hoặc tất cả (which=None)."""
    pct = max(0, min(100, int(round(pct))))
    done = []
    if (which is None or which == LAPTOP_I) and laptop_pct() is not None:
        set_laptop(pct)
        done.append(LAPTOP_I)
        if which == LAPTOP_I:
            return done
    known = {m["i"]: m for m in _ddc_monitors(max_age=30)}

    def write(i, h):
        if which is not None and i != which:
            return
        m = known.get(i) or {"min": 0, "max": 100}
        raw = m["min"] + round((m["max"] - m["min"]) * pct / 100)
        if dxva2.SetMonitorBrightness(h, raw):
            done.append(i)
    with _lock:
        _with_monitors(write)
        for m in _cache["list"]:
            if m["i"] in done:
                m["pct"] = pct
                m["raw"] = m["min"] + round((m["max"] - m["min"]) * pct / 100)
    return done


# --------------------------------------------------------------------------- Ánh sáng ban đêm
_NL_KEY = (r"Software\Microsoft\Windows\CurrentVersion\CloudStore\Store\DefaultAccount\Current"
           r"\default$windows.data.bluelightreduction.bluelightreductionstate"
           r"\windows.data.bluelightreduction.bluelightreductionstate")


def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _read_nl():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NL_KEY) as k:
        return bytes(winreg.QueryValueEx(k, "Data")[0])


def night_light():
    """True/False, hoặc None nếu máy không có / không đọc được."""
    try:
        d = _read_nl()
        if len(d) > 18 and d[:2] == b"CB" and d[18] in (0x13, 0x15):
            return d[18] == 0x15
    except OSError:
        pass
    return None


def set_night_light(on):
    """Bật/tắt Ánh sáng ban đêm. Trả về True nếu ghi được."""
    d = bytearray(_read_nl())
    if len(d) < 26 or d[:2] != b"CB" or d[18] not in (0x13, 0x15):
        raise ValueError("Không nhận ra định dạng cài đặt Ánh sáng ban đêm của Windows")
    cur = d[18] == 0x15
    if cur == bool(on):
        return True
    ts = _varint(int(time.time()))
    if len(ts) == 5 and d[9] == 0x06 and d[10:15] and all(b & 0x80 for b in d[10:14]):
        d[10:15] = ts  # cập nhật dấu thời gian để Windows nhận thay đổi
    if on:
        d[18] = 0x15
        d[23:23] = b"\x10\x00"
    else:
        d[18] = 0x13
        if d[23:25] == b"\x10\x00":
            del d[23:25]
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NL_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "Data", 0, winreg.REG_BINARY, bytes(d))
    return night_light() == bool(on)


def open_night_light_settings():
    try:
        os.startfile("ms-settings:nightlight")
    except OSError:
        subprocess.Popen(["explorer.exe", "ms-settings:nightlight"])
