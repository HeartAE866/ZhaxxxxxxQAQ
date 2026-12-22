"""程序直达多选预览与旧快捷方式补存。"""
import os

from qt_compat.QtCore import Qt, QSize
from qt_compat.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                                 QPushButton, QTreeWidget, QTreeWidgetItem)
import core
from i18n import tr
from program_icons import ProgramIcon
from widgets import FramelessDialog, Toast


class ProgramBatchDialog(FramelessDialog):
    def __init__(self, parent, t, store, paths, existing=None):
        backup = existing is not None
        super().__init__(parent, t, tr("补存旧快捷方式") if backup else tr("批量添加程序"),
                         width=590)
        self.resize(750, 440)
        self.store = store
        self.rows = []
        self.body.addWidget(QLabel(
            tr("为选中项保存副本。原文件已丢失的项目请在编辑窗口重新绑定。") if backup else
            tr("可直接修改名称。快捷方式会保存副本，EXE 只绑定路径。"), wordWrap=True))
        line = QHBoxLayout()
        for label, state in (("全选", Qt.Checked), ("全不选", Qt.Unchecked)):
            button = QPushButton(tr(label))
            button.clicked.connect(lambda _, value=state: self._select(value))
            line.addWidget(button)
        line.addStretch()
        self.summary = QLabel()
        line.addWidget(self.summary)
        self.body.addLayout(line)

        self.tree = tree = QTreeWidget(objectName="ImportFolders")
        tree.setRootIsDecorated(False)
        tree.setHeaderLabels(["", "", tr("名称"), tr("原路径"), tr("状态")])
        tree.header().setStretchLastSection(False)
        tree.header().setMinimumSectionSize(26)
        tree.setColumnWidth(0, 38)
        tree.setColumnWidth(1, 30)
        tree.setColumnWidth(2, 190)
        tree.header().setSectionResizeMode(3, QHeaderView.Stretch)
        tree.header().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.body.addWidget(tree, 1)
        known = {core.path_key(i["program_path"]) for i in store.items
                 if i.get("type") == "program" and i.get("program_path")}
        entries = ([(i["program_path"], i) for i in existing] if backup
                   else [(os.path.normpath(p), None) for p in paths])
        for path, old in entries:
            title = old["title"] if old else os.path.splitext(os.path.basename(path))[0]
            key = core.path_key(path)
            if not core.program_path(path):
                status = tr("文件不可用")
            elif not old and key in known:
                status = tr("重复，已跳过")
            else:
                status = ""
            known.add(key)
            mode = tr("保存副本") if path.lower().endswith(".lnk") else tr("直接绑定")
            row = QTreeWidgetItem(tree, ["", "", "", path, status or mode])
            row.setToolTip(3, path)
            row.setSizeHint(0, QSize(36, max(38, tree.fontMetrics().height() + 18)))
            icon = ProgramIcon(22, t["text"])
            icon.set_source(path, (old or {}).get("program_icon"))
            tree.setItemWidget(row, 1, icon)
            if status:
                row.setText(2, title)
                row.setDisabled(True)
                continue
            name = QLineEdit(title)
            tree.setItemWidget(row, 2, name)
            row.setCheckState(0, Qt.Checked)
            self.rows.append((row, name, path, old))
        tree.itemChanged.connect(self._count)
        line = QHBoxLayout()
        self.error = QLabel(wordWrap=True)
        self.error.setStyleSheet(f"color:{t['high']};")
        line.addWidget(self.error, 1)
        cancel = QPushButton(tr("取消"))
        cancel.clicked.connect(self.reject)
        line.addWidget(cancel)
        self.confirm = QPushButton(tr("保存副本") if backup else tr("添加选中项"),
                                   objectName="AccentButton")
        self.confirm.clicked.connect(self._save)
        line.addWidget(self.confirm)
        self.body.addLayout(line)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self._count()

    def _select(self, state):
        self.tree.blockSignals(True)
        for row, *_ in self.rows:
            row.setCheckState(0, state)
        self.tree.blockSignals(False)
        self._count()

    def _count(self):
        count = sum(row.checkState(0) == Qt.Checked for row, *_ in self.rows)
        self.confirm.setEnabled(count > 0)
        self.summary.setText(tr("已选 {n} / {total}").format(
            n=count, total=self.tree.topLevelItemCount()))

    def _save(self):
        changes = []
        for row, name, path, old in self.rows:
            if row.checkState(0) != Qt.Checked:
                continue
            title = name.text().strip()
            if not title:
                self.error.setText(tr("名称不能为空"))
                self.tree.scrollToItem(row)
                name.setFocus()
                return
            if old:
                fields = {"title": title}
            else:
                fields = core.new_item("program", title, program_path=path,
                                       **self.parentWidget().program_fields())
            changes.append((old, fields))
        if not self.store.save_programs(changes):
            self.error.setText(tr("保存失败，请检查文件和写入权限后重试。"))
            return
        Toast.show_text(tr("已保存 {n} 项程序直达").format(n=len(changes)))
        self.accept()
