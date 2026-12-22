"""程序直达图标。原图标从 Windows 后台读取，自选图标以小尺寸 PNG 跟随事项。"""
from __future__ import annotations

import base64
import ctypes
import os
from ctypes import wintypes
from functools import lru_cache

from qt_compat import QT5, is_valid
from qt_compat.QtCore import (QBuffer, QByteArray, QIODevice, QObject, QRunnable, Qt,
                            QThreadPool, Signal, Slot)
from qt_compat.QtGui import QImage, QImageReader, QPixmap, QPixmapCache
from qt_compat.QtWidgets import QLabel
from icons import icon

import core

_ICON_SIZE = 96
_MAX_ENCODED = 65536


class _FileInfo(ctypes.Structure):
    _fields_ = [("hIcon", wintypes.HICON), ("iIcon", ctypes.c_int),
                ("dwAttributes", wintypes.DWORD), ("szDisplayName", wintypes.WCHAR * 260),
                ("szTypeName", wintypes.WCHAR * 80)]


_file_info = ctypes.WinDLL("shell32").SHGetFileInfoW
_file_info.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_FileInfo),
                       wintypes.UINT, wintypes.UINT]
_file_info.restype = ctypes.c_size_t
_get_icon = ctypes.WinDLL("comctl32").ImageList_GetIcon
_get_icon.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.UINT]
_get_icon.restype = wintypes.HICON
_destroy_icon = ctypes.WinDLL("user32").DestroyIcon
_destroy_icon.argtypes = [wintypes.HICON]


def _windows_icon(path):
    if not core.program_path(path):
        return QImage()
    ole = ctypes.windll.ole32
    initialized = ole.CoInitialize(None) >= 0
    try:
        info = _FileInfo()
        # SHGFI_SYSICONINDEX：读取系统图标列表中的图像，不叠加快捷方式箭头。
        images = _file_info(path, 0, ctypes.byref(info), ctypes.sizeof(info), 0x4000)
        icon = _get_icon(images, info.iIcon, 1) if images else None  # ILD_TRANSPARENT
        if not icon:
            return QImage()
        try:
            if QT5:
                from qt_compat.win_icon import icon_image
                return icon_image(icon)
            return QImage.fromHICON(icon)
        finally:
            _destroy_icon(icon)
    finally:
        if initialized:
            ole.CoUninitialize()


def encode_icon(path):
    """只保存缩略图，自定义图标不依赖源文件，也不占用主题缓存。"""
    reader = QImageReader(path)
    if bytes(reader.format()) not in (b"png", b"jpeg", b"bmp", b"webp", b"ico"):
        return None
    if reader.format() == b"ico":
        sizes = []
        for i in range(min(reader.imageCount(), 64)):
            if reader.jumpToImage(i):
                sizes.append((reader.size().width(), i))
        if sizes:
            reader.jumpToImage(max(sizes)[1])
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 32_000_000:
        return None
    reader.setAutoTransform(True)
    if max(size.width(), size.height()) > _ICON_SIZE:
        reader.setScaledSize(size.scaled(_ICON_SIZE, _ICON_SIZE, Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return None
    data = QBuffer()
    data.open(QIODevice.WriteOnly)
    if not image.convertToFormat(QImage.Format_ARGB32).save(data, "PNG"):
        return None
    # PySide2 的 QByteArray 缓冲区不能直接交给 Python 3.8 的 b64encode。
    encoded = base64.b64encode(bytes(data.data())).decode("ascii")
    return encoded if len(encoded) <= _MAX_ENCODED else None


@lru_cache(maxsize=64)
def _custom_image(encoded):
    try:
        data = QByteArray(base64.b64decode(encoded, validate=True))
    except ValueError:
        return QImage()
    buf = QBuffer(data)
    buf.open(QIODevice.ReadOnly)
    reader = QImageReader(buf, b"png")
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if size.isEmpty() or max(size.width(), size.height()) > _ICON_SIZE:
        return QImage()
    return reader.read()


_pending = {}


class _IconTask(QRunnable):
    """Qt 5 的线程池只接收 QRunnable。"""
    def __init__(self, lookup):
        super().__init__()
        self.lookup = lookup

    def run(self):
        self.lookup.run()


class _Lookup(QObject):
    """同一路径只发起一次读取。QPixmap 与界面更新只在主线程执行。"""
    loaded = Signal(QImage)
    ready = Signal(str, QPixmap)

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.loaded.connect(self._finish, Qt.QueuedConnection)

    def run(self):
        try:
            image = _windows_icon(self.path)
        except Exception:
            core.log.exception("无法读取程序图标")
            image = QImage()
        # 退出时系统图标读取可能晚于 Qt 对象销毁，丢弃迟到的结果。
        try:
            self.loaded.emit(image)
        except RuntimeError:
            if is_valid(self):
                raise

    @Slot(QImage)
    def _finish(self, image):
        _pending.pop(self.path, None)
        if not image.isNull():
            pixmap = QPixmap.fromImage(image)
            QPixmapCache.insert("program:" + self.path, pixmap)
            self.ready.emit(self.path, pixmap)


class ProgramIcon(QLabel):
    def __init__(self, size=22, fallback_color="#518dc6"):
        super().__init__()
        self.fallback_color = fallback_color
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._path = ""

    def set_source(self, path, custom=None):
        self._path = ""
        if isinstance(custom, str) and 0 < len(custom) <= _MAX_ENCODED:
            image = _custom_image(custom)
            if not image.isNull():
                self._display(QPixmap.fromImage(image))
                return
        path = os.path.normpath((path or "").strip().strip('"'))
        self._display(icon("desktop", self.fallback_color).pixmap(48, 48))
        if not os.path.isabs(path) or not path.lower().endswith((".exe", ".lnk")):
            return
        self._path = path
        key = "program:" + path
        if QT5:
            cached = QPixmap()
            if not QPixmapCache.find(key, cached):
                cached = None
        else:
            cached = QPixmapCache.find(key)
        if cached is not None:
            self._display(cached)
            return
        if path not in _pending:
            job = _pending[path] = _Lookup(path)
            QThreadPool.globalInstance().start(_IconTask(job))
        _pending[path].ready.connect(self._on_ready, Qt.UniqueConnection)

    @Slot(str, QPixmap)
    def _on_ready(self, path, pixmap):
        if self._path == path:
            self._display(pixmap)

    def _display(self, pixmap):
        ratio = self.devicePixelRatioF()
        size = round(self.width() * ratio)
        scaled = pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.setPixmap(scaled)
