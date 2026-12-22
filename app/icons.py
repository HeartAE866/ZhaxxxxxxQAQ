"""界面图标使用 24 单位的矢量路径，不读取系统字形或外部图标库。"""
from functools import lru_cache

from qt_compat.QtCore import QEvent, QRectF, QSize, Qt
from qt_compat.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from qt_compat.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QPushButton, QWidget


def _shapes():
    paths = {}

    def shape(name, *lines):
        path = paths[name] = QPainterPath()
        for points in lines:
            path.moveTo(*points[0])
            for point in points[1:]:
                path.lineTo(*point)
        return path

    def circle(path, x=12, y=12, radius=9.25):
        path.addEllipse(QRectF(x - radius, y - radius, radius * 2, radius * 2))

    shape("plus", [(4, 12), (20, 12)], [(12, 4), (12, 20)])
    shape("minus", [(5, 12), (19, 12)])
    shape("close", [(5, 5), (19, 19)], [(5, 19), (19, 5)])
    shape("check", [(3.5, 12), (9, 17.5), (20.5, 6)])
    shape("down", [(5, 9), (12, 16), (19, 9)])
    shape("right", [(9, 5), (16, 12), (9, 19)])
    shape("expand", [(6, 14), (12, 20), (18, 14)], [(6, 10), (12, 4), (18, 10)])
    shape("collapse", [(6, 3), (12, 9), (18, 3)], [(6, 21), (12, 15), (18, 21)])
    shape("up", [(5, 11), (12, 4), (19, 11)], [(12, 4), (12, 20)])
    shape("move_down", [(5, 13), (12, 20), (19, 13)], [(12, 4), (12, 20)])
    shape("bolt", [(14, 2), (3.5, 14), (11, 14), (10, 22), (20.5, 10), (13, 10)]).closeSubpath()
    shape("play", [(6, 3.5), (20, 12), (6, 20.5)]).closeSubpath()
    circle(shape("search", [(15, 15), (21, 21)]), 10, 10, 7.25)
    p = shape("grip")
    for x in (8, 16):
        for y in (5, 12, 19):
            circle(p, x, y, .85)
    p = shape("folder", [(2, 9), (22, 9)])
    p.moveTo(2, 18)
    p.lineTo(2, 6)
    p.quadTo(2, 4, 4, 4)
    p.lineTo(9, 4)
    p.lineTo(11.5, 6.5)
    p.lineTo(20, 6.5)
    p.quadTo(22, 6.5, 22, 8.5)
    p.lineTo(22, 18)
    p.quadTo(22, 20, 20, 20)
    p.lineTo(4, 20)
    p.quadTo(2, 20, 2, 18)
    p = shape("globe", [(3, 12), (21, 12)])
    circle(p)
    p.addEllipse(QRectF(8, 3, 8, 18))
    p = shape("link", [(9, 15), (15, 9)])
    p.moveTo(10, 7)
    p.lineTo(13, 4)
    p.cubicTo(18, -1, 25, 6, 20, 11)
    p.lineTo(17, 14)
    p.moveTo(14, 17)
    p.lineTo(11, 20)
    p.cubicTo(6, 25, -1, 18, 4, 13)
    p.lineTo(7, 10)
    p = shape("bell", [(12, 2), (12, 3.5)])
    p.moveTo(3, 17)
    p.cubicTo(8, 12, 2, 4, 12, 3.5)
    p.cubicTo(22, 4, 16, 12, 21, 17)
    p.closeSubpath()
    p.moveTo(10, 20)
    p.quadTo(12, 23, 14, 20)
    circle(shape("clock", [(12, 6), (12, 12), (16, 14.5)]))
    p = shape("repeat", [(16, 2), (20, 6), (16, 10)], [(8, 14), (4, 18), (8, 22)])
    p.moveTo(3, 12)
    p.quadTo(3, 6, 9, 6)
    p.lineTo(20, 6)
    p.moveTo(21, 12)
    p.quadTo(21, 18, 15, 18)
    p.lineTo(4, 18)
    shape("restart", [(3, 3), (3, 9), (9, 9)]).arcMoveTo(QRectF(3, 3, 18, 18), 157)
    paths["restart"].arcTo(QRectF(3, 3, 18, 18), 157, -312)
    shape("power", [(12, 2), (12, 12)]).arcMoveTo(QRectF(3, 3, 18, 18), 127)
    paths["power"].arcTo(QRectF(3, 3, 18, 18), 127, 286)
    p = shape("eye")
    p.moveTo(1.5, 12)
    p.cubicTo(7, 2, 17, 2, 22.5, 12)
    p.cubicTo(17, 22, 7, 22, 1.5, 12)
    circle(p, radius=3)
    shape("undo", [(8, 4), (3, 9), (8, 14)], [(3, 9), (15, 9)]).cubicTo(23, 9, 23, 20, 15, 20)
    shape("edit", [(3, 21), (4, 16), (17, 3), (21, 7), (8, 20), (3, 21)],
          [(14, 6), (18, 10)])
    shape("trash", [(3, 6), (21, 6)], [(9, 6), (9, 3), (15, 3), (15, 6)],
          [(5, 6), (6.5, 21), (17.5, 21), (19, 6)], [(10, 10), (10, 17)], [(14, 10), (14, 17)])
    shape("notes", [(8, 8), (16, 8)], [(8, 12), (16, 12)], [(8, 16), (13, 16)]).addRoundedRect(
        QRectF(4, 2, 16, 20), 2.5, 2.5)
    circle(shape("info", [(12, 11), (12, 17)], [(12, 7), (12, 7.3)]))
    shape("warning", [(2, 20), (12, 3), (22, 20), (2, 20)], [(12, 10), (12, 13)], [(12, 16.5), (12, 16.6)])
    shape("desktop", [(12, 17), (12, 21)], [(7, 21), (17, 21)]).addRoundedRect(QRectF(2, 3, 20, 14), 2, 2)
    p = shape("settings", [(3, 7), (6, 7)], [(11, 7), (21, 7)], [(3, 17), (13, 17)], [(18, 17), (21, 17)])
    circle(p, 8.5, 7, 2.5)
    circle(p, 15.5, 17, 2.5)
    p = shape("palette")
    p.moveTo(12, 21.5)
    p.cubicTo(-1, 21.5, -1, 2.5, 12, 2.5)
    p.cubicTo(23, 2.5, 25, 16, 16, 15)
    p.cubicTo(9, 14, 19, 21.5, 12, 21.5)
    for x, y in ((7, 12), (11, 7.5), (17, 9)):
        circle(p, x, y, .8)
    p = shape("keyboard", [(8, 15.5), (16, 15.5)])
    p.addRoundedRect(QRectF(1.5, 5, 21, 14), 2, 2)
    for x in (6, 10, 14, 18):
        p.moveTo(x, 10)
        p.lineTo(x, 10.5)
    p = shape("data", [(4, 6), (4, 18)], [(20, 6), (20, 18)])
    p.addEllipse(QRectF(4, 2.5, 16, 7))
    for y in (12, 18):
        p.moveTo(4, y)
        p.cubicTo(4, y + 4.5, 20, y + 4.5, 20, y)
    shape("dropper", [(11, 6), (18, 13)], [(13, 8), (16, 5), (19, 3), (21, 5), (19, 8), (16, 11)],
          [(12, 8), (4, 16), (3, 21), (8, 20), (16, 12)])
    return paths


PATHS = _shapes()


def draw_icon(painter, name, color, x, y, size):
    """以逻辑像素定位中心，让 Qt 在目标设备上处理缩放。"""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.translate(x - size / 2, y - size / 2)
    painter.scale(size / 24, size / 24)
    painter.setPen(QPen(QColor(color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(PATHS[name])
    painter.restore()


@lru_cache(maxsize=128)
def icon(name, color):
    """原生菜单、列表和按钮使用同一路径，缓存常用缩放下的像素尺寸。"""
    if name not in PATHS:
        raise KeyError(name)
    result = QIcon()
    for size in (16, 18, 20, 24, 28, 32, 40, 48, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        draw_icon(p, name, color, size / 2, size / 2, size)
        p.end()
        result.addPixmap(pm)
        result.addPixmap(pm, QIcon.Selected)
    return result


class IconButton(QPushButton):
    def __init__(self, name, text, **kwargs):
        super().__init__(text, **kwargs)
        self.symbol = name
        self.setIconSize(QSize(16, 16))
        self._sync_icon()
        if self.isCheckable():
            self.toggled.connect(self._sync_icon)

    def _sync_icon(self):
        color = "#ffffff" if self.isChecked() else self.palette().buttonText().color().name()
        self.setIcon(icon(self.symbol, color))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange and hasattr(self, "symbol"):
            self._sync_icon()


class IconList(QListWidget):
    def add_icon_item(self, name, text):
        item = QListWidgetItem(icon(name, self.palette().text().color().name()), text)
        item.setData(Qt.UserRole, name)
        self.addItem(item)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:
            for i in range(self.count()):
                item = self.item(i)
                name = item.data(Qt.UserRole)
                if name:
                    item.setIcon(icon(name, self.palette().text().color().name()))


class Symbol(QWidget):
    def __init__(self, name, size=16, color=None):
        super().__init__()
        self.symbol, self.color = name, color
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        draw_icon(p, self.symbol, self.color or self.palette().text().color(),
                  self.width() / 2, self.height() / 2, min(self.width(), self.height()))
        p.end()


class SearchField(QLineEdit):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.setTextMargins(18, 0, 0, 0)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        ink = self.palette().text().color()
        ink.setAlpha(165)
        draw_icon(p, "search", ink, 15, self.height() / 2, 16)
        p.end()
