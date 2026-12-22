"""文件夹页的离线图文指南。截图只在打开对应主题时加载。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from qt_compat.QtCore import QPointF, QSize, Qt
from qt_compat.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from qt_compat.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

import core
import theme
from i18n import current_lang, tr
from widgets import FramelessDialog


@dataclass(frozen=True)
class Topic:
    name: str
    title: str
    steps: tuple[str, str, str]
    note: str


GUIDES = {
    "zh": {
        "base": Topic("父目录", "新项目的文件夹会建在哪里？", (
            "点击「浏览…」，选择一个已有的文件夹，用来存放以后的新项目。",
            "核对路径。也可以直接粘贴路径，按回车保存。",
            "点击「打开父目录」，在资源管理器中确认位置。"),
            "更换父目录不会移动已绑定的项目。想把磁盘上的旧项目加到列表里，请用「批量导入项目」。"),
        "import": Topic("批量导入项目", "怎样一次添加一批已有项目？", (
            "点击「批量导入项目…」，选择直接包含项目的父目录。选错了可点「重新选择…」。",
            "选择分栏规则和归档时间。默认整批统一时间，也可以按文件夹创建时间归档，或双击某一行单独调整。",
            "核对目标分栏和路径，取消勾选不需要的项目，再点「导入选中项目」。之后可在「数据管理」中批量重新归类。"),
            "只绑定原路径，不复制或移动文件，也不会更改默认父目录。只扫描下一层，不会把项目里的素材目录也导入。"),
        "rules": Topic("生成规则", "不同的工作怎样分开存放？", (
            "选择已有规则，或点「新建」创建一套规则。下方表格显示实际文件夹层级。",
            "选择「主页分栏」深度并查看预览。自动模式最多使用项目名之前的前三层。改规则不会移动旧项目。",
            "在「来活了 → 开始新工作」中，找到「文件夹」，选择要用的规则并保存。"),
            "保存后，首次点击事项右侧的文件夹图标才会创建目录。循环任务有单独的存放位置。"),
        "levels": Topic("文件夹层级", "怎样按年份、月份和项目分层？", (
            "点击「添加层级」，新的一层会加到末尾。每一行对应路径中的一个文件夹。",
            "点击左侧的层级名称选中一行，例如「第2层」。父目录是起点，不能移动。",
            "用「上移」「下移」调整顺序，或点「删除层级」移除这一层。至少保留一层。"),
            "从上到下读示例列，图中的存放位置是 D 盘 › 工作项目 › 2026年 › 8月 › 春季海报。调整层级不会重排已有目录。"),
        "template": Topic("命名模板", "怎样自动把日期和项目名写进文件夹名？", (
            "点击「命名模板」列的文字，直接输入新名称。普通文字会原样保留，修改自动保存。",
            "用 {Y}、{M}、{D} 代表事项的创建年、月、日，用 {name} 代表事项名称。请保留英文花括号。",
            "看右侧「示例」。8 月 5 日的「春季海报」用 {M}.{D}-{name} 会生成 8.5-春季海报。"),
            "预览使用当天日期和示例名称。登记以往工作时，实际目录按照你填写的事项创建时间命名。"),
        "quick": Topic("快捷子文件夹", "怎样让多个事项共用一个文件夹？", (
            "点「新建」，输入「常用素材」。应用会在父目录下立即创建它，已有同名目录则直接使用。",
            "选中后可打开、重命名或移除。按住 Ctrl 多选后可「批量移除」。移除只影响快捷列表。",
            "新建或编辑事项时，在「文件夹」下拉框里选中「常用素材」并保存。多个事项都可以指向这里。"),
            "快捷子文件夹直接绑定已有路径。重命名会改动磁盘上的目录名，已有事项可在详情中重新绑定。"),
    },
    "en": {
        "base": Topic("Base folder", "Where will new projects go?", (
            "Click Browse and choose an existing folder for future projects.",
            "Check the path. You can also paste a path and press Enter to save.",
            "Click Open Base Folder to check the location in File Explorer."),
            "Changing the base folder leaves linked projects in place. Use Import projects to add existing folders to your list."),
        "import": Topic("Import projects", "How do I add existing projects in bulk?", (
            "Click Import projects and select the folder that contains your projects. Use Change to pick another location.",
            "Choose a grouping rule. Use one time for all folders, use creation times, or double-click a row to set its time.",
            "Review the groups and paths, uncheck unwanted rows and click Import selected. You can regroup items later in Data Management."),
            "Only immediate subfolders are linked. Files stay in place and your default base folder stays the same."),
        "rules": Topic("Rules", "How do I organize different kinds of work?", (
            "Pick a rule or click New. The table below shows its folder structure.",
            "Preview Home groups. Auto uses up to three levels before the project name. Existing items stay in place.",
            "In Get to Work, start a new task. Pick the rule in the Folder field and save."),
            "The first click on the task’s folder icon creates the folders. Recurring tasks use a separate folder."),
        "levels": Topic("Folder levels", "How do I organize work by year and month?", (
            "Add Level appends a folder to the path. Each row represents one folder.",
            "Select a row by its level name, such as Level 2. The base folder always comes first.",
            "Use Move Up or Move Down to reorder a level, or Delete Level to remove it. Keep at least one level."),
            "Read the examples from top to bottom. The result is D: › Projects › 2026 › 8 › Spring Poster. Existing folders stay in place."),
        "template": Topic("Templates", "How do I put dates and names in folder names?", (
            "Click the text in the Template column and type. Plain text stays as written. Changes save automatically.",
            "Use {Y}, {M} and {D} for the creation year, month and day. Use {name} for the item title. Keep the braces.",
            "Check Example. For Spring Poster created on August 5, {M}.{D}-{name} produces 8.5-Spring Poster."),
            "The preview uses today’s date and a sample title. When logging past work, the actual folder uses the date you enter."),
        "quick": Topic("Quick subfolders", "Can several items share a folder?", (
            "Click New and enter a name such as Assets. The folder is created immediately under the base folder or reused if it exists.",
            "Select a folder to open or rename it. Remove and Remove multiple only clear list entries. Hold Ctrl to select several.",
            "While creating or editing an item, select Assets in the Folder field and save. Repeat for other items."),
            "Each item links directly to that folder. Renaming changes the folder on disk. Use Rebind in the item details to update an old path."),
    },
}


def screenshot_path(name, t):
    mode = "light" if QColor(t["bg"]).lightness() > 128 else "dark"
    return Path(core.RES_DIR) / "folder_help" / current_lang() / mode / (name + ".png")


class HelpButton(QPushButton):
    def __init__(self, topic):
        super().__init__("?", objectName="FolderHelp")
        self.topic = topic
        self.setFixedSize(24, 24)
        self.setAutoDefault(False)
        self.setCursor(Qt.PointingHandCursor)
        label = GUIDES[current_lang()][topic].title
        self.setToolTip(label)
        self.setAccessibleName(label)

    def paintEvent(self, event):
        # 保留 24px 点击范围，图标随主题文字颜色淡入背景。
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        ink = self.palette().buttonText().color()
        highlight = self.underMouse() or self.hasFocus()
        if highlight or self.isDown():
            ink.setAlpha(35 if self.isDown() else 18)
            painter.setPen(Qt.NoPen)
            painter.setBrush(ink)
            painter.drawEllipse(QPointF(), 10.5, 10.5)

        ink.setAlpha(215 if highlight else 116)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(ink, 1.2 if highlight else 1.0))
        painter.drawEllipse(QPointF(), 7.5, 7.5)
        ink.setAlpha(245 if highlight else 158)
        painter.setPen(QPen(ink, 1.4, Qt.SolidLine, Qt.RoundCap))
        mark = QPainterPath(QPointF(-2, -2.2))
        mark.cubicTo(-1.7, -4.9, 2.2, -4.6, 2.2, -2.2)
        mark.cubicTo(2.2, -0.5, 0, -0.5, 0, 1.1)
        painter.drawPath(mark)
        painter.setPen(Qt.NoPen)
        painter.setBrush(ink)
        painter.drawEllipse(QPointF(0, 3.6), .85, .85)
        painter.end()


class Screenshot(QAbstractButton):
    """按窗口宽度等比显示，点开可在小屏上滚动查看高清原图。"""
    def __init__(self, pixmap, description):
        super().__init__()
        self.image = pixmap
        self.setAccessibleName(description + " · " + tr("点击放大"))
        self.setToolTip(tr("点击放大"))
        self.setCursor(Qt.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setFocusPolicy(Qt.StrongFocus)
        self.clicked.connect(self._zoom)

    def sizeHint(self):
        return QSize(480, self.heightForWidth(480))

    def heightForWidth(self, width):
        return round(width * self.image.height() / self.image.width())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(self.rect(), self.image)
        highlight = self.hasFocus() or self.underMouse()
        p.setPen(QPen(QColor(self.window().t["accent"]) if highlight
                      else QColor(128, 128, 150, 95), 2 if highlight else 1))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)
        p.end()

    def _zoom(self):
        guide = self.window()
        dialog = FramelessDialog(guide, guide.t, tr("放大查看 · 按 Esc 返回"), width=300)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.viewport().setAutoFillBackground(False)
        image = QLabel()
        image.setPixmap(self.image)
        image.resize(self.image.size())
        scroll.setWidget(image)
        scroll.setAlignment(Qt.AlignCenter)
        dialog.body.addWidget(scroll)
        area = guide.screen().availableGeometry()
        dialog.resize(min(self.image.width() + 48, area.width() - 32),
                      min(self.image.height() + 90, area.height() - 32))
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()


class FolderGuide(FramelessDialog):
    def __init__(self, parent, t):
        super().__init__(parent, t, tr("文件夹指南"), width=360)
        self.setWindowModality(Qt.NonModal)
        self.topics = GUIDES[current_lang()]
        self.keys = list(self.topics)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.viewport().setAutoFillBackground(False)
        self.body.addWidget(self.scroll, 1)
        footer = QHBoxLayout()
        self.previous = QPushButton(tr("上一项"))
        self.previous.clicked.connect(lambda: self.show_topic(self.keys[self.index - 1]))
        self.next = QPushButton(tr("下一项"))
        self.next.clicked.connect(lambda: self.show_topic(self.keys[self.index + 1]))
        self.page_count = QLabel()
        footer.addWidget(self.previous)
        footer.addWidget(self.page_count)
        footer.addWidget(self.next)
        footer.addStretch()
        self.done_btn = QPushButton(tr("知道了"), objectName="AccentButton")
        self.done_btn.clicked.connect(self.accept)
        footer.addWidget(self.done_btn)
        self.body.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        parent.finished.connect(self.close)
        area = parent.screen().availableGeometry()
        self.resize(min(738, area.width() - 32), min(622, area.height() - 44))
        self._manual_size = False

    def _on_resize_end(self, _):
        self._manual_size = True

    def show_topic(self, key):
        self.t = self.parentWidget().t
        self.panel.set_panel_theme(self.t)
        self.index = self.keys.index(key)
        self.previous.setEnabled(self.index > 0)
        self.next.setEnabled(self.index + 1 < len(self.keys))
        self.page_count.setText(f"  {self.index + 1} / {len(self.keys)}  ")
        topic = self.topics[key]
        self.setWindowTitle(topic.title)
        self.title_label.setText(tr("文件夹指南") + "   /   " + topic.name)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 10, 6)
        layout.setSpacing(13)
        heading = QHBoxLayout()
        title = QLabel(topic.title, wordWrap=True)
        title.setStyleSheet(f"font-size:{self.t.get('font_size', 10) + 4}pt;font-weight:bold;")
        heading.addWidget(title, 1)
        hint = QLabel(tr("点击图片可放大"), wordWrap=True, alignment=Qt.AlignRight | Qt.AlignVCenter)
        hint.setFixedWidth(128)
        hint.setStyleSheet(f"color:{theme.mix(self.t['text'], self.t['bg'], 0.28)};"
                           f"font-size:{min(11, self.t.get('font_size', 10))}pt;")
        heading.addWidget(hint)
        layout.addLayout(heading)

        def picture(name, description):
            pixmap = QPixmap(str(screenshot_path(name, self.t)))
            if not pixmap.isNull():
                layout.addWidget(Screenshot(pixmap, description))
            else:
                hint.hide()
                core.log.warning("缺少文件夹指南截图 %s", name)

        picture(key, topic.name)
        for n, text in enumerate(topic.steps, 1):
            line = QHBoxLayout()
            line.setSpacing(10)
            badge = QLabel(str(n), alignment=Qt.AlignCenter, objectName="GuideNumber")
            badge.setFixedSize(24, 24)
            line.addWidget(badge, 0, Qt.AlignTop)
            line.addWidget(QLabel(text, wordWrap=True), 1)
            layout.addLayout(line)
        if key in ("rules", "quick"):
            picture(key + "_bind", topic.steps[-1])
        note = QLabel(topic.note, wordWrap=True, objectName="GuideNote")
        layout.addWidget(note)
        layout.addStretch()
        self.scroll.setWidget(page)
        self.scroll.verticalScrollBar().setValue(0)
        if not self._manual_size:
            # 短教程紧贴内容，长教程在可用屏幕区域内滚动，保留手动缩放。
            self.ensurePolished()
            self.layout().activate()
            self.panel.layout().activate()
            area = self.parentWidget().screen().availableGeometry()
            height = layout.heightForWidth(self.scroll.width()) + self.height() - self.scroll.height()
            self.resize(self.width(), min(height + 6, area.height() - 44))
            if self.geometry().bottom() > area.bottom():
                self.move(self.x(), area.bottom() - self.height() - 8)
