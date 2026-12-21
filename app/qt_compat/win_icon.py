"""Qt 5 没有 QImage.fromHICON。用 Windows 的 32 位顶向下位图保留图标透明度。"""
import ctypes as ct
from ctypes import wintypes as wt

from .QtGui import QImage


_gdi = ct.WinDLL("gdi32")
_gdi.CreateCompatibleDC.argtypes = [wt.HDC]
_gdi.CreateCompatibleDC.restype = wt.HDC
_gdi.CreateDIBSection.argtypes = [wt.HDC, ct.c_void_p, wt.UINT, ct.POINTER(ct.c_void_p),
                                  wt.HANDLE, wt.DWORD]
_gdi.CreateDIBSection.restype = wt.HBITMAP
_gdi.SelectObject.argtypes = [wt.HDC, wt.HANDLE]
_gdi.SelectObject.restype = wt.HANDLE
_gdi.DeleteObject.argtypes = [wt.HANDLE]
_gdi.DeleteDC.argtypes = [wt.HDC]
_draw = ct.WinDLL("user32").DrawIconEx
_draw.argtypes = [wt.HDC, ct.c_int, ct.c_int, wt.HICON, ct.c_int, ct.c_int,
                  wt.UINT, wt.HBRUSH, wt.UINT]


def icon_image(icon):
    size = 32
    header = (wt.DWORD * 10)(40, size, -size, (32 << 16) | 1)
    bits = ct.c_void_p()
    dc = _gdi.CreateCompatibleDC(None)
    if not dc:
        return QImage()
    bitmap = previous = None
    try:
        bitmap = _gdi.CreateDIBSection(dc, header, 0, ct.byref(bits), None, 0)
        if not bitmap:
            return QImage()
        previous = _gdi.SelectObject(dc, bitmap)
        if not previous:
            return QImage()
        length = size * size * 4
        ct.memset(bits, 0, length)
        if not _draw(dc, 0, 0, icon, size, size, 0, None, 3):
            return QImage()
        _gdi.GdiFlush()
        pixels = ct.string_at(bits, length)
        if not any(pixels[3::4]):  # 老式图标用 AND 掩码代替 alpha 通道
            if not _draw(dc, 0, 0, icon, size, size, 0, None, 1):
                return QImage()
            _gdi.GdiFlush()
            mask = ct.string_at(bits, length)
            data = bytearray(pixels)
            data[3::4] = bytes(255 - x for x in mask[::4])
            pixels = bytes(data)
        return QImage(pixels, size, size, QImage.Format_ARGB32_Premultiplied).copy()
    finally:
        if previous:
            _gdi.SelectObject(dc, previous)
        if bitmap:
            _gdi.DeleteObject(bitmap)
        _gdi.DeleteDC(dc)
