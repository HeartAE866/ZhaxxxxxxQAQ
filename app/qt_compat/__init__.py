"""按构建环境选择唯一的 Qt 绑定。启动前初始化 Qt 5 的插件路径与缩放。"""
import os
import sys
from contextlib import contextmanager

QT5 = sys.version_info[:2] == (3, 8)
if QT5:
    import PySide2
    from shiboken2 import isValid as is_valid
    from PySide2.QtCore import QCoreApplication, Qt
    from PySide2.QtGui import QFontDatabase, QGuiApplication

    # Qt 5 内置的库路径在中文用户名下可能被转成问号。使用 Unicode 绝对路径。
    QCoreApplication.addLibraryPath(os.path.join(os.path.dirname(PySide2.__file__), "plugins"))
    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
else:
    from PySide6.QtGui import QFontDatabase
    from shiboken6 import isValid as is_valid


def font_families():
    return QFontDatabase().families() if QT5 else QFontDatabase.families()


def run_qt(obj, *args):
    return obj.exec_(*args) if QT5 else obj.exec(*args)


def global_point(event):
    return event.globalPos() if QT5 else event.globalPosition().toPoint()


def local_y(event):
    return event.pos().y() if QT5 else event.position().y()


@contextmanager
def block_signals(*widgets):
    """旧版 QSignalBlocker 没有上下文管理器，退出时恢复原有阻塞状态。"""
    previous = []
    try:
        for widget in widgets:
            previous.append((widget, widget.blockSignals(True)))
        yield
    finally:
        for widget, blocked in reversed(previous):
            widget.blockSignals(blocked)
