"""直接转发对应的 Qt 模块，保留原生类型和信号。"""
from . import QT5

if QT5:
    from PySide2.QtWidgets import *
else:
    from PySide6.QtWidgets import *
