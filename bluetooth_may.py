"""Bluetooth của máy tính: bật / tắt Bluetooth, danh sách thiết bị đã ghép đôi (đang kết nối, loại, % pin),
kết nối / ngắt tai nghe, loa. Chỉ dùng thư viện có sẵn của Windows (PowerShell + WinRT, Win32 qua ctypes)."""
import ctypes
import json
import os
import re
import subprocess
import base64
from ctypes import wintypes as W

NO_WINDOW = 0x08000000

_RADIO_PS = r"""
$ErrorActionPreference='SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Aw($t,$r){$x=$m.MakeGenericMethod($r).Invoke($null,@($t));$x.Wait(-1)|Out-Null;$x.Result}
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]|Out-Null
"""

LIST_PS = _RADIO_PS + r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$rs=Aw ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$bt=$rs|?{$_.Kind -eq 'Bluetooth'}|select -First 1
$on=$null; if($bt){$on=($bt.State -eq 'On')}
$all=@(Get-PnpDevice)
$bat=@{}
foreach($d in $all){ if($d.InstanceId -match '^BTHENUM\\\{0000111E[^\\]*\\.*&([0-9A-F]{12})_C'){ $v=(Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2').Data; if($v -ne $null){$bat[$matches[1]]=$v} } }
$devs=@()
foreach($d in $all){
 if($d.InstanceId -match '^BTH(ENUM|LE)\\DEV_([0-9A-F]{12})'){
  $a=$matches[2]
  $p=Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName '{83DA6326-97A6-4088-9453-A1923F573B29} 15','{2BD67D8B-8BEB-48D5-87E0-6CDA3428040A} 10'
  $devs+=[pscustomobject]@{id=$a;name=$d.FriendlyName;connected=[bool]($p[0].Data);cod=[int]($p[1].Data);battery=$bat[$a]}
 }
}
ConvertTo-Json -Compress -Depth 4 -InputObject @{on=$on;devices=@($devs)}
"""

SET_PS = _RADIO_PS + r"""
Aw ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus])|Out-Null
$rs=Aw ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$bt=$rs|?{$_.Kind -eq 'Bluetooth'}|select -First 1
if(-not $bt){'none';exit}
Aw ($bt.SetStateAsync('%s')) ([Windows.Devices.Radios.RadioAccessStatus])
"""


def _ps(script, timeout=40):
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    return r.stdout.decode("utf-8", "ignore").strip()


def _kind(cod, name):
    major, minor = (cod >> 8) & 31, (cod >> 2) & 63
    n = (name or "").lower()
    if major == 4:
        return "speaker" if minor in (5, 7, 8, 9, 10) else "headphone"
    if major == 2:
        return "phone"
    if major == 5:
        return "mouse" if (minor & 0x30) == 0x20 or "mouse" in n else "gamepad" if "controller" in n or "gamepad" in n else "input"
    if "mouse" in n:
        return "mouse"
    return "other"


def state():
    """{"on": True/False/None, "devices": [{id, name, connected, kind, battery}]} -- đang kết nối xếp trước."""
    txt = _ps(LIST_PS)
    d = json.loads(txt) if txt.startswith("{") else {"on": None, "devices": []}
    devs = d.get("devices") or []
    if isinstance(devs, dict):
        devs = [devs]
    out = []
    for x in devs:
        out.append({"id": x.get("id"), "name": x.get("name") or "Thiết bị Bluetooth", "connected": bool(x.get("connected")),
                    "kind": _kind(int(x.get("cod") or 0), x.get("name")), "battery": x.get("battery")})
    out.sort(key=lambda x: (not x["connected"], x["name"].lower()))
    return {"on": d.get("on"), "devices": out}


def set_radio(on):
    r = _ps(SET_PS % ("On" if on else "Off"))
    return "Allowed" in r or r.endswith("0")


# ---------------- kết nối / ngắt tai nghe, loa: lệnh "một phát" của trình điều khiển âm thanh Bluetooth
class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _guid(s):
    s = s.strip("{}").replace("-", "")
    g = GUID(int(s[0:8], 16), int(s[8:12], 16), int(s[12:16], 16))
    for i in range(8):
        g.Data4[i] = int(s[16 + 2 * i:18 + 2 * i], 16)
    return g


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("InterfaceClassGuid", GUID), ("Flags", W.DWORD), ("Reserved", ctypes.c_void_p)]


class KSPROPERTY(ctypes.Structure):
    _fields_ = [("Set", GUID), ("Id", W.ULONG), ("Flags", W.ULONG)]


KSCATEGORY_AUDIO = "{6994AD04-93EF-11D0-A3CC-00A0C9223196}"
KSPROPSETID_BtAudio = "{7FA06C40-B8F6-4C7E-8556-E8C33A12E54D}"
IOCTL_KS_PROPERTY = 0x002F0003


def _audio_paths(addr):
    sa = ctypes.WinDLL("setupapi", use_last_error=True)
    sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    sa.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), W.LPCWSTR, W.HWND, W.DWORD]
    sa.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), W.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
    sa.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
    sa.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    g = _guid(KSCATEGORY_AUDIO)
    h = sa.SetupDiGetClassDevsW(ctypes.byref(g), None, None, 0x2 | 0x10)  # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    paths = []
    if not h or h == ctypes.c_void_p(-1).value:
        return paths
    try:
        i = 0
        while True:
            d = SP_DEVICE_INTERFACE_DATA()
            d.cbSize = ctypes.sizeof(d)
            if not sa.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(g), i, ctypes.byref(d)):
                break
            i += 1
            need = W.DWORD()
            sa.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(d), None, 0, ctypes.byref(need), None)
            buf = ctypes.create_string_buffer(need.value + 4)
            ctypes.cast(buf, ctypes.POINTER(W.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if sa.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(d), buf, need, None, None):
                p = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                if "bthenum" in p.lower() and addr.lower() in p.lower():
                    paths.append(p)
    finally:
        sa.SetupDiDestroyDeviceInfoList(h)
    return paths


def connect(addr, on):
    """Nối lại / ngắt tai nghe, loa Bluetooth đã ghép đôi. Trả về True nếu gửi được lệnh."""
    if not re.fullmatch(r"[0-9A-Fa-f]{12}", addr or ""):
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = W.HANDLE
    k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    k32.DeviceIoControl.argtypes = [W.HANDLE, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
    ok = False
    for p in _audio_paths(addr):
        h = k32.CreateFileW(p, 0xC0000000, 3, None, 3, 0, None)  # đọc+ghi, chia sẻ, OPEN_EXISTING
        if not h or h == W.HANDLE(-1).value:
            continue
        try:
            prop = KSPROPERTY(_guid(KSPROPSETID_BtAudio), 0 if on else 1, 1)  # ONESHOT_RECONNECT / DISCONNECT, GET
            ret = W.DWORD()
            if k32.DeviceIoControl(h, IOCTL_KS_PROPERTY, ctypes.byref(prop), ctypes.sizeof(prop), None, 0, ctypes.byref(ret), None):
                ok = True
        finally:
            k32.CloseHandle(h)
    return ok
