# -*- coding: utf-8 -*-
"""真实录屏生成 README 演示 GIF（Windows + VS Code + 本程序）。

用法：
    .venv\\Scripts\\python.exe -X utf8 tools\\record_demo.py
    然后按 meta.json 里的 events 时间点裁剪，合成 assets/demo.gif（见文件末尾说明）。

流程：拉起隔离 profile 的 VS Code（不污染用户配置）→ 摆正窗口/关副侧栏 →
Alt+Q → 输入「节流」→ 回车 → 等候选真正渲染（像素探测）→ 按 1 → 回 VS Code 粘贴。

前提与注意：
1. 仅支持 Windows；脚本会 SetProcessDPIAware，坐标按 2880×1800 / 200% 缩放写死，
   换分辨率需改 WIN_RECT / CROP / CURSOR。
2. 会移动真实鼠标并发送按键（SendInput）：录制期间不要动键鼠；
   结束时会 taskkill 自己拉起的 VS Code 与 QuickTranslate 进程。
3. 演示文案由本脚本写入 `_agent_tmp/demo_doc.txt`；抓帧落在 `_agent_tmp/demo_rec_v2/`，
   属于临时产物，用完可删。
4. 依赖：Pillow、本仓库 .venv（PyQt6）；VS Code 需装在默认路径。
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
PY = REPO / ".venv" / "Scripts" / "python.exe"
CODE = Path(r"C:\Users\30554\AppData\Local\Programs\Microsoft VS Code\bin\code.cmd")
OUT = REPO / "_agent_tmp" / "demo_rec_v2"
FRAMES = OUT / "frames"
FULL = OUT / "full"
TMP = OUT / "tmp"
DOC = REPO / "_agent_tmp" / "demo_doc.txt"

CROP = (520, 280, 1930, 1180)          # 物理像素裁剪区
SCALE = 0.75
W = int((CROP[2] - CROP[0]) * SCALE)   # 1057
H = int((CROP[3] - CROP[1]) * SCALE)   # 675
FPS = 10
WIN_RECT = (400, 150, 2600, 1550)
CURSOR = (1300, 600)

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
user32.SetProcessDPIAware()
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    pass

SRC_DC = user32.GetDC(0)
MEM_DC = gdi32.CreateCompatibleDC(SRC_DC)
BMP = gdi32.CreateCompatibleBitmap(SRC_DC, W, H)
gdi32.SelectObject(MEM_DC, BMP)
gdi32.SetStretchBltMode(MEM_DC, 3)


class BMIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD),
                ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


bmi = BMIH(ctypes.sizeof(BMIH), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
BUF = ctypes.create_string_buffer(W * H * 4)

# 全屏抓图（调试用，0.5 倍）
SW = user32.GetSystemMetrics(0)
SH = user32.GetSystemMetrics(1)
FW, FH = SW // 2, SH // 2
MEM_DC_F = gdi32.CreateCompatibleDC(SRC_DC)
BMP_F = gdi32.CreateCompatibleBitmap(SRC_DC, FW, FH)
gdi32.SelectObject(MEM_DC_F, BMP_F)
gdi32.SetStretchBltMode(MEM_DC_F, 3)
bmi_f = BMIH(ctypes.sizeof(BMIH), FW, -FH, 1, 32, 0, 0, 0, 0, 0, 0)
BUF_F = ctypes.create_string_buffer(FW * FH * 4)


def screen_pixel(x, y):
    hdc = user32.GetDC(0)
    c = gdi32.GetPixel(hdc, x, y)
    user32.ReleaseDC(0, hdc)
    return (c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF)


def grab_full():
    gdi32.StretchBlt(MEM_DC_F, 0, 0, FW, FH, SRC_DC, 0, 0, SW, SH, 0x00CC0020)
    n = gdi32.GetDIBits(MEM_DC_F, BMP_F, 0, FH, BUF_F, ctypes.byref(bmi_f), 0)
    if n != FH:
        raise RuntimeError("GetDIBits full returned %s" % n)
    return Image.frombuffer("RGB", (FW, FH), bytes(BUF_F), "raw", "BGRX", 0, 1)


def grab():
    gdi32.StretchBlt(MEM_DC, 0, 0, W, H, SRC_DC, CROP[0], CROP[1],
                     CROP[2] - CROP[0], CROP[3] - CROP[1], 0x00CC0020)
    n = gdi32.GetDIBits(MEM_DC, BMP, 0, H, BUF, ctypes.byref(bmi), 0)
    if n != H:
        raise RuntimeError("GetDIBits returned %s" % n)
    return Image.frombuffer("RGB", (W, H), bytes(BUF), "raw", "BGRX", 0, 1)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def key(vk, up=False):
    i = INPUT(type=1)
    i.ki = KEYBDINPUT(vk, 0, 2 if up else 0, 0, None)
    n = user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(i))
    if n != 1:
        raise OSError("SendInput VK %s failed: %s" % (hex(vk), n))
    time.sleep(0.02)


def tap(vk):
    key(vk)
    key(vk, True)


def send_text(s):
    for ch in s:
        code = ord(ch)
        for up in (False, True):
            i = INPUT(type=1)
            i.ki = KEYBDINPUT(0, code, 4 | (2 if up else 0), 0, None)
            n = user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(i))
            if n != 1:
                raise OSError("SendInput unicode failed")
        time.sleep(0.03)


def enum_windows():
    res = []
    CB = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        ln = user32.GetWindowTextLengthW(hwnd)
        if ln:
            buf = ctypes.create_unicode_buffer(ln + 1)
            user32.GetWindowTextW(hwnd, buf, ln + 1)
            res.append((hwnd, buf.value))
        return True

    user32.EnumWindows(CB(cb), 0)
    return res


def find_window(*subs):
    for hwnd, title in enum_windows():
        low = title.lower()
        if all(s.lower() in low for s in subs):
            return hwnd
    return 0


def wait_window(*subs, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        h = find_window(*subs)
        if h:
            return h
        time.sleep(0.25)
    raise RuntimeError("window not found: %s" % (subs,))


def snapshot_windows():
    """所有可见顶层窗口（含空标题），调试用。"""
    rows = []
    CB = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        ln = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(ln + 1)
        user32.GetWindowTextW(hwnd, buf, ln + 1)
        cls = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cls, 128)
        r = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left > 300 and r.bottom - r.top > 200:
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rows.append([buf.value, cls.value, [r.left, r.top, r.right, r.bottom], pid.value])
        return True

    user32.EnumWindows(CB(cb), 0)
    return rows


def kill_stale_code():
    """杀掉之前运行残留的演示用 VS Code 实例（含 Welcome 窗口），避免抢焦点。"""
    out = []
    for hwnd, title in enum_windows():
        low = title.lower()
        if "visual studio code" in low and ("demo_doc" in low or low.startswith("welcome")):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid.value)],
                               capture_output=True)
                out.append((pid.value, title))
    return out


def rect_of(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def place(hwnd):
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    time.sleep(0.3)
    l, t, r, b = WIN_RECT
    user32.MoveWindow(hwnd, l, t, r - l, b - t, True)
    time.sleep(0.6)
    got = rect_of(hwnd)
    if abs(got[0] - l) > 40 or abs(got[1] - t) > 40 or abs(got[2] - r) > 60:
        user32.MoveWindow(hwnd, l, t, r - l, b - t, True)
        time.sleep(0.6)
        got = rect_of(hwnd)
    return got


def force_foreground(hwnd):
    user32.ShowWindow(hwnd, 5)
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
    fg = user32.GetForegroundWindow()
    if fg != hwnd:
        tid1 = user32.GetWindowThreadProcessId(fg, None)
        tid2 = user32.GetWindowThreadProcessId(hwnd, None)
        user32.AttachThreadInput(tid1, tid2, True)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(tid1, tid2, False)


def popup_rect():
    h = find_window("quicktranslate")
    if not h or not user32.IsWindowVisible(h):
        return None
    return rect_of(h)


SETTINGS = {
    "workbench.startupEditor": "none",
    "workbench.welcomePage.walkthroughs.openOnInstall": False,
    "extensions.ignoreRecommendations": True,
    "workbench.secondarySideBar.defaultVisibility": "hidden",
    "chat.commandCenter.enabled": False,
    "editor.fontSize": 18,
    "editor.lineHeight": 30,
    "editor.renderWhitespace": "none",
    "editor.minimap.enabled": False,
    "breadcrumbs.enabled": False,
    "files.hotExit": "off",
    "workbench.colorTheme": "Default Dark Modern",
    "window.titleBarStyle": "custom",
    "chat.disableAIFeatures": True,
    "workbench.tips.enabled": False,
    "window.commandCenter": False,
}


def main():
    FRAMES.mkdir(parents=True, exist_ok=True)
    FULL.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    for f in FRAMES.glob("*.png"):
        f.unlink()
    DOC.write_text(
        "// input.ts\n"
        "// TODO: the preview flickers — the update fires on every keystroke.\n"
        "// The slider feedback also looks jumpy for the same reason.\n"
        "const onKey = (e) => update(e.target.value)\n"
        "// The fix: ",
        encoding="utf-8")

    data = TMP / "data"
    if data.exists():
        shutil.rmtree(data, ignore_errors=True)
    data.mkdir()
    appdata = Path(os.environ["APPDATA"]) / "QuickTranslate"
    if (appdata / "config.json").exists():
        shutil.copy(appdata / "config.json", data / "config.json")

    env = os.environ.copy()
    env["QT_DATA_DIR"] = str(data)
    app = subprocess.Popen([str(PY), "-X", "utf8", str(REPO / "qt.py")], cwd=str(REPO), env=env)

    prof = TMP / ("vscode_profile_%d" % int(time.time()))
    if prof.exists():
        shutil.rmtree(prof, ignore_errors=True)
    user_dir = prof / "User"
    user_dir.mkdir(parents=True, exist_ok=True)
    (user_dir / "settings.json").write_text(json.dumps(SETTINGS, indent=2), encoding="utf-8")

    print("stale code kill:", kill_stale_code(), flush=True)

    vsc = subprocess.Popen(
        ["cmd", "/c", str(CODE), "-n", "--user-data-dir", str(prof),
         "--extensions-dir", str(TMP / "vscode_ext"), str(DOC)],
        cwd=str(REPO))

    t0 = 0.0
    events = {}
    ts = []
    winlog = []
    vsc_pid = [0]
    stop = threading.Event()

    def capture():
        while not stop.is_set():
            try:
                img = grab()
                n = len(ts)
                img.save(FRAMES / ("f%04d.png" % n))
                ts.append(round(time.time() - t0, 3))
                if n % 10 == 0:
                    winlog.append([ts[-1], snapshot_windows()])
                    try:
                        grab_full().save(FULL / ("f_full_%04d.png" % n))
                    except Exception as e:
                        print("full grab fail:", e, flush=True)
            except Exception as e:
                print("grab fail:", e, flush=True)
                time.sleep(0.05)

    try:
        vh = wait_window("demo_doc.txt", "visual studio code", timeout=120)
        wpid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(vh, ctypes.byref(wpid))
        vsc_pid[0] = wpid.value
        for hwnd, title in enum_windows():
            if "demo_doc.txt" in title.lower() and hwnd != vh:
                p2 = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p2))
                if p2.value and p2.value != vsc_pid[0]:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p2.value)],
                                   capture_output=True)
                    print("killed extra window", p2.value, title, flush=True)
        time.sleep(1.5)
        got = place(vh)
        print("window rect after place:", got, flush=True)
        force_foreground(vh)
        time.sleep(0.4)
        key(0x11); key(0x23); key(0x23, True); key(0x11, True)  # Ctrl+End
        time.sleep(0.3)
        key(0x11); key(0x12); key(0x42); key(0x42, True); key(0x12, True); key(0x11, True)  # Ctrl+Alt+B 隐藏副侧栏
        time.sleep(0.4)
        force_foreground(vh)
        key(0x11); key(0x23); key(0x23, True); key(0x11, True)  # 回到文末
        time.sleep(0.3)
        user32.SetCursorPos(CURSOR[0], CURSOR[1])
        time.sleep(0.3)
        force_foreground(vh)

        t0 = time.time()
        th = threading.Thread(target=capture, daemon=True)
        th.start()
        time.sleep(0.7)

        events["hotkey"] = round(time.time() - t0, 3)
        key(0x12)
        key(0x51)
        key(0x51, True)
        key(0x12, True)
        time.sleep(1.2)
        print("popup after hotkey:", popup_rect(), flush=True)

        events["type"] = round(time.time() - t0, 3)
        send_text(b"\xe8\x8a\x82\xe6\xb5\x81".decode("utf-8"))
        time.sleep(0.4)
        base = popup_rect()
        start_h = (base[3] - base[1]) if base else 0
        print("base rect:", base, "start_h:", start_h, flush=True)

        events["enter"] = round(time.time() - t0, 3)
        tap(0x0D)
        deadline = time.time() + 15
        ready = False
        while time.time() < deadline:
            r = popup_rect()
            if not r:
                break
            c = screen_pixel(r[0] + 200, r[1] + 160)
            if not (c[0] >= 245 and c[1] >= 245 and c[2] >= 245):
                ready = True
                print("results ready, sample px:", c, flush=True)
                break
            time.sleep(0.05)
        print("results ready:", ready, popup_rect(), flush=True)
        time.sleep(1.3)

        events["digit"] = round(time.time() - t0, 3)
        tap(0x31)
        time.sleep(0.8)
        r = popup_rect()
        if r:
            print("popup still visible after digit, retry:", r, flush=True)
            time.sleep(0.6)
            events["digit"] = round(time.time() - t0, 3)
            tap(0x31)
            time.sleep(0.8)
        print("after digit:", popup_rect(), flush=True)

        force_foreground(vh)
        time.sleep(0.4)
        key(0x11); key(0x56); key(0x56, True); key(0x11, True)
        events["paste"] = round(time.time() - t0, 3)
        time.sleep(1.6)
        events["end"] = round(time.time() - t0, 3)
        stop.set()
        th.join(timeout=3)

        meta = {
            "fps": FPS, "size": [W, H], "crop": list(CROP), "frames": len(ts),
            "timestamps": ts, "vscode_rect": list(WIN_RECT), "actual_rect": list(got),
            "cursor": list(CURSOR), "events": events, "winlog": winlog,
            "elapsed": round(time.time() - t0, 2),
        }
        (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(meta, ensure_ascii=False), flush=True)
    finally:
        stop.set()
        time.sleep(0.2)
        if vsc_pid[0]:
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(vsc_pid[0])],
                               capture_output=True, timeout=15)
            except Exception as e:
                print("kill vsc fail", e, flush=True)
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)],
                           capture_output=True, timeout=15)
        except Exception as e:
            print("kill app fail", e, flush=True)


if __name__ == "__main__":
    main()
