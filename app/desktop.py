"""让独立的 Qt 工具窗紧邻 Explorer 的桌面图标层，不改动系统窗口。"""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
from time import monotonic

from qt_compat.QtCore import QEvent, QObject, Qt, QTimer, Slot
from qt_compat.QtGui import QGuiApplication
from core import log


_FOREGROUND = 3  # EVENT_SYSTEM_FOREGROUND
_WIN_EVENT = ct.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG,
                            wt.LONG, wt.DWORD, wt.DWORD)
_PREVIOUS = 3  # GW_HWNDPREV
_NEXT = 2      # GW_HWNDNEXT
_TOPMOST = 8   # WS_EX_TOPMOST
_BOTTOM = 1    # HWND_BOTTOM
_TOP = 0       # HWND_TOP（普通窗口层）
_RAISE = -1    # HWND_TOPMOST
_LOWER = -2    # HWND_NOTOPMOST
# SWP_NOSIZE | NOMOVE | NOACTIVATE | NOOWNERZORDER | NOSENDCHANGING
_PLACE = 0x0001 | 0x0002 | 0x0010 | 0x0200 | 0x0400


class WindowsDesktop:
    def __init__(self):
        # 独立 WinDLL，避免与其他模块共用默认的 32 位句柄声明。
        u = self.user = ct.WinDLL("user32", use_last_error=True)
        H = wt.HWND
        for fn, result, args in (
            (u.GetShellWindow, H, []),
            (u.GetForegroundWindow, H, []),
            (u.GetWindow, H, [H, wt.UINT]),
            (u.GetWindowRect, wt.BOOL, [H, ct.POINTER(wt.RECT)]),
            (u.WindowFromPoint, H, [wt.POINT]),
            (u.GetWindowLongW, wt.LONG, [H, ct.c_int]),
            (u.GetWindowThreadProcessId, wt.DWORD, [H, ct.POINTER(wt.DWORD)]),
            (u.FindWindowExW, H, [H, H, wt.LPCWSTR, wt.LPCWSTR]),
            (u.IsWindowVisible, wt.BOOL, [H]),
            (u.IsIconic, wt.BOOL, [H]),
            (u.SetWindowPos, wt.BOOL, [H, H, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT]),
            (u.SetWinEventHook, wt.HANDLE, [wt.DWORD, wt.DWORD, wt.HMODULE, _WIN_EVENT,
                                             wt.DWORD, wt.DWORD, wt.DWORD]),
            (u.UnhookWinEvent, wt.BOOL, [wt.HANDLE]),
        ):
            fn.restype, fn.argtypes = result, args

    def _owner_pid(self, hwnd):
        pid = wt.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        return pid.value

    def host(self):
        # Explorer 重启或切换桌面背景后，图标宿主和 HWND 都可能变化。
        u = self.user
        shell = u.GetShellWindow()
        if not shell:
            return None
        if u.FindWindowExW(shell, None, "SHELLDLL_DefView", None):
            return shell
        pid = self._owner_pid(shell)
        worker = None
        for _ in range(64):
            worker = u.FindWindowExW(None, worker, "WorkerW", None)
            if not worker:
                break
            if (pid and self._owner_pid(worker) == pid and u.IsWindowVisible(worker)
                    and u.FindWindowExW(worker, None, "SHELLDLL_DefView", None)):
                return worker
        return None

    def place(self, hwnd, after):
        return self.user.SetWindowPos(hwnd, after, 0, 0, 0, 0, _PLACE)

    def desktop_active(self):
        host = self.host()
        return bool(host and self.user.GetForegroundWindow() == host)

    def desktop_raised(self):
        # 桌面获得焦点并不等于已执行 Win+D，桌面仍在最底层时也可单击图标。
        host = self.host()
        return bool(host and self.user.GetForegroundWindow() == host
                    and self.user.GetWindow(host, _NEXT))

    def exposed(self, hwnd):
        # 已露出的挂件要赶在合成器的第一帧之前保护。若被工作窗口挡住，
        # 先等系统进入桌面，避免按键瞬间把挂件拉到用户正在操作的窗口上。
        rect = wt.RECT()
        if not self.user.GetWindowRect(hwnd, ct.byref(rect)):
            return False
        x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
        points = ((x, y), (rect.left + 16, rect.top + 16), (rect.right - 16, rect.top + 16),
                  (rect.left + 16, rect.bottom - 16), (rect.right - 16, rect.bottom - 16))
        return any(self.user.WindowFromPoint(wt.POINT(*point)) == hwnd for point in points)

    def protect(self, hwnd):
        u = self.user
        if (not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd)
                or u.GetWindowLongW(hwnd, -20) & _TOPMOST):
            return False
        return bool(self.place(hwnd, _RAISE))

    def release(self, hwnd):
        if not self.place(hwnd, _LOWER):
            self.place(hwnd, _BOTTOM)

    def sync(self, hwnd):
        u = self.user
        if not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
            return
        desktop = self.host()
        if not desktop or not u.IsWindowVisible(desktop):
            return
        # 插入桌面之前，保持工作窗口在挂件之上。Win+D 恢复时同样适用。
        above = u.GetWindow(desktop, _PREVIOUS)
        if above == hwnd:
            return
        if not above or u.GetWindowLongW(above, -20) & _TOPMOST:
            above = _TOP
        self.place(hwnd, above)

    def watch(self, callback):
        # WINEVENT_OUTOFCONTEXT 在注册线程的消息循环中回调，只订阅前台窗口变化。
        return self.user.SetWinEventHook(_FOREGROUND, _FOREGROUND, None, callback, 0, 0, 0)

    def unwatch(self, hook):
        self.user.UnhookWinEvent(hook)


class DesktopResident(QObject):
    """随主窗口显示和隐藏启停。回调只投递任务，避免在系统通知内修改层级。"""
    def __init__(self, window, backend=None):
        super().__init__(window)
        self.window = window
        self.backend = backend
        if backend is None and QGuiApplication.platformName() == "windows":
            self.backend = WindowsDesktop()
        self.enabled = False
        self.hook = None
        self.callback = _WIN_EVENT(self._foreground)
        self.pending = QTimer(self, singleShot=True, timeout=self.sync)
        self.settled = QTimer(self, singleShot=True, interval=180, timeout=self.sync)
        self.guard = QTimer(self, timeout=self.sync)
        self._armed_until = 0
        self._protected = None
        self._entered = False
        self.transition = QTimer(self, interval=8, timeout=self._check_switch)
        self.transition.setTimerType(Qt.PreciseTimer)
        self.restore = QTimer(self, singleShot=True, interval=200, timeout=self._finish_switch)
        window.installEventFilter(self)

    def enable(self, active):
        self.enabled = bool(active and self.backend)
        if self.enabled and self.window.isVisible():
            self._start()
        else:
            self._stop()

    def _start(self):
        if not self.guard.isActive():
            self.hook = self.backend.watch(self.callback)
            if not self.hook:
                log.warning("前台窗口通知不可用，改为定时核对桌面层级")
            # 兜底处理 Explorer 重建、未产生前台变化的桌面切换。
            self.guard.start(2000 if self.hook else 250)
        self._foreground()

    def _foreground(self, *_):
        if self.enabled and self.guard.isActive():
            self.pending.start(0)
            self.settled.start()

    @Slot()
    def prepare_switch(self):
        # 前台变化通常早于 Explorer 提升桌面。只在 Win+D 后短时跟踪这段间隙。
        if not self.enabled or not self.guard.isActive() or self.window.isMinimized():
            return
        self._cancel_switch()
        if self.backend.desktop_raised():
            # 从桌面返回应用时不提升挂件。
            self.settled.start()
            return
        if self.backend.exposed(int(self.window.winId())) and self._protect():
            return
        self._armed_until = monotonic() + .35
        self.transition.start()

    def _protect(self):
        hwnd = int(self.window.winId())
        if not self.backend.protect(hwnd):
            return False
        self._protected = hwnd
        self.restore.start()
        return True

    def _check_switch(self):
        if not self.transition.isActive():
            return
        if monotonic() >= self._armed_until or not self.window.isVisible() or self.window.isMinimized():
            self.transition.stop()
        elif self.backend.desktop_active():
            self.transition.stop()
            self._entered = self._protect()
            self.settled.start()

    def _cancel_switch(self):
        self.transition.stop()
        self.restore.stop()
        self._entered = False
        if self._protected is not None:
            hwnd, self._protected = self._protected, None
            self.backend.release(hwnd)

    def _finish_switch(self):
        self._cancel_switch()
        self.sync()

    def sync(self):
        if self.enabled and self.window.isVisible() and not self.window.isMinimized():
            self._check_switch()
            if self._protected is not None:
                if self.backend.desktop_active():
                    self._entered = True
                    return
                if not self._entered:
                    return
                self._cancel_switch()
            self.backend.sync(int(self.window.winId()))

    def _stop(self):
        self._cancel_switch()
        self.pending.stop()
        self.settled.stop()
        self.guard.stop()
        if self.hook:
            self.backend.unwatch(self.hook)
            self.hook = None

    def shutdown(self):
        self.enable(False)

    def restore_bottom(self):
        if self.backend and self.window.isVisible():
            self.backend.place(int(self.window.winId()), _BOTTOM)

    def eventFilter(self, obj, event):
        if self.enabled:
            if event.type() == QEvent.Hide:
                self._stop()
            elif event.type() == QEvent.Show:
                self._start()
            elif event.type() in (QEvent.WinIdChange, QEvent.WindowStateChange):
                self._foreground()
        return False
