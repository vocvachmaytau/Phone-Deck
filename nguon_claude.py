# -*- coding: utf-8 -*-
"""Số liệu hạn mức Claude (chuyển từ Claude Meter sang): Claude Code, tiện ích Chrome, sessionKey."""
import datetime as dt
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
SHORT_DAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
PUSH_FRESH = 300  # giây: số liệu từ tiện ích Chrome còn coi là mới


class SourceError(Exception):
    pass


def clean_key(raw):
    k = (raw or "").strip().strip('"').strip("'").strip()
    if k.lower().startswith("sessionkey="):
        k = k.split("=", 1)[1]
    return k.split(";")[0].strip()


def _http_json(url, headers, timeout=20):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        raise SourceError("HTTP %s %s" % (e.code, body.strip()))
    except urllib.error.URLError as e:
        raise SourceError("Không kết nối được: %s" % e.reason)


def claude_code_token():
    tok = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if tok:
        return tok
    path = os.path.join(os.path.expanduser("~"), ".claude", ".credentials.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return (json.load(f).get("claudeAiOauth") or {}).get("accessToken")
        except Exception:
            return None
    return None


def fetch_claude_code():
    tok = claude_code_token()
    if not tok:
        raise SourceError("Không tìm thấy đăng nhập Claude Code trên máy này")
    try:
        return _http_json("https://api.anthropic.com/api/oauth/usage", {
            "Authorization": "Bearer " + tok, "anthropic-beta": "oauth-2025-04-20",
            "Accept": "application/json", "User-Agent": "ban-dieu-khien/1.0"})
    except SourceError as e:
        if "401" in str(e) or "403" in str(e):
            raise SourceError("Đăng nhập Claude Code đã hết hạn – mở Claude Code gõ 1 câu bất kỳ để làm mới")
        raise


_org_cache = {}


def fetch_session_key(key):
    h = {"Cookie": "sessionKey=" + key, "Accept": "application/json", "Referer": "https://claude.ai/settings/usage",
         "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
    try:
        org = _org_cache.get(key)
        if not org:
            orgs = _http_json("https://claude.ai/api/organizations", h)
            if not orgs:
                raise SourceError("Tài khoản không có tổ chức nào")
            pick = next((o for o in orgs if "chat" in (o.get("capabilities") or [])), orgs[0])
            org = _org_cache[key] = pick["uuid"]
        return _http_json("https://claude.ai/api/organizations/%s/usage" % org, h)
    except SourceError as e:
        if "session_invalid" in str(e) or "HTTP 401" in str(e) or "Invalid authorization" in str(e):
            raise SourceError("sessionKey sai hoặc đã hết hạn – vào claude.ai lấy sessionKey mới rồi dán lại")
        if "HTTP 403" in str(e):
            raise SourceError("claude.ai chặn yêu cầu (403) – thử lấy sessionKey mới, hoặc dùng Claude Code")
        raise


def parse_iso(s):
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if "." in s:
        head, rest = s.split(".", 1)
        tz = ""
        for sign in ("+", "-"):
            if sign in rest:
                tz = sign + rest.split(sign, 1)[1]
                break
        s = head + tz
    try:
        d = dt.datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def reset_text(when, short_window):
    if not when:
        return "Chưa rõ giờ đặt lại"
    local = when.astimezone()
    secs = max(0, int((local - dt.datetime.now().astimezone()).total_seconds()))
    clock = local.strftime("%H:%M")
    if short_window or secs < 20 * 3600:
        h, m = secs // 3600, (secs % 3600) // 60
        return "đặt lại sau %s · lúc %s" % (("%dg %02dp" % (h, m)) if h else ("%d phút" % m), clock)
    return "đặt lại %s · %s" % (WEEKDAYS[local.weekday()], clock)


class History:
    def __init__(self, path, old_path=None):
        self.path, self.data = path, {}
        for p in (path, old_path):
            if p and os.path.exists(p):
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        self.data = json.load(f)
                    break
                except Exception:
                    pass

    def add(self, used):
        day = dt.date.today().isoformat()
        if used > self.data.get(day, -1):
            self.data[day] = round(used, 1)
            self.data = {k: self.data[k] for k in sorted(self.data)[-30:]}
            try:
                with open(self.path, "w", encoding="utf-8") as f:
                    json.dump(self.data, f)
            except Exception:
                pass

    def last7(self):
        today = dt.date.today()
        out = []
        for i in range(6, -1, -1):
            d = today - dt.timedelta(days=i)
            out.append({"label": SHORT_DAYS[d.weekday()], "used": self.data.get(d.isoformat()), "today": i == 0})
        vals = [x["used"] for x in out if x["used"] is not None]
        return out, (round(sum(vals) / len(vals)) if vals else None)


def shape(raw, history):
    meters = []

    def add(key, label, short):
        blk = raw.get(key)
        if key == "five_hour" and (not isinstance(blk, dict) or blk.get("utilization") is None):
            m = {"key": key, "label": label, "used": 0, "left": 100, "reset_epoch": None, "reset_clock": "",
                 "reset_text": "chưa bắt đầu phiên · phiên tính từ tin nhắn đầu tiên"}
            meters.append(m)
            return m
        if not isinstance(blk, dict) or blk.get("utilization") is None:
            return None
        used = max(0.0, min(100.0, float(blk["utilization"])))
        when = parse_iso(blk.get("resets_at"))
        m = {"key": key, "label": label, "used": round(used), "left": int(round(100 - used)),
             "reset_epoch": int(when.timestamp() * 1000) if when else None,
             "reset_clock": when.astimezone().strftime("%H:%M") if when else "",
             "reset_text": reset_text(when, short)}
        meters.append(m)
        return m

    five = add("five_hour", "Phiên 5 giờ", True)
    add("seven_day", "Tuần · tất cả model", False)
    if not add("seven_day_opus", "Tuần · Opus", False):
        add("seven_day_sonnet", "Tuần · Sonnet", False)
    if five:
        history.add(five["used"])
    limited = None
    for m in meters:
        if m["left"] <= 0 and (limited is None or (m["reset_epoch"] or 0) > (limited["reset_epoch"] or 0)):
            limited = m
    days, avg = history.last7()
    breakdown = []
    bd = raw.get("seven_day_breakdown")
    if isinstance(bd, dict):
        for r in bd.get("rows") or []:
            try:
                breakdown.append({"name": r.get("display_name") or r.get("key"),
                                  "percent": int(round(float(r.get("percent") or 0))),
                                  "of_limit": int(round(float(r.get("percent_of_limit") or 0)))})
            except Exception:
                pass
    return {"meters": meters, "limited": limited, "history": days, "avg": avg, "breakdown": breakdown}


def advice(p):
    """(nhãn, lời khuyên, lời nhắc tuần) giống Claude Meter."""
    ms = {m["key"]: m for m in p.get("meters") or []}
    five, week = ms.get("five_hour"), ms.get("seven_day")
    if p.get("limited"):
        lim = p["limited"]
        return "HẾT HẠN MỨC", "Chờ đặt lại lúc %s." % (lim.get("reset_clock") or "?"), ""
    used = five["used"] if five else 0
    tag, say = ("SẮP HẾT", "Gần chạm giới hạn phiên, dùng dè dặt.") if used >= 80 else (
        ("CHẬM LẠI", "Đã dùng khá nhiều trong phiên này.") if used >= 50 else ("AN TOÀN", "Còn rộng, dùng thoải mái."))
    tip = ""
    if week and week.get("reset_epoch"):
        days = max(0.0, (week["reset_epoch"] / 1000 - time.time()) / 86400)
        pace = max(0, min(100, (1 - days / 7) * 100))
        if week["used"] >= 90 and tag != "SẮP HẾT":
            tag, say = "SẮP HẾT", "Hạn mức tuần gần hết."
        elif week["used"] > pace + 10 and tag == "AN TOÀN":
            tag, say = "CHẬM LẠI", "Tuần đang dùng nhanh hơn nhịp."
        left_days = max(1, int(days + 0.999))
        per_day = max(0, round((100 - week["used"]) / left_days))
        tip = "Tuần đã dùng %d%% · nên giữ dưới ~%d%% mỗi ngày để đủ tới %s." % (week["used"], per_day, week["reset_text"].replace("đặt lại ", ""))
    return tag, say, tip


class ClaudeState:
    def __init__(self, cfg, history_path, old_history=None):
        self.cfg = cfg
        self.history = History(history_path, old_history)
        self.lock = threading.Lock()
        self.payload = {"ok": False, "error": "Đang lấy số liệu Claude lần đầu...", "meters": [],
                        "history": self.history.last7()[0], "avg": None}
        self.last_ok = None
        self.pushed, self.pushed_at = None, 0.0
        self.started = time.time()
        self.wake = threading.Event()

    def push(self, raw):
        self.pushed, self.pushed_at = raw, time.time()
        self.wake.set()

    def _fetch(self):
        if self.pushed and time.time() - self.pushed_at < PUSH_FRESH:
            return self.pushed, "Tiện ích Chrome"
        errors = []
        use_code = self.cfg.get("use_claude_code", True) and "--khong-claude-code" not in sys.argv
        if use_code and claude_code_token():
            try:
                return fetch_claude_code(), "Claude Code"
            except SourceError as e:
                errors.append("Claude Code: %s" % e)
        key = self.cfg.get("session_key")
        if key:
            try:
                return fetch_session_key(key), "sessionKey"
            except SourceError as e:
                errors.append("claude.ai: %s" % e)
        if time.time() - self.started < 90 and not errors:
            raise SourceError("Đang chờ số liệu (tiện ích Chrome gửi khoảng 1 phút một lần)...")
        if not errors:
            errors.append("Chưa có nguồn số liệu: đăng nhập Claude Code, cài tiện ích Chrome, hoặc dán sessionKey trên trang máy tính")
        raise SourceError(" | ".join(errors))

    def loop(self, log=print):
        while True:
            try:
                raw, src = self._fetch()
                shaped = shape(raw, self.history)
                shaped.update(ok=True, error=None, source=src, updated=dt.datetime.now().strftime("%H:%M"))
                self.last_ok = time.time()
                with self.lock:
                    self.payload = shaped
            except Exception as e:
                msg = str(e) if isinstance(e, SourceError) else "Lỗi: %r" % e
                with self.lock:
                    self.payload = dict(self.payload, ok=False, error=msg)
            self.wake.wait(int(self.cfg.get("claude_refresh", 60)))
            self.wake.clear()

    def snapshot(self):
        with self.lock:
            p = json.loads(json.dumps(self.payload))
        now = int(time.time() * 1000)
        for m in p.get("meters") or []:
            if m.get("reset_epoch") and m["reset_epoch"] <= now:
                m.update(used=0, left=100, reset_epoch=None, reset_clock="", reset_text="đã đặt lại · đang chờ số liệu mới")
        p["stale"] = not self.last_ok or time.time() - self.last_ok > 300
        if p.get("meters"):
            p["tag"], p["say"], p["tip"] = advice(p)
        return p
