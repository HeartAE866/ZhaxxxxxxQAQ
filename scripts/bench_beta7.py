"""用独立进程和临时数据对比挂件负载。时间含 Qt 布局，CPU 为单核占比。"""
import ctypes
import gc
import statistics
import subprocess
import sys
import time
from ctypes import wintypes


def private_mib():
    class Memory(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                    ("counters", ctypes.c_size_t * 8), ("private", ctypes.c_size_t)]
    info = Memory()
    info.size = ctypes.sizeof(info)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
            wintypes.HANDLE(-1), ctypes.byref(info), info.size):
        raise ctypes.WinError()
    return info.private / 1048576


def measure(n):
    from test_beta1 import FakeApp, core, main, qt, root, settle, theme
    from qt_compat.QtCore import QPoint, QEventLoop, QTimer, qVersion
    from qt_compat import run_qt

    app = FakeApp(root)
    app.config.get("window").update(x=10, y=10, h=370, user_resized=True)
    app.store.items = [core.new_item("todo", f"测试事项 {i}", order=i + 1) for i in range(n)]
    theme.apply_desktop_style(qt, app.t)
    app.win = w = main.FloatWindow(app)
    settle()

    def run(action, count=3):
        times = []
        for _ in range(count):
            start = time.perf_counter()
            action()
            settle()
            settle()
            times.append((time.perf_counter() - start) * 1000)
        return statistics.median(times)

    def drag():
        w._drag_start(w._rows[0])
        last = w._rows[3]
        w._drag_move(last.mapToGlobal(QPoint(5, last.height())))
        w._drag_end()

    def font():
        app.t["font_size"] = 23 - app.t["font_size"]
        app.apply_theme("theme")

    rebuild = run(w.refresh)
    soft = run(lambda: w.refresh(soft=True), 5)
    move = run(drag) if n else 0
    style = run(font, 5)
    gc.collect()
    settle()
    memory = private_mib()
    loop = QEventLoop()
    QTimer.singleShot(3100, loop.quit)
    t, cpu = time.perf_counter(), time.process_time()
    run_qt(loop)
    idle = (time.process_time() - cpu) * 100 / (time.perf_counter() - t)
    print(f"Qt{qVersion()} {n:3} full={rebuild:.1f} soft={soft:.2f} drag={move:.1f} "
          f"font={style:.1f} private={memory:.1f}MiB idle={idle:.2f}%", flush=True)
    w.hide()
    w.deleteLater()
    settle()


if __name__ == "__main__":
    if len(sys.argv) == 2:
        measure(int(sys.argv[1]))
    else:
        for count in (0, 50, 150, 500):
            subprocess.run([sys.executable, "-X", "utf8", __file__, str(count)], check=True)
