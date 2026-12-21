"""交互桌面专项验证。显式传 --win-d 后在当前会话成对按 Win+D，使用临时数据。"""
import ctypes as ct
import os
import shutil
import sys
import tempfile
import time
from ctypes import wintypes as wt
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

if __name__ != "__main__" or sys.argv[1:] != ["--win-d"]:
    raise SystemExit("Run explicitly with --win-d on a Windows desktop")

os.environ["QT_QPA_PLATFORM"] = "windows"
root = Path(__file__).resolve().parents[1]
temp = tempfile.TemporaryDirectory()
folder = Path(temp.name)
shutil.copytree(root / "app", folder / "app", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(root / "resources", folder / "resources")
sys.path.insert(0, str(folder / "app"))
from qt_compat.QtCore import Qt, qVersion
from qt_compat.QtTest import QTest
from qt_compat.QtWidgets import QApplication, QLabel
import core
import main
import theme
from desktop import DesktopResident
from hotkeys import HotkeyPoller
from main_window import FloatWindow

qt = QApplication([])
qt.setQuitOnLastWindowClosed(False)
u = ct.WinDLL("user32")
g = ct.WinDLL("gdi32")
u.WindowFromPoint.argtypes = [wt.POINT]
u.WindowFromPoint.restype = wt.HWND
u.GetForegroundWindow.restype = wt.HWND
u.GetDC.restype = wt.HDC
u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
g.GetPixel.argtypes = [wt.HDC, ct.c_int, ct.c_int]
g.GetPixel.restype = wt.DWORD


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qt.processEvents()
        time.sleep(.008)


def win_d():
    if any(u.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92, 68)):
        raise RuntimeError("Modifier or D held, stopping desktop test")
    for key, up in ((91, 0), (68, 0), (68, 2), (91, 2)):
        u.keybd_event(key, 0, up, 0)


def marker_point(win):
    hwnd = int(win.winId())
    r = wt.RECT()
    u.GetWindowRect(wt.HWND(hwnd), ct.byref(r))
    offset = round(18 * win.devicePixelRatioF())
    return wt.POINT(r.left + offset, r.top + offset)


def marker_visible(dc, point):
    pixel = g.GetPixel(dc, point.x, point.y)
    expected = (0x23, 0xAC, 0x77)
    return all(abs(((pixel >> (8 * i)) & 255) - value) <= 3
               for i, value in enumerate(expected))


def pixel_and_hit(win):
    # 只读取临时窗口的一个标记像素，不截取或保存桌面图像。
    point = marker_point(win)
    dc = u.GetDC(None)
    try:
        return marker_visible(dc, point), u.WindowFromPoint(point) == int(win.winId())
    finally:
        u.ReleaseDC(None, dc)


def sample_transition(point, stop, samples):
    # 独立线程采样，避免屏幕读取阻塞 Qt 的事件处理。
    dc = u.GetDC(None)
    try:
        while not stop.is_set():
            samples.append((time.perf_counter(), marker_visible(dc, point)))
            time.sleep(0)
    finally:
        u.ReleaseDC(None, dc)


def check_modes(a):
    a.win.hide()
    wait(.1)
    assert not a.desktop.hook and not a.desktop.guard.isActive()
    a.set_topmost(True)
    assert not a.win.isVisible()
    a.win.show()
    wait(.2)
    assert u.GetWindowLongW(wt.HWND(int(a.win.winId())), -20) & 8
    a.set_topmost(False)
    wait(.3)
    assert not u.GetWindowLongW(wt.HWND(int(a.win.winId())), -20) & 8
    assert a.desktop.enabled and a.desktop.guard.isActive()
    a.set_desktop_resident(False)
    assert not a.desktop.enabled and not a.desktop.hook
    a.set_desktop_resident(True)
    wait(.2)
    print("hide, topmost, resident toggle passed", flush=True)


def check_rapid_return(a):
    # 在临时保护结束前再次按键，确保不会持续盖住工作窗口。
    original = u.GetForegroundWindow()
    if original == a.desktop.backend.host():
        raise RuntimeError("Start with a normal work window in front")
    win_d()
    try:
        wait(.14)
    finally:
        win_d()
        wait(.85)
    assert not a.desktop.restore.isActive() and not a.desktop.transition.isActive()
    assert not u.GetWindowLongW(wt.HWND(int(a.win.winId())), -20) & 8
    assert original == u.GetForegroundWindow() and pixel_and_hit(a.win) == (False, False)
    print("rapid return passed")


def check(a, compact):
    win, layer = a.win, a.desktop
    win.set_compact(compact)
    marker.raise_()
    wait(.35)
    hwnd = int(win.winId())
    before = win.geometry()
    original = u.GetForegroundWindow()
    if original == layer.backend.host():
        raise RuntimeError("Start with a normal work window in front")
    # 让标记在切换前露出，并确保测试起点是普通非置顶窗口。
    layer.backend.place(hwnd, -1)
    layer.backend.place(hwnd, -2)
    wait(.06)
    assert pixel_and_hit(win) == (True, True)
    assert not u.GetWindowLongW(wt.HWND(hwnd), -20) & 8
    stop, samples = Event(), []
    reader = Thread(target=sample_transition, args=(marker_point(win), stop, samples))
    reader.start()
    sent = False
    try:
        win_d()
        sent = True
        until = time.perf_counter() + .64
        while time.perf_counter() < until:
            qt.processEvents()
            time.sleep(.0005)
        stop.set()
        reader.join()
        missing = [t for t, visible in samples if not visible]
        gap = 1000 * max((b[0] - a[0] for a, b in zip(samples, samples[1:])), default=0)
        print("samples", len(samples), "missing", len(missing), "max interval ms", round(gap, 1),
              "first miss ms", round((missing[0] - samples[0][0]) * 1000, 1) if missing else None,
              "missing span ms", round((missing[-1] - missing[0]) * 1000, 1) if missing else 0)
        desktop = layer.backend.host()
        color, hit = pixel_and_hit(win)
        focus = u.GetForegroundWindow() == desktop
        print("compact", compact, "pixels", color, "hit", hit, "desktop focus", focus,
              "topmost", bool(u.GetWindowLongW(wt.HWND(hwnd), -20) & 8), flush=True)
        assert color and hit and focus and win.geometry() == before
        assert not u.GetWindowLongW(wt.HWND(hwnd), -20) & 8
        if compact:
            QTest.mouseClick(win.compact_bar, Qt.LeftButton)
            wait(.3)
            assert win.panel.isVisible() and not win.compact_bar.isVisible()
        else:
            win.hide()
            wait(.1)
            assert not win.isVisible() and not layer.guard.isActive()
            win.show()
            wait(.35)
            assert pixel_and_hit(win) == (True, True)
            win.search.setText("模拟")
            QTest.mouseClick(win.search.clear_button, Qt.LeftButton)
            assert win.search.text() == ""
            wait(.3)
        assert pixel_and_hit(win) == (True, True)
    finally:
        stop.set()
        reader.join()
        if sent:
            win_d()
            wait(.75)
    print("restored focus", original == u.GetForegroundWindow(), "behind work window",
          pixel_and_hit(win) == (False, False), flush=True)
    assert original == u.GetForegroundWindow()
    assert pixel_and_hit(win) == (False, False)
    assert len(samples) >= 20 and not missing


if __name__ == "__main__":
    app = SimpleNamespace(config=core.Config(str(folder / "c.json")),
                          store=core.DataStore(str(folder / "d.json")), qapp=qt)
    screen = qt.primaryScreen().availableGeometry()
    app.config.get("window").update(x=screen.center().x()-170, y=screen.center().y()-80,
                                    w=380, h=340, user_resized=True)
    app.store.items = [core.new_item("record", "模拟项目 %d" % i) for i in range(100)]
    app.t = app.config.get("theme")
    theme.apply_desktop_style(qt, app.t)
    app.win = FloatWindow(app)
    app.toggle_compact = app.win.set_compact
    app.desktop = DesktopResident(app.win)
    app.hk = HotkeyPoller()
    app.hk.desktop_requested.connect(app.desktop.prepare_switch, Qt.QueuedConnection)
    app._rebuild_menu = lambda: None
    for method in ("set_topmost", "set_desktop_resident", "_sync_desktop"):
        setattr(app, method, getattr(main.App, method).__get__(app))
    app._sync_desktop()
    marker = QLabel(app.win)
    marker.setGeometry(12, 12, 12, 12)
    marker.setStyleSheet("background:#23ac77;border:none;border-radius:0;")
    marker.setAttribute(Qt.WA_TransparentForMouseEvents)
    marker.show()
    print("Qt", qVersion(), "DPR", app.win.devicePixelRatioF(),
          "hook", bool(app.desktop.hook), flush=True)
    try:
        check_modes(app)
        check(app, False)
        check(app, True)
        check_rapid_return(app)
    finally:
        app.hk.shutdown()
        app.desktop.shutdown()
        app.win.hide()
        qt.processEvents()
        import logging
        logging.shutdown()
        temp.cleanup()
