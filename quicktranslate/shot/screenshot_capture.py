# -*- coding: utf-8 -*-
"""屏幕捕获：ctypes GDI 抓取整个虚拟桌面，裁图、转 PNG、亮度检测。

设计约束（见 docs/截图翻译设计.md 5.1）：
- 全程纯 ctypes 调 GDI，不引入 Pillow / mss；
- 坐标一律物理像素，返回 QImage 的 devicePixelRatio 固定为 1.0；
- 支持多屏与负坐标（SM_XVIRTUALSCREEN 等）；
- 失败抛 ShotError，由 UI 转成可展示提示。
"""

import ctypes
import ctypes.wintypes as wt
import sys

from quicktranslate.qt_compat import QImage, QRect
from quicktranslate.shot.shot_types import ShotError

try:  # PyQt6 主线
    from PyQt6.QtCore import QBuffer, QIODevice

    _OPEN_WRITE = QIODevice.OpenModeFlag.WriteOnly
    _FMT_RGB32 = QImage.Format.Format_RGB32
except ImportError:  # PyQt5 兼容
    from PyQt5.QtCore import QBuffer, QIODevice

    _OPEN_WRITE = QIODevice.WriteOnly
    _FMT_RGB32 = QImage.Format_RGB32

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
BI_RGB = 0

_dpi_done = False


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class _RGBQUAD(ctypes.Structure):
    _fields_ = [
        ("rgbBlue", ctypes.c_ubyte),
        ("rgbGreen", ctypes.c_ubyte),
        ("rgbRed", ctypes.c_ubyte),
        ("rgbReserved", ctypes.c_ubyte),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", _RGBQUAD * 1)]


def _api():
    if sys.platform != "win32":
        raise ShotError("屏幕截图仅支持 Windows")
    return ctypes.windll.user32, ctypes.windll.gdi32


def _ensure_dpi_awareness():
    """一次性声明 Per-Monitor DPI Aware，保证 GDI 拿到物理像素。

    进程可能已由 Qt 设置过；这里失败不报错，只影响多屏混合缩放下的尺寸。
    """
    global _dpi_done
    if _dpi_done or sys.platform != "win32":
        return
    _dpi_done = True
    try:
        user32 = ctypes.windll.user32
        try:
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            user32.SetProcessDPIAware()
    except Exception:
        pass


def virtual_desktop_geometry() -> QRect:
    """整个虚拟桌面（所有显示器并集）的物理像素矩形，可能带负坐标。"""
    _ensure_dpi_awareness()
    user32, _ = _api()
    space = QRect(
        int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)),
    )
    if space.width() <= 0 or space.height() <= 0:
        raise ShotError("无法获取屏幕尺寸（可能处于无桌面会话）")
    return space


def capture_desktop() -> QImage:
    """BitBlt 抓取整个虚拟桌面，返回 Format_RGB32、DPR=1.0 的 QImage。"""
    geo = virtual_desktop_geometry()
    return _capture_rect(geo.x(), geo.y(), geo.width(), geo.height())


def _capture_rect(x, y, width, height) -> QImage:
    _ensure_dpi_awareness()
    user32, gdi32 = _api()

    user32.GetDC.restype = wt.HDC
    user32.GetDC.argtypes = [wt.HWND]
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateDIBSection.restype = wt.HBITMAP
    gdi32.CreateDIBSection.argtypes = [
        wt.HDC, ctypes.POINTER(_BITMAPINFO), wt.UINT,
        ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD,
    ]
    gdi32.SelectObject.restype = wt.HGDIOBJ
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi32.BitBlt.restype = wt.BOOL
    gdi32.BitBlt.argtypes = [
        wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD,
    ]
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wt.HDC]

    hdc_screen = None
    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        hdc_screen = user32.GetDC(None)
        if not hdc_screen:
            raise ShotError("获取屏幕设备上下文失败")
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        if not hdc_mem:
            raise ShotError("创建截图缓冲区失败")
        stride = width * 4
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # 负数 = 自上而下，QImage 顺序一致
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bmi.bmiHeader.biSizeImage = stride * height

        # 用 DIB 段直接拿像素地址，不用 CreateCompatibleBitmap + GetDIBits：
        # 实测后者每次抓屏泄漏约 19.8 MB 私有内存（8 次 +158 MB），DIB 段稳定。
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(
            hdc_screen, ctypes.byref(bmi), DIB_RGB_COLORS,
            ctypes.byref(bits), None, 0,
        )
        if not hbmp or not bits.value:
            raise ShotError("创建截图缓冲区失败")
        old_obj = gdi32.SelectObject(hdc_mem, hbmp)
        if not gdi32.BitBlt(hdc_mem, 0, 0, width, height, hdc_screen, x, y, SRCCOPY):
            raise ShotError("屏幕捕获失败（窗口可能禁止截屏）")
        gdi32.SelectObject(hdc_mem, old_obj)
        old_obj = None

        image = QImage(bits.value, width, height, stride, _FMT_RGB32).copy()
        if image.isNull():
            raise ShotError("截图数据转换失败")
        image.setDevicePixelRatio(1.0)
        return image
    finally:
        if old_obj is not None:
            try:
                gdi32.SelectObject(hdc_mem, old_obj)
            except Exception:
                pass
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        if hdc_screen:
            user32.ReleaseDC(None, hdc_screen)


def crop_region(image: QImage, rect: QRect) -> QImage:
    """按物理像素裁剪；越界自动收窄，完全在图像外时抛 ShotError。"""
    if image is None or image.isNull():
        raise ShotError("截图图像为空")
    target = QRect(rect).normalized().intersected(image.rect())
    if target.isEmpty():
        raise ShotError("截取区域超出屏幕范围")
    cropped = image.copy(target)
    if cropped.isNull():
        raise ShotError("截取区域超出屏幕范围")
    cropped.setDevicePixelRatio(1.0)
    return cropped


def image_to_png_bytes(image: QImage) -> bytes:
    """QImage → PNG 字节，全程内存，不落盘。"""
    if image is None or image.isNull():
        raise ShotError("截图图像为空")
    buffer = QBuffer()
    buffer.open(_OPEN_WRITE)
    try:
        if not image.save(buffer, "PNG"):
            raise ShotError("图像编码失败")
        return bytes(buffer.data())
    finally:
        buffer.close()


def average_luma(image: QImage, step: int = 16) -> float:
    """按步长抽样计算平均亮度（0-255），用于全黑/受保护内容检测。"""
    if image is None or image.isNull():
        raise ShotError("截图图像为空")
    step = max(1, int(step or 1))
    width = image.width()
    height = image.height()
    total = 0.0
    count = 0
    for y in range(0, height, step):
        for x in range(0, width, step):
            rgb = image.pixel(x, y)
            r = (rgb >> 16) & 0xFF
            g = (rgb >> 8) & 0xFF
            b = rgb & 0xFF
            total += 0.299 * r + 0.587 * g + 0.114 * b
            count += 1
    return total / count if count else 0.0
