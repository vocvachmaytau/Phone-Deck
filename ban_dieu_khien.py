# -*- coding: utf-8 -*-
"""Bàn điều khiển - biến điện thoại thành màn hình phụ cho máy tính Windows.

Chạy:  python ban_dieu_khien.py   (hoặc bấm CHAY_BAN_DIEU_KHIEN.bat / CAI_DAT.bat)
Trang kết nối trên máy tính:  http://localhost:8787/ket-noi  (quét mã QR hoặc nhập PIN)
Điện thoại (cùng Wi-Fi) mở:  http://<IP-máy-tính>:8787

Gộp luôn Claude Meter (số liệu hạn mức Claude). Tham số:
  --khoi-dong          chạy lúc bật Windows
  --khong-mo           không tự mở trang kết nối
  --khong-claude-code  không đọc đăng nhập Claude Code trên máy
Chỉ dùng thư viện có sẵn của Python (ctypes, http.server...), không cần cài thêm.
"""
import ctypes
import ctypes.wintypes as W
import datetime as dt
import hashlib
import json
import os
import random
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import winreg
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(APP_DIR, "cau_hinh.json")
CACHE_DIR = os.path.join(APP_DIR, "bo_nho_tam")
ICON_DIR = os.path.join(CACHE_DIR, "icon")
CATALOG_PATH = os.path.join(CACHE_DIR, "ung_dung.json")
PAGE_PATH = os.path.join(APP_DIR, "trang.html")
LOG_PATH = os.path.join(APP_DIR, "ban_dieu_khien.log")
NO_WINDOW = 0x08000000
sys.path.insert(0, APP_DIR)
import man_hinh  # noqa: E402
import chinh_am  # noqa: E402

DEFAULT_CITIES = [["Đức", "Europe/Berlin"], ["Pháp", "Europe/Paris"], ["Tokyo", "Asia/Tokyo"],
                  ["New York", "America/New_York"], ["LA", "America/Los_Angeles"]]
DEFAULT_APPS = ["Google Chrome", "Visual Studio Code", "Zalo", "Spotify", "File Explorer", "Claude",
                "Word", "Excel", "Discord", "OBS Studio", "Telegram", "Notion", "Microsoft Edge",
                "Steam", "VLC media player", "PowerPoint"]


# --------------------------------------------------------------------------- nhật ký
_log_lock = threading.Lock()


def log(msg):
    try:
        with _log_lock:
            if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 300_000:
                os.replace(LOG_PATH, LOG_PATH + ".cu")
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write("%s  %s\n" % (dt.datetime.now().strftime("%d/%m %H:%M:%S"), msg))
    except Exception:
        pass


# --------------------------------------------------------------------------- cấu hình
_cfg_lock = threading.Lock()


def load_cfg():
    cfg = {}
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:
            log("Không đọc được cấu hình: %r" % e)
    if cfg.get("port") in (None, 8790):
        cfg["port"] = 8787  # gộp với Claude Meter: dùng chung cổng 8787
    cfg.setdefault("pin", "%06d" % random.SystemRandom().randrange(1000000))
    cfg.setdefault("city", "Hà Nội")
    cfg.setdefault("city_auto", True)   # tự định vị thành phố theo mạng cho tới khi người dùng tự gõ thành phố
    cfg.setdefault("scene", "hills")    # cảnh nền dưới bầu trời: city / suburb / hills
    cfg.setdefault("cities", DEFAULT_CITIES)
    cfg.setdefault("tiles", None)
    cfg.setdefault("devices", [])
    cfg.setdefault("open_on_start", True)
    if "session_key" not in cfg:
        # lấy sessionKey từ Claude Meter cũ (nếu có, cùng thư mục cha) để khỏi phải dán lại
        old = os.path.join(os.path.dirname(APP_DIR), "claude_meter_config.json")
        try:
            with open(old, "r", encoding="utf-8") as f:
                cfg["session_key"] = json.load(f).get("session_key", "")
        except Exception:
            cfg["session_key"] = ""
    return cfg


def save_cfg(cfg):
    with _cfg_lock:
        tmp = CFG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        os.replace(tmp, CFG_PATH)


# --------------------------------------------------------------------------- Win32
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
dwmapi = ctypes.WinDLL("dwmapi")
iphlpapi = ctypes.WinDLL("iphlpapi")
ole32 = ctypes.OleDLL("ole32")

WNDENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, W.LPARAM]
user32.EnumChildWindows.argtypes = [W.HWND, WNDENUMPROC, W.LPARAM]
user32.IsWindow.argtypes = [W.HWND]
user32.IsWindowVisible.argtypes = [W.HWND]
user32.IsIconic.argtypes = [W.HWND]
user32.GetWindow.argtypes = [W.HWND, W.UINT]
user32.GetWindow.restype = W.HWND
user32.GetWindowLongW.argtypes = [W.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetWindowTextLengthW.argtypes = [W.HWND]
user32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
user32.GetWindowThreadProcessId.restype = W.DWORD
user32.GetForegroundWindow.restype = W.HWND
user32.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [W.HWND]
user32.BringWindowToTop.argtypes = [W.HWND]
user32.keybd_event.argtypes = [W.BYTE, W.BYTE, W.DWORD, ctypes.c_size_t]
user32.PrivateExtractIconsW.argtypes = [W.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        ctypes.POINTER(W.HICON), ctypes.POINTER(W.UINT), W.UINT, W.UINT]
user32.PrivateExtractIconsW.restype = W.UINT
user32.DestroyIcon.argtypes = [W.HICON]
user32.GetDC.argtypes = [W.HWND]
user32.GetDC.restype = W.HDC
user32.ReleaseDC.argtypes = [W.HWND, W.HDC]
dwmapi.DwmGetWindowAttribute.argtypes = [W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD]
kernel32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
kernel32.OpenProcess.restype = W.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]
kernel32.CloseHandle.argtypes = [W.HANDLE]
kernel32.GetTickCount64.restype = ctypes.c_ulonglong
gdi32.GetDIBits.argtypes = [W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]
gdi32.DeleteObject.argtypes = [W.HGDIOBJ]
iphlpapi.GetIfTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(W.ULONG), W.BOOL]

SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                "Windows.UI.Core.CoreWindow", "TopLevelWindowForOverflowXamlIsland", "XamlExplorerHostIslandWindow"}


def _text(h):
    n = user32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(h, b, n + 1)
    return b.value


def _cls(h):
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, b, 256)
    return b.value


def _pid(h):
    p = W.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(p))
    return p.value


def proc_path(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        b = ctypes.create_unicode_buffer(1024)
        n = W.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)):
            return b.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def _uwp_child_path(h, host_pid):
    found = []

    def cb(c, _):
        p = _pid(c)
        if p != host_pid:
            found.append(p)
            return False
        return True
    user32.EnumChildWindows(h, WNDENUMPROC(cb), 0)
    return proc_path(found[0]) if found else ""


def list_windows():
    """Cửa sổ thật trên thanh taskbar, theo thứ tự trên-xuống (cửa sổ dùng gần nhất trước)."""
    out = []
    fg = user32.GetForegroundWindow()

    def cb(h, _):
        try:
            if not user32.IsWindowVisible(h) or user32.GetWindow(h, 4):  # GW_OWNER
                return True
            if user32.GetWindowLongW(h, -20) & 0x80:  # WS_EX_TOOLWINDOW
                return True
            if user32.GetWindowTextLengthW(h) == 0:
                return True
            cloaked = W.DWORD(0)
            dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
            if cloaked.value:
                return True
            if _cls(h) in SKIP_CLASSES:
                return True
            pid = _pid(h)
            path = proc_path(pid)
            if path.lower().endswith("\\applicationframehost.exe"):
                path = _uwp_child_path(h, pid) or path
            out.append({"hwnd": int(h), "title": _text(h), "exe": path, "fg": h == fg, "min": bool(user32.IsIconic(h))})
        except Exception:
            pass
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def focus_window(h):
    if not user32.IsWindow(h):
        return False
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)  # SW_RESTORE
    # Giữ phím Alt khi gọi SetForegroundWindow để Windows cho phép đổi cửa sổ.
    user32.keybd_event(0x12, 0, 0, 0)
    ok = user32.SetForegroundWindow(h)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.BringWindowToTop(h)
    return bool(ok)


user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]


def minimize_window(h):
    user32.ShowWindow(h, 6)  # SW_MINIMIZE


# --------------------------------------------------------------------------- icon -> PNG
class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", W.BOOL), ("xHotspot", W.DWORD), ("yHotspot", W.DWORD),
                ("hbmMask", W.HBITMAP), ("hbmColor", W.HBITMAP)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD), ("pad", W.DWORD * 4)]


user32.GetIconInfo.argtypes = [W.HICON, ctypes.POINTER(ICONINFO)]


def png_bytes(w, h, rgba):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _bits(hdc, hbm, size):
    bmi = BITMAPINFOHEADER()
    bmi.biSize = 40
    bmi.biWidth = size
    bmi.biHeight = -size
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    buf = (ctypes.c_ubyte * (size * size * 4))()
    if not gdi32.GetDIBits(hdc, hbm, 0, size, buf, ctypes.byref(bmi), 0):
        return None
    return bytearray(buf)


def extract_icon_png(path, index=0, size=96):
    hicon = W.HICON()
    iid = W.UINT()
    n = user32.PrivateExtractIconsW(path, index, size, size, ctypes.byref(hicon), ctypes.byref(iid), 1, 0)
    if n in (0, 0xFFFFFFFF) or not hicon:
        return None
    return _hicon_png(hicon, size)


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [("hIcon", W.HICON), ("iIcon", ctypes.c_int), ("dwAttributes", W.DWORD),
                ("szDisplayName", W.WCHAR * 260), ("szTypeName", W.WCHAR * 80)]


def shell_icon_png(path):
    """Biểu tượng Windows tự hiện cho tệp bất kỳ (lối tắt, .msc, tài liệu...): dùng khi tệp không chứa biểu tượng."""
    try:
        ctypes.windll.ole32.CoInitialize(None)
        shell32 = ctypes.windll.shell32
        info = SHFILEINFOW()
        shell32.SHGetFileInfoW.argtypes = [W.LPCWSTR, W.DWORD, ctypes.c_void_p, W.UINT, W.UINT]
        if not shell32.SHGetFileInfoW(path, 0, ctypes.byref(info), ctypes.sizeof(info), 0x4000):  # SHGFI_SYSICONINDEX
            return None
        himl = ctypes.c_void_p()
        iid = mkguid("{46EB5926-582E-4017-9FDF-E8998DAA0950}")  # IImageList
        if shell32.SHGetImageList(2, ctypes.byref(iid), ctypes.byref(himl)) != 0 or not himl:  # 48 x 48
            return None
        comctl = ctypes.windll.comctl32
        comctl.ImageList_GetIcon.restype = W.HICON
        comctl.ImageList_GetIcon.argtypes = [ctypes.c_void_p, ctypes.c_int, W.UINT]
        hicon = comctl.ImageList_GetIcon(himl, info.iIcon, 0)
        return _hicon_png(hicon, 48) if hicon else None
    except Exception:
        return None


def _hicon_png(hicon, size):
    info = ICONINFO()
    hdc = user32.GetDC(None)
    try:
        if not user32.GetIconInfo(hicon, ctypes.byref(info)) or not info.hbmColor:
            return None
        px = _bits(hdc, info.hbmColor, size)
        if px is None:
            return None
        if not any(px[3::4]):  # biểu tượng cũ không có kênh alpha -> dùng mặt nạ
            mask = _bits(hdc, info.hbmMask, size) if info.hbmMask else None
            for i in range(0, len(px), 4):
                px[i + 3] = 0 if (mask and mask[i]) else 255
        px[0::4], px[2::4] = px[2::4], px[0::4]  # BGRA -> RGBA
        return png_bytes(size, size, px)
    finally:
        if info.hbmColor:
            gdi32.DeleteObject(info.hbmColor)
        if info.hbmMask:
            gdi32.DeleteObject(info.hbmMask)
        user32.ReleaseDC(None, hdc)
        user32.DestroyIcon(hicon)


WEB_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def _http_get(url, limit=3_000_000, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": WEB_UA, "Accept-Language": "vi,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit), r.headers.get("Content-Type", ""), r.geturl()


def image_type(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"\x00\x00\x01\x00":
        return "image/x-icon"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"GIF8":
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    head = data[:300].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in data[:1000].lower()):
        return "image/svg+xml"
    return ""


def fetch_site_icon(url):
    """Lấy biểu tượng do chính trang web khai báo (apple-touch-icon / icon), không được thì /favicon.ico."""
    cands = []
    try:
        html, ctype, final = _http_get(url, limit=600_000)
        text = html.decode("utf-8", "ignore")
        for tag in re.findall(r"<link\b[^>]*>", text, re.I):
            rel = (re.search(r'rel\s*=\s*["\']?([^"\'>]+)', tag, re.I) or [None, ""])[1].lower()
            href = (re.search(r'href\s*=\s*["\']?([^"\'\s>]+)', tag, re.I) or [None, ""])[1]
            if not href or "icon" not in rel or "mask" in rel:
                continue
            sz = re.search(r'sizes\s*=\s*["\']?(\d+)', tag, re.I)
            size = int(sz.group(1)) if sz else (180 if "apple" in rel else 32)
            score = -abs(size - 128) + (40 if "apple" in rel else 0) - (60 if href.lower().endswith(".svg") else 0)
            cands.append((score, urllib.parse.urljoin(final, href.replace("&amp;", "&"))))
        base = final
    except Exception:
        base = url
    cands.sort(reverse=True)
    p = urllib.parse.urlparse(base)
    urls = [u for _, u in cands] + ["%s://%s/favicon.ico" % (p.scheme or "https", p.netloc)]
    for u in urls[:6]:
        try:
            data, _, _ = _http_get(u, limit=2_000_000)
            if image_type(data):
                return data
        except Exception:
            continue
    return None


# Trang web hay dùng: (tên, địa chỉ, [nguồn biểu tượng cố định nếu trang không tự khai báo được])
WEB_APPS = [
    ("Facebook", "https://www.facebook.com", []),
    ("Messenger", "https://www.messenger.com", ["https://static.xx.fbcdn.net/rsrc.php/ym/r/YQbyhl59TWY.ico"]),
    ("Zalo", "https://chat.zalo.me", []),
    ("YouTube", "https://www.youtube.com", []),
    ("Gmail", "https://mail.google.com", ["https://ssl.gstatic.com/ui/v1/icons/mail/rfr/gmail.ico"]),
    ("Pinterest", "https://www.pinterest.com", []),
    ("Spotify", "https://open.spotify.com", ["https://www.scdn.co/i/_global/touch-icon-144.png"]),
    ("TikTok", "https://www.tiktok.com", []),
    ("Instagram", "https://www.instagram.com", []),
    ("Threads", "https://www.threads.net", []),
    ("X", "https://x.com", []),
    ("Google", "https://www.google.com", ["https://www.google.com/images/branding/googleg/1x/googleg_standard_color_128dp.png"]),
    ("Google Drive", "https://drive.google.com", ["https://ssl.gstatic.com/images/branding/product/2x/drive_2020q4_48dp.png"]),
    ("Google Docs", "https://docs.google.com/document", ["https://ssl.gstatic.com/docs/documents/images/kix-favicon-2023q4.ico"]),
    ("Google Sheets", "https://docs.google.com/spreadsheets", ["https://ssl.gstatic.com/docs/spreadsheets/spreadsheets_2023q4.ico"]),
    ("Google Maps", "https://www.google.com/maps", ["https://www.google.com/images/branding/product/ico/maps15_bnuw3a_32dp.ico"]),
    ("Google Calendar", "https://calendar.google.com", ["https://ssl.gstatic.com/calendar/images/dynamiclogo_2020q4/calendar_31_2x.png"]),
    ("Google Meet", "https://meet.google.com", ["https://fonts.gstatic.com/s/i/productlogos/meet_2020q4/v1/web-96dp/logo_meet_2020q4_color_2x_web_96dp.png"]),
    ("Google Dịch", "https://translate.google.com", ["https://ssl.gstatic.com/translate/favicon.ico"]),
    ("Gemini", "https://gemini.google.com", []),
    ("Outlook", "https://outlook.live.com", ["https://res.cdn.office.net/assets/mail/pwa/v1/pngs/apple-touch-icon.png"]),
    ("ChatGPT", "https://chatgpt.com", []),
    ("Claude", "https://claude.ai", []),
    ("Netflix", "https://www.netflix.com", []),
    ("Shopee", "https://shopee.vn", []),
    ("Lazada", "https://www.lazada.vn", []),
    ("Tiki", "https://tiki.vn", []),
    ("Zing MP3", "https://zingmp3.vn", ["https://zjs.zmdcdn.me/zmp3-desktop/releases/v1.0.13/static/media/icon_zing_mp3_60.f6b51045.svg"]),
    ("SoundCloud", "https://soundcloud.com", []),
    ("VnExpress", "https://vnexpress.net", []),
    ("Telegram", "https://web.telegram.org", []),
    ("Discord", "https://discord.com/app", []),
    ("Reddit", "https://www.reddit.com", []),
    ("LinkedIn", "https://www.linkedin.com", ["https://static.licdn.com/scds/common/u/images/logos/favicons/v1/favicon.ico"]),
    ("GitHub", "https://github.com", ["https://github.githubassets.com/apple-touch-icon-180x180.png"]),
    ("Notion", "https://www.notion.so", []),
    ("Canva", "https://www.canva.com", []),
    ("Figma", "https://www.figma.com", []),
    ("Trello", "https://trello.com", []),
    ("Dropbox", "https://www.dropbox.com", []),
    ("Twitch", "https://www.twitch.tv", []),
]


def _host_path(url):
    u = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    return re.sub(r"^www\.", "", (u.hostname or "").lower()), (u.path or "").rstrip("/").lower()


def web_entry(url):
    """Trang web hay dùng khớp với địa chỉ (khớp đường dẫn dài nhất, ví dụ docs.google.com/spreadsheets)."""
    host, path = _host_path(url)
    best = None
    for e in WEB_APPS:
        eh, ep = _host_path(e[1])
        if eh == host and (path + "/").startswith(ep + "/") and (best is None or len(ep) > len(_host_path(best[1])[1])):
            best = e
    return best


def web_icon_spec(url):
    e = web_entry(url)
    if e:
        return ("url", e[1])
    host, _ = _host_path(url)
    return ("url", "https://" + host) if host else ("url", url)


def prefetch_web_icons():
    """Tải sẵn biểu tượng các trang web hay dùng để gõ link là có ngay."""
    for e in WEB_APPS:
        try:
            icon_file(register_icon(("url", e[1])))
        except Exception as ex:
            log("Lỗi tải sẵn biểu tượng %s: %r" % (e[0], ex))


ICON_SPECS = {}  # khoá -> ("exe", đường dẫn, chỉ số), ("png", đường dẫn) hoặc ("url", địa chỉ web)
_icon_locks = {}
_icon_locks_guard = threading.Lock()


def icon_key(spec):
    return hashlib.sha1(repr(spec).lower().encode("utf-8")).hexdigest()[:14]


def register_icon(spec):
    if not spec or not spec[1]:
        return ""
    k = icon_key(spec)
    ICON_SPECS[k] = spec
    return k


TO_PNG_PS = r"""
Add-Type -AssemblyName PresentationCore
$b=[IO.File]::ReadAllBytes('%s'); $ms=New-Object IO.MemoryStream(,$b)
$d=[Windows.Media.Imaging.BitmapDecoder]::Create($ms,[Windows.Media.Imaging.BitmapCreateOptions]::PreservePixelFormat,[Windows.Media.Imaging.BitmapCacheOption]::OnLoad)
$e=New-Object Windows.Media.Imaging.PngBitmapEncoder; $e.Frames.Add($d.Frames[0]); $o=[IO.File]::Create('%s'); $e.Save($o); $o.Close()
"""


def to_png(data):
    """Đổi ảnh WebP / AVIF sang PNG bằng bộ giải mã ảnh có sẵn của Windows (Safari cũ trên iPad không hiện được WebP)."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        src = os.path.join(CACHE_DIR, "doi_anh_%d.bin" % threading.get_ident())
        dst = src + ".png"
        with open(src, "wb") as f:
            f.write(data)
        enc = __import__("base64").b64encode((TO_PNG_PS % (src, dst)).encode("utf-16-le")).decode()
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, timeout=60, creationflags=NO_WINDOW)
        out = open(dst, "rb").read() if os.path.exists(dst) else None
        for x in (src, dst):
            try:
                os.remove(x)
            except OSError:
                pass
        return out if out and image_type(out) == "image/png" else None
    except Exception as e:
        log("Không đổi được ảnh sang PNG: %r" % e)
        return None


def icon_file(key):
    if not re.fullmatch(r"[0-9a-f]{14}", key or ""):
        return None
    p = os.path.join(ICON_DIR, key + ".png")
    if os.path.exists(p):
        if os.path.getsize(p) < 3_000_000:
            with open(p, "rb") as f:
                head = f.read(16)
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":  # ảnh WebP lưu từ trước: đổi sang PNG một lần
                png = to_png(open(p, "rb").read())
                if png:
                    with open(p, "wb") as f:
                        f.write(png)
        return p
    spec = ICON_SPECS.get(key)
    if not spec:
        return None
    with _icon_locks_guard:
        lock = _icon_locks.setdefault(key, threading.Lock())
    with lock:
        if os.path.exists(p):
            return p
        data = None
        try:
            if spec[0] == "png" and os.path.exists(spec[1]):
                with open(spec[1], "rb") as f:
                    data = f.read()
            elif spec[0] == "game":
                data = extract_icon_png(spec[1], 0) if os.path.exists(spec[1]) else None
                if data is None and spec[2] and os.path.exists(spec[2]):
                    with open(spec[2], "rb") as f:
                        data = f.read()
            elif spec[0] == "exe" and os.path.exists(spec[1]):
                data = extract_icon_png(spec[1], spec[2])
                if data is None and spec[2] != 0:
                    data = extract_icon_png(spec[1], 0)
                if data is None:
                    data = shell_icon_png(spec[1])
            elif spec[0] == "url":
                fail = os.path.join(ICON_DIR, key + ".loi")
                if os.path.exists(fail) and time.time() - os.path.getmtime(fail) < 3600:
                    return None  # vừa thử không được, 1 giờ sau mới thử lại
                e = web_entry(spec[1])
                for u in (e[2] if e else []):
                    try:
                        d, _, _ = _http_get(u)
                        if image_type(d):
                            data = d
                            break
                    except Exception:
                        continue
                if not data:
                    data = fetch_site_icon(spec[1])
                if not data:
                    os.makedirs(ICON_DIR, exist_ok=True)
                    open(fail, "w").close()
                    log("Không lấy được biểu tượng trang %s" % spec[1])
        except Exception as e:
            log("Lỗi lấy icon %s: %r" % (spec, e))
        if not data:
            return None
        if image_type(data) in ("image/webp", "image/avif"):
            data = to_png(data) or data
        os.makedirs(ICON_DIR, exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return p


# --------------------------------------------------------------------------- danh sách ứng dụng
CATALOG_PS = r"""
$ErrorActionPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$sh=New-Object -ComObject WScript.Shell
$lnk=@{}
$desk=@{}
$dirs=@("$env:ProgramData\Microsoft\Windows\Start Menu\Programs","$env:APPDATA\Microsoft\Windows\Start Menu\Programs",[Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('CommonDesktopDirectory'))
foreach($d in $dirs){
 if(-not $d){ continue }
 $isDesk=($d -notlike '*Start Menu*')
 $items=if($isDesk){ Get-ChildItem -LiteralPath $d -File | Where-Object { $_.Extension -in '.lnk','.url' } } else { Get-ChildItem -LiteralPath $d -Recurse -File | Where-Object { $_.Extension -in '.lnk','.url' } }
 foreach($it in $items){
  if($lnk.ContainsKey($it.BaseName)){ continue }
  $e=@{lnk=$it.FullName;target='';icon='';args='';url=''}
  if($it.Extension -eq '.lnk'){ $s=$sh.CreateShortcut($it.FullName); $e.target=$s.TargetPath; $e.icon=$s.IconLocation; $e.args=$s.Arguments }
  else { $ii='0'; foreach($ln in (Get-Content -LiteralPath $it.FullName)){ if($ln -like 'URL=*'){$e.url=$ln.Substring(4)} elseif($ln -like 'IconFile=*'){$e.icon=$ln.Substring(9)} elseif($ln -like 'IconIndex=*'){$ii=$ln.Substring(10)} }; if($e.icon){$e.icon=$e.icon+','+$ii} }
  $lnk[$it.BaseName]=$e
  if($isDesk){ $desk[$it.BaseName]=$e }
 }
}
$pk=@{}
Get-AppxPackage | ForEach-Object { $pk[$_.PackageFamilyName]=$_.InstallLocation }
$out=New-Object System.Collections.ArrayList
foreach($a in Get-StartApps){
 $o=[ordered]@{name=$a.Name;appid=$a.AppID;lnk='';target='';icon='';pkg='';args='';url=''}
 if($lnk.ContainsKey($a.Name)){ $l=$lnk[$a.Name]; $o.lnk=$l.lnk; $o.target=$l.target; $o.icon=$l.icon; $o.args=$l.args; $o.url=$l.url; $desk.Remove($a.Name) }
 if($a.AppID -like '*!*'){ $f=$a.AppID.Split('!')[0]; if($pk.ContainsKey($f)){ $o.pkg=$pk[$f] } }
 [void]$out.Add([pscustomobject]$o)
}
foreach($k in @($desk.Keys)){ $l=$desk[$k]; $id=$l.url; if(-not $id){$id=$l.lnk}
 [void]$out.Add([pscustomobject][ordered]@{name=$k;appid=$id;lnk=$l.lnk;target=$l.target;icon=$l.icon;pkg='';args=$l.args;url=$l.url}) }
ConvertTo-Json -InputObject $out -Compress
"""

KNOWN_FOLDERS = {
    "{6D809377-6AF0-444B-8957-A3773F02200E}": os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles", ""),
    "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}": os.environ.get("ProgramFiles(x86)", ""),
    "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}": os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
    "{F38BF404-1D43-42F2-9305-67DE0B28FC23}": os.environ.get("SystemRoot", r"C:\Windows"),
    "{D65231B0-B2F1-4857-A4CE-A8E7C6EA7D27}": os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "SysWOW64"),
}
SKIP_NAME = re.compile(r"uninstall|gỡ cài|gỡ bỏ|readme|release notes|documentation|website|help$", re.I)

STEAM = {}
_catalog = {"apps": [], "by_exe": {}, "by_id": {}, "ready": False, "busy": False}


def _resolve_known(p):
    for k, v in KNOWN_FOLDERS.items():
        if p.upper().startswith(k):
            return v + p[len(k):]
    return p


def _uwp_logo(pkg_dir):
    try:
        with open(os.path.join(pkg_dir, "AppxManifest.xml"), "r", encoding="utf-8", errors="ignore") as f:
            man = f.read()
        m = re.search(r'Square44x44Logo="([^"]+)"', man) or re.search(r'Square150x150Logo="([^"]+)"', man) \
            or re.search(r"<Logo>([^<]+)</Logo>", man)
        if not m:
            return ""
        rel = m.group(1).replace("/", "\\")
        folder = os.path.join(pkg_dir, os.path.dirname(rel))
        stem, ext = os.path.splitext(os.path.basename(rel))
        files = [f for f in os.listdir(folder) if f.lower().startswith(stem.lower()) and f.lower().endswith(ext.lower())]
        if not files:
            return ""

        def score(f):
            fl = f.lower()
            s = 0
            if "contrast" in fl:
                s -= 100
            m2 = re.search(r"targetsize-(\d+)", fl)
            if m2:
                s += 50 - abs(int(m2.group(1)) - 96) / 4 + (10 if "unplated" in fl else 0)
            m3 = re.search(r"scale-(\d+)", fl)
            if m3:
                s += 20 + int(m3.group(1)) / 20
            return s
        return os.path.join(folder, max(files, key=score))
    except Exception:
        return ""


def _vdf_values(text, key):
    return re.findall(r'"%s"\s+"([^"]*)"' % key, text, re.I)


def steam_dir():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            p = winreg.QueryValueEx(k, "SteamPath")[0]
        p = os.path.normpath(p)
        return p if os.path.isdir(p) else ""
    except OSError:
        return ""


def _steam_icon(root, gid):
    """Ảnh biểu tượng vuông Steam đã tải sẵn cho game, nếu có."""
    lc = os.path.join(root, "appcache", "librarycache")
    p = os.path.join(lc, gid + "_icon.jpg")
    if os.path.exists(p):
        return p
    d = os.path.join(lc, gid)
    try:
        cands = [os.path.join(d, f) for f in os.listdir(d) if re.fullmatch(r"[0-9a-f]{40}\.jpg", f)]
        if cands:
            jpg = min(cands, key=os.path.getsize)  # ảnh băm 40 ký tự nhỏ nhất là biểu tượng
            ico = os.path.join(root, "steam", "games", os.path.basename(jpg)[:-4] + ".ico")
            return ico if os.path.exists(ico) else jpg
    except OSError:
        pass
    return ""


def steam_games():
    """Game Steam đã cài: số hiệu -> {name, dir, icon}. Đọc thẳng các tệp thư viện của Steam trên máy."""
    root = steam_dir()
    if not root:
        return {}
    libs = [root]
    try:
        with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="ignore") as f:
            libs += [os.path.normpath(x.replace("\\\\", "\\")) for x in _vdf_values(f.read(), "path")]
    except OSError:
        pass
    out = {}
    for lib in dict.fromkeys(l.lower() for l in libs):
        sa = os.path.join(lib, "steamapps")
        try:
            names = os.listdir(sa)
        except OSError:
            continue
        for fn in names:
            m = re.fullmatch(r"appmanifest_(\d+)\.acf", fn)
            if not m:
                continue
            try:
                with open(os.path.join(sa, fn), encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
            except OSError:
                continue
            name = (_vdf_values(txt, "name") or [""])[0]
            inst = (_vdf_values(txt, "installdir") or [""])[0]
            gid = m.group(1)
            d = os.path.join(sa, "common", inst) if inst else ""
            if not name or not d or not os.path.isdir(d) or re.search(r"redistributable|proton|steamworks|steam linux", name, re.I):
                continue
            out[gid] = {"name": name, "dir": d, "icon": _steam_icon(root, gid)}
    return out


def epic_games():
    out = []
    d = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Epic\EpicGamesLauncher\Data\Manifests")
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for fn in names:
        if not fn.lower().endswith(".item"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8", errors="ignore") as f:
                m = json.load(f)
            loc, exe = m.get("InstallLocation") or "", m.get("LaunchExecutable") or ""
            if not loc or not os.path.isdir(loc) or "UE_" in (m.get("AppName") or ""):
                continue
            out.append({"name": m.get("DisplayName") or m.get("AppName"), "dir": loc,
                        "exe": os.path.join(loc, exe) if exe else "",
                        "launch": "com.epicgames.launcher://apps/%s?action=launch&silent=true" % m.get("AppName")})
        except Exception:
            continue
    return out


def biggest_exe(d, name=""):
    """Tệp chạy chính trong thư mục game: ưu tiên tệp có tên giống tên game (cs2.exe cho Counter-Strike 2),
    không có thì lấy tệp .exe lớn nhất. Bỏ qua bộ cài, báo lỗi, công cụ."""
    words = re.findall(r"[a-z0-9]+", (name or "").lower())
    want = {"".join(words), "".join(w[0] for w in words), re.sub(r"[^a-z0-9]", "", os.path.basename(d.rstrip("\\/")).lower())}
    want = {w for w in want if len(w) >= 2}
    best, size = "", (-1, 0)
    try:
        for root, dirs, files in os.walk(d):
            if root[len(d):].count(os.sep) >= 3:
                dirs[:] = []
            for f in files:
                fl = f.lower()
                if fl.endswith(".exe") and not re.search(r"crash|setup|install|redist|unins|vc_|dxsetup|report|helper|launcher|console|editor|server|benchmark|tool", fl):
                    p = os.path.join(root, f)
                    stem = re.sub(r"[^a-z0-9]", "", fl[:-4])
                    like = int(any(stem == w or (len(stem) >= 4 and (w.startswith(stem) or stem.startswith(w))) for w in want))
                    sz = (like, os.path.getsize(p))
                    if sz > size:
                        best, size = p, sz
    except OSError:
        pass
    return best


LAUNCHER_EXES = {"firefox.exe", "steam.exe", "epicgameslauncher.exe", "battle.net.exe", "battle.net launcher.exe",
                 "riotclientservices.exe", "origin.exe", "eadesktop.exe", "ubisoftconnect.exe", "upc.exe", "galaxyclient.exe"}
def game_spec(g):
    """Biểu tượng game: tệp .ico nét của Steam -> ảnh nhỏ Steam tải sẵn -> biểu tượng trong tệp chạy của game."""
    ic = g.get("icon") or ""
    if ic.lower().endswith(".ico"):
        return ("exe", ic, 0)
    if ic:
        return ("png", ic)
    big = biggest_exe(g["dir"], g.get("name"))
    return ("exe", big, 0) if big else None


SHELL_EXES = {"explorer.exe", "mmc.exe", "rundll32.exe", "cmd.exe", "wscript.exe", "notepad.exe"}


def _build_catalog():
    enc = __import__("base64").b64encode(CATALOG_PS.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, timeout=300, creationflags=NO_WINDOW)
    txt = r.stdout.decode("utf-8", "ignore").strip()
    data = json.loads(txt) if txt else []
    if isinstance(data, dict):
        data = [data]
    apps = []
    seen = set()
    global STEAM
    STEAM = steam_games()
    for a in data:
        name = (a.get("name") or "").strip()
        appid = (a.get("appid") or "").strip()
        if not name or not appid or SKIP_NAME.search(name) or appid in seen:
            continue
        seen.add(appid)
        target = a.get("target") or ""
        exe = target if target.lower().endswith(".exe") else ""
        args = (a.get("args") or "").strip()
        url = a.get("url") or ""
        game_dir = ""
        m_steam = re.match(r"steam://rungameid/(\d+)", appid if "://" in appid else url, re.I) or \
            (re.search(r"(?:-applaunch\s+|rungameid/)(\d+)", args) if args else None)
        if not exe and appid.lower().endswith(".exe"):
            exe = _resolve_known(appid)
        if appid == "Microsoft.Windows.Explorer":
            exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
        elif exe and (os.path.basename(exe).lower() in SHELL_EXES
                      or (args and os.path.basename(exe).lower() in CHROMIUM_EXES | LAUNCHER_EXES)):
            # lối tắt chỉ mượn File Explorer / trình duyệt để mở thứ khác (thư mục, ứng dụng web...):
            # không coi mọi cửa sổ Explorer / trình duyệt là của ô này, ô sẽ tự nhớ cửa sổ nó mở ra
            exe = ""
        pkg = a.get("pkg") or ""
        spec = None
        if m_steam:
            g = STEAM.get(m_steam.group(1))
            if g:
                game_dir = g["dir"]
                spec = game_spec(g)
        if pkg:
            logo = _uwp_logo(pkg)
            if logo:
                spec = ("png", logo)
        if not spec:
            loc = os.path.expandvars(a.get("icon") or "")
            ipath, _, idx = loc.rpartition(",")
            if not ipath and loc and os.path.exists(loc):
                ipath, idx = loc, "0"
            if ipath and os.path.exists(ipath):
                try:
                    spec = ("exe", ipath, int(idx))
                except ValueError:
                    spec = None
        if not spec and exe and os.path.exists(exe):
            spec = ("exe", exe, 0)
        if not spec and game_dir:
            big = biggest_exe(game_dir)
            if big:
                spec = ("exe", big, 0)
        if not spec and a.get("lnk") and a["lnk"].lower().endswith(".lnk"):
            spec = ("exe", a["lnk"], 0)
        apps.append({"id": hashlib.sha1(appid.encode("utf-8")).hexdigest()[:10], "name": name, "appid": appid,
                     "exe": exe, "pkg": pkg, "lnk": a.get("lnk") or "", "dir": game_dir, "spec": list(spec) if spec else None})
    # game Steam / Epic đã cài nhưng không có lối tắt trong menu Start hay trên màn hình nền
    for gid, g in STEAM.items():
        appid = "steam://rungameid/" + gid
        if appid in seen or any(x["name"].lower() == g["name"].lower() for x in apps):
            continue
        seen.add(appid)
        spec = game_spec(g)
        apps.append({"id": hashlib.sha1(appid.encode("utf-8")).hexdigest()[:10], "name": g["name"], "appid": appid,
                     "exe": "", "pkg": "", "lnk": "", "dir": g["dir"], "spec": list(spec) if spec else None})
    for g in epic_games():
        if g["launch"] in seen or any(x["name"].lower() == (g["name"] or "").lower() for x in apps):
            continue
        seen.add(g["launch"])
        spec = ("exe", g["exe"], 0) if g["exe"] and os.path.exists(g["exe"]) else None
        apps.append({"id": hashlib.sha1(g["launch"].encode("utf-8")).hexdigest()[:10], "name": g["name"], "appid": g["launch"],
                     "exe": g["exe"], "pkg": "", "lnk": "", "dir": g["dir"], "spec": list(spec) if spec else None})
    apps.sort(key=lambda x: x["name"].lower())
    return apps


def _index_catalog(apps):
    by_exe, by_id = {}, {}
    for a in apps:
        a["icon"] = register_icon(tuple(a["spec"])) if a.get("spec") else ""
        by_id[a["id"]] = a
        if a["exe"]:
            by_exe.setdefault(a["exe"].lower(), a)
    _catalog.update(apps=apps, by_exe=by_exe, by_id=by_id, ready=True)


def refresh_catalog():
    if _catalog["busy"]:
        return
    _catalog["busy"] = True
    try:
        apps = _build_catalog()
        if apps:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(CATALOG_PATH, "w", encoding="utf-8") as f:
                json.dump(apps, f, ensure_ascii=False)
            _index_catalog(apps)
            log("Đã đọc %d ứng dụng" % len(apps))
    except Exception as e:
        log("Lỗi đọc danh sách ứng dụng: %r" % e)
    finally:
        _catalog["busy"] = False


def load_catalog_cache():
    try:
        with open(CATALOG_PATH, "r", encoding="utf-8") as f:
            _index_catalog(json.load(f))
    except Exception:
        pass


def app_for_exe(exe):
    if not exe:
        return None
    a = _catalog["by_exe"].get(exe.lower())
    if a:
        return a
    el = exe.lower()
    base = os.path.basename(el)
    same_base = None
    for app in _catalog["apps"]:
        if app["pkg"] and el.startswith(app["pkg"].lower() + "\\"):
            return app
        if not same_base and app["exe"] and os.path.basename(app["exe"].lower()) == base and base not in ("browser.exe", "app.exe", "launcher.exe", "update.exe"):
            same_base = app
    return same_base


version = ctypes.WinDLL("version")
version.GetFileVersionInfoSizeW.argtypes = [W.LPCWSTR, ctypes.POINTER(W.DWORD)]
version.GetFileVersionInfoW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p]
version.VerQueryValueW.argtypes = [ctypes.c_void_p, W.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(W.UINT)]
_desc_cache = {}


def file_description(path):
    """Tên hiển thị trong thuộc tính tệp .exe (ví dụ "Cốc Cốc" thay vì "browser")."""
    if path in _desc_cache:
        return _desc_cache[path]
    name = ""
    try:
        n = version.GetFileVersionInfoSizeW(path, None)
        if n:
            buf = ctypes.create_string_buffer(n)
            if version.GetFileVersionInfoW(path, 0, n, buf):
                p, ln = ctypes.c_void_p(), W.UINT()
                langs = []
                if version.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(p), ctypes.byref(ln)) and ln.value >= 4:
                    raw = ctypes.string_at(p, ln.value)
                    langs = ["%04x%04x" % struct.unpack_from("<HH", raw, i) for i in range(0, ln.value - 3, 4)]
                for lang in langs + ["040904b0", "040904e4"]:
                    for field in ("FileDescription", "ProductName"):
                        if version.VerQueryValueW(buf, "\\StringFileInfo\\%s\\%s" % (lang, field), ctypes.byref(p), ctypes.byref(ln)) and ln.value > 1:
                            name = ctypes.wstring_at(p, ln.value - 1).strip()
                            if name:
                                break
                    if name:
                        break
    except Exception:
        name = ""
    _desc_cache[path] = name
    return name


def exe_display(exe):
    a = app_for_exe(exe)
    if a:
        return a["name"], a["icon"]
    base = os.path.splitext(os.path.basename(exe))[0] if exe else "?"
    name = file_description(exe) if exe else ""
    if not name or len(name) > 28:
        name = base[:1].upper() + base[1:]
    return name, (register_icon(("exe", exe, 0)) if exe else "")


# --------------------------------------------------------------------------- ô ứng dụng
def default_tiles():
    tiles = []
    used = set()
    for want in DEFAULT_APPS:
        for a in _catalog["apps"]:
            if a["id"] in used:
                continue
            n = a["name"].lower()
            if n == want.lower() or (n.startswith(want.lower()) and len(n) < len(want) + 12):
                tiles.append(tile_from_app(a))
                used.add(a["id"])
                break
        if len(tiles) >= 11:
            break
    return tiles


def tile_from_app(a, mode="focus"):
    return {"kind": "app", "name": a["name"], "appid": a["appid"], "exe": a["exe"], "pkg": a["pkg"],
            "lnk": a.get("lnk", ""), "dir": a.get("dir", ""), "icon": a["icon"], "spec": a.get("spec"), "mode": mode}


DOMAIN_RE = re.compile(r"^(?:www\.)?[\w-]+(?:\.[\w-]+)+(?::\d+)?(?:[/?#].*)?$", re.I)


def normalize_custom(kind, target, name=""):
    """Đoán loại ô tuỳ chọn. "youtube.com" là trang web, không phải tệp."""
    target = (target or "").strip().strip('"')
    is_path = bool(re.match(r"^[a-zA-Z]:[\\/]|^\\\\|^%", target))
    if re.match(r"^https?://", target, re.I):
        kind = "url"
    elif not is_path and DOMAIN_RE.match(target) and not os.path.exists(target):
        kind, target = "url", "https://" + target
    elif is_path:
        target = os.path.expandvars(target)
        kind = "folder" if os.path.isdir(target) else "file"
    if kind == "url":
        host = urllib.parse.urlparse(target).hostname or target
        host = re.sub(r"^www\.", "", host)
        e = web_entry(target)
        default = e[0] if e else (host.split(".")[0].capitalize() if host else target)
    else:
        default = os.path.basename(target.rstrip("\\/")) or target
    name = (name or "").strip()
    if not name or name.lower() == (target.split("://")[-1]).lower().rstrip("/") or name.lower() in target.lower():
        name = default
    return kind, target, name[:30]


CUSTOM_ICON_DIR = os.path.join(CACHE_DIR, "anh_rieng")


def custom_icon_ok(p):
    return bool(p) and isinstance(p, str) and os.path.normcase(os.path.abspath(p)).startswith(
        os.path.normcase(CUSTOM_ICON_DIR) + os.sep) and os.path.exists(p)


def custom_tile(kind, target, name="", icon_custom=""):
    kind, target, name = normalize_custom(kind, target, name)
    if custom_icon_ok(icon_custom):
        spec = ["png", icon_custom]
        return {"kind": kind, "target": target, "name": name, "mode": "new", "spec": spec,
                "icon": register_icon(tuple(spec)), "icon_custom": icon_custom}
    if kind == "url":
        spec = list(web_icon_spec(target))
    elif kind == "file":
        spec = ["exe", target, 0]
    else:
        spec = ["exe", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe"), 0]
    return {"kind": kind, "target": target, "name": name, "mode": "new", "spec": spec, "icon": register_icon(tuple(spec))}


def tile_matches(t, w):
    exe = (w.get("exe") or "").lower()
    if not exe or t.get("kind") != "app":
        return False
    if t.get("exe") and exe == t["exe"].lower():
        return True
    if t.get("pkg") and exe.startswith(t["pkg"].lower() + "\\"):
        return True
    if t.get("dir") and exe.startswith(t["dir"].lower().rstrip("\\") + "\\"):
        return True  # game: mọi tệp chạy trong thư mục cài game
    if t.get("win_exe") and exe == t["win_exe"].lower():
        return True  # tệp chạy thật đã học được lần mở trước
    # Ứng dụng mà tệp chạy chỉ là trình khởi động, cửa sổ thật do tệp trong thư mục con tạo ra:
    # Discord\Discord.exe -> Discord\app-1.0.x\Discord.exe, Steam\steam.exe -> Steam\bin\cef\...\steamwebhelper.exe
    if t.get("exe"):
        d = os.path.dirname(t["exe"].lower()) + "\\"
        if not d.startswith(WIN_DIR) and exe.startswith(d) and "\\" in exe[len(d):]:
            return True
    return False


WIN_DIR = (os.environ.get("SystemRoot") or r"C:\Windows").lower() + "\\"


CHROMIUM_EXES = {"chrome.exe", "msedge.exe", "browser.exe", "brave.exe", "vivaldi.exe", "opera.exe", "launcher.exe", "coccoc.exe"}


def default_browser_exe():
    """Đường dẫn trình duyệt mặc định (đọc từ cài đặt Windows), hoặc None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as k:
            prog = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog + r"\shell\open\command") as k:
            cmd = winreg.QueryValueEx(k, "")[0]
        m = re.match(r'\s*"([^"]+)"|\s*(\S+)', cmd)
        exe = m.group(1) or m.group(2)
        return exe if exe and os.path.exists(exe) else None
    except OSError:
        return None


WEB_WINS = {}  # địa chỉ của ô trang web -> cửa sổ trình duyệt đã mở cho ô đó
WEB_PENDING = {}  # địa chỉ -> lúc vừa ra lệnh mở (trình duyệt có thể mất vài giây mới hiện cửa sổ)


def web_windows(t, wins):
    """Cửa sổ của một ô trang web: cửa sổ đã mở cho ô này; nếu mất dấu thì tìm cửa sổ trình duyệt có tên trang trong tiêu đề."""
    key = t.get("target") or ""
    h = WEB_WINS.get(key)
    if h:
        m = [w for w in wins if w["hwnd"] == h]
        if m:
            return m
        WEB_WINS.pop(key, None)
    exe = (default_browser_exe() or "").lower()
    name = (t.get("name") or "").lower()
    if not exe or len(name) < 3:
        return []
    m = [w for w in wins if (w["exe"] or "").lower() == exe and name in (w["title"] or "").lower()]
    if m:
        WEB_WINS[key] = m[0]["hwnd"]
        return m[:1]
    return []


APP_WINS = {}  # ô ứng dụng -> cửa sổ đã thấy hiện ra khi chạm mở ô đó
APP_PENDING = {}
SAVE_HOOK = [None]  # App gắn hàm lưu cấu hình vào đây (để lưu tệp chạy vừa học)


def tile_key(t):
    return t.get("appid") or t.get("exe") or t.get("target") or t.get("name") or ""


def remembered(t, wins):
    h = APP_WINS.get(tile_key(t))
    if h:
        m = [w for w in wins if w["hwnd"] == h]
        if m:
            return m
        APP_WINS.pop(tile_key(t), None)
    return []


def path_windows(t, wins):
    """Cửa sổ của ô thư mục / tệp: cửa sổ đã nhớ lúc mở; nếu mất dấu thì tìm theo tiêu đề
    (File Explorer đặt tên cửa sổ theo thư mục đang mở, Word / Excel... theo tên tệp)."""
    m = remembered(t, wins)
    if m:
        return m
    base = os.path.basename((t.get("target") or "").rstrip("\\/")).lower()
    if t.get("kind") == "file":
        base = os.path.splitext(base)[0]
    if len(base) < 2:
        return []
    if t.get("kind") == "folder":
        m = [w for w in wins if os.path.basename((w["exe"] or "").lower()) == "explorer.exe"
             and ((w["title"] or "").lower() == base or (w["title"] or "").lower().startswith(base + " - "))]
    else:
        m = [w for w in wins if base in (w["title"] or "").lower()]
    if m:
        APP_WINS[tile_key(t)] = m[0]["hwnd"]
    return m[:1]


def tile_windows(t, wins, tiles):
    """Cửa sổ thuộc về ô. Cửa sổ đã thuộc về ô khác (ô trang web YouTube, game mở qua Steam...) không bị
    ô ứng dụng chung (Chrome, Steam, File Explorer) nhận nhầm."""
    kind = t.get("kind")
    if kind == "url":
        return web_windows(t, wins)
    if kind in ("folder", "file"):
        return path_windows(t, wins)
    if kind != "app":
        return []
    mine = remembered(t, wins)
    claimed = set()
    for o in tiles:
        if o is t:
            continue
        if o.get("kind") == "url":
            claimed.update(w["hwnd"] for w in web_windows(o, wins))
        elif o.get("kind") in ("folder", "file"):
            claimed.update(w["hwnd"] for w in path_windows(o, wins))  # cửa sổ thư mục không bị ô File Explorer nhận
        elif o.get("kind") == "app":
            claimed.update(w["hwnd"] for w in remembered(o, wins))
    return mine + [w for w in wins if tile_matches(t, w) and w["hwnd"] not in claimed and w not in mine]


IGNORE_LEARN = {"explorer.exe", "applicationframehost.exe", "searchhost.exe", "shellexperiencehost.exe",
                "startmenuexperiencehost.exe", "steamwebhelper.exe", "steam.exe", "epicgameslauncher.exe", "python.exe",
                "pythonw.exe", "conhost.exe", "windowsterminal.exe", "mmc.exe"} | CHROMIUM_EXES | {"firefox.exe"}


def watch_launch(t, tiles, before):
    """Sau khi mở ô ứng dụng: chờ cửa sổ mới hiện ra (game có thể lâu), nhớ cửa sổ đó thuộc về ô này,
    và học tệp chạy thật để lần sau mở cách khác vẫn nhận ra."""
    key, name = tile_key(t), (t.get("name") or "").lower()
    others = [o for o in tiles if o is not t and o.get("kind") == "app"]
    for i in range(240):  # chờ tối đa 2 phút
        time.sleep(0.5)
        allw = list_windows()
        new = [w for w in allw if w["hwnd"] not in before]
        if not new and t.get("kind") == "folder" and i >= 3:
            # File Explorer có thể mở thư mục thành một thẻ trong cửa sổ đang có: nhận cửa sổ Explorer đang ở trước
            new = [w for w in allw if w["fg"] and os.path.basename((w["exe"] or "").lower()) == "explorer.exe"]
        if not new:
            continue
        good = [w for w in new if tile_matches(t, w)] or \
               [w for w in new if len(name) >= 3 and name in (w["title"] or "").lower()]
        if not good and t.get("kind") == "folder":
            good = [w for w in new if os.path.basename((w["exe"] or "").lower()) == "explorer.exe"]
        if not good and i >= 2:
            # cửa sổ mới đang ở trước, không thuộc ô khác, không phải trình duyệt / trình khởi động: là cửa sổ vừa mở
            good = [w for w in new if w["fg"] and (t.get("kind") in ("folder", "file") or not any(tile_matches(o, w) for o in others))
                    and os.path.basename((w["exe"] or "").lower()) not in (IGNORE_LEARN - SHELL_EXES)]
        if not good:
            continue
        w = good[0]
        APP_WINS[key] = w["hwnd"]
        APP_PENDING.pop(key, None)
        if not w["fg"]:
            focus_window(w["hwnd"])  # chương trình chạy nền: cửa sổ vừa mở hay nằm sau, đưa lên trước
        exe = w["exe"] or ""
        if t.get("kind") == "app" and exe and not tile_matches(t, w) and os.path.basename(exe.lower()) not in IGNORE_LEARN \
                and not exe.lower().startswith(WIN_DIR):
            t["win_exe"] = exe
            if not t.get("icon_custom") and not t.get("icon"):
                spec = ["exe", exe, 0]
                t["spec"], t["icon"] = spec, register_icon(tuple(spec))
            if SAVE_HOOK[0]:
                SAVE_HOOK[0]()
            log("Ô %s: học được tệp chạy %s" % (t.get("name"), exe))
        return
    APP_PENDING.pop(key, None)


def open_url_new_window(url, key=None):
    """Mở trang web trong một CỬA SỔ trình duyệt mới (không chèn thành tab vào cửa sổ đang mở)."""
    exe = default_browser_exe()
    base = os.path.basename(exe or "").lower()
    if base not in CHROMIUM_EXES and base != "firefox.exe":
        start_visible(url)
        return
    before = {w["hwnd"] for w in list_windows() if (w["exe"] or "").lower() == exe.lower()}
    subprocess.Popen([exe, "--new-window" if base in CHROMIUM_EXES else "-new-window", url])

    def bring_front():  # trình duyệt chạy nền thường không tự nhảy lên trước -> tìm cửa sổ mới và đưa lên
        for _ in range(60):
            time.sleep(0.25)
            new = [w for w in list_windows() if (w["exe"] or "").lower() == exe.lower() and w["hwnd"] not in before]
            if new:
                if key:
                    WEB_WINS[key] = new[0]["hwnd"]
                    WEB_PENDING.pop(key, None)  # nhớ cửa sổ này thuộc về ô trang web
                user32.ShowWindow(new[0]["hwnd"], 3)  # SW_MAXIMIZE: trang web mở đầy màn hình
                focus_window(new[0]["hwnd"])
                return
    threading.Thread(target=bring_front, daemon=True).start()


def start_visible(path):
    """Mở tệp / thư mục / đường link và bắt cửa sổ phải hiện ra. Chương trình chạy ẩn nên nếu không nói rõ,
    File Explorer có thể mở thư mục trong một cửa sổ ẩn."""
    try:
        os.startfile(path, "open", show_cmd=1)  # SW_SHOWNORMAL
    except TypeError:
        os.startfile(path)


def launch_tile(t):
    kind = t.get("kind")
    target = t.get("target") or ""
    if kind == "url" and re.match(r"https?://", target, re.I):
        open_url_new_window(target, target)
    elif kind in ("file", "folder") and os.path.exists(target):
        start_visible(target)
    elif kind == "app":
        aid = t.get("appid") or ""
        if re.match(r"^[a-z][\w.+-]*://", aid, re.I) or (re.match(r"^[a-zA-Z]:\\", aid) and os.path.exists(aid)):
            start_visible(aid)  # steam://rungameid/..., com.epicgames.launcher://..., lối tắt trên màn hình nền
        elif aid:
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + aid], creationflags=NO_WINDOW)
        elif t.get("lnk") and os.path.exists(t["lnk"]):
            start_visible(t["lnk"])
        elif t.get("exe") and os.path.exists(t["exe"]):
            start_visible(t["exe"])
        else:
            return False
    else:
        return False
    return True


def tap_tile(t, tiles=()):
    """Chạm 1 lần: chưa mở thì mở, đang nằm sau / thu nhỏ thì đưa lên trước, đang ở trước thì thu nhỏ.
    Ô trang web làm giống hệt, nhưng chỉ với đúng cửa sổ trình duyệt của ô đó."""
    if t.get("kind") not in ("app", "url", "folder", "file"):
        return {"ok": launch_tile(t), "did": "open"}
    wins = tile_windows(t, list_windows(), tiles)
    key = t.get("target") or ""
    if t.get("kind") == "url":
        if wins:
            WEB_PENDING.pop(key, None)
        elif time.time() - WEB_PENDING.get(key, 0) < 15:
            return {"ok": True, "did": "launch"}  # đang mở dở, không mở thêm cửa sổ nữa
        else:
            WEB_PENDING[key] = time.time()
    elif not wins:
        k = tile_key(t)
        if time.time() - APP_PENDING.get(k, 0) < 25:
            return {"ok": True, "did": "launch"}  # game / ứng dụng nặng đang khởi động, không mở thêm
        APP_PENDING[k] = time.time()
        before = {w["hwnd"] for w in list_windows()}
        ok = launch_tile(t)
        if ok:
            threading.Thread(target=watch_launch, args=(t, list(tiles), before), daemon=True).start()
        else:
            APP_PENDING.pop(k, None)
        return {"ok": ok, "did": "launch"}
    if not wins:
        return {"ok": launch_tile(t), "did": "launch"}
    fg = [w for w in wins if w["fg"] and not w["min"]]
    if fg:
        minimize_window(fg[0]["hwnd"])
        return {"ok": True, "did": "minimize"}
    return {"ok": focus_window(wins[0]["hwnd"]), "did": "focus"}


def close_tile(t, tiles=()):
    """Chạm đúp: tắt = gửi lệnh đóng (như bấm X) tới các cửa sổ của ô. Ô trang web chỉ đóng cửa sổ của nó."""
    if t.get("kind") not in ("app", "url", "folder", "file"):
        return {"ok": False, "did": "none"}
    wins = tile_windows(t, list_windows(), tiles)
    for w in wins:
        user32.PostMessageW(w["hwnd"], 0x0010, 0, 0)  # WM_CLOSE
    if t.get("kind") == "url":
        WEB_WINS.pop(t.get("target") or "", None)
    else:
        APP_WINS.pop(tile_key(t), None)
        APP_PENDING.pop(tile_key(t), None)
    return {"ok": bool(wins), "did": "close" if wins else "none", "count": len(wins)}


# --------------------------------------------------------------------------- âm thanh (Core Audio qua COM)
class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]


def mkguid(s):
    g = GUID()
    ole32.CLSIDFromString(s, ctypes.byref(g))
    return g


CLSID_MMDeviceEnumerator = mkguid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IMMDeviceEnumerator = mkguid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_IAudioEndpointVolume = mkguid("{5CDF2C82-841E-4546-9722-0CF74078229A}")
IID_IAudioSessionManager2 = mkguid("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
IID_IAudioSessionControl2 = mkguid("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
IID_ISimpleAudioVolume = mkguid("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", W.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", W.WORD), ("r1", W.WORD), ("r2", W.WORD), ("r3", W.WORD), ("ptr", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


PKEY_FriendlyName = PROPERTYKEY(mkguid("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14)
ole32.PropVariantClear.argtypes = [ctypes.POINTER(PROPVARIANT)]
ole32.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, W.DWORD, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
_RELEASE = ctypes.WINFUNCTYPE(W.ULONG, ctypes.c_void_p)


def vcall(obj, idx, argtypes, *args):
    vt = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(vt[idx])
    return fn(obj, *args)


class Com:
    """Gom các con trỏ COM để giải phóng khi xong."""

    def __init__(self):
        self.objs = []
        try:
            ole32.CoInitializeEx(None, 0)
        except OSError:
            pass

    def keep(self, p):
        if p:
            self.objs.append(p)
        return p

    def __enter__(self):
        return self

    def __exit__(self, *a):
        for p in reversed(self.objs):
            try:
                vt = ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                _RELEASE(vt[2])(p)
            except Exception:
                pass

    def out(self, obj, idx, argtypes, *args):
        p = ctypes.c_void_p()
        vcall(obj, idx, tuple(argtypes) + (ctypes.POINTER(ctypes.c_void_p),), *(args + (ctypes.byref(p),)))
        return self.keep(p)

    def qi(self, obj, iid):
        return self.out(obj, 0, (ctypes.POINTER(GUID),), ctypes.byref(iid))

    def enumerator(self):
        e = ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(CLSID_MMDeviceEnumerator), None, 23,
                               ctypes.byref(IID_IMMDeviceEnumerator), ctypes.byref(e))
        return self.keep(e)

    def device(self):
        return self.out(self.enumerator(), 4, (ctypes.c_int, ctypes.c_int), 0, 0)  # eRender, eConsole

    def activate(self, dev, iid):
        return self.out(dev, 3, (ctypes.POINTER(GUID), W.DWORD, ctypes.c_void_p), ctypes.byref(iid), 23, None)


def _prop(c, dev, key):
    """Đọc một thuộc tính của thiết bị âm thanh: chuỗi (VT_LPWSTR) hoặc số (VT_UI4)."""
    try:
        store = c.out(dev, 4, (W.DWORD,), 0)
        pv = PROPVARIANT()
        vcall(store, 5, (ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT)), ctypes.byref(key), ctypes.byref(pv))
        try:
            if pv.vt == 31 and pv.ptr:
                return ctypes.wstring_at(pv.ptr)
            if pv.vt == 19:
                return ctypes.c_uint32.from_address(ctypes.addressof(pv) + 8).value
            return None
        finally:
            ole32.PropVariantClear(ctypes.byref(pv))
    except Exception:
        return None


def _device_name(c, dev):
    return _prop(c, dev, PKEY_FriendlyName) or ""


# --------------------------------------------------------------------------- đầu ra âm thanh
PKEY_FormFactor = PROPERTYKEY(mkguid("{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E}"), 0)
PKEY_IfaceName = PROPERTYKEY(mkguid("{026E516E-B814-414B-83CD-856D6FEF4822}"), 2)
PKEY_Enumerator = PROPERTYKEY(mkguid("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 24)
# IPolicyConfig: giao diện nội bộ của Windows để đổi loa mặc định (SoundSwitch, NirCmd... cũng dùng)
CLSID_PolicyConfig = mkguid("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}")
IID_PolicyConfig = mkguid("{F8679F50-850A-41CF-9C72-430F290290C8}")
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
ole32.CoTaskMemFree.restype = None
_out_cache = {"t": 0, "list": []}


def _dev_id(dev):
    p = ctypes.c_void_p()
    vcall(dev, 5, (ctypes.POINTER(ctypes.c_void_p),), ctypes.byref(p))
    try:
        return ctypes.wstring_at(p.value)
    finally:
        ole32.CoTaskMemFree(p)


_in_cache = {"t": 0, "list": []}


def list_inputs(max_age=5.0):
    """Mọi micro đang bật: [{id, name, desc, kind (mic / headset / webcam), default}]."""
    if time.time() - _in_cache["t"] < max_age:
        return [dict(o) for o in _in_cache["list"]]
    lst = _list_endpoints(1)
    for o in lst:
        n = (o["name"] + " " + o["desc"]).lower()
        o["kind"] = "headset" if o["kind"] in ("bluetooth", "headphone") or "headset" in n or "tai nghe" in n \
            else "webcam" if "cam" in n else "mic"
    _in_cache.update(t=time.time(), list=lst)
    return [dict(o) for o in lst]


def list_outputs(max_age=5.0):
    """Mọi loa / tai nghe đang bật: [{id, name, desc, kind, default}]."""
    if time.time() - _out_cache["t"] < max_age:
        return [dict(o) for o in _out_cache["list"]]
    out = _list_endpoints(0)
    _out_cache.update(t=time.time(), list=out)
    return [dict(o) for o in out]


def _list_endpoints(flow):
    out = []
    with Com() as c:
        e = c.enumerator()
        try:
            default_id = _dev_id(c.out(e, 4, (ctypes.c_int, ctypes.c_int), flow, 0))
        except OSError:
            default_id = ""
        col = c.out(e, 3, (ctypes.c_int, W.DWORD), flow, 1)  # eRender / eCapture, DEVICE_STATE_ACTIVE
        n = ctypes.c_uint()
        vcall(col, 3, (ctypes.POINTER(ctypes.c_uint),), ctypes.byref(n))
        for i in range(n.value):
            try:
                d = c.out(col, 4, (ctypes.c_uint,), i)
                did = _dev_id(d)
                ff = _prop(c, d, PKEY_FormFactor)
                enum = (_prop(c, d, PKEY_Enumerator) or "").upper()
                kind = "bluetooth" if enum.startswith("BTH") else \
                    "headphone" if ff in (3, 5) else "monitor" if ff == 9 else "speaker"
                out.append({"id": did, "name": _prop(c, d, PKEY_FriendlyName) or "Thiết bị %d" % (i + 1),
                            "desc": _prop(c, d, PKEY_IfaceName) or "", "kind": kind, "default": did == default_id})
            except Exception:
                continue
    return out


def set_output(dev_id):
    if dev_id not in [o["id"] for o in list_outputs(max_age=0)] + [o["id"] for o in list_inputs(max_age=0)]:
        raise ValueError("Không thấy thiết bị này")
    with Com() as c:
        pc = ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(CLSID_PolicyConfig), None, 23, ctypes.byref(IID_PolicyConfig), ctypes.byref(pc))
        c.keep(pc)
        for role in (0, 1, 2):  # eConsole, eMultimedia, eCommunications
            vcall(pc, 13, (W.LPCWSTR, ctypes.c_int), dev_id, role)  # SetDefaultEndpoint
    _out_cache["t"] = 0
    _in_cache["t"] = 0
    return True


def _sessions(c, dev):
    mgr = c.activate(dev, IID_IAudioSessionManager2)
    en = c.out(mgr, 5, ())
    n = ctypes.c_int()
    vcall(en, 3, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(n))
    res = []
    for i in range(n.value):
        try:
            ctl = c.out(en, 4, (ctypes.c_int,), i)
            st = ctypes.c_int()
            vcall(ctl, 3, (ctypes.POINTER(ctypes.c_int),), ctypes.byref(st))
            if st.value == 2:  # đã hết hạn
                continue
            ctl2 = c.qi(ctl, IID_IAudioSessionControl2)
            pid = W.DWORD()
            vcall(ctl2, 14, (ctypes.POINTER(W.DWORD),), ctypes.byref(pid))
            system = vcall(ctl2, 15, ()) == 0
            vol = c.qi(ctl, IID_ISimpleAudioVolume)
            res.append({"pid": pid.value, "system": system, "active": st.value == 1, "vol": vol})
        except Exception:
            continue
    return res


def audio_state():
    with Com() as c:
        dev = c.device()
        ep = c.activate(dev, IID_IAudioEndpointVolume)
        lv, mu = ctypes.c_float(), W.BOOL()
        vcall(ep, 9, (ctypes.POINTER(ctypes.c_float),), ctypes.byref(lv))
        vcall(ep, 15, (ctypes.POINTER(W.BOOL),), ctypes.byref(mu))
        apps = {}
        for s in _sessions(c, dev):
            if s["system"]:
                key, name, icon = "system", "Hệ thống", ""
            else:
                exe = proc_path(s["pid"])
                if not exe:
                    continue
                key = exe.lower()
                name, icon = exe_display(exe)
            v, m = ctypes.c_float(), W.BOOL()
            vcall(s["vol"], 4, (ctypes.POINTER(ctypes.c_float),), ctypes.byref(v))
            vcall(s["vol"], 6, (ctypes.POINTER(W.BOOL),), ctypes.byref(m))
            a = apps.setdefault(key, {"key": key, "name": name, "icon": icon, "level": 0, "mute": True, "active": False})
            a["level"] = max(a["level"], round(v.value * 100))
            a["mute"] = a["mute"] and bool(m.value)
            a["active"] = a["active"] or s["active"]
        lst = sorted(apps.values(), key=lambda a: (not a["active"], a["key"] == "system", a["name"].lower()))
        name = _device_name(c, dev)
    try:
        outs = list_outputs()
    except Exception as e:
        log("Lỗi đọc danh sách đầu ra: %r" % e)
        outs = []
    return {"level": round(lv.value * 100), "mute": bool(mu.value), "device": name, "apps": lst, "outputs": outs}


def set_master(level=None, delta=None, mute=None):
    with Com() as c:
        dev = c.device()
        ep = c.activate(dev, IID_IAudioEndpointVolume)
        if delta is not None:
            lv = ctypes.c_float()
            vcall(ep, 9, (ctypes.POINTER(ctypes.c_float),), ctypes.byref(lv))
            level = round(lv.value * 100) + delta
        if level is not None:
            level = max(0, min(100, int(level)))
            vcall(ep, 7, (ctypes.c_float, ctypes.c_void_p), level / 100.0, None)
            if mute is None and delta is not None and delta > 0:
                mute = False
        if mute is not None:
            vcall(ep, 14, (W.BOOL, ctypes.c_void_p), bool(mute), None)


def mic_mute(mute=None):
    """Mọi micro đang bật của máy: tắt / bật hết cùng lúc (nếu mute khác None), rồi trả về True khi tất cả đều tắt.
    Không có micro nào: None."""
    try:
        with Com() as c:
            col = c.out(c.enumerator(), 3, (ctypes.c_int, W.DWORD), 1, 1)  # eCapture, DEVICE_STATE_ACTIVE
            n = ctypes.c_uint()
            vcall(col, 3, (ctypes.POINTER(ctypes.c_uint),), ctypes.byref(n))
            if not n.value:
                return None
            allm = True
            for i in range(n.value):
                try:
                    ep = c.activate(c.out(col, 4, (ctypes.c_uint,), i), IID_IAudioEndpointVolume)
                    if mute is not None:
                        vcall(ep, 14, (W.BOOL, ctypes.c_void_p), bool(mute), None)
                    mu = W.BOOL()
                    vcall(ep, 15, (ctypes.POINTER(W.BOOL),), ctypes.byref(mu))
                    allm = allm and bool(mu.value)
                except Exception:
                    continue
            return allm
    except Exception:
        return None


def set_app_volume(key, level=None, mute=None):
    with Com() as c:
        dev = c.device()
        for s in _sessions(c, dev):
            k = "system" if s["system"] else proc_path(s["pid"]).lower()
            if k != key:
                continue
            if level is not None:
                vcall(s["vol"], 3, (ctypes.c_float, ctypes.c_void_p), max(0, min(100, int(level))) / 100.0, None)
            if mute is not None:
                vcall(s["vol"], 5, (W.BOOL, ctypes.c_void_p), bool(mute), None)


# --------------------------------------------------------------------------- thông số máy
class FILETIME(ctypes.Structure):
    _fields_ = [("lo", W.DWORD), ("hi", W.DWORD)]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", W.DWORD), ("dwMemoryLoad", W.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _ft(f):
    return (f.hi << 32) | f.lo


def cpu_name():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            n = winreg.QueryValueEx(k, "ProcessorNameString")[0]
        n = re.sub(r"\((R|TM|tm|r)\)|CPU|Processor|with Radeon Graphics|\d+-Core|@.*$", "", n)
        n = re.sub(r"\s+", " ", n).strip()
        return n
    except Exception:
        return ""


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


kernel32.GetDriveTypeW.argtypes = [W.LPCWSTR]
kernel32.GetVolumeInformationW.argtypes = [W.LPCWSTR, W.LPWSTR, W.DWORD, ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_void_p, W.LPWSTR, W.DWORD]


def fixed_drives():
    """Mọi ổ cứng trong máy (bỏ USB, ổ mạng, ổ CD): [{letter, label, used, total, pct}] (GB)."""
    out = []
    mask = kernel32.GetLogicalDrives()
    for i in range(26):
        if not mask >> i & 1:
            continue
        root = "%s:\\" % chr(65 + i)
        if kernel32.GetDriveTypeW(root) != 3:  # DRIVE_FIXED
            continue
        fa, tot, tf = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if not kernel32.GetDiskFreeSpaceExW(root, ctypes.byref(fa), ctypes.byref(tot), ctypes.byref(tf)) or not tot.value:
            continue
        lab = ctypes.create_unicode_buffer(64)
        kernel32.GetVolumeInformationW(root, lab, 64, None, None, None, None, 0)
        used, total = (tot.value - tf.value) / 2 ** 30, tot.value / 2 ** 30
        out.append({"letter": chr(65 + i), "label": lab.value, "used": round(used, 1), "total": round(total, 1),
                    "pct": round(100 * used / total)})
    return out


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.cpu_hist = []
        self.data = {}
        self.cpu_label = "%s · %d luồng" % (cpu_name() or "CPU", os.cpu_count() or 0)
        self.gpu = None
        self.has_smi = bool(self._smi_path())

    @staticmethod
    def _smi_path():
        for p in (os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe"),
                  r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"):
            if os.path.exists(p):
                return p
        return ""

    def _net(self):
        size = W.ULONG(0)
        iphlpapi.GetIfTable(None, ctypes.byref(size), False)
        buf = ctypes.create_string_buffer(size.value + 1024)
        size = W.ULONG(len(buf))
        if iphlpapi.GetIfTable(buf, ctypes.byref(size), False) != 0:
            return 0, 0, ""
        raw = buf.raw
        count = struct.unpack_from("<I", raw, 0)[0]
        seen, rx, tx, kind = set(), 0, 0, ""
        for i in range(count):
            o = 4 + i * 860
            if o + 860 > len(raw):
                break
            typ, oper = struct.unpack_from("<I", raw, o + 516)[0], struct.unpack_from("<I", raw, o + 544)[0]
            inn, out = struct.unpack_from("<I", raw, o + 552)[0], struct.unpack_from("<I", raw, o + 576)[0]
            if typ not in (6, 71) or oper != 5 or (inn == 0 and out == 0) or (inn, out) in seen:
                continue
            seen.add((inn, out))
            rx += inn
            tx += out
            if not kind or typ == 71:
                kind = "Wi-Fi" if typ == 71 else "Ethernet"
        return rx, tx, kind

    def _gpu(self):
        try:
            r = subprocess.run([self._smi_path(), "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
                                "--format=csv,noheader,nounits"], capture_output=True, timeout=4, creationflags=NO_WINDOW)
            name, util, temp, mu, mt = [x.strip() for x in r.stdout.decode("utf-8", "ignore").splitlines()[0].split(",")]
            name = name.replace("NVIDIA ", "").replace("GeForce ", "")
            return {"name": name, "util": int(float(util)), "temp": int(float(temp)),
                    "mem_used": round(float(mu) / 1024, 1), "mem_total": round(float(mt) / 1024, 1)}
        except Exception:
            return None

    def loop(self):
        idle0 = ker0 = usr0 = None
        net0 = None
        t_net = time.time()
        tick = 0
        while True:
            try:
                idle, ker, usr = FILETIME(), FILETIME(), FILETIME()
                kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(ker), ctypes.byref(usr))
                idle, ker, usr = _ft(idle), _ft(ker), _ft(usr)
                cpu = None
                if idle0 is not None:
                    total = (ker - ker0) + (usr - usr0)
                    cpu = max(0, min(100, round(100 * (1 - (idle - idle0) / total)))) if total > 0 else 0
                idle0, ker0, usr0 = idle, ker, usr

                ms = MEMORYSTATUSEX()
                ms.dwLength = ctypes.sizeof(ms)
                kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
                if tick % 10 == 0 or not getattr(self, "disks", None):
                    self.disks = fixed_drives()
                disks = self.disks
                d_used, d_total = sum(d["used"] for d in disks), sum(d["total"] for d in disks)

                rx, tx, kind = self._net()
                now = time.time()
                down = up = 0.0
                if net0 is not None:
                    span = max(0.2, now - t_net)
                    d_rx, d_tx = rx - net0[0], tx - net0[1]
                    if d_rx < 0:
                        d_rx += 1 << 32
                    if d_tx < 0:
                        d_tx += 1 << 32
                    down, up = d_rx / span, d_tx / span
                net0, t_net = (rx, tx), now

                if self.has_smi and tick % 5 == 0:
                    self.gpu = self._gpu()
                tick += 1

                with self.lock:
                    if cpu is not None:
                        self.cpu_hist = (self.cpu_hist + [cpu])[-60:]
                    self.data = {
                        "cpu": cpu if cpu is not None else 0, "cpu_label": self.cpu_label, "cpu_hist": list(self.cpu_hist),
                        "ram": ms.dwMemoryLoad, "ram_used": round((ms.ullTotalPhys - ms.ullAvailPhys) / 2 ** 30, 1),
                        "ram_total": round(ms.ullTotalPhys / 2 ** 30, 1),
                        "disk": round(100 * d_used / d_total) if d_total else 0,
                        "disk_used": round(d_used), "disk_total": round(d_total), "disks": disks,
                        "down": down, "up": up, "net": kind or "Mạng", "gpu": self.gpu,
                        "uptime": int(kernel32.GetTickCount64() / 1000), "ip": lan_ip(),
                    }
            except Exception as e:
                log("Lỗi đọc thông số: %r" % e)
            time.sleep(1)

    def snapshot(self):
        with self.lock:
            return dict(self.data)


# --------------------------------------------------------------------------- thời tiết + Claude
WMO = [((0,), "Trời quang"), ((1,), "Ít mây"), ((2,), "Có mây"), ((3,), "Nhiều mây"), ((45, 48), "Sương mù"),
       ((51, 53, 55, 56, 57), "Mưa phùn"), ((61, 63, 66), "Mưa"), ((65, 67), "Mưa to"),
       ((71, 73, 75, 77, 85, 86), "Tuyết"), ((80, 81), "Mưa rào"), ((82,), "Mưa rất to"), ((95, 96, 99), "Dông")]
# mã thời tiết của wttr.in -> mã WMO (để vẽ bầu trời)
WTTR_WMO = {113: 0, 116: 2, 119: 3, 122: 3, 143: 45, 248: 45, 260: 45, 176: 80, 263: 51, 266: 51, 293: 61, 296: 61,
            353: 80, 299: 63, 302: 63, 305: 65, 308: 65, 356: 81, 359: 82, 281: 56, 284: 56, 311: 66, 314: 67, 317: 66,
            350: 66, 179: 71, 182: 71, 185: 66, 227: 73, 230: 75, 320: 71, 323: 71, 326: 71, 329: 73, 332: 73, 335: 75,
            338: 75, 362: 85, 365: 85, 368: 85, 371: 86, 374: 77, 377: 77, 200: 95, 386: 95, 389: 95, 392: 95, 395: 95}


def get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "BanDieuKhien/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _hm_from_iso(s):
    try:
        return s.split("T")[1][:5]
    except Exception:
        return ""


def _hm_from_ampm(s):
    try:
        t = dt.datetime.strptime(s.strip(), "%I:%M %p")
        return t.strftime("%H:%M")
    except Exception:
        return ""


def locate_city():
    """Đoán thành phố theo địa chỉ mạng của máy (mức tỉnh / thành phố). Trả về (vĩ độ, kinh độ, tên) hoặc None."""
    for url, f in (("https://ipwho.is/", lambda d: (d.get("latitude"), d.get("longitude"), d.get("city")) if d.get("success", True) else None),
                   ("https://ipapi.co/json/", lambda d: (d.get("latitude"), d.get("longitude"), d.get("city"))),
                   ("http://ip-api.com/json/", lambda d: (d.get("lat"), d.get("lon"), d.get("city")))):
        try:
            r = f(get_json(url, timeout=8))
            if r and r[0] is not None and r[1] is not None and r[2]:
                lat, lon, name = float(r[0]), float(r[1]), r[2]
                try:  # tên tiếng Việt của thành phố (Hanoi -> Hà Nội)
                    g = (get_json("https://geocoding-api.open-meteo.com/v1/search?count=5&language=vi&name="
                                  + urllib.parse.quote(name)).get("results") or [])
                    near = [x for x in g if abs(x["latitude"] - lat) < 1 and abs(x["longitude"] - lon) < 1]
                    if near:
                        name = near[0].get("name") or name
                except Exception:
                    pass
                return lat, lon, name
        except Exception as e:
            log("Định vị qua %s lỗi: %r" % (url, e))
    return None


class Feeds:
    def __init__(self, cfg):
        self.cfg = cfg
        self.weather = {"ok": False}
        self.place = None
        self.located = False
        self.wake = threading.Event()

    def relocate(self):
        self.located = False
        self.place = None
        self.wake.set()

    def weather_loop(self):
        while True:
            if self.cfg.get("city_auto") and not self.located:
                self.located = True
                loc = locate_city()
                if loc:
                    lat, lon, name = loc
                    if name != self.cfg.get("city"):
                        log("Tự định vị thời tiết: %s" % name)
                    self.cfg["city"] = name
                    self.place = (lat, lon, name, name)
                    save_cfg(self.cfg)
            wait = 900
            try:
                self.weather = self._open_meteo()
            except Exception as e:
                log("Lỗi thời tiết (open-meteo): %r · thử nguồn dự phòng" % e)
                try:
                    self.weather = self._wttr()
                    wait = 1800
                except Exception as e2:
                    log("Lỗi thời tiết (wttr.in): %r" % e2)
                    wait = 300
            self.wake.wait(wait)
            self.wake.clear()

    def _open_meteo(self):
        city = self.cfg.get("city") or "Hà Nội"
        if city.lower() in ("hà nội", "ha noi", "hanoi") and (not self.place or self.place[2] != city):
            self.place = (21.0285, 105.8542, city, "Hà Nội")
        if not self.place or self.place[2] != city:
            d = get_json("https://geocoding-api.open-meteo.com/v1/search?count=1&language=vi&name=" + urllib.parse.quote(city))
            r = (d.get("results") or [None])[0]
            if not r:
                raise ValueError("không tìm thấy thành phố %s" % city)
            self.place = (r["latitude"], r["longitude"], city, r.get("name") or city)
        lat, lon, _, label = self.place
        d = get_json("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
                     "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code,is_day"
                     "&daily=temperature_2m_max,temperature_2m_min,sunrise,sunset&timezone=auto&forecast_days=1" % (lat, lon))
        cur, daily = d.get("current") or {}, d.get("daily") or {}
        code = int(cur.get("weather_code") or 0)
        text = next((t for codes, t in WMO if code in codes), "Không rõ")
        if text == "Trời quang" and cur.get("is_day", 1) != 1:
            text = "Trời trong"
        first = lambda k: (daily.get(k) or [None])[0]
        return {"ok": True, "city": label, "temp": cur.get("temperature_2m"), "text": text, "code": code,
                "tmin": first("temperature_2m_min"), "tmax": first("temperature_2m_max"),
                "hum": cur.get("relative_humidity_2m"), "wind": cur.get("wind_speed_10m"),
                "rise": _hm_from_iso(first("sunrise") or ""), "set": _hm_from_iso(first("sunset") or "")}

    def _wttr(self):
        city = self.cfg.get("city") or "Hà Nội"
        q = "Hanoi" if city.lower() in ("hà nội", "ha noi", "hanoi") else city
        d = get_json("https://wttr.in/%s?format=j1&lang=vi" % urllib.parse.quote(q))
        c, day = d["current_condition"][0], d["weather"][0]
        text = ((c.get("lang_vi") or [{}])[0].get("value") or (c.get("weatherDesc") or [{}])[0].get("value") or "").strip()
        astro = (day.get("astronomy") or [{}])[0]
        return {"ok": True, "city": city, "temp": float(c["temp_C"]), "text": text[:1].upper() + text[1:],
                "code": WTTR_WMO.get(int(c.get("weatherCode") or 116), 2),
                "tmin": float(day["mintempC"]), "tmax": float(day["maxtempC"]),
                "hum": int(c.get("humidity") or 0), "wind": int(c.get("windspeedKmph") or 0),
                "rise": _hm_from_ampm(astro.get("sunrise", "")), "set": _hm_from_ampm(astro.get("sunset", ""))}


# --------------------------------------------------------------------------- tự chạy cùng Windows
STARTUP_DIR = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
STARTUP_VBS = os.path.join(STARTUP_DIR, "Ban dieu khien.vbs")


def python_exe():
    exe = sys.executable or "python.exe"
    if exe.lower().endswith("pythonw.exe"):
        alt = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(alt):
            exe = alt
    return exe


def autostart_on():
    return os.path.exists(STARTUP_VBS)


def set_autostart(on):
    if on:
        os.makedirs(STARTUP_DIR, exist_ok=True)
        script = os.path.join(APP_DIR, "ban_dieu_khien.py")
        vbs = ('Set sh = CreateObject("WScript.Shell")\r\n'
               'sh.CurrentDirectory = "%s"\r\n'
               'sh.Run """%s"" -X utf8 ""%s"" --im --khoi-dong", 0, False\r\n') % (APP_DIR, python_exe(), script)
        with open(STARTUP_VBS, "w", encoding="utf-16") as f:
            f.write(vbs)
    elif os.path.exists(STARTUP_VBS):
        os.remove(STARTUP_VBS)


# --------------------------------------------------------------------------- gói cài đặt cho máy khác
PACKAGE_FILES = ["ban_dieu_khien.py", "nguon_claude.py", "man_hinh.py", "chinh_am.py", "khay.py", "trang.html", "ket_noi.html", "canh_nen.js", "bluetooth_may.py",
                 "CAI_DAT.bat", "CHAY_BAN_DIEU_KHIEN.bat", "HUONG_DAN.txt"]


def ext_dir():
    """Thư mục tiện ích Chrome: trong thư mục chương trình (máy đã cài từ gói), hoặc cạnh nó (máy phát triển)."""
    for d in (os.path.join(APP_DIR, "tien_ich_chrome"), os.path.join(os.path.dirname(APP_DIR), "tien_ich_chrome")):
        if os.path.exists(os.path.join(d, "manifest.json")):
            return d
    return ""


def chrome_exe():
    exe = default_browser_exe()
    if exe and os.path.basename(exe).lower() == "chrome.exe":
        return exe
    for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("LOCALAPPDATA", "")):
        p = os.path.join(base, r"Google\Chrome\Application\chrome.exe")
        if base and os.path.exists(p):
            return p
    return ""


def build_package():
    import zipfile
    out_dir = os.path.join(os.path.expanduser("~"), "Downloads")
    if not os.path.isdir(out_dir):
        out_dir = os.path.expanduser("~")
    out = os.path.join(out_dir, "BanDieuKhien_cai_dat.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in PACKAGE_FILES:
            p = os.path.join(APP_DIR, name)
            if os.path.exists(p):
                z.write(p, "BanDieuKhien/" + name)
        ext = ext_dir()  # tiện ích Chrome lấy số liệu Claude
        if ext:
            for f in os.listdir(ext):
                fp = os.path.join(ext, f)
                if os.path.isfile(fp):
                    z.write(fp, "BanDieuKhien/tien_ich_chrome/" + f)
    subprocess.Popen(["explorer.exe", "/select,", out])
    return out, os.path.getsize(out)


# --------------------------------------------------------------------------- kết nối điện thoại
CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LIFE = 600  # giây


def _hash(tok):
    return hashlib.sha256(tok.encode("utf-8")).hexdigest()


def device_label(ua):
    ua = ua or ""
    os_name = "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else "Android" if "Android" in ua else \
        "Windows" if "Windows" in ua else "Mac" if "Mac OS" in ua else "Thiết bị"
    br = "Cốc Cốc" if "coc_coc" in ua.lower() else "Edge" if "Edg/" in ua else "Chrome" if ("Chrome" in ua or "CriOS" in ua) else \
        "Firefox" if "Firefox" in ua else "Safari" if "Safari" in ua else "trình duyệt"
    return os_name, br


class App:
    def __init__(self):
        self.cfg = load_cfg()
        self.stats = Stats()
        self.feeds = Feeds(self.cfg)
        import nguon_claude
        self.claude = nguon_claude.ClaudeState(self.cfg, os.path.join(CACHE_DIR, "claude_lich_su.json"),
                                               os.path.join(os.path.dirname(APP_DIR), "claude_meter_history.json"))
        self.codes = []  # [(mã, hạn)]
        self.fails = {}  # ip -> [thời điểm nhập sai]
        self.seen_save = 0
        self.seen_ips = set()
        self.dev_lock = threading.Lock()
        tiles = self.cfg.get("tiles") or []
        changed = False
        for i, t in enumerate(tiles):
            if t.get("kind") in ("url", "file", "folder") and t.get("target"):
                fixed = custom_tile(t["kind"], t["target"], t.get("name") or "", t.get("icon_custom") or "")
                if (fixed["kind"], fixed["target"], fixed["name"], fixed["spec"]) != (t.get("kind"), t.get("target"), t.get("name"), t.get("spec")):
                    tiles[i] = t = fixed
                    changed = True
            if t.get("spec"):
                t["icon"] = register_icon(tuple(t["spec"]))
        if changed:
            save_cfg(self.cfg)
        SAVE_HOOK[0] = lambda: save_cfg(self.cfg)
        self.bt = {"on": None, "devices": []}
        self.bt_wake = threading.Event()
        self._enriched = None
        self.eq = chinh_am.ChinhAm(self.cfg, lambda: save_cfg(self.cfg), log)
        if self.cfg.get("eq"):  # cài lại Equalizer APO thì config.txt mất dòng Include: ghi lại khi chạy
            threading.Thread(target=self.eq.write, daemon=True).start()

    def set_tile_icon(self, index, image):
        """Gắn ảnh riêng cho ô (ảnh vuông bo góc do trang làm sẵn), hoặc bỏ ảnh riêng khi image rỗng."""
        tiles = self.tiles()
        if not isinstance(index, int) or not 0 <= index < len(tiles):
            return {"ok": False, "error": "Không có ô này"}
        t = tiles[index]
        if not image:
            t.pop("icon_custom", None)
            if t.get("kind") == "app":
                a = _catalog["by_id"].get(hashlib.sha1((t.get("appid") or "").encode("utf-8")).hexdigest()[:10])
                spec = (a or {}).get("spec") or (["exe", t["win_exe"], 0] if t.get("win_exe") else None)
                t["spec"] = spec
                t["icon"] = register_icon(tuple(spec)) if spec else ""
            else:
                tiles[index] = custom_tile(t["kind"], t["target"], t.get("name") or "")
        else:
            m = re.match(r"data:image/[\w+.-]+;base64,(.+)$", str(image), re.S)
            if not m:
                return {"ok": False, "error": "Ảnh không đúng định dạng"}
            data = __import__("base64").b64decode(m.group(1))
            if len(data) > 3_000_000 or not image_type(data):
                return {"ok": False, "error": "Ảnh quá lớn hoặc không đọc được"}
            os.makedirs(CUSTOM_ICON_DIR, exist_ok=True)
            p = os.path.join(CUSTOM_ICON_DIR, hashlib.sha1(data).hexdigest()[:16] + ".png")
            with open(p, "wb") as f:
                f.write(data)
            t["icon_custom"] = p
            t["spec"] = ["png", p]
            t["icon"] = register_icon(tuple(t["spec"]))
        save_cfg(self.cfg)
        return {"ok": True, "tiles": tiles}

    def screen_diag(self):
        try:
            lap = man_hinh.laptop_info()
            mons = man_hinh.monitors()
            ext = [m for m in mons if m.get("kind") != "laptop"]
            return {"laptop": lap["pct"] is not None, "via": lap["via"], "why": lap["why"],
                    "ext_ok": sum(1 for m in ext if m["ok"]), "ext_bad": sum(1 for m in ext if not m["ok"])}
        except Exception as e:
            return {"laptop": False, "why": repr(e), "ext_ok": 0, "ext_bad": 0}

    def bt_loop(self):
        import bluetooth_may
        while True:
            try:
                self.bt = bluetooth_may.state()
            except Exception as e:
                log("Lỗi đọc Bluetooth: %r" % e)
            self.bt_wake.wait(30)
            self.bt_wake.clear()

    def bt_public(self):
        return {"on": self.bt.get("on"), "devices": [dict(d, battery=d["battery"] if d["connected"] else None)
                                                    for d in self.bt.get("devices") or []]}

    def bt_action(self, b):
        import bluetooth_may
        if b.get("settings"):
            start_visible("ms-settings:bluetooth")
            return {"ok": True}
        if b.get("on") is not None:
            ok = bluetooth_may.set_radio(bool(b["on"]))
            self.bt["on"] = bool(b["on"]) if ok else self.bt.get("on")
            threading.Timer(1.5, self.bt_wake.set).start()
            return {"ok": ok, "error": None if ok else "Windows không cho đổi Bluetooth"}
        if b.get("id"):
            ok = bluetooth_may.connect(str(b["id"]), bool(b.get("connect")))
            for t in (3, 8):
                threading.Timer(t, self.bt_wake.set).start()
            if not ok:
                start_visible("ms-settings:bluetooth")
                return {"ok": False, "error": "Thiết bị này phải bấm Kết nối trên máy tính · đã mở cài đặt Bluetooth"}
            return {"ok": True}
        return {"ok": False}

    # ---- mã kết nối
    def pair_code(self):
        now = time.time()
        self.codes = [c for c in self.codes if c[1] > now - 120]  # giữ mã cũ thêm 2 phút
        if not self.codes or self.codes[-1][1] - now < 5:
            code = "".join(random.SystemRandom().choice(CODE_CHARS) for _ in range(8))
            self.codes.append((code, now + CODE_LIFE))
        return self.codes[-1]

    def pair_url(self):
        code, _ = self.pair_code()
        # đường link ngắn, không có ? và = để máy quét QR đời cũ (iPad iOS 12) đọc không sai
        return "http://%s:%s/k/%s" % (lan_ip(), self.cfg["port"], code)

    def try_pair(self, ip, code, pin, name, ua):
        now = time.time()
        f = [t for t in self.fails.get(ip, []) if t > now - 300]
        if len(f) >= 8:
            return None, "Nhập sai quá nhiều lần, chờ 5 phút rồi thử lại"
        ok = False
        if code:
            code = code.strip().upper().replace("-", "")
            ok = any(c == code and exp + 120 > now for c, exp in self.codes)
        if not ok and pin:
            ok = str(pin).strip() == str(self.cfg["pin"])
        if not ok:
            log("Kết nối sai mã từ %s" % ip)
            f.append(now)
            self.fails[ip] = f
            return None, "Mã không đúng hoặc đã hết hạn"
        tok = hashlib.sha256(os.urandom(32)).hexdigest()
        os_name, br = device_label(ua)
        kind = "Máy tính bảng" if os_name == "iPad" else "Điện thoại"
        dev = {"id": tok[:10], "hash": _hash(tok), "name": (name or "").strip()[:40] or ("%s %s" % (kind, os_name)),
               "os": os_name, "browser": br, "ip": ip, "created": int(now), "last": int(now)}
        with self.dev_lock:
            devs = self.cfg.setdefault("devices", [])
            # cùng máy kết nối lại -> thay bản cũ, giữ tên đã đặt
            old = [d for d in devs if d.get("ip") == ip and d.get("os") == os_name and d.get("browser") == br]
            if old and not (name or "").strip():
                dev["name"] = old[-1]["name"]
            self.cfg["devices"] = [d for d in devs if d not in old] + [dev]
            save_cfg(self.cfg)
        log("Đã kết nối thiết bị mới: %s (%s)" % (dev["name"], ip))
        return tok, dev

    def device_for(self, tok, ip):
        if not tok:
            return None
        h = _hash(tok)
        for d in self.cfg.get("devices") or []:
            if d.get("hash") == h:
                now = time.time()
                d["last"], d["ip"] = int(now), ip
                if now - self.seen_save > 60:
                    self.seen_save = now
                    with self.dev_lock:
                        save_cfg(self.cfg)
                return d
        return None

    def devices_public(self):
        now = time.time()
        return [{"id": d["id"], "name": d["name"], "os": d.get("os"), "browser": d.get("browser"), "ip": d.get("ip"),
                 "online": now - d.get("last", 0) < 15, "last": d.get("last")} for d in self.cfg.get("devices") or []]

    # ---- ô ứng dụng
    def tiles(self):
        if self.cfg.get("tiles") is None and _catalog["ready"]:
            self.cfg["tiles"] = default_tiles()
            save_cfg(self.cfg)
        tiles = self.cfg.get("tiles") or []
        if _catalog["ready"] and self._enriched is not _catalog["apps"]:
            self._enriched = _catalog["apps"]
            changed = False
            for t in tiles:
                if t.get("kind") != "app" or not t.get("appid"):
                    continue
                a = _catalog["by_id"].get(hashlib.sha1(t["appid"].encode("utf-8")).hexdigest()[:10])
                if not a:
                    continue
                if a.get("dir") and not t.get("dir"):
                    t["dir"] = a["dir"]
                    changed = True
                if t.get("exe") != a.get("exe"):  # lối tắt chỉ mượn Explorer / trình duyệt -> không nhận cửa sổ theo tệp chạy
                    t["exe"] = a.get("exe")
                    changed = True
                if not t.get("icon_custom") and a.get("spec") and (not t.get("spec") or (t.get("spec") or [""])[0] != a["spec"][0]):
                    t["spec"], t["icon"] = a["spec"], a["icon"]
                    changed = True
            if changed:
                save_cfg(self.cfg)
        return tiles

    def screen(self, fresh=False):
        if fresh or not getattr(self, "_screen", None):
            self._screen = self._read_screen()
        return self._screen

    def screen_loop(self):
        while True:
            try:
                self._screen = self._read_screen()
            except Exception as e:
                log("Lỗi đọc màn hình: %r" % e)
            time.sleep(3)

    def _read_screen(self):
        try:
            mons = man_hinh.monitors()
        except Exception:
            mons = []
        try:
            night = man_hinh.night_light()
        except Exception:
            night = None
        return {"monitors": mons, "night": night}

    def live(self):
        wins = list_windows()
        tstate = []
        tiles = self.tiles()
        for t in tiles:
            m = tile_windows(t, wins, tiles)
            tstate.append({"open": len(m), "fg": any(w["fg"] for w in m), "min": bool(m) and all(w["min"] for w in m)})
        groups = {}
        for w in wins:
            k = (w["exe"] or "").lower()
            if not k or k.endswith("\\applicationframehost.exe"):
                continue
            g = groups.get(k)
            if not g:
                name, icon = exe_display(w["exe"])
                g = groups[k] = {"key": k, "name": name, "icon": icon, "count": 0, "fg": False, "title": w["title"]}
            g["count"] += 1
            g["fg"] = g["fg"] or w["fg"]
        try:
            vol = audio_state()
        except Exception as e:
            log("Lỗi âm thanh: %r" % e)
            vol = {"level": 0, "mute": False, "device": "Không đọc được âm thanh", "apps": []}
        vol["mic_mute"] = mic_mute()
        try:
            vol["inputs"] = list_inputs()
        except Exception:
            vol["inputs"] = []
        try:
            eq = self.eq.public(vol.get("outputs") or [])
        except Exception as e:
            log("Lỗi đọc chỉnh âm: %r" % e)
            eq = None
        return {"sys": self.stats.snapshot(), "vol": vol, "running": list(groups.values()), "tiles": tstate,
                "weather": self.feeds.weather, "claude": self.claude.snapshot(), "screen": self.screen(),
                "now": int(time.time() * 1000), "scene": self.cfg.get("scene", "hills"), "bt": self.bt_public(),
                "desk": any(w["hwnd"] in DESK_HIDDEN and w["min"] for w in wins), "eq": eq,
                # dấu của danh sách ô: đổi ô trên trang máy tính -> điện thoại thấy dấu khác và tải lại ô
                "tiles_sig": hashlib.sha1(json.dumps([[t.get("name"), t.get("icon"), t.get("kind"), t.get("target")] for t in tiles],
                                                     ensure_ascii=False).encode("utf-8")).hexdigest()[:12]}

    def prefs(self):
        return {"tab_order": self.cfg.get("tab_order"), "clock_page": self.cfg.get("clock_page", 0),
                "cities": self.cfg["cities"], "city": self.cfg["city"], "scene": self.cfg.get("scene", "hills")}

    def pc_status(self):
        code, exp = self.pair_code()
        c = self.claude.snapshot()
        return {"addr": "%s:%s" % (lan_ip(), self.cfg["port"]), "url": self.pair_url(), "code_left": max(0, int(exp - time.time())),
                "pin": self.cfg["pin"], "devices": self.devices_public(), "autostart": autostart_on(),
                "open_on_start": self.cfg.get("open_on_start", True), "city": self.cfg["city"],
                "city_auto": bool(self.cfg.get("city_auto")), "ext_dir": ext_dir(), "has_chrome": bool(chrome_exe()), "screen_diag": self.screen_diag(), "scene": self.cfg.get("scene", "hills"),
                "weather": self.feeds.weather,
                "claude": {"ok": c.get("ok"), "source": c.get("source"), "updated": c.get("updated"), "error": c.get("error"),
                           "has_code": bool(self.cfg.get("use_claude_code", True)), "has_key": bool(self.cfg.get("session_key"))}}


DESK_HIDDEN = []  # cửa sổ vừa bị nút "màn hình chính" thu nhỏ, theo thứ tự trên -> dưới


def toggle_desktop():
    """Chạm lần 1: thu nhỏ hết cửa sổ, hiện màn hình chính. Chạm lần 2: mở lại đúng các cửa sổ đó, giữ thứ tự trước - sau."""
    wins = list_windows()
    by = {w["hwnd"]: w for w in wins}
    back = [h for h in DESK_HIDDEN if h in by and by[h]["min"]]
    if back:
        del DESK_HIDDEN[:]
        for h in reversed(back):  # mở cửa sổ dưới cùng trước, cửa sổ trên cùng sau để nó nằm trên
            user32.ShowWindow(h, 9)  # SW_RESTORE
        focus_window(back[0])
        return {"ok": True, "did": "restore", "count": len(back)}
    shown = [w["hwnd"] for w in wins if not w["min"]]
    del DESK_HIDDEN[:]
    DESK_HIDDEN.extend(shown)
    for h in shown:
        user32.ShowWindow(h, 6)  # SW_MINIMIZE
    return {"ok": True, "did": "minimize", "count": len(shown)}


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, ctype, body, extra=None):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store" if "json" in ctype or "html" in ctype else "max-age=86400")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False))

        def _local(self):
            return self.client_address[0] in ("127.0.0.1", "::1")

        def _authed(self):
            return self._local() or app.device_for(self.headers.get("X-Dev", ""), self.client_address[0]) is not None

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 2_000_000:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

        def _file(self, name):
            with open(os.path.join(APP_DIR, name), "r", encoding="utf-8") as f:
                html = f.read()
            if "<!--CANH_NEN-->" in html:
                try:
                    with open(os.path.join(APP_DIR, "canh_nen.js"), "r", encoding="utf-8") as f:
                        html = html.replace("<!--CANH_NEN-->", "<script>\n" + f.read() + "\n</script>")
                except OSError:
                    pass
            return self._send(200, "text/html; charset=utf-8", html)

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            try:
                if path in ("/", "/index.html") or re.match(r"^/k/[A-Za-z0-9]{4,12}", path):
                    ip = self.client_address[0]
                    if ip not in ("127.0.0.1", "::1") and ip not in app.seen_ips:
                        app.seen_ips.add(ip)
                        log("Trang được mở từ %s · %s" % (ip, (self.headers.get("User-Agent") or "?")[:160]))
                    return self._file("trang.html")
                if path in ("/ket-noi", "/setup"):
                    if not self._local():
                        return self._send(403, "text/plain; charset=utf-8", "Trang này chỉ mở được trên chính máy tính.")
                    return self._file("ket_noi.html")
                if path.startswith("/icon/") and path.endswith(".png"):
                    p = icon_file(path[6:-4])
                    if not p:
                        return self._send(404, "text/plain", "")
                    with open(p, "rb") as f:
                        data = f.read()
                    return self._send(200, image_type(data) or "image/png", data)
                if path == "/api/pc":
                    if not self._local():
                        return self._json({"error": "local"}, 403)
                    return self._json(app.pc_status())
                if path.startswith("/api/"):
                    if not self._authed():
                        return self._json({"error": "pin"}, 401)
                    if path == "/api/live":
                        return self._json(app.live())
                    if path == "/api/config":
                        return self._json(dict(app.prefs(), tiles=app.tiles(), apps_ready=_catalog["ready"]))
                    if path == "/api/apps":
                        if "refresh=1" in self.path:
                            threading.Thread(target=refresh_catalog, daemon=True).start()
                        return self._json({"ready": _catalog["ready"], "busy": _catalog["busy"],
                                           "web": [{"name": e[0], "url": e[1], "icon": register_icon(("url", e[1]))} for e in WEB_APPS],
                                           "apps": [{"id": a["id"], "name": a["name"], "icon": a["icon"], "exe": a["exe"] or a["pkg"]}
                                                    for a in _catalog["apps"]]})
                return self._send(404, "text/plain; charset=utf-8", "Không có trang này")
            except Exception as e:
                log("GET %s lỗi: %r" % (path, e))
                return self._json({"error": str(e)}, 500)

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            try:
                b = self._body()
                ip = self.client_address[0]
                # --- không cần đăng nhập
                if path == "/api/pair":
                    tok, info = app.try_pair(ip, b.get("code"), b.get("pin"), b.get("name"), self.headers.get("User-Agent", ""))
                    if not tok:
                        return self._json({"ok": False, "error": info}, 403)
                    return self._json({"ok": True, "token": tok, "name": info["name"]})
                if path == "/api/push":  # tiện ích Chrome gửi số liệu Claude (chỉ từ chính máy này)
                    if not self._local():
                        return self._json({"error": "local"}, 403)
                    if not isinstance(b, dict) or "five_hour" not in b:
                        return self._json({"error": "thiếu five_hour"}, 400)
                    app.claude.push(b)
                    return self._json({"ok": True})
                # --- chỉ trên máy tính
                if path.startswith("/api/pc/"):
                    if not self._local():
                        return self._json({"error": "local"}, 403)
                    return self._json(pc_action(app, path[8:], b))
                if not self._authed():
                    return self._json({"error": "pin"}, 401)
                # --- điện thoại đã kết nối
                if path in ("/api/tap", "/api/close"):
                    tiles = app.tiles()
                    i = int(b.get("index", -1))
                    if not 0 <= i < len(tiles):
                        return self._json({"ok": False}, 400)
                    return self._json(tap_tile(tiles[i], tiles) if path == "/api/tap" else close_tile(tiles[i], tiles))
                if path == "/api/mic":
                    return self._json({"ok": True, "mute": mic_mute(bool(b.get("mute")))})
                if path == "/api/bt":
                    return self._json(app.bt_action(b))
                if path == "/api/desktop":
                    return self._json(toggle_desktop())
                if path == "/api/focus":
                    key = (b.get("key") or "").lower()
                    wins = [w for w in list_windows() if (w["exe"] or "").lower() == key]
                    if not wins:
                        return self._json({"ok": False})
                    if any(w["fg"] for w in wins):
                        minimize_window(next(w for w in wins if w["fg"])["hwnd"])
                        return self._json({"ok": True, "did": "minimize"})
                    return self._json({"ok": focus_window(wins[0]["hwnd"]), "did": "focus"})
                if path == "/api/vol":
                    set_master(level=b.get("level"), delta=b.get("delta"), mute=b.get("mute"))
                    return self._json({"ok": True})
                if path in ("/api/output", "/api/input"):
                    try:
                        set_output(str(b.get("id") or ""))
                        return self._json({"ok": True})
                    except Exception as e:
                        log("Lỗi đổi đầu ra âm thanh: %r" % e)
                        try:
                            start_visible("ms-settings:sound")
                        except OSError:
                            pass
                        return self._json({"ok": False, "error": "Không tự đổi được, đã mở cài đặt Âm thanh trên máy tính"})
                if path == "/api/eq":
                    try:
                        outs = list_outputs()
                    except Exception:
                        outs = []
                    return self._json(app.eq.set(b, outs))
                if path == "/api/appvol":
                    set_app_volume(b.get("key") or "", level=b.get("level"), mute=b.get("mute"))
                    return self._json({"ok": True})
                if path == "/api/screen":
                    if b.get("delta") is not None:
                        mons = man_hinh.monitors(max_age=30)
                        for m in mons:
                            if m.get("ok") and (b.get("which") is None or m["i"] == b.get("which")):
                                man_hinh.set_brightness(m["pct"] + int(b["delta"]), m["i"])
                    else:
                        man_hinh.set_brightness(b.get("pct", 100), b.get("which"))
                    return self._json({"ok": True, "screen": app.screen(fresh=True)})
                if path == "/api/night":
                    if b.get("settings"):
                        man_hinh.open_night_light_settings()
                        return self._json({"ok": True})
                    try:
                        ok = man_hinh.set_night_light(bool(b.get("on")))
                    except Exception as e:
                        log("Lỗi bật/tắt ánh sáng ban đêm: %r" % e)
                        ok = False
                    if not ok:
                        man_hinh.open_night_light_settings()
                        return self._json({"ok": False, "error": "Không tự đổi được, đã mở cài đặt Ánh sáng ban đêm trên máy tính"})
                    return self._json({"ok": True, "screen": app.screen(fresh=True)})
                if path == "/api/tiles":
                    new = []
                    for t in b.get("tiles") or []:
                        if t.get("kind") == "app" and t.get("app"):
                            a = _catalog["by_id"].get(t["app"])
                            if a:
                                new.append(tile_from_app(a))
                                continue
                        if t.get("kind") == "app" and t.get("appid"):
                            n = {k: t.get(k) for k in ("kind", "name", "appid", "exe", "pkg", "lnk", "dir", "win_exe", "icon", "spec")}
                            if custom_icon_ok(t.get("icon_custom")):
                                n["icon_custom"] = t["icon_custom"]
                                n["spec"] = ["png", t["icon_custom"]]
                                n["icon"] = register_icon(tuple(n["spec"]))
                            new.append(n)
                        elif t.get("kind") in ("url", "file", "folder") and t.get("target"):
                            new.append(custom_tile(t["kind"], str(t["target"]), t.get("name") or "", t.get("icon_custom") or ""))
                    app.cfg["tiles"] = new
                    save_cfg(app.cfg)
                    return self._json({"ok": True, "tiles": new})
                if path == "/api/tile_icon":
                    return self._json(app.set_tile_icon(b.get("index"), b.get("image")))
                if path == "/api/prefs":
                    if isinstance(b.get("tab_order"), list):
                        app.cfg["tab_order"] = [str(x) for x in b["tab_order"]][:10]
                    if b.get("clock_page") in (0, 1):
                        app.cfg["clock_page"] = b["clock_page"]
                    if isinstance(b.get("cities"), list) and len(b["cities"]) == 5:
                        app.cfg["cities"] = [[str(c[0])[:20], str(c[1])[:40]] for c in b["cities"]]
                    save_cfg(app.cfg)
                    return self._json(dict(ok=True, **app.prefs()))
                return self._json({"error": "không có lệnh này"}, 404)
            except Exception as e:
                log("POST %s lỗi: %r" % (path, e))
                return self._json({"ok": False, "error": str(e)}, 500)
    return H


PICK_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$owner=New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false;WindowState='Minimized'}
$owner.Show(); $owner.Activate()
if('%s' -eq 'file'){ $d=New-Object System.Windows.Forms.OpenFileDialog; $d.Title='Chọn tệp cho ô'; if($d.ShowDialog($owner) -eq 'OK'){ $d.FileName } }
else { $d=New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description='Chọn thư mục cho ô'; if($d.ShowDialog($owner) -eq 'OK'){ $d.SelectedPath } }
$owner.Close()
"""


def pick_path(is_file):
    """Mở hộp chọn thư mục / tệp của Windows ngay trên máy tính, trả về đường dẫn (rỗng nếu bấm Huỷ)."""
    enc = __import__("base64").b64encode((PICK_PS % ("file" if is_file else "folder")).encode("utf-16-le")).decode()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                           capture_output=True, timeout=600, creationflags=NO_WINDOW)
        return r.stdout.decode("utf-8", "ignore").strip().splitlines()[-1].strip() if r.stdout.strip() else ""
    except Exception as e:
        log("Lỗi hộp chọn: %r" % e)
        return ""


def pc_action(app, name, b):
    """Các nút trên trang máy tính (localhost)."""
    if name == "autostart":
        set_autostart(bool(b.get("on")))
    elif name == "open_on_start":
        app.cfg["open_on_start"] = bool(b.get("on"))
        save_cfg(app.cfg)
    elif name == "rename":
        for d in app.cfg.get("devices") or []:
            if d["id"] == b.get("id"):
                d["name"] = (b.get("name") or "").strip()[:40] or d["name"]
        save_cfg(app.cfg)
    elif name == "remove":
        app.cfg["devices"] = [d for d in app.cfg.get("devices") or [] if d["id"] != b.get("id")]
        save_cfg(app.cfg)
    elif name == "new_pin":
        app.cfg["pin"] = "%06d" % random.SystemRandom().randrange(1000000)
        app.cfg["devices"] = []
        app.codes = []
        save_cfg(app.cfg)
    elif name == "session_key":
        import nguon_claude
        app.cfg["session_key"] = nguon_claude.clean_key(b.get("key"))
        save_cfg(app.cfg)
        app.claude.wake.set()
    elif name == "city":
        city = (b.get("city") or "").strip()
        if city:
            app.cfg["city"] = city
            app.cfg["city_auto"] = False  # đã tự gõ thành phố: không tự định vị nữa
            save_cfg(app.cfg)
            app.feeds.place = None
            app.feeds.wake.set()
    elif name == "city_auto":
        app.cfg["city_auto"] = bool(b.get("on"))
        save_cfg(app.cfg)
        if app.cfg["city_auto"]:
            app.feeds.relocate()
    elif name == "scene":
        if b.get("scene") in ("city", "suburb", "hills"):
            app.cfg["scene"] = b["scene"]
            save_cfg(app.cfg)
    elif name == "package":
        out, size = build_package()
        return {"ok": True, "path": out, "size": size}
    elif name == "pick":
        return {"ok": True, "path": pick_path(b.get("kind") == "file")}
    elif name == "open_ext":
        start_visible(ext_dir() or APP_DIR)
    elif name == "open_chrome_ext":
        exe = chrome_exe()
        if not exe:
            return {"ok": False, "error": "Không thấy Chrome trên máy này"}
        subprocess.Popen([exe, "chrome://extensions/"])
    return dict(ok=True, **app.pc_status())


class Server(ThreadingHTTPServer):
    """Chỉ cho một bản chạy trên cổng (Windows mặc định cho 2 chương trình dùng chung cổng)."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def open_browser(url):
    import webbrowser
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main():
    os.makedirs(ICON_DIR, exist_ok=True)
    load_catalog_cache()
    app = App()
    port = int(app.cfg["port"])
    first_run = not os.path.exists(CFG_PATH)
    try:
        srv = Server(("0.0.0.0", port), make_handler(app))
    except OSError as e:
        log("Cổng %s đang bận: %r" % (port, e))
        if "--khoi-dong" not in sys.argv:
            open_browser("http://localhost:%s/ket-noi" % port)
        return
    if first_run or "--cai-dat" in sys.argv:
        save_cfg(app.cfg)
        if "--cai-dat" in sys.argv or first_run:
            try:
                set_autostart(True)
            except Exception as e:
                log("Không bật được tự chạy: %r" % e)
    threading.Thread(target=refresh_catalog, daemon=True).start()
    threading.Thread(target=prefetch_web_icons, daemon=True).start()
    threading.Thread(target=app.stats.loop, daemon=True).start()
    threading.Thread(target=app.feeds.weather_loop, daemon=True).start()
    threading.Thread(target=app.claude.loop, daemon=True).start()
    threading.Thread(target=app.bt_loop, daemon=True).start()
    threading.Thread(target=app.screen_loop, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log("Bàn điều khiển chạy ở http://%s:%s" % (lan_ip(), port))
    url = "http://localhost:%s/ket-noi" % port
    at_boot = "--khoi-dong" in sys.argv
    # Bật máy: mở trang kết nối nếu đang bật "Mở trang kết nối khi bật máy". Chạy tay: luôn mở.
    if "--khong-mo" not in sys.argv and (not at_boot or app.cfg.get("open_on_start", True)):
        threading.Timer(3 if at_boot else 1.5, lambda: open_browser(url)).start()

    import khay

    def tip():
        n = sum(1 for d in app.devices_public() if d["online"])
        return "Bàn điều khiển · %s\n%d điện thoại đang kết nối" % (lan_ip() + ":" + str(port), n)

    def menu():
        return [(1, "Mở trang kết nối điện thoại", False), (2, "Mở bàn điều khiển trên máy này", False), None,
                (3, "Tự chạy cùng Windows", autostart_on()), (4, "Mở trang kết nối khi bật máy", app.cfg.get("open_on_start", True)),
                None, (99, "Thoát bàn điều khiển", False)]

    def pick(cmd):
        if cmd == 1:
            open_browser(url)
        elif cmd == 2:
            open_browser("http://localhost:%s/" % port)
        elif cmd == 3:
            set_autostart(not autostart_on())
        elif cmd == 4:
            app.cfg["open_on_start"] = not app.cfg.get("open_on_start", True)
            save_cfg(app.cfg)
    menu.pick = pick
    try:
        khay.run_tray(os.path.join(CACHE_DIR, "ban_dieu_khien.ico"), tip, menu, lambda: open_browser(url))
    except Exception as e:
        log("Không tạo được biểu tượng khay: %r" % e)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
