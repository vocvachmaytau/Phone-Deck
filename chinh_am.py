# -*- coding: utf-8 -*-
"""Tab "Chỉnh âm": EQ 10 dải, mỗi đầu ra âm thanh (loa Bluetooth, tai nghe, loa máy...) nhớ kiểu riêng.

Âm thanh được chỉnh bằng Equalizer APO (phần mềm miễn phí, mã nguồn mở) chạy trong Windows:
chương trình ghi tệp ban_dieu_khien_eq.txt vào thư mục cấu hình của Equalizer APO và thêm một dòng
"Include:" vào config.txt. Mỗi đầu ra có một khối "Device: {GUID}" riêng nên đổi loa là tự đổi kiểu âm.
"""
import os
import re
import threading
import time

try:
    import winreg
except ImportError:  # chạy thử trên máy không phải Windows
    winreg = None

FREQS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
# Q 1.41 (khoảng 1 quãng tám) cho 10 dải cách nhau 1 quãng tám: các dải nối liền nhau, không bị lõm giữa hai dải
Q = 1.41
PRESETS = {
    "game":      [3, 2, 0, -1, -2, 0, 3, 5, 4, 2],     # rõ tiếng bước chân, súng (2–8 kHz), bass vừa phải
    "house":     [8, 7, 4, 1, -2, -1, 2, 4, 5, 4],     # bass dày, treble sáng
    "authentic": [1, 1, 0, 0, 0, 0, 0, 1, 1, 1],      # gần như nguyên bản, chỉ thêm chút ấm và thoáng
    "pop":       [-1, 2, 4, 4, 2, 0, -1, 0, 2, 2],     # giọng hát nổi, bass gọn
    "cinema":    [6, 5, 2, 0, -1, 1, 3, 3, 2, 1],      # xem phim: tiếng nổ, nhạc nền sâu; lời thoại rõ (1–4 kHz)
    "dem":       [-8, -7, -5, -2, 0, 1, 2, 1, -1, -3],  # ban đêm: cắt bass, nâng nhẹ giọng nói
}
ORDER = ["game", "house", "authentic", "pop", "cinema", "dem", "custom"]
EAPO_CLSID = "{EACD2258-FCAC-4FF4-B36D-419E924A6D79}"
OUR_FILE = "ban_dieu_khien_eq.txt"
INCLUDE_LINE = "Include: " + OUR_FILE


def _clamp_gains(g):
    try:
        g = [int(round(float(x))) for x in g][:10]
    except (TypeError, ValueError):
        return None
    if len(g) != 10:
        return None
    return [max(-12, min(12, x)) for x in g]


def device_guid(dev_id):
    """'{0.0.0.00000000}.{a1b2...}' (mã đầu ra của Windows) -> '{a1b2...}'."""
    m = re.search(r"\}\.(\{[0-9a-fA-F-]{36}\})$", dev_id or "")
    return m.group(1).lower() if m else ""


def _reg_str(root, path, name):
    if not winreg:
        return ""
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as k:
                v = winreg.QueryValueEx(k, name)[0]
                if v:
                    return str(v)
        except OSError:
            continue
    return ""


def apo_paths():
    """(thư mục cài, thư mục cấu hình) của Equalizer APO, hoặc ("", "") nếu chưa cài."""
    if not winreg:
        return "", ""
    inst = _reg_str(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EqualizerAPO", "InstallPath")
    conf = _reg_str(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EqualizerAPO", "ConfigPath")
    if not inst:
        pf = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files"
        guess = os.path.join(pf, "EqualizerAPO")
        if os.path.isdir(guess):
            inst = guess
    if inst and not conf:
        conf = os.path.join(inst, "config")
    if inst and not os.path.isdir(inst):
        return "", ""
    return inst, conf


def apo_on_device(dev_id):
    """Equalizer APO đã được gắn vào đầu ra này chưa (tick trong Configurator). None = không đọc được."""
    if not winreg:
        return None
    guid = device_guid(dev_id)
    if not guid:
        return None
    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\%s\FxProperties" % guid
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            i = 0
            while True:
                try:
                    _, val, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                i += 1
                if isinstance(val, str) and EAPO_CLSID.lower() in val.lower():
                    return True
                if isinstance(val, list) and any(EAPO_CLSID.lower() in str(x).lower() for x in val):
                    return True
        return False
    except OSError:
        return False


def render(devices):
    """Nội dung tệp cấu hình cho Equalizer APO từ {mã đầu ra: kiểu âm}."""
    out = ["# Tệp này do Bàn điều khiển tự tạo (tab Chỉnh âm trên điện thoại). Đừng sửa tay, sẽ bị ghi đè.", ""]
    for dev_id, d in sorted(devices.items()):
        guid = device_guid(dev_id)
        g = d.get("gains") or [0] * 10
        if not guid or d.get("bypass") or not any(g):
            continue
        out.append("# " + (d.get("name") or guid))
        out.append("Device: " + guid)
        # hạ trước mức to nhất của các dải tăng để không vỡ tiếng (giống "chống vỡ tiếng")
        out.append("Preamp: %.1f dB" % -(max(0, max(g)) + 0.5 if max(g) > 0 else 0))
        for i, (f, x) in enumerate(zip(FREQS, g), 1):
            if x:
                out.append("Filter %d: ON PK Fc %d Hz Gain %.1f dB Q %.2f" % (i, f, x, Q))
        out.append("Device: all")
        out.append("")
    return "\n".join(out) + "\n"


class ChinhAm:
    def __init__(self, cfg, save, log):
        self.cfg, self.save, self.log = cfg, save, log
        self.cfg.setdefault("eq", {})
        self.lock = threading.Lock()
        self._apo = {"t": 0}
        self._dev_apo = {}  # mã đầu ra -> (lúc đọc, có / không)
        self.last_error = ""
        self._written = None

    # ---------- trạng thái
    def apo(self, max_age=15):
        if time.time() - self._apo["t"] > max_age:
            inst, conf = apo_paths()
            self._apo = {"t": time.time(), "installed": bool(inst), "dir": inst, "config": conf}
        return self._apo

    def dev(self, dev_id):
        d = self.cfg["eq"].get(dev_id)
        if not isinstance(d, dict):
            d = {}
        d.setdefault("preset", "authentic")
        if _clamp_gains(d.get("gains") or []) is None:
            d["gains"] = list(PRESETS.get(d["preset"], PRESETS["authentic"]))
        if _clamp_gains(d.get("custom") or []) is None:
            d["custom"] = list(d["gains"])
        d.setdefault("bypass", False)
        return d

    def _apo_on(self, dev_id):
        t, v = self._dev_apo.get(dev_id, (0, None))
        if time.time() - t > 10:
            v = apo_on_device(dev_id)
            self._dev_apo[dev_id] = (time.time(), v)
        return v

    def public(self, outputs):
        a = self.apo()
        if a["installed"] and self._written is None and self.cfg["eq"] and not self.last_error:
            threading.Thread(target=self.write, daemon=True).start()  # vừa cài Equalizer APO: ghi kiểu âm đã chỉnh
            self._written = ""
        devs = {}
        for o in outputs or []:
            d = self.dev(o["id"])
            devs[o["id"]] = {"preset": d["preset"], "gains": d["gains"], "custom": d["custom"], "bypass": d["bypass"],
                             "apo": self._apo_on(o["id"]) if a["installed"] else False}
        return {"installed": a["installed"], "error": self.last_error, "presets": PRESETS, "order": ORDER, "dev": devs}

    # ---------- đổi kiểu âm
    def set(self, b, outputs):
        dev_id = str(b.get("id") or "")
        names = {o["id"]: o["name"] for o in outputs or []}
        if b.get("setup"):
            return self.setup(b["setup"], dev_id)
        if dev_id not in names and dev_id not in self.cfg["eq"]:
            return {"ok": False, "error": "Không thấy đầu ra này"}
        with self.lock:
            d = self.dev(dev_id)
            if b.get("preset") in ORDER:
                d["preset"] = b["preset"]
                if d["preset"] != "custom" and "gains" not in b:
                    d["gains"] = list(PRESETS[d["preset"]])
                elif d["preset"] == "custom" and "gains" not in b:
                    d["gains"] = list(d["custom"])
            g = _clamp_gains(b.get("gains")) if "gains" in b else None
            if g is not None:
                d["gains"] = g
                if d["preset"] != "custom" and g != PRESETS.get(d["preset"]):
                    d["preset"] = "custom"  # chỉnh tay -> tự vào ô Tùy chỉnh
                if d["preset"] == "custom":
                    d["custom"] = list(g)
            if "bypass" in b:
                d["bypass"] = bool(b["bypass"])
            d["name"] = names.get(dev_id, d.get("name", ""))
            self.cfg["eq"][dev_id] = d
            self.save()
            ok = self.write()
        res = {"ok": True, "dev": {"preset": d["preset"], "gains": d["gains"], "custom": d["custom"], "bypass": d["bypass"]}}
        if not ok:
            res["warn"] = self.last_error
        return res

    def write(self):
        """Ghi tệp cấu hình cho Equalizer APO. False nếu chưa cài hoặc không ghi được."""
        a = self.apo(max_age=0)
        if not a["installed"] or not a["config"]:
            self.last_error = "Máy tính chưa cài Equalizer APO"
            return False
        text = render(self.cfg["eq"])
        try:
            os.makedirs(a["config"], exist_ok=True)
            p = os.path.join(a["config"], OUR_FILE)
            if text != self._written or not os.path.exists(p):
                tmp = p + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, p)
                self._written = text
            main = os.path.join(a["config"], "config.txt")
            cur = ""
            if os.path.exists(main):
                with open(main, "r", encoding="utf-8-sig", errors="replace") as f:
                    cur = f.read()
            if not re.search(r"^\s*Include:\s*" + re.escape(OUR_FILE) + r"\s*$", cur, re.M | re.I):
                # lần đầu: tắt tệp ví dụ mẫu đi kèm Equalizer APO để nó không chồng lên kiểu âm của mình
                cur = re.sub(r"^(\s*Include:\s*example\.txt\s*)$", r"# \1  (Bàn điều khiển tắt ví dụ mẫu)", cur, flags=re.M | re.I)
                tmp = main + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(cur + ("" if not cur or cur.endswith("\n") else "\n") + INCLUDE_LINE + "\n")
                os.replace(tmp, main)
            self.last_error = ""
            return True
        except PermissionError:
            self.last_error = "Không có quyền ghi vào thư mục cấu hình Equalizer APO"
        except OSError as e:
            self.last_error = "Không ghi được cấu hình Equalizer APO: %s" % e
        self.log("Chỉnh âm: " + self.last_error)
        return False

    def setup(self, what, dev_id=""):
        """Mở trên máy tính: trang tải Equalizer APO, hoặc Configurator để bật cho loa / tai nghe."""
        a = self.apo(max_age=0)
        try:
            if what == "configurator" and a["installed"]:
                exe = os.path.join(a["dir"], "Configurator.exe")
                if os.path.exists(exe):
                    os.startfile(exe)
                    self._dev_apo.clear()
                    return {"ok": True, "msg": "Đã mở Configurator trên máy tính: tích loa / tai nghe rồi bấm OK"}
            os.startfile("https://sourceforge.net/projects/equalizerapo/files/latest/download")
            return {"ok": True, "msg": "Đã mở trang tải Equalizer APO trên máy tính"}
        except OSError as e:
            return {"ok": False, "error": "Không mở được: %s" % e}
