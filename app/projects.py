"""从现有目录导入工作记录。后台任务只读文件系统，确认后由主线程一次写入。"""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from datetime import datetime
from threading import Event

from qt_compat.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from qt_compat.QtWidgets import (QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QTreeWidget, QTreeWidgetItem)

import core
from i18n import tr
from widgets import FramelessDialog


@dataclass
class Folder:
    path: str
    created: str = ""
    state: str = "ready"
    reason: str = ""
    identity: tuple = ()

    @property
    def name(self):
        return os.path.basename(self.path)


def inspect_folder(path, known, previous=None):
    """检查单个直属目录，不跟随目录链接。预览后被替换的路径需要重新核对。"""
    try:
        info = os.lstat(path)
        attrs = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return Folder(path, state="skip", reason=tr("目录链接"))
        if not stat.S_ISDIR(info.st_mode):
            return Folder(path, state="error", reason=tr("不是文件夹"))
        created = getattr(info, "st_birthtime", info.st_ctime)
        identity = (info.st_dev, info.st_ino, created)
        if previous and previous.identity != identity:
            return Folder(path, state="error", reason=tr("目录已变更，请重新扫描"))
        row = Folder(path, core.dt_str(datetime.fromtimestamp(created)), identity=identity)
        key = core.path_key(os.path.realpath(path))
        if key in known:
            row.state, row.reason = "skip", tr("已绑定")
        else:
            # 只检查是否能打开目录，不读取项目中的文件。
            with os.scandir(path):
                pass
            known.add(key)
        return row
    except (OSError, ValueError, OverflowError) as exc:
        return Folder(path, state="error", reason=getattr(exc, "strerror", None) or str(exc))


def scan_folders(parent, bound, cancel, selected=None):
    known = set()
    for path in bound:
        if cancel.is_set():
            return []
        known.add(core.path_key(os.path.realpath(path)))
    rows = []
    if selected is not None:
        for old in selected:
            if cancel.is_set():
                return []
            rows.append(inspect_folder(old.path, known, old))
        return rows
    with os.scandir(parent) as entries:
        for entry in entries:
            if cancel.is_set():
                return []
            try:
                if entry.is_dir(follow_symlinks=False) or entry.is_symlink():
                    rows.append(inspect_folder(entry.path, known))
            except OSError as exc:
                rows.append(Folder(entry.path, state="error", reason=exc.strerror or str(exc)))
    return sorted(rows, key=lambda row: row.name.casefold())


class _Result(QObject):
    finished = Signal(object, str)


class _Scan(QRunnable):
    def __init__(self, parent, bound, cancel, selected):
        super().__init__()
        self.args = parent, bound, cancel, selected
        self.result = _Result()

    def run(self):
        try:
            rows = scan_folders(*self.args)
        except Exception as exc:
            self.result.finished.emit([], str(exc))
        else:
            self.result.finished.emit(rows, "")


class ProjectImportDialog(FramelessDialog):
    imported = Signal()

    def __init__(self, parent, t, store, source):
        super().__init__(parent, t, tr("批量导入项目"), width=580)
        self.resize(720, 490)
        self.store = store
        self.rows = []
        self.cancel = Event()
        self.finished.connect(lambda _: self.cancel.set())
        self.body.addWidget(QLabel(tr(
            "每个直属子文件夹生成一条工作记录，按文件夹创建时间归档。只绑定原路径，不移动或复制文件。"),
            wordWrap=True))
        line = QHBoxLayout()
        self.source = QLineEdit(readOnly=True)
        line.addWidget(self.source, 1)
        self.browse = QPushButton(tr("重新选择…"))
        self.browse.clicked.connect(self._choose)
        line.addWidget(self.browse)
        self.body.addLayout(line)

        line = QHBoxLayout()
        self.all_btn = QPushButton(tr("全选"))
        self.none_btn = QPushButton(tr("全不选"))
        self.all_btn.clicked.connect(lambda: self._select(Qt.Checked))
        self.none_btn.clicked.connect(lambda: self._select(Qt.Unchecked))
        line.addWidget(self.all_btn)
        line.addWidget(self.none_btn)
        self.summary = QLabel(wordWrap=True)
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        line.addWidget(self.summary, 1)
        self.body.addLayout(line)

        self.tree = QTreeWidget(objectName="ImportFolders")
        self.tree.setHeaderLabels([tr("项目名称"), tr("创建时间"), tr("状态")])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setColumnWidth(1, max(175, self.tree.fontMetrics().horizontalAdvance("2026-12-31 23:59") + 24))
        skipped = tr("跳过 · ") + tr("已绑定")
        self.tree.setColumnWidth(2, max(155, self.tree.fontMetrics().horizontalAdvance(skipped) + 30))
        self.tree.itemChanged.connect(self._update_count)
        self.body.addWidget(self.tree, 1)
        line = QHBoxLayout()
        line.addStretch()
        self.close_btn = QPushButton(tr("取消"))
        self.close_btn.clicked.connect(self.reject)
        line.addWidget(self.close_btn)
        self.confirm = QPushButton(tr("导入选中项目"), objectName="AccentButton")
        self.confirm.clicked.connect(self._confirm)
        line.addWidget(self.confirm)
        self.body.addLayout(line)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self._preview(source)

    def _choose(self):
        source = QFileDialog.getExistingDirectory(self, tr("选择项目所在的父目录"), self.source.text())
        if source:
            self._preview(source)

    def _preview(self, source):
        self.rows = []
        self.tree.clear()
        path = os.path.abspath(source)
        self.source.setText(path)
        self.source.setToolTip(path)
        self._start(None)

    def _start(self, selected):
        self.checking = selected is not None
        self.summary.setText(tr("正在核对所选目录…") if self.checking else tr("正在扫描直属子文件夹…"))
        self.close_btn.setText(tr("取消"))
        self.confirm.show()
        for w in (self.tree, self.confirm, self.browse, self.all_btn, self.none_btn):
            w.setEnabled(False)
        bound = [it["folder"] for it in self.store.items if it.get("folder")]
        task = _Scan(self.source.text(), bound, self.cancel, selected)
        task.result.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _finished(self, rows, error):
        if self.cancel.is_set():
            return
        self.browse.setEnabled(True)
        self.tree.setEnabled(True)
        if error:
            self.summary.setText(tr("扫描失败：{error}").format(error=error))
            return
        if self.checking:
            self._commit(rows)
        else:
            self.rows = rows
            self._render()
            self._update_count()

    def _render(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        for row in self.rows:
            status = row.reason or tr("可导入")
            if row.state == "skip":
                status = tr("跳过 · ") + status
            elif row.state == "error":
                status = tr("失败 · ") + status
            item = QTreeWidgetItem([row.name, row.created or "—", status])
            item.setToolTip(0, row.path)
            item.setToolTip(2, status)
            if row.state == "ready":
                item.setCheckState(0, Qt.Checked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            self.tree.addTopLevelItem(item)
        self.tree.blockSignals(False)

    def _select(self, state):
        self.tree.blockSignals(True)
        for i, row in enumerate(self.rows):
            if row.state == "ready":
                self.tree.topLevelItem(i).setCheckState(0, state)
        self.tree.blockSignals(False)
        self._update_count()

    def _selected(self):
        return [row for i, row in enumerate(self.rows)
                if row.state == "ready" and self.tree.topLevelItem(i).checkState(0) == Qt.Checked]

    def _update_count(self):
        count = len(self._selected())
        available = sum(row.state == "ready" for row in self.rows)
        self.confirm.setEnabled(bool(count))
        self.none_btn.setEnabled(bool(count))
        self.all_btn.setEnabled(count < available)
        self.summary.setText(tr("共 {total} 个目录，已选 {n} 个，跳过 {skip} 个，失败 {err} 个").format(
            total=len(self.rows), n=count, skip=sum(r.state == "skip" for r in self.rows),
            err=sum(r.state == "error" for r in self.rows)) if self.rows else tr("没有找到直属子文件夹"))

    def _confirm(self):
        selected = self._selected()
        if selected:
            self._start(selected)

    def _commit(self, checked):
        # 以此刻的数据为准，避免覆盖预览期间新增的事项。
        known = {core.path_key(it["folder"]) for it in self.store.items if it.get("folder")}
        additions = []
        for row in checked:
            if row.state != "ready":
                continue
            key = core.path_key(row.path)
            if key in known:
                row.state, row.reason = "skip", tr("已绑定")
                continue
            known.add(key)
            item = core.new_item("record", row.name, priority="low", folder=row.path,
                                 folder_source="imported")
            item["created"] = row.created
            additions.append(item)
            row.state, row.reason = "added", tr("已导入")
        if additions and not self.store.replace_items(self.store.items + additions):
            self._update_count()
            self.summary.setText(tr("保存失败，原数据未改动。请检查磁盘空间和写入权限后重试。"))
            return
        results = {row.path: row for row in checked}
        for i, row in enumerate(self.rows):
            if row.path in results:
                self.rows[i] = results[row.path]
            elif row.state == "ready":
                row.state, row.reason = "skip", tr("未勾选")
        self._render()
        self.summary.setText(tr("新增 {n} 条，跳过 {skip} 个，失败 {err} 个").format(
            n=len(additions), skip=sum(r.state == "skip" for r in self.rows),
            err=sum(r.state == "error" for r in self.rows)))
        self.confirm.hide()
        self.close_btn.setText(tr("关闭"))
        if additions:
            core.log.info("批量导入项目：新增 %d 条", len(additions))
            self.imported.emit()
