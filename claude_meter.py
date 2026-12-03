#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Claude Meter – theo dõi hạn mức Claude (giao diện kiểu Đồng hồ thế giới).

Chạy:  python3 claude_meter.py
  - Phát trang theo dõi cho iPad qua wifi:   http://<IP-máy-tính>:8787
  - Hiện ô nhỏ ở góc màn hình máy tính khi iPad tắt (hết pin).

Chỉ dùng thư viện có sẵn của Python 3.8+ (không cần cài thêm gì).
"""
import base64
import datetime as dt
import json
import os
import platform
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))

# pythonw (Windows, chạy ẩn) không có cửa sổ dòng lệnh: ghi log ra file
if sys.stdout is None or sys.stderr is None:
    _log = open(os.path.join(HERE, "claude_meter.log"), "a", encoding="utf-8")
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass
CONFIG_PATH = os.path.join(HERE, "claude_meter_config.json")
HISTORY_PATH = os.path.join(HERE, "claude_meter_history.json")
EXT_DIR = os.path.join(HERE, "tien_ich_chrome")
PUSH_FRESH = 300  # giây: số liệu từ tiện ích Chrome còn coi là mới

DEFAULT_CONFIG = {
    # "auto": thử Claude Code trước, rồi tới session_key của claude.ai
    # "claude_code" | "session_key" | "demo"
    "source": "auto",
    "session_key": "",
    "port": 8787,
    # "auto": tự hiện ô góc màn hình khi iPad không mở trang quá 3 phút
    # "always": luôn hiện | "off": không bao giờ hiện
    "widget": "auto",
    "widget_corner": "top-right",
    "refresh_seconds": 60,
    "ipad_timeout_seconds": 180,
}

ASSETS = {
    "eat8": "iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAYAAABccqhmAAAFH0lEQVR42u3dP4tcVRzH4e+GNGkkdaKBVAH/QJpAsAuCpDFg51bWwjIRC1+EhbjDQopUqdZOWBsRZDsRbQSjkCqwauoUQjrHd3AP8bcn98yd52mH3bl75+6HM5xzz00AAAAAAAAAAAAAAAAAAACA0ew5BX29deXyxln4/35/9tw12tEFpwAEABAAQAAAAQAEABAAYGkuOgXpOo9//841J7Hg8DQb6wiMAAABAAQAEABAAAABAAQAiP0Acj7z/Obxs+XrCM5inYARACAAgAAAAgACAAgAIABArAOIeX5incDi1wkYAYCvAIAAAAIACAAgAIAAALEOIOb5iXUCWcY6ASMA8BUAEABAAAABAAQAEABgcS46BfPaXx10/f3H66NFHx9GAIAAAAIACAAgAIAAAAIA5Fz3A2jdj1/Vut967v0Aes+Tk1nXEVT3A5j7/8MIABAAQAAAAQAEAAQAEAAg9gPIWPPsh6fZZMH369P38+m9TmD0/4/WOgEjAPAVABAAQAAAAQAEABAAIJ4L8JLufXCv+BtOUrlfO53n+W+8vyr9/JPv1zt9AfY+f73XCbTm+avX/8m3J0YAgAAAAgAIACAAgAAAAgBkpHUAu+7v5y8mX//n54fOz4Srly+5iIwAAAEABAAQAEAAAAEABADIOOsAqvczV+/3n1trHnvX9wPY9nn+9vV5EiMAQAAAAQAEABAAQAAAAQAy0DqA1vPFW88nr2q9f+v57C2b3y4sel//2x9+Xvr5n775ouvxVc9f9fPrfX3O/f9hBAAIACAAgAAAAgACAAgAEOsA8mrnIee2986/Qx/fg8++mnz90dNnk68/fvJ16f3fvvHR5OsfX78y+fonX3469ud3mow8T28EAAgAIACAAAACAAgAIABABnsuwOiO10eTr++vDmY9vtY8+qPi/f69j2/0z9cIABAAQAAAAQAEABAAQACAhdlb+h/Yem7A/TvXSr+/uk7gdud5/N77AVRVnztQnec/PD3Lkve7MAIABAAQAEAAAAEAAQAEAIj9ABam//Pbj0rzzL98927p3W/d/XHW81s//ul1EK11Gq3zu/TnWhgBAAIACAAgAIAAAAIACAAQzwXIy8wDt/YT6O3PP/4a+vy1ju+NN18f+vM1AgAEABAAQAAAAQAEABAAIJ4LkF16bkA672vfei5A9X77S9dXpZ9/8XSdyn4Evc9Pdb8A+wEAAgAIACAAgAAAAgAIABD7AbBFWvP4GAEAAgAIACAAgAAAAgAIABD7AWQ59/u37idvqT6fvnW/fO/9Aqr7+rf2A6iqfj7Vz6+6X0Dv50pUj88IAHwFAAQAEABAAAABAAQAiP0AyKucp65qzfP31lrncLw+inUmKaxjyKayTsAIAHwFAAQAEABAAAABAAQAiHUAZKR59Ft3p/cLeO/ma6X3/+HXs9LxZcf3k6juN9B7PwEjAPAVABAAQAAAAQAEABAAINYBcK5a98Pvrw7S87kCKa5DqP59pOu+/0YAgAAAAgAIACAAIACAAAA7Zy9bfj92Fr6vP+m8r/7ZrNdPdb8AIwBAAAABAAQAEABAAAABADLYfgCtef7e+8637pe3TiCLnuevXl/bfv0YAYCvAIAAAAIACAAgAIAAALEfQJa1DiDFeV7GNvr10/t+fyMAQAAAAQAEABAAEABAAIBYB5Ddei5AZn4+O64fIwBAAAABAAQAEABAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgK3wH/TYUV/1NjECAAAAAElFTkSuQmCC",
    "low8": "iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAYAAABccqhmAAAFKUlEQVR42u3dPYtcVRjA8WeWNGnC1nkrs2AUbAIhXRDEIi6sVfYjCMskpNg6dYqQHRZS+AHWSmFNIYJst4g2QrSI5YDWKQS7jN9gHpJnzt6336+dZF7u3P1zhnPuuREAAAAAAAAAAAAAAAAAAABA38wcgrZuX91eOQof7s9/3jpHG9pyCEAAAAEABAAQAEAAAAEAxuaSQxBN5/Ef3b/pIBYcncXKOgIjAEAAAAEABAAQAEAAAAEAwn4AsZl5fvP4MfB1BMuwTsAIABAAQAAAAQABAAQAEAAgrAMI8/yEdQLldQLz89Xa829xbzYzAgAEABAAQAAAAQAEABAAIKwDCPP8xADWCWTrADKt1wkYAYCfAIAAAAIACAAgAIAAAKNzySHo1v78oOnznyyOR/3++q7r6/2NAAABAAQAEABAAEAAAAEAwn4Asdnr8auy66273g8gmyff+Xxeev43Py0GfYK1/vyt1xFU9wPo+u/DCAAQAEAAAAEABAAEABAAIKwDiH7Ns2fzsJnq+3v66q+Y8jx+DHwdwdMHtwZ9/rVep2AEAH4CAAIACAAgAIAAAAIAhPsCvKfdL3eLz3AaLedps+v59+e1eers8amvE+h6v4TqfgLZPH/1/D/94dQIABAAQAAAAQAEABAAQACA6NM6gKn7++1/ax//99dvHJ81rm1fdhIZAQACAAgAIACAAAACAAgAEP1ZB1C9nrl6vX/Xsnnsqe8HMPR5/vz8PA0jAEAAAAEABAAQAEAAAAEAokfrALL7ix+dxarlG8xe//bV7dLrr15vdbov/dRVj1/1+2t9fnb992EEAAgAIACAAAACAAIACAAQ1gHExc5Ddm32yTtnwZS/v7OIPs/TGwEAAgAIACAAgAAAAgAIABA9uy9A350sjtc+vj8/GPTne/nkRen/f/388ai/XyMAQAAAAQAEABAAQAAAAQBGZjb2D5jdN+DR/Zul5+96ncDdvcO1j//x5tvS83+883Dt4798/yyGPM9/dLaMMe93YQQACAAgAIAAAAIAAgAIABD2AxiZ9vdvbzsP3XfZOoRMdR1G9fiNfZ7fCAAQAEAAAAEABAAEABAAIKwDmJhsHjjbTyCK89S//Xiv9P7vfHEelev5q1q//+o6ganP8xsBAAIACAAgAIAAgAAAAgCE+wJMTHWev7ovfnY9/XfP18+Df/Vk2en76/r4ZOsEpr7vvxEAIACAAAACAAgACAAgAEDYD4BeufHR9eRfLB0kjAAAAQAEABAAQAAAAQAEAIip7AeQXe/f9f3po+N99/v++tXvp/r9VfcLqO43EY3ve2AEAH4CAAIACAAgAIAAAAIAhP0AiE3OU+/PD2L9PPphaZ4+u69AVTbPn90X4GRxHNaZRGEdQ6wq6wSMAMBPAEAAAAEABAAQAEAAgLAOgAuVzaNn6wQ++/RK6fV//n1Zen8x8f0kqvsNtN5PwAgA/AQABAAQAEAAAAEABAAI6wDYqOx6+Gy/gGwe/u7eYbRch1D9fETTff+NAAABAAQAEABAAEAAAAEAJmcWA78eOzre159hy67Xb33+VPcLMAIABAAQAEAAAAEABAAQACB6th9ANs/fet/57Hp56wRi1PP81fNr6OePEQD4CQAIACAAgAAAAgAIABD2A4hxrQOI4jwv/db386f19f5GAIAAAAIACAAgACAAgAAAYR1ATOu+ANHx/dlx/hgBAAIACAAgAIAAAAIACAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAMwv8/klW/uVGH8gAAAABJRU5ErkJggg==",
    "eat6": "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAYAAABS3GwHAAAELklEQVR42u3dMasUZxQG4PeKjY1YaxSshCSCjSDpQkDSKKSLlbUgN2Lhj7CQ5CKkSGVlusBNEwJiJ0GbQFSwEkxibSHYeS3S7kc4cobZ2X2ecll378zsyxkP5/smAQAAAAAAAAAANsGOU/Cfz44fO9im4332+o1rn+SQU4AAgACAAIAAwLY4HF2dJMl3X57aqgv/w8Mc6BqpALgFAgEAAQABgJgFytK7PdvW1cnkXaNX2cTukAqAWyAQABAAEACILlB0e8jGd4dUANwCgQCAAIAAQHSBottDNr47pALgFggEAAQABABiXyCSJFd2r7d8zv29u4v4XhUABAAEAAQABABiFihJ37O0RjMhU88CdXVXNlVX16g6CzT170oFAAEAAQABAAEgZoEyz8qs6jOqotuTOWefurpDc/2uRt0hFQC3QCAAIAAgABArwoouX7pc/Bf7pRmSNHV7zlzcLb3/xe97i77AXcfb1R0adXuqv5/9X/dVABAAEAAQABAAiH2B6v59827l628f/7SRx3Xi2BEXXQVAAEAAQABAACC6QHXV2YzqzM/URl2Rpc8CrVu3Z3zd96MCgACAAIAAgABAZugCjfZR6drPp2uX4IO/Di1ihdeFb26V3v/HL7dbvrd6vNXz2XXdp/5dqQAgACAAIAAgAEQXaOL/ZU9t5+z7Wb73x5vfr3z93svXK19/+uLn0ud/fubbla9fPX185evX7tyY53w+TObo3qgAIAAgACAAIACQLdsXaLQ78dTPCBt1Xe4VZ366vncpT5BXAUAAQABAAEAAYCY7S/lDu54wXu0OXWjq6nTNAlVVV5ZVuz2jfX7WbWZMBQABAAEAAQABIGaBFqJvP5m7pW7Gk9++KH36+a8fTXoe6n/PrdIT26u7di+l26MCgACAAIAAgAAQXaCF69pluurv5//Mcryj7z356SeznGcVAAQABAAEAAQAYkVY5lwplqYVUqMVYdWZnCOnd0vvf/dyrzRr1HVc1Rkhs0AgACAAIAAgABCzQOT/uzqoACAAIAAgACAAELNA6d8durrvzWjGpmtGqLrCq2vfoep5m3p36K4VfNXvVQFwCwQCAAIAAgAxC7ShurofWbN9hEbdqnV7wntXNy/DrtTq3cJH3SEVALdAIAAgACAAEF0g8jFdl9Ezub46d7T0+Q/+fNWy/08W0u2pzhR1zQ6pALgFAgEAAQABgOgCkWQ8S3Nl93o6VpClaRfrdZv5yUzPhlMBQABAAEAAQAAga7YvUNcsx1wrvMhH7bPUtY+TLhAIAAgACAAIAGTNZoFG3Z6ulU3VJ56T1m7P1E+oVwFAAEAAQABAACALmQWauguUYreBtO6DNPX16pr5UQFAAEAAQABAAIguUJa9IiwT7xvDZl8vFQC3QCAAIAAgAAAAAAAAAAAAAAAAAAAAa+YD8h9Q8zV18y0AAAAASUVORK5CYII=",
    "low6": "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAYAAABS3GwHAAAEMklEQVR42u3dvY8NURwG4HdFoxG1r5LER6KRiE4ksgUSKv4EiSxRqNUKsZtNFP4AKpKlEIlsJ0IjQUG5CbVCorMK7T3FkXN2Zu59nvLi7r0z++aMN785kwAAAAAAAAAAAPNgySH45/j+fduL9H2//Pjp3CfZ5RAgACAAIAAgALAodkerkyS5de7wQp341c1sa42sALgEAgEAAQABgJgFytTbnkVrddK9NdrKPLZDVgBcAoEAgACAAEC0QNH2kB1rh1bebs88v2tnl5asACAAIAAgACAAkDlsgbQ9Wch2qNQClbRqh6wAuAQCAQABAAGA2BeIJMn1lZtN3ufJ2vokfu5Qes/8WAFAAEAAQABAAIhZoAzzLK3STEjvWaBSu3L0wkrV+3x9vTaqE9nq87dqjWpngXr/XlkBQABAAEAAQACIFijD3JlVagnS6Ble915+y5RbnYysNbp38ciozm+r9skKgEsgEAAQABAAiDvCKl2+dLnyX2w0aQ9Ksz3XV+raj9LrU2+Hes841c4Oldqe2t+fjRcbVgAQABAAEAAQAIh9gep9//l75uu/3j+ey+91YN8eJ90KgACAAIAAgABAtED1amczamd+eiu1IlOfBRpb21M+7xuxAoAAgACAAIAAQAZogUr7qKxuZpDdoUu2P+2y/0/D71t7PFud996/V1YAEAAQABAAEACiBer8v+zelk7+cRaHPJ6byRDtjRUABAAEAAQABACyYPsClXYnLu0aPZRHdx5W/f0bD25P4jhbAUAAQABAAEAAIBN/UvzYtHpyfe926MyVuzNf//z1adX7nDh6bebr757fz5jantons1sBQABAAEAAQAAgZoGyM/vJrE96F+tSy5TKJ7O3+r5TaXusACAAIAAgACAARAs0ca12mS61Hx9ena36PKeX36ZmtqdWq89T2w5Nve2xAoAAgACAAIAAEHeETVxt21N7R1Vp9ubZg9ktytU7W11/bu/vVWqHpn7nlxUABAAEAAQABICYBeK/HDp2sPAnWw6OFQAEAAQABAAEAGIWKAPvDt1qn59Wd2YN9f61x6337tC1M11pdOeaFQCXQCAAIAAgABCzQHOq1TPFTi/frWpvSneQ1Sq1PaU7wsb2hPdWbV6KrdTs3cJL7ZAVAJdAIAAgACAAEC0Q+Z99eErt0PlTe6ve/83HrUGeFJ+B2p7amaJWs0NWAFwCgQCAAIAAQLRAJCnP0pRmhEotTe/dnsc285OBng1nBQABAAEAAQABgIxsX6BWsxyt7iQiTfcFanW+ej+bzAqASyAQABAAEACIWaD0bXta3dlU+8Rz0rTt6f2EeisACAAIAAgACABkIrNAvVugVLYNpOk+SL3PV6uZHysACAAIAAgACADRAmXad4Sl874xzPf5sgLgEggEAAQABAAAAAAAAAAAAAAAAAAAYGT+AuOxVVPd/VwFAAAAAElFTkSuQmCC",
    "sleep8": "iVBORw0KGgoAAAANSUhEUgAAAUAAAAEACAYAAADCyK/GAAAFTElEQVR42u3dsWpUWQDG8W8WH8BaWLETViwXVjsbsTGwNrI+QCqJkMKHsBAnCD5BFBuFsZE007mCnaKQNrtY+wRe3+AeyOFw79zz+7WDMZvJ/j0DH+euAtDI65f/DlP+/fcf3FiNvf6btwjolQACAggggAACCCCAAAIIsCQrP4Jx1y5dnHTH9PX7D+8R5Hw7QztAAAEEEEAAAQQEEEAAAQQQoAMXYuc3uiN6dOvypN/fepvBTpDY+eU8Oz8nQAABBBBAAAEEBBBAAAEEECB2gBTs3d2r+vObdxs/RGLnlyY7PydAAAEEEEAAAQQEEEAAAQQQIHaAQHZ3R1erdodX+/3V/nnPBQYQQAABBBBAQAABBBBAAAE64Jmymfa5wevtWTz3l3R6H58TIIAAAggggAACCCCAAAIIIEC63wGWdnrEzjB2ful05+cECCCAAAIIIICAAAIIIIAAAsRzgbP0+/h6t95msBOMnZ8TIIAAAggggAACCCCAAAIIIEDcB5gud37/HDxs+vWHL+P/Rq2u/xx9/dXR86q/f//4sx1ZdncHWMtzgQEEEEAAAQQQQAABBBBAAAHS/Q6w953f1dsHo6+fnhyl5Q6wpLQTtAPECRBAAAEEEEAAAQQQQAABBBAgngucfu/zq1W786v9798/3k/NzpO2PLfZCRBAAAEEEEAAAQQQQAABBBCIHWD6vu8P7+8uW28z2BE6AQIIIIAAAggggAACCCCAAAKxA4z7/nr119+PM+ed39Lfv9JzmUtq35/SjnDpO0EnQMBHYAABBBBAAAEEEEAAAQSIHSAFpydHs/7+Wu/87DDb/nxqd4RpfF9kZn4foRMg4CMwgAACCCCAAAIIIIAAAsQOkNixMd+ff+1OsLTz+/j2SWrum3QCBBBAAAEEEEAAAQQQQAABBIgdYOruS1v6ju3F4bPR1y9eMQUl5975OQECCCCAAAIIIIAAAggggAACxA4QmK3SfX67vhN0AgR8BAYQQAABBBBAAAEEEECABVjVfoHSc0Mf3bocz63Nzt6X6Oe/7PdvvT0bff3r9x+rmv//S0pf3wkQQAABBBBAAAEEEEAAAQQQIO4DJDU7sNodZ+1Obek7wtY7zNam3vE5AQIIIIAAAggggAACCCCAAALYAbZ29fbB6OunJ0eTfn+l57qWngvb+r7HXd/JZeIdZ0np/VtvM9gBAvgIDCCAAAIIIIAAAggggACxA8x871vz3NpU3fdW2okx7ftT+9zepe8EnQABH4EBBBBAAAEEEEAAAQQQIHaA1Tux1vfJEc+F9f7YcToBAggggAACAggggAACCCCAALEDjPsCJzF8Gf83anX9p+fuEjtOJ0AAAQQQQAABBBBAAAEEEECgW5NvgErPLZ37fYGtd4K1O8Dand/+8Wf3/eEECCCAAAIIIIAAAggggAACCBA7wHS6E5y79fYs7ovDCRBAAAEEEEAAAQQQQAABBBAgdoCZ506Q2PmBEyCAAAIIICCAAAIIIIAAAggQO8Betb6P0H18LHlnO/ffXydAwEdgAAEEEEAAAQQQQAABBFiAC7Fzqtr57d3dq/wONhnfCWawE2Sq3/9P729Wff0/73yY9e+vEyDgIzCAAAIIIIAAAggggAACxA4QyHJ3fv99+3/09XuH4/dZvnk6vqP9/Y+bQ2FHmJY7QidAwEdgAAEEEEAAAQQQQAABBIgdYPc27zZ+COys0s4ulc/9vXeYwnOFz5wAAQQQQAABBBBAAAEEEEAAAep4pmzq7lNrzXN/wQkQQAABBBBAAAEEEEAAAQQQAAAAAAAAAAAAAFikXyP4QSq+u43TAAAAAElFTkSuQmCC",
    "eat2": "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAACc0lEQVR42u1bO0sDQRCeBJs0Yh0fkCrgA2yEYCeC2Biw08pakCgW+REWoiFgnUo7ITYiSDoRbAQfkCoQTep06YzVFjtmsnu53eTifdMlt8zu5fv2m8duiGAwWJwt4cvxUnqm59LfR7vjZa3JuDNgyhfixxsLThd6WaOeD0YkoQGOkHeNuJkRTSdMAAMmDXnXTAADJhV5V0xAHuB7gv3CUd/vr0vlocYhE/StAVIOr/aWSQMkJF2ZxAiuAab3AAO4BpiQ5bn4qJHn80hMsH0PxQQwQHqQ38mzb6raXpOQz24VtM/1h1KoBUr+JCYo5Pn6q3dVRIGR/gCtTpdanW5k/CAPCKoBfM/wvW+y2ZmUEw1QfoLWBEqzwABbBqi4KMV7KcPqvSWHUv3cblH7/Hx71ncc98fnk9Zpeg8wQNKAoPV0YuXHatzV6QUREVUabSIieq/faM+Xs3tERHSQSRMR0eH5id18tXDnCGCAq+rMVAsoRCts70vjhq0KkQeMuyvMmZATEJc0gBuPDhx5dIXHpQFyvC1ryLzcr2tP17afBvr9O76oVXk8I8XJ0LijgKkHp+zr89vKnxo3vzg3kvsCiALk+F4AV20VBfjeTmX0Tk+3UdI0QvLDtQAaEPWTIckU4vRfW2KxzQR5nFZ7WdICrvpSniD3+ftrAU6GxqUBtvcGTHmBYk7Qqg8nQ1GNAgpRldtvrk5rzx9fmwN7g0GRtz0tBgN8T8A7Rjwq2Nb9vu4aIw8Ie/s7KvcEpfWYagZogC3ykjrzKm3UyJuqRtQCYTXAxABT99d3XmFaj6lfAAa4+g+Qr//0+F5P7BkAg8FgsDjbL8pMUyTAdSlIAAAAAElFTkSuQmCC",
    "low2": "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAChElEQVR42u1bO0sDQRCeBBsbsfZVGvABNoLYiSApNKCV+QmCRElhbW0hGgL+BK0UooUIkk4EG0EtYnkQ63TpPIs4xY2Os5fdPS/cfE2Su8vu5r5v53kBUCgUWUbO18CzY6Ohy/HePjpe1prPugKGfDG+tzLldKGnTQh9KCKvNsAR864ZlxUROFGCKmDQmDdVQuUhDAEAasu5nCrApQLSwrykBFQAglOCxgG+JyhXdn89fl6r93WdKaS9rwrgbAAXw+PekmwAMllYq0SOt+5qsRbGfZ9TBLUB0u9QBVAFSMziHeZi/cObdyvG4yricH061vo4pagX4E6UNkrkSOPXO417vlyJMoWvtkqQbAm1Ccg8XX/juqFeINEb0O50od3ppmYcjQPi2gC6Z+jelzA+OuzEBuA4cXMCtFmqAFMFoF+ktTcuEkSEL3mv/p+OR+fj1in9DlUAZwPi1thy85/Jhq50vqZdH0EVYDsARmJcPs/hrHoS+bxzvN/XvBoHpK0qLClhafMAAABeWxeR43OFbQAAeLw6isW8bX9AbQBYdmt/+tu6VQSJCuHyejqedob+2wtwESIy9XS7HLl+sfgQ2fMU3PVUCdodTlt3GEGtOO7py+Meg1vV4M/rpHFQCdodHpTOEGJyZuL7XQCZKIllNhLk/D5n3U3Pm9b5TTtcqgBfNoDLDRaLBxGm0StQIPPoBeJmfXKHqxe5amcoaS+AjKISVhdGIufvnwOjbNCUedNusSrA9wS0YoQMS5Gfq4qPlDtoHGD79HdanhOU6geqgH5tADLPWWeapSXNvJQ1ai5gawMkBXD5fFJxhbQeqV6gCnD1HyBf/+nxvZ7MK0ChUCgUWcYXkadXhDSdJBsAAAAASUVORK5CYII=",
    "sleep2": "iVBORw0KGgoAAAANSUhEUgAAAEgAAABACAYAAAC5vjEqAAACS0lEQVR42u2csUrDUBSG/4gP0NmhuDmIY0HdXKSLBbuIPkAnqdDBh3AQWwSfoIqLQl3EpVsV3BQFVxVnn8A4lDvkNMm9ae5NbuD/tyZtUnK/nvOfc+9tACpW15ePIQAs8FGkK7B1odWlWph2/u3nN6jiAyJBGi3aIudoq576vv4YYRVJIkGuCZJq7bQir0d3o0o/IBJUNEFV8TdSewcbAX2QDz5IZrP++NNrH6RIkQQxBrkiSOeYs6ossnTkkCDbWczUMWdV0Q7blBwSZCsGZSVnv3sYezx8nY5FsPYHALganEfOd4YvgU8+iATlJSgvOSvbXQDAx8MgliAlRVJRBLEW860WS4o5M6gKcuTnO8OOE5+V13eRoKwEufI7ZfmsJN9lShQJchWDTGOPTuu7xzAhZ977Sb81221Id/IkqKyOovI/OiWRY4tQeR1JlK5bQYKq1pO2RY7u+pIkRc7T7UkkNpIgVwSpEZh3xC96ZwCA2rIfECtymMVYrM7vx1Tc4QNCjn6QaU1kK9sk+RJX2UzeT87b0QdVzQepEZTEypG2VYshY7+IBJVFkOxJ6/yHrqrPSoKOWFkLJlX1JMhXJ53025cdPzjqSctslUQSCcpKkBzJonvTRc3RmxJLglxnMdNYpJtZLUuc1eDqDrY7qrFG0d0KM79XwZIgrnIlQVxpjwJXl0iySVDROw7lfjFg5PWOQ/X9n+83I8cbzQl3+3C/WAZyvt6/AQDt3jRm3pzWmcVKIahqe1QbzUmsL2v3wBjEf16gk6Yo3/UPtaUfcq+rYNMAAAAASUVORK5CYII=",
    "ban4": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAArklEQVR42u2XPQ5AMBhAVcxidgWLxWK1mB3F6ZzAYuYAiNkNWLWLiK+UvLc1nV7yvv4oz3GSONqO6yINtX3f+zgIvI1yvfmuybX9rGxJCAFJAtebn4aZhBD41QycNU9CCPztLXS1efPcr+pRW/fLqkgIAZdmwGzcRLp5EkLg6Rm427h08ySEgPQMSDduu3kSQsD2n/juuW4i3TwJIWD7LXR2L1xFunkSQgAAAECQHa+EQ+SzYwPEAAAAAElFTkSuQmCC",
    "banE4": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAAmElEQVR42u2XsQ2AMAwEE8QUULIMYhpGYRrEMpRkDaihIEL5gIPu2lQnnRXbO+MM/bjfvVeucBD4Gm+9+S2sp/e26UgIASW19eZJCIG/zUBq8ySEQGm7UGrz191nXiZPQghYmoHYzapunoQQeHsG1I2nNk9CCKhnIHfj6uZJCIHcN7H15kkIgdy7UOxfeIq6eRJCAAAAQMgBOUY1oxrtHPgAAAAASUVORK5CYII=",
    "ban3": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAmUlEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZEQZrmgakiE0fAtGYqIJOWcFFT2Cs68++8A4GmU0izLkqEEGlETTaC6jSpSRGjWURNNolJEUZZREDbWiaTTKyG5+kJqDkAEl0TQaZWQXjLhyHDGAkmgajbJRMApGwWACALs6Q9CYG0X3AAAAAElFTkSuQmCC",
    "banE3": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAh0lEQVR42mNkGCDg5VHwH5s4E8MgA4POQYwDFU1Pn92Fi0tLKY9GGdGAZaCiaciE0MiIMlKjaTTKBqRgJDWakAvDbTsmMI5GGc2iDFezgZJoGs1lVIkySqKG1GgajTKSooxaUUNJNI1GGdnNj4GKptEoI7tgxJXjiAGURNNolI2CUTAKBhMAACQ5NY/FZk+6AAAAAElFTkSuQmCC",
    "icon": "iVBORw0KGgoAAAANSUhEUgAAAHIAAAByCAYAAACP3YV9AAADK0lEQVR42u2dv0sjQRTHJ3KNzWHtL0gliHdcIwQ7EcTmBDutrA/Ekyv8IyxEg2Cd6q4TYiPCYXcINoIipBJyerVduovdMsW85E12Nzuz+/mAsMTd7I8v78vbN28mtZnpz30D0TPBI0BIQEhASEBIhASEBIQEhERIQEhASEBIQMhS8SGWC50y3ULO+2bmiUhASIjdWiUL/b5ajMWd3nSjsFwiEmuFkKiF0Hxl22lRFprGckOwWSISawWsNVI7DdlmiUisFSprrWWy09BslojEWsFQa03Hzv7e0H1+Ns8yP5aIBISEMWStmlF7O3PzzVo1NjhONJYrZa2+z4qIxFqhUlmrrz1KI+yx2Kl0bRqbTfOsfG2WiMRaoZQFgc2vm8J/2kNtVrLThfV95+ed62auD0VzXo3N2nYqPZ/2ZZuIBIREyKJ4feslf2U6FxEJCEnWOgAp+/ItCEjMTE2OLWu1z2Uym27QJiIBIbFWoxhq0dimZiin/zCR+Yt/Y+vQ+fntxdHQY6XzSteZx7MiIrFWqGzWmlXfZu3T/5GPPf9xkmy3nv8l24+dX879lxa2k+3d+nSy/e34YPTrvCl+LQIiEmsF+lqN3NTk2yFgW2JLyFQ1x+bRiEVEAkIa+lpNcBNdJZttKCxUk7VKSEUDyU6Z6AoICYFkrbo65Jlzn7urFefeyxt/vK5B/p5Dp+2HvAoWEYm1AtY6wlCXxN+nl5HPax87tzgb9TquRCTWChQElBNmpRdzuyAgZZ6TdXfbf++56cxyNeeSMliyVkBIKMHyLBpsCyUiASGBYayhtU07w9RksNKLv6Y2m9Xcf5ZnAYQkaw2ENGu6+tZgbbvOqrGK5VkAa8VaI8W2RHtkf+3LR+f+v++7XjOzsrLTNIsNEpFYK2CtprgpBlKhIE3PqonkF2OJSKwVTJVqrZqsrEy/jaW5rzy6C4hIrBVKn7Xadqp56ZYanGKxU9/GLSISEJKsdQzW6juJ1QRW4/W9rzz6YIlIrBUoCJh4ZjnFcl9EJNYKlRrGisUqY78vIhJrBYQEhASEREhASEBIQEiEBIQEhASEBIRESEBIQEgYyDtSwTALBah3ggAAAABJRU5ErkJggg==",
    "banP14": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAApklEQVR42u2XMQ5AMBhG28YpGDmMOI2jOIlFIs5hNxiYTC7AqhaR/o1W3tuaTi95X5RWgVOV9XE9F6a17o2KHAS+Jgm9+WWdrPt520kIgV9t4Kl5EkLgbxtwbZ6EEIhtA67NZ2lunfux0ySEgCBauvE7zs0PjSYhBL7cgHTjrs2TEALSG/DduHTzJISA7/+B0JsnIQR8v4WevgtvkW6ehBAAAAAQ5ATptzkh/KpGDwAAAABJRU5ErkJggg==",
    "banP13": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAkklEQVR42mNkGCDg5VHwH8ZWYVoHF2diGGRg0DmIZaCi6emzu3Dxh28+jUbZ4IkyXNE0ZEJoZEQZqdE0GmUDEmWkRpO0lDKcve3SZsbRKCMWMFISNciA5GjaMYFxNJdRNcooiRpSo2k0ykiKMmpFDSXRNBplZNdlAxVNo1FGdsGIK8cRAyiJptEoGwWjYBQMJgAAvn45DSvIJz0AAAAASUVORK5CYII=",
    "banP24": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAAyElEQVR42u2WMQrCQBAAs2It1rG0tLHxBTbB1/iOVD7EThB7wQcIWghWmlQWeYCgrZvmCO6ZNcx0xzY3MMeeJM6ZpMPX53k+Hah5L/lzEGgb8XahRbZUza/zi5rPsgMJIWBJ31vzRXlV89v5TkIIdOoNhJonIQS69hf6tvnnY6/Op7ISEkLA0x6oN16nafOjdKzO2+NGSAiBNveAdePB5ncrISEEfvkGYjdu3TwJIRD7L+S9eRJCIPZfKLQXmmLdPAkhAAAAYMgbUmY7p44qOsYAAAAASUVORK5CYII=",
    "banP23": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAqUlEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzESE/LvDwK4NG0pusWXNzU49holBENWOgZTU+f3YWLP772ZGiE0MiIMlzRNCRDaPgWjKRG0583h+Hsq88+MI5GGc1yGXLUIANioklaShnO3nZpM+NoLqNqLqMkanBG044JjKMFI8VRRq2ooSSaRqOM7IJxoKJpNMrILhhx5ThiACXRNBplo2AUjILBBADqeDuTxla52AAAAABJRU5ErkJggg==",
    "banP34": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAA0UlEQVR42mNkGORAW0rgPzLf2YAPRZ6JYYiDUQ8MNGAc7Gn+9A4rFHlTj2OjSWjUA9QELIM9zT++9mQ0CY16YFjlAS+PApQ0v6br1mgSGvXAsM4D6Gn+6bO7eNWjl/tBRY9Q+FeffWAcTUKjHhhMeQA9jaMDaqf50SQ06gF694kpTeOEwJ83h0lK86NJaNQD1K4HaJ3G0YG0lDIKf9ulzYyjSWjUA4OpLUTzNL9jAuNoDIx6YDC3hQjVC6QCaqf50SQ06oFRMApGwSgYBaOAigAAmMJBrScS8NEAAAAASUVORK5CYII=",
    "banP33": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAsklEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZESZl0cBPJrWdN0a2iE0fKMMOZqePruLVQ1yzgoqegRnX332gXE0ymgWZchRgwwoiabRXEaV5gepUYML/HlzmGA0jUYZSbmMWlGDDKSllOHsbZc2M47WZTQrGKkWTTsmMA6bEBrcBSOuHEcMoCSaRqNsFIyCUTCYAAAP/UGZiuQ1uwAAAABJRU5ErkJggg==",
    "banP44": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAA0UlEQVR42mNkGORAW0rgPzLf2YAPRZ6JYYiDUQ8MNGAc7Gn+9A4rFHlTj2OjSWjUA9QELIM9zT++9mQ0CY16YFjlAUJpfjQJjXpguLWFvDwKUNL8mq5beNWjl/tBRY9Q+FeffWAcTUKjHhhM9QB6GkcHT5/dpWqaH01Cox6gdx6gNI1TO82PJqFRD1C7LUTtNE4I/HlzmKI0P5qERj1A63qA2mleWkoZhb/t0mbG0RgY9cBg7hMTqhdIBdt2TGAcjYFRD4yCUTAKRsEoGAWDFAAA9vxEqt0GvRoAAAAASUVORK5CYII=",
    "banP43": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAtUlEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZEQZrmgakiE0fAtGL48CeDSt6bqFVQ1yzgoqegRnX332gXE0ymiWy5CjBhk8fXaX7GgazWVUiTJSo4aSaBqNMpIKRkqiBhf48+YwSdE0GmVk5zJKoklaShnO3nZpM+OwCaHB3fzAleOIAdt2TGAcliE06Bw0CkbBKKA1AADt50SWmWiYQwAAAABJRU5ErkJggg==",
    "banP54": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAAxklEQVR42mNkGORAW0rgPzLf2YAPRZ6JYYiDUQ8MNGAc7Gn+9A4rFHlTj2OjSWjUA9QELIM9zT++9mQ0CY16YFjlAUJpfjQJjXpguLWFSE3z6OV+UNEjFP7VZx8YR5PQqAcGUx7w8ij4j09+Tdctqqb50SQ06gF6t4UIpfGnz+6SZCGlaX40CY16gNp5gNppnNZpfjQJjXqA1vUApWkeHVA7zY8moVEP0Lo/QKheIBVs2zGBcTQGRj0wCkbBKBgFo2AUDFIAAKuaRmgST9rbAAAAAElFTkSuQmCC",
    "banP53": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAqUlEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZEQZrmgakiE0fAtGYqIJOWcFFT2Cs68++8A4GmU0izIvj4L/2MTXdN0iO5pGcxlVCkZcUfP02V2ChpIaTaNRRlKUURI11Iqm0SgjO5eRGk3IgJJoGo0ysusyXDmOGLBtxwTGYRlCg85Bo2AUjAJaAwAnJkZUPbB7xQAAAABJRU5ErkJggg==",
    "banP64": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAAxklEQVR42u2XKw7CQBBAdwmaoLkCBoPBYhokJ2k4EaKH4AQgcCTgEHxa3QsQsJ01m01mYWjec5NVL3nb7nhnnOlk/O7Oy9lInA/cn4PAr/HWmz/uFuJ8XuxJCAFNhtabf1yeJIRAr+5ArHkSQqBvb6HU5sPv/npzF/O5aT0JIWDpDqyKUjR+O21dzuZJCIFv34Gw8ZC6uYr5UL2yNk9CCGjvA6mNp6LdPAkhkHsntt48CSGQ+y0U+y/ECPcB7eZJCAEAAABFPq60UGoQqiH6AAAAAElFTkSuQmCC",
    "banP63": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAqUlEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZEQZrmgakiE0fAtGYqIJOWcFFT2Cs68++8A4GmU0izIvjwJ41Dy8tICBGtE0msuoEmXIUYMMnj67C2cfX/KXKtE0GmUk1WXERA0xgJJoGo0yspsfAxVNo1FGdsGIK8fhAsh1GSXRNBplo2AUjILBBAD86VBW80qX0AAAAABJRU5ErkJggg==",
    "banP74": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAAzklEQVR42mNkGORAW0rgPzLf2YAPRZ6JYYiDUQ8MNGAc7Gn+9A4rFHlTj2OjSWjUA9QELIM9zT++9mQ0CY16YFjlAUJpfjQJjXpguLWFSE3z6OV+UNEjFP7VZx8YR5PQqAcGUx5AT+PogNppfjQJjXqA3nnAy6MAbxpf03WLJAspTfOjSWjUA9TuDxBK40+f3aXIAmqn+dEkNOoBWveJSU3zhMZtqJ3mR5PQqAdo3RYiVC+gg4eXFuCVp3aaH01Cox4YBaNgFIyCUTAKqAgAMqdKanGghzcAAAAASUVORK5CYII=",
    "banP73": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAArklEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZEQZrmgakiE0fAtGYqIJOWcFFT2Cs68++8A4GmU0izLkqEEGlETTaC6jSpR5eRRgjZo1XbcIGkpqNI1GGUl1Ga6oefrsLkkGURJNo1FGdvODmGjC1dKjJJpGo4zsghFXjkMGDy8twCpOSTSNRtkoGAWjYDABAFQtSlZzOgmJAAAAAElFTkSuQmCC",
    "banP84": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAAyUlEQVR42mNkGORAW0rgPzLf2YAPRZ6JYYiDUQ8MNGAc7Gn+9A4rFHlTj2OjSWjUA9QELIM9zT++9mQ0CY16YFjlAUJpfjQJjXpguLWFSE3z6OV+UNEjFP7VZx8YR5PQqAcGUx5AT+PogNppfjQJjXqA3nmA0jRO7TQ/moRGPUDtPODlUYA3ja/pukWRBdRO86NJaNQDtO4TP312l6I0jg6oneZHk9CoB2jdFkKvFx5eWkCRBdRO86NJaNQDo2AUjIJRMApGARUBAIOwSM/W89lWAAAAAElFTkSuQmCC",
    "banP83": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAqUlEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZEQZrmgakiE0fAtGYqIJOWcFFT2Cs68++8A4GmU0izLkqEEGlETTaC6jSpSRGjWURNNolJEUZV4eBVijZk3XLZIMoiSaRqOM7ObH02d3SYoaZEBJNI1GGdkFI3KOe3hpAUkGURJNo1E2CkbBKBhMAABmMUi73NnJKwAAAABJRU5ErkJggg==",
    "banP94": "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAAv0lEQVR42u2XLw6DMBhH2wW9TO8KGAwGO0MmOcmyE3EMToDBkTC/P5neDcDSGkL4sXXkPddUveR9zVdrAic+Hvrx+ZTsnfud+XMQ+DU29OabKnPu07wmIQSURKE3/7y9SAiBTc3AVPMkhMDWdqG5zfvvfnF9OOfu/bEkhEBIM+A37qNunoQQ+PYMLG1c3TwJIaCegXN+cRq/t6VR7uvq5kkIgbX/xEvfdR918ySEwNq70NTuMxd18ySEAAAAgJABwvdG5KHVQ0QAAAAASUVORK5CYII=",
    "banP93": "iVBORw0KGgoAAAANSUhEUgAAACQAAAAkCAYAAADhAJiYAAAAo0lEQVR42mNkGCCgLSXwH8Z2NuCDizMxDDIw6BzEOFDRdHqHFVzc1OPYaJQRDVgGKpoeX3syNEJoZEQZrmgakiE0fAtGYqIJOWcFFT2Cs68++8A4GmU0izLkqEEGlETTaC6jSpSRGjWURNNolJEUZV4eBfCoeXhpAQO5dRAl0TQaZWQ3P0jNQciAkmgajTKyC0ZchSExgJJoGo2yUTAKRsFgAgAX3EbQZq6C6QAAAABJRU5ErkJggg==",
    "tray32": "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAACLElEQVR42u1XvUsjURD/vSWNzbH16glWgYuKjRCuE0FEMJDu5IqrBYlikT9iC9FwcJDuKu0Wck0Qgp2sXBPi5cBK8GPrxYB2PguZ5e3bfdnZfFR3U4Vhdn7zfvMZ4F8Xkce45NiSY9cPQrbfQh7g/bV5ltOTC0huIIIDzgVOBnKXGYQ1LXBiLCtt1rTAuUEU8jrcqe1Fv08b34263F2gRtkPQqEzoIJwRA2EakHHiBjQwaiKRwWnb9Qg0jD6QShiNVDZrqCyXUHay4sbNRQ3apnAqp0a+P7afOSf3QW6PIYvE7ExFmHrVyvKWZrM2jO4OW8MdThrzxhnAtBKD6AfhELNu1ow8vqdpDTgcrUOAPA9N9KRHX2n+tQxYgyYJpZYek3ofhwe4+dtgD83ZwCAxeIXfFtwsHt0kPzuYviOsPK0E4kKNEzHmQmCO4qpool2ADEGSCgdBM7ZB5nLqOTYsvl1WZYcWz73tuRzb0uWHFvKQVvKQTuhJ1vO+rZG2e33fx/A0Y31cp2BwVVTDq6asdcSA/Ry1YZYmMhBYpKX28Z0TzK1CGk4+Z6LcrWO3+3PEfUfP81hdfMyNnbTjhLjMuLu9ay8+55rbD3TMhopBb7nYnWzjvWVDwCATvcuNg1N4Glr2coLTi/0PRed7hM63adE73M6i1Igss7vcc8yqh21ltT2LKSBq3SWq3WMcxWTL5MfkRWAPn7z1oruRx9OgvMPaNSJNik//2Wq8gbOTGaNp+0LiQAAAABJRU5ErkJggg==",
}

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
SHORT_DAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


# --------------------------------------------------------------------------- config
def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception as e:  # noqa
            print("! Không đọc được claude_meter_config.json:", e)
    else:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
    if "--demo" in sys.argv:
        cfg["source"] = "demo"
    for a in sys.argv:
        if a.startswith("--widget="):
            cfg["widget"] = a.split("=", 1)[1]
    if "--no-widget" in sys.argv:
        cfg["widget"] = "off"
    return cfg


def save_config(cfg):
    keep = {k: cfg.get(k, v) for k, v in DEFAULT_CONFIG.items()}
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, indent=2)


def clean_key(raw):
    k = (raw or "").strip().strip('"').strip("'").strip()
    if k.lower().startswith("sessionkey="):
        k = k.split("=", 1)[1]
    return k.split(";")[0].strip()


# --------------------------------------------------------------------------- data sources
class SourceError(Exception):
    pass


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
    blobs = []
    path = os.path.join(os.path.expanduser("~"), ".claude", ".credentials.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            blobs.append(f.read())
    if platform.system() == "Darwin":
        try:
            out = subprocess.run(
                ["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                blobs.append(out.stdout.strip())
        except Exception:
            pass
    for b in blobs:
        try:
            data = json.loads(b)
            t = (data.get("claudeAiOauth") or {}).get("accessToken")
            if t:
                return t
        except Exception:
            continue
    return None


def fetch_claude_code():
    tok = claude_code_token()
    if not tok:
        raise SourceError("Không tìm thấy đăng nhập Claude Code trên máy này")
    try:
        return _http_json("https://api.anthropic.com/api/oauth/usage", {
            "Authorization": "Bearer " + tok,
            "anthropic-beta": "oauth-2025-04-20",
            "Accept": "application/json",
            "User-Agent": "claude-meter/1.0",
        })
    except SourceError as e:
        if "401" in str(e) or "403" in str(e):
            raise SourceError("Đăng nhập Claude Code đã hết hạn – mở Claude Code gõ 1 câu bất kỳ để làm mới")
        raise


_org_cache = {}


def fetch_session_key(key):
    if not key:
        raise SourceError("Chưa có sessionKey – mở http://localhost:8787/setup để dán")
    h = {
        "Cookie": "sessionKey=" + key,
        "Accept": "application/json",
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"),
        "Referer": "https://claude.ai/settings/usage",
    }
    try:
        return _fetch_session_key(key, h)
    except SourceError as e:
        if "session_invalid" in str(e) or "HTTP 401" in str(e) or "Invalid authorization" in str(e):
            raise SourceError("sessionKey sai hoặc đã hết hạn – vào claude.ai lấy sessionKey mới rồi dán lại")
        if "HTTP 403" in str(e):
            raise SourceError("claude.ai chặn yêu cầu (403) – thử lấy sessionKey mới, hoặc dùng Claude Code")
        raise


def _fetch_session_key(key, h):
    org = _org_cache.get(key)
    if not org:
        orgs = _http_json("https://claude.ai/api/organizations", h)
        if not orgs:
            raise SourceError("Tài khoản không có tổ chức nào")
        pick = orgs[0]
        for o in orgs:
            caps = o.get("capabilities") or []
            if "chat" in caps:
                pick = o
                break
        org = pick["uuid"]
        _org_cache[key] = org
    return _http_json("https://claude.ai/api/organizations/%s/usage" % org, h)


_demo_t0 = time.time()


def fetch_demo():
    # phần trăm đã dùng chạy vòng để xem đủ các trạng thái
    k = ((time.time() - _demo_t0) / 4.0) % 120
    used = min(100.0, k)
    if os.environ.get("CLAUDE_METER_DEMO_USED"):
        used = float(os.environ["CLAUDE_METER_DEMO_USED"])
    now = dt.datetime.now(dt.timezone.utc)
    return {
        "five_hour": {"utilization": used, "resets_at": (now + dt.timedelta(hours=2, minutes=14)).isoformat()},
        "seven_day": {"utilization": 59.0, "resets_at": (now + dt.timedelta(days=3, hours=5)).isoformat()},
        "seven_day_opus": {"utilization": 88.0, "resets_at": (now + dt.timedelta(days=3, hours=5)).isoformat()},
    }


def fetch(cfg, state=None):
    src = cfg.get("source", "auto")
    if src in ("auto", "chrome") and state is not None and state.pushed and time.time() - state.pushed_at < PUSH_FRESH:
        return state.pushed, "chrome"
    if src == "demo":
        return fetch_demo(), "demo"
    if src == "claude_code":
        return fetch_claude_code(), "claude_code"
    if src == "session_key":
        return fetch_session_key(cfg.get("session_key", "")), "session_key"
    errors = []
    waiting = state is not None and os.path.isdir(EXT_DIR)
    if waiting and time.time() - state.started < 90 and not state.pushed:
        raise SourceError("Đang chờ số liệu từ tiện ích Chrome (khoảng 1 phút)...")
    if src == "chrome":
        raise SourceError("Chưa nhận được số liệu từ tiện ích Chrome – mở Chrome (đã đăng nhập claude.ai)")
    if claude_code_token():
        try:
            return fetch_claude_code(), "claude_code"
        except SourceError as e:
            errors.append("Claude Code: %s" % e)
    if cfg.get("session_key"):
        try:
            return fetch_session_key(cfg["session_key"]), "session_key"
        except SourceError as e:
            errors.append("claude.ai: %s" % e)
    if waiting:
        raise SourceError("Chưa nhận được số liệu từ Chrome – hãy mở Chrome (đã đăng nhập claude.ai), "
                          "khoảng 1 phút sau sẽ tự cập nhật")
    if not errors:
        errors.append("Chưa nhận được số liệu: mở Chrome (đã đăng nhập claude.ai) và cài tiện ích "
                      "Claude Meter – xem http://localhost:8787/setup")
    raise SourceError(" | ".join(errors))


# --------------------------------------------------------------------------- shaping
def parse_iso(s):
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if "." in s:  # cắt phần lẻ giây cho Python cũ
        head, rest = s.split(".", 1)
        tz = ""
        for sign in ("+", "-"):
            if sign in rest:
                tz = sign + rest.split(sign, 1)[1]
                break
        s = head + tz
    try:
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d
    except Exception:
        return None


def reset_text(when, short_window):
    if not when:
        return "Chưa rõ giờ đặt lại"
    local = when.astimezone()
    now = dt.datetime.now().astimezone()
    secs = max(0, int((local - now).total_seconds()))
    clock = local.strftime("%H:%M")
    if short_window or secs < 20 * 3600:
        h, m = secs // 3600, (secs % 3600) // 60
        span = ("%dg %02dp" % (h, m)) if h else ("%d phút" % m)
        return "Đặt lại sau %s · lúc %s" % (span, clock)
    return "Đặt lại %s · %s" % (WEEKDAYS[local.weekday()], clock)


class History:
    def __init__(self):
        self.data = {}
        if os.path.exists(HISTORY_PATH):
            try:
                with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                    self.data = json.load(f)
            except Exception:
                self.data = {}

    def add(self, used):
        day = dt.date.today().isoformat()
        if used > self.data.get(day, -1):
            self.data[day] = round(used, 1)
            keep = sorted(self.data)[-30:]
            self.data = {k: self.data[k] for k in keep}
            try:
                with open(HISTORY_PATH, "w", encoding="utf-8") as f:
                    json.dump(self.data, f)
            except Exception:
                pass

    def last7(self):
        today = dt.date.today()
        out = []
        for i in range(6, -1, -1):
            d = today - dt.timedelta(days=i)
            v = self.data.get(d.isoformat())
            out.append({"label": SHORT_DAYS[d.weekday()], "used": v, "today": i == 0})
        vals = [x["used"] for x in out if x["used"] is not None]
        avg = round(sum(vals) / len(vals)) if vals else None
        return out, avg


def shape(raw, history):
    meters = []

    def add(key, label, short):
        blk = raw.get(key)
        if key == "five_hour" and (not isinstance(blk, dict) or blk.get("utilization") is None):
            m = {"key": key, "label": label, "used": 0, "left": 100, "reset_epoch": None, "reset_clock": "",
                 "reset_text": "Chưa bắt đầu phiên · phiên tính từ tin nhắn đầu tiên"}
            meters.append(m)
            return m
        if not isinstance(blk, dict) or blk.get("utilization") is None:
            return None
        used = max(0.0, min(100.0, float(blk["utilization"])))
        when = parse_iso(blk.get("resets_at"))
        m = {
            "key": key, "label": label,
            "used": round(used), "left": int(round(100 - used)),
            "reset_epoch": int(when.timestamp() * 1000) if when else None,
            "reset_clock": when.astimezone().strftime("%H:%M") if when else "",
            "reset_text": reset_text(when, short),
        }
        meters.append(m)
        return m

    five = add("five_hour", "Phiên 5 giờ", True)
    week = add("seven_day", "Tuần · Tất cả model", False)
    if not add("seven_day_opus", "Tuần · Opus", False):
        add("seven_day_sonnet", "Tuần · Sonnet", False)

    if five:
        history.add(five["used"])

    limited = None
    for m in meters:
        if m["left"] <= 0:
            if limited is None or (m["reset_epoch"] or 0) > (limited["reset_epoch"] or 0):
                limited = m
    days, avg = history.last7()
    breakdown = []
    bd = raw.get("seven_day_breakdown")
    if isinstance(bd, dict):
        for r in bd.get("rows") or []:
            try:
                breakdown.append({"key": r.get("key"), "name": r.get("display_name") or r.get("key"),
                                  "percent": int(round(float(r.get("percent") or 0))),
                                  "of_limit": int(round(float(r.get("percent_of_limit") or 0)))})
            except Exception:
                pass
    return {
        "breakdown": breakdown,
        "raw": raw,
        "meters": meters,
        "limited": limited,
        "history": days,
        "avg": avg,
    }


# --------------------------------------------------------------------------- state
class State:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.history = History()
        self.payload = {"ok": False, "error": "Đang lấy dữ liệu lần đầu...", "meters": [],
                        "limited": None, "history": self.history.last7()[0], "avg": None}
        self.last_ok = None
        self.ipad_seen = 0.0
        self.wake = threading.Event()
        self.pushed = None
        self.pushed_at = 0.0
        self.started = time.time()

    def push(self, raw):
        self.pushed, self.pushed_at = raw, time.time()
        self.wake.set()

    def snapshot(self):
        with self.lock:
            p = dict(self.payload)
        now = int(time.time() * 1000)
        p["now_epoch"] = now
        meters = []
        for m in p.get("meters") or []:
            m = dict(m)
            if m.get("reset_epoch") and m["reset_epoch"] <= now:
                m.update(used=0, left=100, reset_epoch=None, reset_clock="",
                         reset_text="Đã đặt lại · đang chờ số liệu mới")
            meters.append(m)
        p["meters"] = meters
        lim = None
        for m in meters:
            if m["left"] <= 0 and (lim is None or (m["reset_epoch"] or 0) > (lim["reset_epoch"] or 0)):
                lim = m
        p["limited"] = lim
        p["stale"] = not self.last_ok or time.time() - self.last_ok > 300
        return p

    def loop(self):
        while True:
            try:
                raw, src = fetch(self.cfg, self)
                shaped = shape(raw, self.history)
                self.last_ok = time.time()
                shaped.update({"ok": True, "error": None, "source": src,
                               "updated": dt.datetime.now().strftime("%H:%M")})
                with self.lock:
                    self.payload = shaped
            except Exception as e:
                msg = str(e) if isinstance(e, SourceError) else ("Lỗi: %r" % e)
                print("! " + msg)
                with self.lock:
                    self.payload = dict(self.payload, ok=False, error=msg)
            wait = 4 if self.cfg.get("source") == "demo" else max(30, int(self.cfg.get("refresh_seconds", 60)))
            self.wake.wait(wait)
            self.wake.clear()


# --------------------------------------------------------------------------- web
PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<title>Claude Meter</title>
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black">
<meta name="apple-mobile-web-app-title" content="Claude Meter">
<link rel="apple-touch-icon" href="/icon.png">
<style>
html,body{margin:0;padding:0;height:100%;background:#0f0f0f;color:#efeee8;overflow:hidden}
body{font-family:'Avenir Next','Segoe UI','Helvetica Neue',Helvetica,Arial,sans-serif;-webkit-text-size-adjust:none;-webkit-user-select:none;user-select:none}
#app{position:absolute;left:0;top:0;overflow:hidden;background:#0f0f0f;background-repeat:repeat;-webkit-transform-origin:0 0;transform-origin:0 0}
.ab{position:absolute}
canvas{display:block}
.head{font-size:22px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;white-space:nowrap}
.head b{display:inline-block;width:16px;height:16px;background:#efeee8;-webkit-transform:rotate(45deg);transform:rotate(45deg);margin-right:13px;vertical-align:1px}
.hr{white-space:nowrap;font-size:20px;text-align:right}
.hr .d{font-weight:700}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin:0 8px 0 26px;vertical-align:2px}
.lbl{font-size:17px;color:#7c7b76;letter-spacing:.04em;white-space:nowrap}
.sub{color:#9a9993}
.dim{color:#6a6a66}
.err{font-size:15px;color:#E5534B;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pct{font-weight:200;line-height:1}
.status{font-size:22px;font-weight:600;letter-spacing:.03em;line-height:1.35}
.status .tag{display:inline-block;padding:2px 10px;background:#efeee8;color:#0f0f0f;font-weight:700;margin-right:12px;letter-spacing:.06em}
.status .tag.warn{background:#F2C14E}
.status .tag.bad{background:#E5534B;color:#fff}
.status .tip{display:block;font-size:17px;font-weight:400;color:#9a9993;letter-spacing:0;margin-top:8px;line-height:1.4}
.m .pip{display:block;width:8px;height:8px;border-radius:50%;background:#efeee8;margin-bottom:12px}
.m .n{font-size:18px;font-weight:500;margin-bottom:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.m .row canvas{display:inline-block;vertical-align:bottom}
.m .u{display:inline-block;vertical-align:bottom;margin-left:10px;line-height:1;color:#9a9993}
.m .bar{height:3px;background:#2c2c2a;margin:12px 0 8px}
.m .bar div{height:3px;background:#efeee8}
.m .r{font-size:16px;color:#9a9993;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panel{background:#141413;overflow:hidden}
.panel .t{font-size:17px;color:#7c7b76;white-space:nowrap}
.panel .t b{color:#efeee8;font-weight:600}
.link{font-size:16px;color:#7c7b76;white-space:nowrap;text-decoration:none;-webkit-user-select:text;user-select:text}
.link b{color:#efeee8;font-weight:500}
.day{text-align:center;font-size:16px;color:#7c7b76}
.day.on{color:#efeee8;font-weight:700}
.wait{font-size:30px;line-height:1.4}
.wait span{display:block;font-size:20px;color:#9a9993;margin-top:8px}
</style>
</head>
<body>
<div id="app"></div>
<script>
var S = null, offset = 0, lastOk = 0, VER = '__VER__', ADDR = '__ADDR__';
var K = 1, MODE = 'land', W = 1024, H = 748, P = 45, CW = 155, CD = null;
var THU = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy'];
var INK = '#efeee8';

// ---------- so hinh khoi (giong mat "The gioi" cua dong ho) ----------
var GL = {
 '0': [{p: [[0,0],[4,0],[4,5],[0,5]], c: true}, {p: [[1.25,3.75],[2.75,1.25]]}],
 '1': [{p: [[0.7,1.4],[2.6,0],[2.6,5]]}],
 '2': [{p: [[0,0],[4,0],[4,2.5],[0,2.5],[0,5],[4,5]]}],
 '3': [{p: [[0,0],[4,0],[4,5],[0,5]]}, {p: [[1.3,2.5],[4,2.5]]}],
 '4': [{p: [[0,0],[0,3.1],[4,3.1]]}, {p: [[3,1.4],[3,5]]}],
 '5': [{p: [[4,0],[0,0],[0,2.5],[4,2.5],[4,5],[0,5]]}],
 '6': [{p: [[4,0],[0,0],[0,5],[4,5],[4,2.5],[0,2.5]]}],
 '7': [{p: [[0,0],[4,0],[1.4,5]]}],
 '8': [{p: [[0,0],[4,0],[4,5],[0,5]], c: true}, {p: [[0,2.5],[4,2.5]]}],
 '9': [{p: [[4,2.5],[0,2.5],[0,0],[4,0],[4,5],[0,5]]}]
};
function dist(a, b) { var dx = a[0] - b[0], dy = a[1] - b[1]; return Math.sqrt(dx * dx + dy * dy); }
function cutTo(c, prev, cur, next, r) {
  var a = dist(prev, cur), b = dist(cur, next), rr = Math.min(r, a / 2, b / 2);
  c.lineTo(cur[0] + (prev[0] - cur[0]) / a * rr, cur[1] + (prev[1] - cur[1]) / a * rr);
  c.lineTo(cur[0] + (next[0] - cur[0]) / b * rr, cur[1] + (next[1] - cur[1]) / b * rr);
}
function hardStroke(c, pts, closed, r) {
  var n = pts.length, i;
  if (closed) {
    var m = [(pts[0][0] + pts[n - 1][0]) / 2, (pts[0][1] + pts[n - 1][1]) / 2];
    c.moveTo(m[0], m[1]);
    for (i = 0; i < n; i++) { cutTo(c, i === 0 ? m : pts[i - 1], pts[i], pts[(i + 1) % n], r); }
    c.lineTo(m[0], m[1]);
  } else {
    c.moveTo(pts[0][0], pts[0][1]);
    for (i = 1; i < n - 1; i++) { cutTo(c, pts[i - 1], pts[i], pts[i + 1], r); }
    c.lineTo(pts[n - 1][0], pts[n - 1][1]);
  }
}
function techDigit(c, ch, x, y, w, h, color) {
  var g = GL[ch]; if (!g) return;
  var t = w * 0.27, sx = (w - t) / 4, sy = (h - t) / 5, ox = x + t / 2, oy = y + t / 2, i, j, pts;
  c.strokeStyle = color; c.lineWidth = t; c.lineCap = 'butt'; c.lineJoin = 'miter'; c.miterLimit = 4;
  for (i = 0; i < g.length; i++) {
    pts = [];
    for (j = 0; j < g[i].p.length; j++) { pts.push([ox + g[i].p[j][0] * sx, oy + g[i].p[j][1] * sy]); }
    c.beginPath(); hardStroke(c, pts, !!g[i].c, Math.min(sx, sy) * 0.85); c.stroke();
  }
}
function techW(s, dw) {
  var w = 0, i;
  for (i = 0; i < s.length; i++) { w += (s.charAt(i) === ':' ? dw * 0.3 : dw) + (i ? dw * 0.14 : 0); }
  return w;
}
function tech(s, dw, color) {
  var dh = dw * 1.25, gap = dw * 0.14, cwid = dw * 0.3, w = techW(s, dw), x = 0, i, ch;
  var r = (window.devicePixelRatio || 1) * K;
  var cv = document.createElement('canvas');
  cv.width = Math.max(1, Math.round(w * r)); cv.height = Math.round(dh * r);
  cv.style.width = Math.round(w) + 'px'; cv.style.height = Math.round(dh) + 'px';
  var c = cv.getContext('2d'); c.setTransform(r, 0, 0, r, 0, 0);
  for (i = 0; i < s.length; i++) {
    ch = s.charAt(i);
    if (ch === ':') {
      c.fillStyle = color; var q = dw * 0.25;
      c.fillRect(x + (cwid - q) / 2, dh * 0.28, q, q); c.fillRect(x + (cwid - q) / 2, dh * 0.62, q, q);
      x += cwid + gap;
    } else { techDigit(c, ch, x, 0, dw, dh, color); x += dw + gap; }
  }
  return cv;
}

// ---------- tien ich ----------
function $(id) { return document.getElementById(id); }
function pad(n) { return (n < 10 ? '0' : '') + n; }
function esc(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;'); }
function now() { return new Date().getTime() + offset; }
function el(html, x, y, w, h, cls, parent) {
  var e = document.createElement('div');
  e.className = 'ab ' + (cls || ''); e.innerHTML = html || '';
  e.style.left = Math.round(x) + 'px'; e.style.top = Math.round(y) + 'px';
  if (w != null) e.style.width = Math.round(w) + 'px';
  if (h != null) e.style.height = Math.round(h) + 'px';
  (parent || $('app')).appendChild(e); return e;
}
function rightAt(e, r) { e.style.left = 'auto'; e.style.right = Math.round(r) + 'px'; return e; }
function meterBy(key) {
  var ms = (S && S.meters) || [], i;
  for (i = 0; i < ms.length; i++) { if (ms[i].key === key) return ms[i]; }
  return null;
}
function whenText(ep) {
  if (!ep) return '';
  var d = new Date(ep), today = new Date(now());
  var hm = pad(d.getHours()) + ':' + pad(d.getMinutes());
  if (ep - now() < 20 * 3600000 && d.getDate() === today.getDate()) return 'lúc ' + hm;
  if (ep - now() < 20 * 3600000) return 'lúc ' + hm + ' mai';
  return THU[d.getDay()] + ' · ' + hm;
}
function cdText(ep) {
  var ms = Math.max(0, ep - now()), m = Math.floor(ms / 60000);
  return Math.floor(m / 60) + ':' + pad(m % 60);
}

// ---------- loi khuyen ----------
function advice() {
  var five = meterBy('five_hour'), week = meterBy('seven_day'), lim = S.limited;
  var used = five ? five.used : 0, a = {cls: '', tag: 'AN TOÀN', say: 'Còn rộng, dùng thoải mái.', tip: ''};
  if (five && !five.reset_epoch && !five.used) a.say = 'Chưa bắt đầu phiên, dùng thoải mái.';
  if (used >= 80) a = {cls: 'bad', tag: 'SẮP HẾT', say: 'Để dành, chỉ làm việc thật cần.', tip: ''};
  else if (used >= 50) a = {cls: 'warn', tag: 'CHẬM LẠI', say: 'Ưu tiên việc quan trọng, gom câu hỏi lại.', tip: ''};
  if (lim) {
    a = {cls: 'bad', tag: 'HẾT HẠN MỨC', say: 'Tạm nghỉ, đặt lại ' + whenText(lim.reset_epoch) + '.', tip: ''};
  }
  if (week && week.reset_epoch && !lim) {
    var left = week.reset_epoch - now(), days = left / 86400000;
    var pace = Math.round(Math.max(0, Math.min(100, (1 - days / 7) * 100)));
    var per = Math.round((100 - week.used) / Math.max(days, 0.5));
    var until = THU[new Date(week.reset_epoch).getDay()] + ' ' + whenText(week.reset_epoch).replace(/^.* · /, '').replace(/^lúc /, '');
    if (week.used >= 90) {
      a.tip = 'Tuần đã dùng ' + week.used + '% · gần chạm hạn mức tuần, đặt lại ' + until + '.';
      if (a.cls !== 'bad') { a.cls = 'bad'; a.tag = 'SẮP HẾT'; a.say = 'Hạn mức tuần gần hết, để dành.'; }
    } else if (week.used > pace + 10) {
      a.tip = 'Tuần đang nhanh hơn nhịp đều (' + week.used + '% so với ' + pace + '%) · nên giữ dưới ~' + per + '% mỗi ngày để đủ tới ' + until + '.';
      if (!a.cls) { a.cls = 'warn'; a.tag = 'CHẬM LẠI'; a.say = 'Phiên còn rộng nhưng tuần đang nhanh.'; }
    } else {
      a.tip = 'Tuần đã dùng ' + week.used + '% · nên giữ dưới ~' + per + '% mỗi ngày để đủ tới ' + until + '.';
    }
  }
  return a;
}

// ---------- ve ----------
function layout() {
  var w = window.innerWidth, h = window.innerHeight, r = w / h, app = $('app');
  if (r > 1.15) { MODE = 'land'; W = 1024; H = 748; }
  else if (r < 0.87) { MODE = 'port'; W = 768; H = 1004; }
  else { MODE = 'sq'; W = 768; H = 820; }
  K = Math.min(w / W, h / H);
  P = Math.round(Math.min(W, H) * 0.06); CW = (W - 2 * P) / 6;
  app.style.width = W + 'px'; app.style.height = H + 'px';
  app.style.webkitTransform = app.style.transform = 'scale(' + K + ')';
  app.style.left = Math.floor((w - W * K) / 2) + 'px';
  app.style.top = Math.floor((h - H * K) / 2) + 'px';
  app.style.backgroundImage = 'linear-gradient(90deg,#262624 1px,transparent 1px)';
  app.style.backgroundSize = CW + 'px 100%'; app.style.backgroundPosition = P + 'px 0';
  render();
}
function meterBox(m, x, y, w, dw) {
  var e = el('<i class="pip"></i><div class="n">' + esc(m.label) + '</div>', x, y, w, null, 'm');
  var row = document.createElement('div'); row.className = 'row';
  row.appendChild(tech(pad(Math.min(99, m.used)), dw, INK));
  var u = document.createElement('span'); u.className = 'u'; u.style.fontSize = Math.round(dw * 0.42) + 'px';
  u.textContent = (m.used >= 100 ? '100' : '') + '% đã dùng'; row.appendChild(u); e.appendChild(row);
  var b = document.createElement('div'); b.className = 'bar';
  b.innerHTML = '<div style="width:' + Math.min(100, m.used) + '%"></div>'; e.appendChild(b);
  var r = document.createElement('div'); r.className = 'r';
  r.textContent = m.reset_epoch ? 'đặt lại ' + whenText(m.reset_epoch) : (m.key === 'five_hour' ? 'chưa bắt đầu phiên' : '');
  e.appendChild(r);
}
function sideItems() {
  var bd = S.breakdown || [], out = [], i, ms = S.meters || [];
  if (bd.length) {
    for (i = 0; i < bd.length && i < 4; i++) out.push({n: bd[i].name, v: bd[i].percent, r: bd[i].of_limit + '% hạn mức'});
    return {title: 'tuần này theo sản phẩm', items: out};
  }
  for (i = 0; i < ms.length; i++) {
    if (ms[i].key !== 'five_hour' && ms[i].key !== 'seven_day') out.push({n: ms[i].label, v: ms[i].used, r: '% đã dùng'});
  }
  return {title: 'theo model', items: out};
}
function sideItem(it, x, y, w, dw, small) {
  var e = el('<i class="pip"' + (small ? ' style="display:none"' : '') + '></i><div class="n"' + (small ? ' style="font-size:16px"' : '') + '>' + esc(it.n) + '</div>', x, y, w, null, 'm');
  e.appendChild(tech(pad(Math.min(99, it.v)), dw, INK));
  var r = document.createElement('div'); r.className = 'r';
  r.style.cssText = small ? 'margin-top:6px;font-size:14px' : 'margin-top:8px';
  r.textContent = it.r; e.appendChild(r);
}
function history(x, y, w, h) {
  var p = el('', x, y, w, h, 'panel'), hist = S.history || [], i;
  el('7 ngày qua · <b>trung bình ' + (S.avg == null ? '--' : S.avg + '%') + '</b>', 24, 18, null, null, 't', p);
  if (ADDR.indexOf('__') !== 0) {
    var ln = document.createElement('a'); ln.className = 'ab link'; ln.href = ADDR;
    ln.innerHTML = 'Mở trên máy khác: <b>' + esc(ADDR) + '</b>'; ln.style.top = '18px';
    ln.style.right = Math.round(w - (W - P - x) + 24) + 'px'; p.appendChild(ln);
  }
  var ch = h - 110, cw = (W - 2 * P) / 7;
  for (i = 0; i < hist.length && i < 7; i++) {
    var d = hist[i], v = d.used, cx = (P - x) + i * cw + 14;
    var bw = Math.min(cw - 28, 56), bx = cx + (cw - 28 - bw) / 2, n = 10, g = 4, sh = (ch - g * (n - 1)) / n;
    var on = v == null ? 0 : Math.round(v / 10), segs = '', s;
    for (s = 0; s < n; s++) {
      segs += '<div style="position:absolute;left:0;right:0;height:' + sh.toFixed(1) + 'px;bottom:' + (s * (sh + g)).toFixed(1) +
        'px;background:' + (s < on ? (d.today ? '#efeee8' : '#9a9993') : '#232321') + '"></div>';
    }
    el(segs, bx, 56, bw, ch, '', p);
    el(v == null ? '–' : Math.round(v) + '%', cx, 56 + ch + 8, cw - 28, null, 'day' + (d.today ? ' on' : ''), p);
    el(esc(d.label), cx, 56 + ch + 28, cw - 28, null, 'day' + (d.today ? ' on' : ''), p);
  }
}
function render() {
  var app = $('app'); app.innerHTML = ''; CD = null;
  var port = MODE !== 'land', d = new Date(now());
  el('<b></b>Claude Meter', P, port ? 36 : 34, null, null, 'head');
  var hr = el('', 0, port ? 38 : 34, null, null, 'hr', null); rightAt(hr, P); hr.id = 'hr';
  if (!port) hr.innerHTML = '<span class="d">' + THU[d.getDay()] + ',</span>&nbsp; ' + d.getDate() + ' tháng ' + (d.getMonth() + 1) + ', ' + d.getFullYear();
  hr.innerHTML += '<span id="sync"><i class="dot"></i><span class="sub" id="syncT"></span></span>';
  var er = el('', P, port ? 66 : 62, W - 2 * P, null, 'err'); er.id = 'err';
  if (S && S.error) er.innerHTML = esc(S.error);
  if (!S || !(S.meters && S.meters.length)) {
    el('<div class="wait">Đang chờ số liệu từ Chrome...<span>Mở Chrome (đã đăng nhập claude.ai), khoảng 1 phút sau sẽ có số liệu.</span></div>', P, port ? 200 : 180, W - 2 * P);
    tick(); return;
  }
  var five = meterBy('five_hour') || S.meters[0], week = meterBy('seven_day'), lim = S.limited;
  var used = five.used >= 100 ? '100' : pad(five.used), a = advice(), side = sideItems(), i;
  var cdEp = lim ? lim.reset_epoch : five.reset_epoch;
  var adv = '<span class="tag ' + a.cls + '">' + a.tag + '</span>' + esc(a.say) + (a.tip ? '<span class="tip">' + esc(a.tip) + '</span>' : '');
  var cdLbl = lim ? 'hết hạn mức · đặt lại sau' : 'đặt lại sau';
  if (!port) {
    el('đã dùng · ' + esc(five.label.toLowerCase()), P, 84, null, null, 'lbl');
    var D1 = used.length > 2 ? 100 : 150;
    el('', P, 108).appendChild(tech(used, D1, INK));
    el('<div class="pct" style="font-size:72px">%</div>', P + techW(used, D1) + 22, 102);
    var x3 = P + 3 * CW + 10;
    el(cdLbl, x3, 84, null, null, 'lbl');
    CD = {box: el('', x3, 108), ep: cdEp, dw: 56, s: ''};
    el('<span class="dim" style="font-size:18px">' + (cdEp ? whenText(cdEp) : 'chưa bắt đầu phiên') + '</span>', x3, 186);
    el(adv, x3, 218, 3 * CW - 10, null, 'status');
    meterBox(five, P, 352, 2 * CW - 30, 40);
    if (week) meterBox(week, P + 2 * CW, 352, 2 * CW - 30, 40);
    if (side.items.length) {
      el(side.title, P + 4 * CW + 10, 352, null, null, 'lbl');
      for (i = 0; i < side.items.length && i < 4; i++) sideItem(side.items[i], P + 4 * CW + 10 + (i % 2) * CW, 380 + Math.floor(i / 2) * 76, CW - 10, 20, true);
    }
    history(P, 548, W - P, H - 548);
  } else {
    el('đã dùng · ' + esc(five.label.toLowerCase()), P, 84, null, null, 'lbl');
    var D2 = used.length > 2 ? 130 : 196;
    el('', P, 112).appendChild(tech(used, D2, INK));
    var rx = P + 4 * CW + 8;
    el('<div class="pct" style="font-size:96px">%</div>', rx, 104);
    el(cdLbl, rx, 250, null, null, 'lbl');
    CD = {box: el('', rx, 278), ep: cdEp, dw: 40, s: ''};
    el('<span class="dim" style="font-size:18px">' + (cdEp ? whenText(cdEp) : 'chưa bắt đầu phiên') + '</span>', rx, 340);
    el(adv, P, 396, W - 2 * P, null, 'status');
    meterBox(five, P, 490, 3 * CW - 24, 52);
    if (week) meterBox(week, P + 3 * CW, 490, 3 * CW - 24, 52);
    if (side.items.length) {
      el(side.title, P, 670, null, null, 'lbl');
      for (i = 0; i < side.items.length && i < 4; i++) sideItem(side.items[i], P + i * 1.5 * CW, 700, 1.5 * CW - 12, 26, false);
    }
    if (MODE === 'port') history(P, 824, W - P, H - 824);
  }
  tick();
}
function tick() {
  if (CD) {
    var s = CD.ep ? cdText(CD.ep) : '0:00';
    if (s !== CD.s) {
      CD.s = s; CD.box.innerHTML = '';
      var dw = s.length > 5 ? CD.dw * 0.8 : CD.dw;
      CD.box.appendChild(tech(s, dw, CD.ep ? INK : '#3a3a38'));
    }
    if (CD.ep && CD.ep - now() <= 0) { CD.ep = 0; poll(); }
  }
  var t = new Date().getTime(), fresh = lastOk && (t - lastOk < 3 * 60000), ok = S && S.ok && fresh;
  var dot = document.querySelector('#sync .dot'), st = $('syncT');
  if (dot) dot.style.background = ok ? '#7BD88F' : '#E5534B';
  if (st) st.innerHTML = ok ? ('Đã đồng bộ ' + esc(S.updated || '')) : (S && S.updated ? 'Mất kết nối · số liệu lúc ' + esc(S.updated) : 'Đang kết nối...');
}
function poll() {
  var x = new XMLHttpRequest();
  x.open('GET', '/api/state?t=' + new Date().getTime(), true);
  x.onreadystatechange = function () {
    if (x.readyState != 4) return;
    if (x.status == 200) {
      try {
        var p = JSON.parse(x.responseText);
        if (p.ver && p.ver != VER) { location.reload(); return; }
        offset = p.now_epoch - new Date().getTime();
        if (p.meters && p.meters.length) { S = p; }
        else if (!S) { S = p; }
        else { S.ok = p.ok; S.error = p.error; }
        lastOk = new Date().getTime();
        render();
      } catch (err) {}
    }
  };
  x.send(null);
}
window.onresize = layout;
window.onorientationchange = layout;
layout();
poll();
setInterval(poll, 30000);
setInterval(tick, 1000);
</script>
</body>
</html>
"""


SETUP = r"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><title>Claude Meter – Cài đặt</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
__REFRESH__
<style>
html{background:#0f0f0f}
body{margin:0;min-height:100vh;color:#efeee8;font:18px/1.5 'Avenir Next','Segoe UI','Helvetica Neue',Helvetica,Arial,sans-serif;
 background:#0f0f0f linear-gradient(90deg,#1c1c1a 1px,transparent 1px);background-size:calc((100% - 40px)/6) 100%;background-position:20px 0}
.wrap{max-width:720px;margin:0 auto;padding:36px 20px 60px}
h1{font-size:22px;font-weight:700;letter-spacing:.06em;margin:0 0 24px}
h1 b{display:inline-block;width:16px;height:16px;background:#efeee8;transform:rotate(45deg);margin-right:13px;vertical-align:1px}
.card{background:#141413;border:1px solid #262624;padding:20px 24px;margin:0 0 18px;overflow-wrap:anywhere}
.ok{color:#7BD88F}.bad{color:#E5534B}.muted{color:#9a9993}
.lbl{font-size:15px;color:#7c7b76;letter-spacing:.04em;margin-bottom:4px}
.big{font-size:22px;font-weight:600}
.addr{font-size:30px;font-weight:300;word-break:break-all}
textarea{width:100%;box-sizing:border-box;height:90px;font:16px Consolas,monospace;background:#0f0f0f;color:#efeee8;border:1px solid #3a3a38;padding:10px}
button{margin-top:12px;font:600 18px 'Avenir Next','Segoe UI',sans-serif;background:#efeee8;color:#0f0f0f;border:0;padding:10px 24px;cursor:pointer;letter-spacing:.02em}
button.alt{background:transparent;color:#efeee8;border:1px solid #3a3a38}
ol{padding-left:22px;margin:8px 0}li{margin:4px 0}
code{background:#0f0f0f;border:1px solid #262624;padding:1px 6px}
summary{cursor:pointer}
</style></head><body><div class="wrap">
<h1><b></b>CLAUDE METER · CÀI ĐẶT</h1>
<div class="card"><div class="lbl">trạng thái</div>
<div class="big __STCLASS__">__STATUS__</div>
<div class="muted">__DETAIL__</div></div>
<div class="card"><div class="lbl">mở trên iPad / máy khác</div><div class="muted">Mở Safari (hoặc trình duyệt bất kỳ) và gõ địa chỉ này:</div>
<div class="addr">__ADDR__</div>
<div class="muted">Sau đó bấm nút chia sẻ → <b>Add to Home Screen</b>. iPad phải dùng cùng wifi với máy tính.</div></div>
<div class="card" id="steps"><div class="big" style="margin-bottom:6px">Cài tiện ích Chrome (làm 1 lần, khoảng 1 phút)</div>
__CCNOTE__
<ol>
<li>Mở <b>Chrome</b> và chắc chắn đã đăng nhập <b>claude.ai</b>.</li>
<li>Trong Chrome, gõ vào thanh địa chỉ: <code id="ce">chrome://extensions</code>
 <button type="button" style="font-size:15px;padding:4px 12px;margin:0 0 0 6px" onclick="navigator.clipboard.writeText('chrome://extensions');this.textContent='Đã chép!'">Chép</button></li>
<li>Bật công tắc <b>Developer mode</b> (Chế độ cho nhà phát triển) ở góc trên bên phải.</li>
<li>Bấm nút dưới đây, rồi <b>kéo thư mục <code>tien_ich_chrome</code></b> thả vào trang Extensions.
<form method="post" action="/openfolder"><button type="submit">Mở thư mục tiện ích</button></form></li>
</ol>
<div class="muted">Xong! Trang này tự chuyển sang màu xanh trong vòng 1 phút. Trên thanh Chrome sẽ có icon tiện ích hiện % hạn mức.</div></div>
<details class="card"><summary class="muted" style="cursor:pointer">Cách khác: dán sessionKey (không cần tiện ích)</summary>
<form method="post" action="/setup"><textarea name="key" placeholder="sk-ant-sid01-..."></textarea>
<button type="submit">Lưu</button></form>
<div class="muted">claude.ai → F12 → Application → Cookies → https://claude.ai → sessionKey → chép cột Value. Đừng gửi cho ai.</div></details>
__AUTOSTART__
<div class="card"><div class="big">Ô nhỏ ở góc màn hình máy tính</div><div class="muted">Đang chọn: __WMODE__</div>
<form method="post" action="/widget" style="display:inline"><input type="hidden" name="m" value="auto"><button type="submit">Tự hiện khi iPad tắt</button></form>
<form method="post" action="/widget" style="display:inline"><input type="hidden" name="m" value="always"><button type="submit">Luôn hiện</button></form>
<form method="post" action="/widget" style="display:inline"><input type="hidden" name="m" value="off"><button type="submit">Tắt</button></form></div>
<form method="post" action="/quit" style="text-align:center;margin-top:10px"><button type="submit" class="alt">Thoát Claude Meter</button></form>
</div></body></html>"""


def open_ext_folder():
    try:
        if platform.system() == "Windows":
            subprocess.Popen(["explorer", "/select,", EXT_DIR])
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", "-R", EXT_DIR])
        else:
            subprocess.Popen(["xdg-open", HERE])
    except Exception as e:
        print("! Không mở được thư mục:", e)


def startup_bat_path():
    appdata = os.environ.get("APPDATA")
    if platform.system() != "Windows" or not appdata:
        return None
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "ClaudeMeter.bat")


def set_autostart(on):
    p = startup_bat_path()
    if not p:
        return
    if on:
        exe = sys.executable
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(w):
            exe = w
        with open(p, "w", encoding="utf-8") as f:
            f.write('@echo off\r\nstart "" "%s" "%s"\r\n' % (exe, os.path.abspath(__file__)))
    elif os.path.exists(p):
        os.remove(p)


def autostart_card():
    p = startup_bat_path()
    if not p:
        return ""
    on = os.path.exists(p)
    label = "Tắt tự chạy" if on else "Bật tự chạy khi mở máy"
    st = "Đang BẬT: Claude Meter tự chạy mỗi khi bật máy tính." if on else "Đang tắt: mỗi lần bật máy phải bấm lại file BAM_VAO_DAY."
    return ('<div class="card"><div class="big">Tự chạy khi bật máy</div><div class="muted">%s</div>'
            '<form method="post" action="/autostart"><input type="hidden" name="on" value="%s">'
            '<button type="submit">%s</button></form></div>') % (st, "0" if on else "1", label)


def setup_page(state, saved=False):
    p = state.snapshot()
    has_cc = bool(claude_code_token())
    if p.get("ok") and p.get("meters"):
        five = next((m for m in p["meters"] if m["key"] == "five_hour"), p["meters"][0])
        st, cls = "Đang nhận số liệu. Phiên 5 giờ đã dùng %d%%, tuần đã dùng %s%%." % (five["used"], next((str(m["used"]) for m in p["meters"] if m["key"] == "seven_day"), "?")), "ok"
        src = {"chrome": "tiện ích Chrome", "claude_code": "đăng nhập Claude Code", "session_key": "sessionKey claude.ai", "demo": "chế độ demo"}.get(p.get("source"), "")
        detail = "Đang lấy dữ liệu từ %s · cập nhật lúc %s. Xong rồi, bạn có thể đóng trang này." % (src, p.get("updated", ""))
    elif saved:
        st, cls, detail = "Đã lưu! Đang thử lấy dữ liệu...", "muted", "Trang tự tải lại sau vài giây."
    else:
        st, cls = "Chưa nhận được số liệu", "bad"
        detail = "Làm theo các bước cài tiện ích Chrome bên dưới. Trang này tự kiểm tra lại mỗi 5 giây."
    ccnote = ('<div class="ok" style="margin-bottom:8px">Đã thấy Claude Code trên máy này – nếu ô trên đã xanh thì '
              'không cần cài tiện ích.</div>') if has_cc else ""
    html = (SETUP.replace("__STATUS__", st).replace("__STCLASS__", cls)
            .replace("__DETAIL__", detail.replace("<", "&lt;"))
            .replace("__ADDR__", "http://%s:%s" % (lan_ip(), state.cfg.get("port", 8787)))
            .replace("__CCNOTE__", ccnote)
            .replace("__AUTOSTART__", autostart_card())
            .replace("__WMODE__", {"auto": "tự hiện khi iPad tắt", "always": "luôn hiện", "off": "tắt"}.get(state.cfg.get("widget", "auto"), "tự hiện khi iPad tắt"))
            .replace("__REFRESH__", ('<script>setInterval(function(){var d=document.querySelector("details");'
                                     'if(!d||!d.open)location.href="/setup"},5000)</script>') if (saved or cls != "ok") else ""))
    return html


_UI = {"mtime": None, "page": None, "assets": None}


def ui():
    """Đọc lại giao diện (trang + hình) mỗi khi file claude_meter.py được thay bản mới,
    nên cập nhật giao diện không cần tắt app."""
    try:
        mt = os.path.getmtime(os.path.abspath(__file__))
    except Exception:
        mt = 0
    if _UI["mtime"] != mt:
        page, assets = PAGE, ASSETS
        if _UI["mtime"] is not None:
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("cm_hot", os.path.abspath(__file__))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                page, assets = mod.PAGE, mod.ASSETS
                print("* Đã nạp giao diện mới")
            except Exception as e:
                print("! Không nạp được giao diện mới:", e)
                page, assets = _UI["page"] or PAGE, _UI["assets"] or ASSETS
        _UI.update(mtime=mt, page=page.replace("__VER__", str(int(mt))), assets=assets)
    return _UI


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def make_handler(state):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, ctype, body, cache=False):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _local(self):
            return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

        def do_POST(self):
            route = self.path.split("?", 1)[0]
            if route == "/quit" and self._local():
                self._send(200, "text/html; charset=utf-8", "Đã tắt Claude Meter.".encode("utf-8"))
                threading.Timer(0.5, lambda: os._exit(0)).start()
                return
            if route == "/widget" and self._local():
                n = int(self.headers.get("Content-Length") or 0)
                form = urllib.parse.parse_qs(self.rfile.read(min(n, 2000)).decode("utf-8", "replace"))
                mode = (form.get("m") or ["auto"])[0]
                if mode in ("auto", "always", "off"):
                    state.cfg["widget"] = mode
                    save_config(state.cfg)
                self.send_response(303)
                self.send_header("Location", "/setup")
                self.end_headers()
                return
            if route not in ("/setup", "/autostart", "/api/push", "/openfolder") or not self._local():
                return self._send(403, "text/plain; charset=utf-8", b"forbidden")
            n = int(self.headers.get("Content-Length") or 0)
            if route == "/api/push":
                try:
                    raw = json.loads(self.rfile.read(min(n, 200000)).decode("utf-8"))
                    if not isinstance(raw, dict) or "five_hour" not in raw:
                        raise ValueError("thiếu five_hour")
                    state.push(raw)
                    return self._send(200, "application/json", b'{"ok":true}')
                except Exception as e:
                    return self._send(400, "text/plain; charset=utf-8", str(e).encode("utf-8"))
            if route == "/openfolder":
                open_ext_folder()
                self.send_response(303)
                self.send_header("Location", "/setup")
                self.end_headers()
                return
            form = urllib.parse.parse_qs(self.rfile.read(min(n, 20000)).decode("utf-8", "replace"))
            if route == "/autostart":
                try:
                    set_autostart((form.get("on") or ["0"])[0] == "1")
                except Exception as e:
                    print("! Không bật được tự chạy:", e)
                self.send_response(303)
                self.send_header("Location", "/setup")
                self.end_headers()
                return
            key = clean_key((form.get("key") or [""])[0])
            if key:
                state.cfg["session_key"] = key
                if state.cfg.get("source") == "demo":
                    state.cfg["source"] = "auto"
                save_config(state.cfg)
                _org_cache.clear()
                state.wake.set()
            self.send_response(303)
            self.send_header("Location", "/setup?saved=1")
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                addr = "http://%s:%s" % (lan_ip(), state.cfg.get("port", 8787))
                return self._send(200, "text/html; charset=utf-8", ui()["page"].replace("__ADDR__", addr).encode("utf-8"))
            if path == "/setup":
                if not self._local():
                    return self._send(403, "text/plain; charset=utf-8", "Chỉ mở trang cài đặt trên máy tính.".encode("utf-8"))
                saved = "saved=1" in self.path
                return self._send(200, "text/html; charset=utf-8", setup_page(state, saved).encode("utf-8"))
            if path == "/api/state":
                if self.client_address[0] not in ("127.0.0.1", "::1"):
                    state.ipad_seen = time.time()
                snap = state.snapshot()
                snap["ver"] = str(int(ui()["mtime"] or 0))
                body = json.dumps(snap, ensure_ascii=False).encode("utf-8")
                return self._send(200, "application/json; charset=utf-8", body)
            if path == "/icon.png" or path == "/apple-touch-icon.png":
                return self._send(200, "image/png", base64.b64decode(ui()["assets"]["icon"]), True)
            if path.startswith("/a/") and path.endswith(".png"):
                key = path[3:-4]
                assets = ui()["assets"]
                if key in assets:
                    return self._send(200, "image/png", base64.b64decode(assets[key]), False)
            self._send(404, "text/plain; charset=utf-8", b"not found")
    return H


# --------------------------------------------------------------------------- desktop widget
def advice_tag(p):
    """Muc loi khuyen giong trang chinh: ("", "AN TOÀN") / ("warn", "CHẬM LẠI") / ("bad", ...)."""
    ms = {m["key"]: m for m in p.get("meters") or []}
    five, week = ms.get("five_hour"), ms.get("seven_day")
    if p.get("limited"):
        return "bad", "HẾT HẠN MỨC"
    used = five["used"] if five else 0
    cls, tag = ("bad", "SẮP HẾT") if used >= 80 else (("warn", "CHẬM LẠI") if used >= 50 else ("", "AN TOÀN"))
    if week and week.get("reset_epoch"):
        days = (week["reset_epoch"] / 1000 - time.time()) / 86400
        pace = max(0, min(100, (1 - days / 7) * 100))
        if week["used"] >= 90 and cls != "bad":
            cls, tag = "bad", "SẮP HẾT"
        elif week["used"] > pace + 10 and not cls:
            cls, tag = "warn", "CHẬM LẠI"
    return cls, tag


def run_widget(state, cfg):
    try:
        import tkinter as tk
    except Exception:
        print("! Máy này thiếu tkinter nên không hiện được ô góc màn hình.")
        print("  Vẫn xem được trên máy tính bằng trình duyệt: http://localhost:%s" % cfg["port"])
        while True:
            time.sleep(3600)

    root = tk.Tk()
    root.title("Claude Meter")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    BG, PANEL, MUTED = "#1B1A2E", "#2A2944", "#A9A6C7"
    W, Hh = 300, 96
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    corner = cfg.get("widget_corner", "top-right")
    x = sw - W - 16 if "right" in corner else 16
    y = 40 if "top" in corner else sh - Hh - 80
    root.geometry("%dx%d+%d+%d" % (W, Hh, x, y))

    # Giao dien kieu "Dong ho the gioi": nen den, vach cot mo, so % da dung, nhan loi khuyen
    INK, LBL, SUB, LINE = "#efeee8", "#7c7b76", "#9a9993", "#262624"
    root.configure(bg="#0f0f0f")
    cv = tk.Canvas(root, width=W, height=Hh, bg="#0f0f0f", highlightthickness=1, highlightbackground=LINE, bd=0)
    cv.place(x=0, y=0, width=W, height=Hh)
    fam = "Segoe UI" if platform.system() == "Windows" else "Helvetica"
    drag = {"x": 0, "y": 0}

    def start(e):
        drag["x"], drag["y"] = e.x_root - root.winfo_x(), e.y_root - root.winfo_y()

    def move(e):
        root.geometry("+%d+%d" % (e.x_root - drag["x"], e.y_root - drag["y"]))

    menu = tk.Menu(root, tearoff=0)
    addr = "http://%s:%s" % (lan_ip(), cfg["port"])

    def copy_addr():
        root.clipboard_clear()
        root.clipboard_append(addr)

    menu.add_command(label="Địa chỉ cho iPad: %s (bấm để chép)" % addr, command=copy_addr)
    menu.add_command(label="Cài đặt", command=lambda: __import__("webbrowser").open("http://localhost:%s/setup" % cfg["port"]))
    menu.add_command(label="Mở bản đầy đủ trên trình duyệt", command=lambda: __import__("webbrowser").open("http://localhost:%s" % cfg["port"]))
    menu.add_command(label="Làm mới ngay", command=state.wake.set)
    menu.add_separator()

    def hide_widget():
        cfg["widget"] = "off"
        try:
            save_config(cfg)
        except Exception:
            pass

    menu.add_command(label="Tắt ô này (app vẫn chạy, bật lại ở icon khay hệ thống)", command=hide_widget)
    menu.add_separator()
    menu.add_command(label="Thoát Claude Meter", command=lambda: os._exit(0))
    for w in (root, cv):
        w.bind("<Button-1>", start)
        w.bind("<B1-Motion>", move)
        w.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        w.bind("<Button-2>", lambda e: menu.tk_popup(e.x_root, e.y_root))

    shown = {"v": True}

    TAGC = {"": (INK, "#0f0f0f"), "warn": ("#F2C14E", "#0f0f0f"), "bad": ("#E5534B", "#ffffff")}

    def draw(p):
        cv.delete("all")
        for i in (1, 2):
            cv.create_line(W * i // 3, 0, W * i // 3, Hh, fill="#1c1c1a")
        ms = {m["key"]: m for m in p.get("meters") or []}
        five, week = ms.get("five_hour"), ms.get("seven_day")
        bad = not p.get("ok") or p.get("stale")
        cv.create_polygon(16, 11, 21, 16, 16, 21, 11, 16, fill=INK, outline="")
        cv.create_text(26, 16, text="CLAUDE METER", anchor="w", fill=INK, font=(fam, 9, "bold"))
        cv.create_oval(W - 18, 13, W - 11, 20, fill="#E5534B" if bad else "#7BD88F", outline="")
        if not five:
            cv.create_text(12, 56, text="Đang chờ số liệu từ Chrome...", anchor="w", fill=SUB, font=(fam, 11))
            return
        for x, lab, m in ((12, "phiên 5 giờ", five), (W // 3 + 12, "tuần", week)):
            cv.create_text(x, 34, text=lab, anchor="w", fill=LBL, font=(fam, 9))
            cv.create_text(x - 1, 58, text=("%d%%" % m["used"]) if m else "--", anchor="w", fill=INK, font=(fam, 20, "bold"))
            cv.create_rectangle(x, 76, x + W // 3 - 24, 78, fill="#2c2c2a", outline="")
            if m:
                cv.create_rectangle(x, 76, x + (W // 3 - 24) * min(100, m["used"]) // 100, 78, fill=INK, outline="")
        cls, tag = advice_tag(p)
        bg, fg = TAGC[cls]
        x3 = 2 * W // 3 + 10
        cv.create_rectangle(x3, 26, W - 10, 46, fill=bg, outline="")
        cv.create_text((x3 + W - 10) // 2, 36, text=tag, fill=fg, font=(fam, 8, "bold"))
        cv.create_text(x3, 58, text="đặt lại sau", anchor="w", fill=LBL, font=(fam, 9))
        ep = (p.get("limited") or five).get("reset_epoch")
        if ep:
            mins = max(0, int((ep / 1000 - time.time()) // 60))
            cv.create_text(x3, 76, text="%d:%02d" % (mins // 60, mins % 60), anchor="w", fill=INK, font=(fam, 13, "bold"))
        else:
            cv.create_text(x3, 76, text="chưa bắt đầu", anchor="w", fill=SUB, font=(fam, 10))

    def refresh():
        p = state.snapshot()
        try:
            draw(p)
        except Exception as e:
            print("! Lỗi vẽ ô góc màn hình:", e)
        mode = cfg.get("widget", "auto")
        want = mode == "always" or (mode == "auto" and time.time() - state.ipad_seen > cfg.get("ipad_timeout_seconds", 180))
        if want and not shown["v"]:
            root.deiconify(); root.lift(); root.attributes("-topmost", True); shown["v"] = True
        elif not want and shown["v"]:
            root.withdraw(); shown["v"] = False
        root.after(2000, refresh)

    refresh()
    root.mainloop()
    os._exit(0)


# --------------------------------------------------------------------------- Windows tray icon
def make_ico(png_b64, path):
    import struct
    data = base64.b64decode(png_b64)
    head = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 32, 32, 0, 0, 1, 32, len(data), 22)
    with open(path, "wb") as f:
        f.write(head + entry + data)


def diamond_png(n=32):
    """Icon hinh thoi trang tren nen den (PNG 32x32, khong can thu vien ngoai)."""
    import struct, zlib
    ink, bg = bytes([0xef, 0xee, 0xe8, 0xff]), bytes([0x0f, 0x0f, 0x0f, 0xff])
    c = (n - 1) / 2.0
    rows = b""
    for y in range(n):
        rows += bytes([0])
        for x in range(n):
            rows += ink if abs(x - c) + abs(y - c) <= n * 0.36 else bg

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    sig = bytes([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])
    return (sig + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def run_tray(state, cfg):
    """Icon hinh thoi o khay he thong (góc phải thanh taskbar) – chỉ có trên Windows."""
    if platform.system() != "Windows":
        return
    import ctypes
    from ctypes import wintypes as W
    user32, shell32, kernel32 = ctypes.windll.user32, ctypes.windll.shell32, ctypes.windll.kernel32
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                    ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                    ("lpszClassName", W.LPCWSTR)]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                    ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                    ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                    ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                    ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", W.HICON)]

    user32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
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
    shell32.Shell_NotifyIconW.argtypes = [W.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    kernel32.GetModuleHandleW.restype = W.HMODULE
    user32.LoadIconW.argtypes = [W.HINSTANCE, W.LPVOID]
    user32.LoadIconW.restype = W.HICON

    WM_APP_TRAY, WM_TIMER, WM_LBUTTONDBLCLK, WM_LBUTTONUP, WM_RBUTTONUP = 0x8000 + 20, 0x113, 0x203, 0x202, 0x205
    NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
    NIF_MESSAGE, NIF_ICON, NIF_TIP = 1, 2, 4
    port = cfg.get("port", 8787)

    ico = os.path.join(HERE, "claude_meter.ico")
    try:
        make_ico(base64.b64encode(diamond_png()), ico)
    except Exception:
        pass
    hicon = user32.LoadImageW(None, ico, 1, 0, 0, 0x10 | 0x40)  # IMAGE_ICON, LR_LOADFROMFILE|LR_DEFAULTSIZE
    if not hicon:
        hicon = user32.LoadIconW(None, ctypes.c_void_p(32512))  # icon mặc định

    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.uID = 1
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_APP_TRAY
    nid.hIcon = hicon
    nid.szTip = "Claude Meter"

    def tip_text():
        p = state.snapshot()
        ms = {m["key"]: m for m in p.get("meters") or []}
        if not ms:
            return "Claude Meter: đang chờ số liệu từ Chrome"
        f, w = ms.get("five_hour"), ms.get("seven_day")
        t = "Claude Meter\nPhiên 5 giờ đã dùng %s%%\nTuần đã dùng %s%%" % (
            f["used"] if f else "?", w["used"] if w else "?")
        return t[:127]

    def open_url(u):
        import webbrowser
        webbrowser.open(u)

    def menu(hwnd):
        hm = user32.CreatePopupMenu()
        mode = cfg.get("widget", "auto")
        items = [
            (1, "Mở Claude Meter"),
            (2, "Cài đặt (địa chỉ cho iPad)"),
            (0, None),
            (3, ("✓ " if mode == "auto" else "    ") + "Ô góc màn hình: tự hiện khi iPad tắt"),
            (4, ("✓ " if mode == "always" else "    ") + "Ô góc màn hình: luôn hiện"),
            (5, ("✓ " if mode == "off" else "    ") + "Ô góc màn hình: tắt"),
            (0, None),
            (6, "Làm mới số liệu ngay"),
            (9, "Thoát Claude Meter"),
        ]
        for i, t in items:
            if t is None:
                user32.AppendMenuW(hm, 0x800, 0, None)
            else:
                user32.AppendMenuW(hm, 0, i, t)
        pt = W.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        cmd = user32.TrackPopupMenu(hm, 0x100 | 0x80, pt.x, pt.y, 0, hwnd, None)
        user32.PostMessageW(hwnd, 0, 0, 0)
        user32.DestroyMenu(hm)
        if cmd == 1:
            open_url("http://localhost:%s/" % port)
        elif cmd == 2:
            open_url("http://localhost:%s/setup" % port)
        elif cmd in (3, 4, 5):
            cfg["widget"] = {3: "auto", 4: "always", 5: "off"}[cmd]
            try:
                save_config(cfg)
            except Exception:
                pass
        elif cmd == 6:
            state.wake.set()
        elif cmd == 9:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            os._exit(0)

    def proc(hwnd, msg, wp, lp):
        if msg == WM_APP_TRAY:
            if lp == WM_RBUTTONUP:
                menu(hwnd)
            elif lp == WM_LBUTTONUP:
                open_url("http://localhost:%s/" % port)
            return 0
        if msg == WM_TIMER:
            nid.szTip = tip_text()
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    wndproc = WNDPROC(proc)
    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW()
    wc.lpfnWndProc = wndproc
    wc.hInstance = hinst
    wc.lpszClassName = "ClaudeMeterTray"
    user32.RegisterClassW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(0, "ClaudeMeterTray", "Claude Meter", 0, 0, 0, 0, 0, None, None, hinst, None)
    nid.hWnd = hwnd
    shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
    user32.SetTimer(hwnd, 1, 15000, None)
    run_tray._keep = (wndproc, wc, nid)  # giữ tham chiếu, tránh bị dọn rác
    msg = W.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


# --------------------------------------------------------------------------- main
def main():
    cfg = load_config()
    state = State(cfg)
    threading.Thread(target=state.loop, daemon=True).start()
    port = int(cfg.get("port", 8787))
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(state))
    except OSError:
        print("! Claude Meter đã đang chạy rồi – mở trang cài đặt của bản đang chạy.")
        import webbrowser
        webbrowser.open("http://localhost:%d/setup" % port)
        return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ip = lan_ip()
    need_setup = cfg.get("source") == "auto" and not cfg.get("session_key") and not claude_code_token()
    if need_setup or "--open" in sys.argv:
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open("http://localhost:%d/setup" % port)).start()
    print("=" * 56)
    print("  CLAUDE METER đang chạy")
    print("  Trên iPad mở Safari, gõ:   http://%s:%d" % (ip, port))
    print("  Cài đặt trên máy tính:     http://localhost:%d/setup" % port)
    print("  Nguồn dữ liệu: %s   ·   Ô góc màn hình: %s" % (cfg.get("source"), cfg.get("widget")))
    print("  Tắt: đóng cửa sổ này (hoặc chuột phải ô góc màn hình > Thoát)")
    print("=" * 56)
    def tray_safe():
        try:
            run_tray(state, cfg)
        except Exception as e:
            print("! Không tạo được icon ở khay hệ thống:", repr(e))
    threading.Thread(target=tray_safe, daemon=True).start()
    try:
        run_widget(state, cfg)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
