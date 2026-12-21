r"""重截文件夹教程。运行 venv\Scripts\python.exe -X utf8 scripts\capture_folder_help.py。

使用真实 Qt 页面、独立的示例配置和目录，标号先叠在控件上再截图。
不打开用户配置、事项或资源管理器。
"""
import os
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ["QT_SCALE_FACTOR"] = "2"
os.environ["QT_FONT_DPI"] = "96"
from test_beta1 import FakeApp, core, i18n, qt, root, settings, settle, theme

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QWidget

from editor import ItemEditDialog
from folder_help import HelpButton
from projects import ProjectImportDialog
from test_beta3 import wait_until

OUTPUT = Path(__file__).resolve().parents[1] / "resources" / "folder_help"


def layout():
    for _ in range(4):
        settle()


class Marks(QWidget):
    def __init__(self, widget, targets, light):
        super().__init__(widget)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(widget.rect())
        self.targets = targets
        self.accent = QColor("#1564bf" if light else "#69dbff")
        self.ink = QColor("#ffffff" if light else "#102334")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont("Microsoft YaHei UI")
        font.setBold(True)
        font.setPixelSize(14)
        painter.setFont(font)
        for number, area, side in self.targets:
            painter.setPen(QPen(self.accent, 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(area, 6, 6)
            x = {"left": area.left() + 3, "right": area.right() - 3,
                 "combo": area.right() - 40}[side]
            circle = QRect(x - 10, area.top() - 7, 21, 21)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.accent)
            painter.drawEllipse(circle)
            painter.setPen(self.ink)
            painter.drawText(circle, Qt.AlignCenter, str(number))
        painter.end()


def rect(parent, child):
    return QRect(child.mapTo(parent, QPoint()), child.size())


def capture(out, name, widget, region, targets):
    overlay = Marks(widget, targets, out.name == "light")
    overlay.show()
    overlay.raise_()
    layout()
    assert widget.rect().contains(region), (name, region, widget.rect())
    for number, area, side in targets:
        assert region.contains(area), (name, number, area, region)
    shot = widget.grab(region)
    assert not shot.isNull() and shot.save(str(out / (name + ".png")))
    overlay.hide()
    overlay.deleteLater()
    layout()


def build(lang, mode):
    out = OUTPUT / lang / mode
    out.mkdir(parents=True, exist_ok=True)
    i18n.set_lang(lang)
    en = lang == "en"
    a = FakeApp(root)
    t = dict(theme.DEFAULT_THEMES["亮色磨砂" if mode == "light" else "深色磨砂"])
    t["bg_alpha"] = 255
    a.config.data["theme_settings"] = t
    a.t = t
    theme.apply_desktop_style(qt, t)
    base = r"D:\Projects" if en else r"D:\工作项目"
    rule = "Design Projects" if en else "设计项目"
    quick = ["Assets", "References", "Finals"] if en else ["常用素材", "参考图", "对外发布"]
    levels = ["{Y}", "{M}", "{name}"] if en else ["{Y}年", "{M}月", "{name}"]
    a.config.data.update(base_folder=base, custom_folders=quick,
                         folder_rules={"rules": [{"name": rule, "levels": [
                             {"template": s} for s in levels]}]})
    w = settings.SettingsWindow(a)
    w.goto_folder_page()
    w.setMaximumHeight(1000)
    w.resize(880, 860)
    w.folder_list.setFixedHeight(108)
    w.rule_tree.setFixedHeight(158)
    w.show()
    w.nav.setFocus()
    layout()
    page = w.pages.currentWidget().widget()
    buttons = page.findChildren(QPushButton)
    headers = {b.topic: b for b in page.findChildren(HelpButton)}

    def button(label, last=False):
        group = [b for b in buttons if b.text() == i18n.tr(label)]
        return group[-1 if last else 0]

    def rows(top, bottom):
        return QRect(0, top, page.width(), bottom - top)

    opening = page.findChild(QPushButton, "OpenBase")
    browse = page.findChild(QPushButton, "BrowseBase")
    capture(out, "base", page, rows(0, opening.geometry().bottom() + 9), [
        (1, browse.geometry(), "right"), (2, w.base_edit.geometry(), "right"),
        (3, opening.geometry(), "left")])

    select = w.rule_combo.geometry()
    ops = button("＋ 新建").geometry().united(button("删除").geometry())
    capture(out, "rules", page, rows(select.top()-13, select.bottom()+12), [
        (1, select, "combo"), (2, ops, "right")])

    tree = w.rule_tree
    tree.setCurrentItem(w._rule_items[2])
    layout()
    def cell(row, col):
        area = tree.visualItemRect(w._rule_items[row])
        return QRect(tree.viewport().mapTo(page, QPoint(tree.columnViewportPosition(col), area.top())),
                     QSize(tree.columnWidth(col), area.height())).adjusted(3, 1, -3, -1)
    add = button("＋ 添加层级").geometry()
    updown = button("▲ 上移").geometry().united(button("▼ 下移").geometry())
    capture(out, "levels", page, rows(headers["levels"].y()-5, add.bottom()+8), [
        (1, add, "left"), (2, cell(2, 0), "left"), (3, updown, "left")])

    tree.clearSelection()
    tree.itemWidget(w._rule_items[3], 1).setText("{M}.{D}-{name}")
    layout()
    capture(out, "template", page, rows(headers["template"].y()-5, tree.geometry().bottom()+4), [
        (1, cell(1, 1), "right"), (2, cell(3, 1), "right"), (3, cell(3, 2), "right")])

    w.folder_list.setCurrentRow(0)
    new = button("＋ 新建", True).geometry()
    remove = button("移除").geometry().united(button("批量移除").geometry())
    capture(out, "quick", page, rows(headers["quick"].y()-4, new.bottom()+8), [
        (1, new, "left"), (2, remove, "left")])

    for section, index in (("rules", 0), ("quick", 1)):
        d = ItemEditDialog(w, t, "todo", config=a.config)
        d.title_edit.setText(i18n.tr("春季海报"))
        d.folder_mode.setCurrentIndex(index)
        d.resize(page.width(), d.sizeHint().height())
        d.show()
        layout()
        field = rect(d, d.folder_mode)
        save = rect(d, d.findChild(QPushButton, "AccentButton"))
        capture(out, section+"_bind", d, QRect(0, field.y()-11, d.width(), save.bottom()+8-field.y()+11),
                [(3, field, "combo")])
        d.close()
        d.deleteLater()
        layout()

    names = ["01 Poster", "02 Catalog", "03 Photos"] if en else ["01 春季海报", "02 产品画册", "03 外景摄影"]
    source = root / ("demo-" + lang)
    for name in names:
        (source / name).mkdir(parents=True, exist_ok=True)
    a.store.items = [core.new_item("record", names[1], folder=str(source/names[1]))]
    preview = ProjectImportDialog(w, t, a.store, str(source))
    preview.resize(704, 324)
    preview.show()
    wait_until(preview.browse.isEnabled)
    # 展示便于理解的示例路径和日期，隐藏机器上的临时目录。
    preview.source.setText(r"D:\Archive" if en else r"D:\历史项目")
    for i in range(3):
        preview.tree.topLevelItem(i).setText(1, f"2026-08-0{5+i} 10:30")
    preview.tree.topLevelItem(2).setCheckState(0, Qt.Unchecked)
    preview.tree.clearFocus()
    layout()
    tree = preview.tree
    choices = tree.visualItemRect(tree.topLevelItem(0)).united(tree.visualItemRect(tree.topLevelItem(2)))
    choices.moveTopLeft(tree.viewport().mapTo(preview, choices.topLeft()))
    choices.setWidth(162)
    capture(out, "import", preview, preview.rect(), [
        (1, rect(preview, preview.source), "right"),
        (2, choices.adjusted(1, 1, 0, -1), "right"),
        (3, rect(preview, preview.confirm), "right")])
    preview.reject()
    w.close()
    w.deleteLater()
    layout()


if __name__ == "__main__":
    for filename in ("msyh.ttc", "msyhbd.ttc", "seguisym.ttf", "seguiemj.ttf", "segoeui.ttf", "segoeuib.ttf"):
        QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / filename))
    with patch.object(core, "now", return_value=datetime(2026, 8, 5)):
        for language in ("zh", "en"):
            for style in ("dark", "light"):
                build(language, style)
                print("Captured", language, style)
