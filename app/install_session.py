"""按安装目录协调卸载。所有句柄均由持有进程退出时释放。"""
import ctypes
import hashlib
import os
import re
import stat
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path

ROOT = Path(sys.executable).parent
INSTALLED = bool(getattr(sys, "frozen", False)) and (ROOT / "installed.txt").is_file()
KEY = hashlib.sha256(str(ROOT).lower().encode("utf-16-le")).hexdigest()
PREFIX = "ZhaxxxxxxQAQ-" + KEY[:16] + "-"
_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_kernel.CreateMutexW.restype = wintypes.HANDLE
_kernel.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_kernel.OpenMutexW.restype = wintypes.HANDLE
_kernel.CloseHandle.argtypes = [wintypes.HANDLE]


def _name(role):
    return "Local\\ZhaxxxxxxQAQ." + role + "." + KEY


def signal(role):
    # 保持到进程退出，避免 Qt 退出过程中卸载器提前删除 DLL。
    if not _kernel.CreateMutexW(None, False, _name(role)):
        raise ctypes.WinError(ctypes.get_last_error())


def active(role):
    handle = _kernel.OpenMutexW(0x100000, False, _name(role))
    if handle:
        _kernel.CloseHandle(handle)
        return True
    if ctypes.get_last_error() != 2:
        raise ctypes.WinError(ctypes.get_last_error())
    return False


def ordinary(path, directory=False):
    try:
        info = path.lstat()
    except OSError:
        return False
    return (not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode))


def remove_empty(path):
    if ordinary(path, True):
        try:
            path.rmdir()
        except OSError:
            pass


# 旧客户端的随机临时目录没有安装路径标识，仅认可已发布安装包的原始内容。
_LEGACY = {
    "ZhaxxxxxxQAQ_Setup_v1.4.0.exe": "af31b41675b99b6b19a70de42dd9d267bb00960789f487d1d7322ebff73a71b1",
    "ZhaxxxxxxQAQ_Win7_x64_Setup_v1.4.0.exe": "46bd4c8c623ccb438842e2c24a2921a293e8c7db9087b95654ad788b8f5ab133",
    "ZhaxxxxxxQAQ_Setup_v1.4.1.exe": "a41aa284ffd3336ae28a609191acabf7f6509d56464045cad2deee2212ea203b",
    "ZhaxxxxxxQAQ_Win7_x64_Setup_v1.4.1.exe": "cc6a2988113d8814afb39b11af2a0b9bf5ea2a865a9e3f76c275a6a0edb91aa8",
}


def clean_downloads(legacy=False, updated_from=""):
    """仅处理本安装实例的自动更新临时包，用户另存的 ZIP 不参与。"""
    failed = []
    known = dict(_LEGACY) if legacy else {}
    if re.fullmatch(r"[a-f0-9]{64}", updated_from):
        # 老客户端使用没有路径标识的临时目录，由刚执行的安装器传入内容摘要。
        from release import package_name
        from qt_compat import QT5
        from core import APP_VERSION
        known[package_name(APP_VERSION, QT5)] = updated_from
    temp = Path(tempfile.gettempdir())
    for folder in temp.glob("ZhaxxxxxxQAQ-*"):
        own = re.fullmatch(PREFIX + r"[a-z0-9_]{8}", folder.name)
        if not own and not (known and re.fullmatch(r"ZhaxxxxxxQAQ-[a-z0-9_]{8}", folder.name)):
            continue
        if not ordinary(folder, True):
            continue
        try:
            cleaned = False
            for path in folder.iterdir():
                if not ordinary(path):
                    continue
                if own:
                    if not re.fullmatch(r"ZhaxxxxxxQAQ_(Win7_x64_)?Setup_v\d+\.\d+\.\d+\.exe|tmp[a-z0-9_]{8}\.part", path.name):
                        continue
                elif (path.name not in known or path.stat().st_size > 64 * 1024**2
                      or hashlib.sha256(path.read_bytes()).hexdigest() != known[path.name]):
                    continue
                path.unlink()
                cleaned = True
            if own or cleaned:
                remove_empty(folder)
        except OSError:
            failed.append(str(folder))
    return failed
