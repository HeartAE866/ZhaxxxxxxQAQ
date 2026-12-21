"""直接转发对应的 Qt 模块，保留原生类型和信号。"""
from . import QT5

if QT5:
    from PySide2.QtTest import QTest as _QTest
    from PySide2.QtCore import QEventLoop, QTimer

    class QTest(_QTest):
        @staticmethod
        def qWait(ms):
            loop = QEventLoop()
            QTimer.singleShot(ms, loop.quit)
            loop.exec_()
else:
    from PySide6.QtTest import QTest
