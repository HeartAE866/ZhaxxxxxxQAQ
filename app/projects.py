"""批量导入和重新归类。后台任务只读文件系统，确认后由主线程一次写入。"""
from __future__ import annotations

import os
import stat
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from threading import Event

from qt_compat import block_signals, run_qt
from qt_compat.QtCore import QDateTime, QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from qt_compat.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QTreeWidget, QTreeWidgetItem)

import core
from i18n import tr
from widgets import CalendarEdit, ComboBox, FramelessDialog


@dataclass
class Folder:
    path: str
    created: str = ""
    state: str = "ready"
    reason: str = ""
    identity: tuple = ()
    work: dict | None = None
    filing: dict | None = None
    custom_time: str = ""

    @property
    def name(self):
        return self.work["title"] if self.work else os.path.basename(self.path)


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

    def __init__(self, parent, t, store, source=None, target=None, *, items=None, rule_index=0):
        self.reclass = items is not None
        title = tr("批量重新归类") if self.reclass else tr("批量导入项目")
        super().__init__(parent, t, title, width=620)
        area = self.screen().availableGeometry()
        self.resize(min(1060, area.width() - 40), min(555, area.height() - 40))
        self.store = store
        self.rows = []
        self.cancel = Event()
        self.finished.connect(lambda _: self.cancel.set())
        self.target = target
        self.config = target.config if target else parent.app.config
        self.rules = target.rules if target else deepcopy(
            core.folder_rules_list(self.config.get("folder_rules")))
        if self.reclass:
            self.rows = [Folder(it.get("folder") or "", core.archive_time(it), work=it)
                         for it in items if it["type"] in ("record", "todo")]
            note = tr("仅更改主页分栏和归档时间。原目录、创建时间和提醒保持不变。")
            if len(items) > len(self.rows):
                note += "  " + tr("已跳过 {n} 条非工作事项。").format(n=len(items) - len(self.rows))
            if self.rows:
                first = self.rows[0].work
                selected = (first.get("filing") or {}).get("rule") or first.get("folder_rule")
                rule_index = core.folder_rule_index({"rules": self.rules}, selected)
        else:
            note = tr("只导入直属子文件夹，保留原路径和创建时间。")
            line = QHBoxLayout()
            self.source = QLineEdit(readOnly=True)
            line.addWidget(self.source, 1)
            self.browse = QPushButton(tr("重新选择…"))
            self.browse.clicked.connect(self._choose)
            line.addWidget(self.browse)
            self.body.addLayout(line)
        self.body.addWidget(QLabel(note, wordWrap=True))
        line = QHBoxLayout()
        line.addWidget(QLabel(tr("分栏规则")))
        self.rule = ComboBox()
        for i, rule in enumerate(self.rules):
            self.rule.addItem(tr(rule.get("name") or f"规则{i + 1}"))
        self.rule.setCurrentIndex(target.index if target else max(0, min(rule_index, len(self.rules) - 1)))
        line.addWidget(self.rule, 1)
        self.mode = ComboBox()
        self.mode.addItem(tr("整批统一时间"), "uniform")
        self.mode.addItem(tr("保留原归档时间") if self.reclass else tr("按文件夹创建时间"), "source")
        self.mode.addItem(tr("逐项调整"), "custom")
        self.mode.setCurrentIndex(1 if self.reclass else 0)
        line.addWidget(self.mode)
        initial = target.when if target else core.now()
        if self.rows:
            initial = core.parse_dt(self.rows[0].created) or initial
        self.archive_date = CalendarEdit(QDateTime(initial))
        self.archive_date.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.archive_date.setCalendarPopup(True)
        line.addWidget(self.archive_date)
        self.apply_time = QPushButton(tr("应用到勾选项"))
        self.apply_time.clicked.connect(self._apply_time)
        line.addWidget(self.apply_time)
        self.body.addLayout(line)
        self.destination = QLabel(wordWrap=True)
        self.destination.setTextFormat(Qt.PlainText)
        self.body.addWidget(self.destination)

        line = QHBoxLayout()
        self.all_btn = QPushButton(tr("全选"))
        self.none_btn = QPushButton(tr("全不选"))
        self.all_btn.clicked.connect(lambda: self._select(Qt.Checked))
        self.none_btn.clicked.connect(lambda: self._select(Qt.Unchecked))
        line.addWidget(self.all_btn)
        line.addWidget(self.none_btn)
        hint = QLabel(tr("双击一行可单独调整归档时间"), objectName="FolderHint", wordWrap=True)
        line.addWidget(hint)
        self.summary = QLabel(wordWrap=True)
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        line.addWidget(self.summary, 1)
        self.body.addLayout(line)

        self.tree = QTreeWidget(objectName="ImportFolders")
        columns = [tr("项目名称"), tr("原归档时间") if self.reclass else tr("创建时间"),
                   tr("原分栏") if self.reclass else tr("状态"), tr("目标分栏"),
                   tr("归档时间"), tr("绑定路径")]
        self.tree.setHeaderLabels(columns)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        # 同一列在两种模式下共用索引，界面上把新旧时间和新旧分栏并排显示。
        self.tree.header().moveSection(4, 2)
        if not self.reclass:
            self.tree.header().moveSection(3, 4)
        clock_width = self.tree.fontMetrics().horizontalAdvance("2026-12-31 23:59") + 28
        for i, width in enumerate((160, clock_width, 160, 190, clock_width, 185)):
            self.tree.setColumnWidth(i, width)
        self.tree.header().setStretchLastSection(True)
        self.tree.setHorizontalScrollMode(QTreeWidget.ScrollPerPixel)
        self.tree.itemDoubleClicked.connect(self._edit_time)
        self.rule.currentIndexChanged.connect(self._preview_groups)
        self.archive_date.dateTimeChanged.connect(self._calendar_changed)
        self.mode.currentIndexChanged.connect(self._preview_groups)
        self.tree.itemChanged.connect(self._update_count)
        self.body.addWidget(self.tree, 1)
        line = QHBoxLayout()
        line.addStretch()
        self.close_btn = QPushButton(tr("取消"))
        self.close_btn.clicked.connect(self.reject)
        line.addWidget(self.close_btn)
        self.confirm = QPushButton(tr("确认重新归类") if self.reclass else tr("导入选中项目"),
                                   objectName="AccentButton")
        self.confirm.clicked.connect(self._confirm)
        line.addWidget(self.confirm)
        self.body.addLayout(line)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        if self.reclass:
            self._render()
        else:
            self._preview(source)

    def _choose(self):
        source = QFileDialog.getExistingDirectory(self, tr("选择项目所在的父目录"), self.source.text())
        if source:
            self._preview(source)

    def _preview(self, source):
        self.rows = []
        self.tree.clear()
        self.destination.clear()
        self.apply_time.setVisible(self.mode.currentData() == "custom")
        path = os.path.abspath(source)
        self.source.setText(path)
        self.source.setToolTip(path)
        self._start(None)

    def _start(self, selected):
        self.checking = selected is not None
        self.summary.setText(tr("正在核对所选目录…") if self.checking else tr("正在扫描直属子文件夹…"))
        self.close_btn.setText(tr("取消"))
        self.confirm.show()
        self._controls(False)
        for w in (self.tree, self.confirm, self.browse, self.all_btn, self.none_btn):
            w.setEnabled(False)
        bound = [it["folder"] for it in self.store.items if it.get("folder")]
        task = _Scan(self.source.text(), bound, self.cancel, selected)
        # Qt 5 下由主线程持有信号对象，直至扫描结果已交付。
        self._scan_result = task.result
        self._scan_result.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _finished(self, rows, error):
        self._scan_result = None
        if self.cancel.is_set():
            return
        self.browse.setEnabled(True)
        self.tree.setEnabled(True)
        self._controls(True)
        if error:
            self._update_count()
            self.summary.setText(tr("扫描失败：{error}").format(error=error))
            return
        if self.checking:
            self._commit(rows)
        else:
            self.rows = rows
            self._render()

    def _controls(self, enabled):
        for widget in (self.rule, self.mode, self.archive_date, self.apply_time):
            widget.setEnabled(enabled)

    def _display(self, groups):
        return "  ›  ".join(core.group_display_path(self.config, groups)) or tr("直接显示项目")

    def _calendar_changed(self):
        if self.mode.currentData() == "uniform":
            self._preview_groups()

    def _apply_time(self):
        self._set_time(self._selected(), self.archive_date.dateTime())

    def _set_time(self, rows, value):
        for row in rows:
            row.custom_time = core.dt_str(value.toPython())
        with block_signals(self.mode):
            self.mode.setCurrentIndex(self.mode.findData("custom"))
        self._preview_groups()

    def _edit_time(self, item, column):
        row = self.rows[self.tree.indexOfTopLevelItem(item)]
        if row.state != "ready" or not self.mode.isEnabled():
            return
        d = FramelessDialog(self, self.t, tr("归档时间"), width=360)
        title = QLabel(row.name, wordWrap=True)
        title.setTextFormat(Qt.PlainText)
        d.body.addWidget(title)
        edit = CalendarEdit(QDateTime(core.parse_dt(item.text(4))))
        edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        edit.setCalendarPopup(True)
        d.body.addWidget(edit)
        ok = QPushButton(tr("确定"), objectName="AccentButton")
        ok.clicked.connect(d.accept)
        d.body.addWidget(ok)
        if run_qt(d) == QDialog.Accepted:
            self._set_time([row], edit.dateTime())
        d.deleteLater()

    def _preview_groups(self):
        mode = self.mode.currentData()
        self.archive_date.setVisible(mode != "source")
        self.apply_time.setVisible(mode == "custom")
        rule = self.rules[self.rule.currentIndex()]
        uniform = core.dt_str(self.archive_date.dateTime().toPython())
        with block_signals(self.tree):
            for index, row in enumerate(self.rows):
                if row.state != "ready":
                    continue
                item = self.tree.topLevelItem(index)
                if mode == "custom":
                    # 切换时继承表中各行正在显示的时间，仅覆盖用户单独选定的行。
                    stamp = row.custom_time or item.text(4) or uniform
                    row.custom_time = stamp
                else:
                    row.custom_time = ""
                    stamp = uniform if mode == "uniform" else row.created
                when = core.parse_dt(stamp) or core.parse_dt(uniform)
                row.filing = core.make_filing(rule, when.date(), row.name)
                row.filing.update(time=when.strftime("%H:%M"), rule=rule.get("name") or "")
                text = self._display(row.filing["groups"])
                item.setText(3, text)
                item.setToolTip(3, text)
                item.setText(4, core.dt_str(when))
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
            if row.work:
                status = self._display(core.group_path(row.work))
            group, stamp = "", ""
            if row.filing:
                group = self._display(row.filing["groups"])
                stamp = core.archive_time({"filing": row.filing})
            item = QTreeWidgetItem([row.name, row.created or "—", status, group, stamp, row.path or "—"])
            item.setToolTip(0, row.path)
            item.setToolTip(2, status)
            item.setToolTip(3, group)
            item.setToolTip(5, row.path)
            if row.state == "ready":
                item.setCheckState(0, Qt.Checked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            self.tree.addTopLevelItem(item)
        self.tree.blockSignals(False)
        self._preview_groups()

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
        selected = self._selected()
        count = len(selected)
        groups = {tuple(row.filing["groups"]) for row in selected}
        label = tr("将归入 {n} 个分栏").format(n=len(groups))
        if self.target:
            label += "    " + tr("所选分栏  {path}").format(path=self.target.display(self.target.parts))
            if any(not self.target.contains(list(path)) for path in groups):
                label += "    " + tr("当前选择将归入其他分栏。")
        self.destination.setText(label)
        available = sum(row.state == "ready" for row in self.rows)
        self.confirm.setEnabled(bool(count))
        self.apply_time.setEnabled(bool(count))
        self.none_btn.setEnabled(bool(count))
        self.all_btn.setEnabled(count < available)
        if self.reclass:
            self.summary.setText(tr("已选 {n} / {total}").format(n=count, total=available))
            return
        self.summary.setText(tr("共 {total} 个目录，已选 {n} 个，跳过 {skip} 个，失败 {err} 个").format(
            total=len(self.rows), n=count, skip=sum(r.state == "skip" for r in self.rows),
            err=sum(r.state == "error" for r in self.rows)) if self.rows else tr("没有找到直属子文件夹"))

    def _confirm(self):
        selected = self._selected()
        if not selected:
            return
        if self.reclass:
            rules = self.config.get("folder_rules")
            changes = [(row.work, dict(row.filing, directory=core.directory_plan(row.work, rules)))
                       for row in selected]
            if not self.store.reclassify(changes):
                self.summary.setText(tr("保存失败，原数据未改动。请检查磁盘空间和写入权限后重试。"))
                return
            self.changed_count = len(changes)
            self.accept()
        else:
            self._start(selected)

    def _commit(self, checked):
        # 以此刻的数据为准，避免覆盖预览期间新增的事项。
        known = {core.path_key(it["folder"]) for it in self.store.items if it.get("folder")}
        plans = {row.path: row.filing for row in self.rows}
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
            row.filing = plans[row.path]
            item["filing"] = row.filing
            item["folder_rule"] = row.filing["rule"]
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
        self.destination.setText(tr("已归入 {n} 个分栏").format(
            n=len({tuple(i["filing"]["groups"]) for i in additions})))
        self.summary.setText(tr("新增 {n} 条，跳过 {skip} 个，失败 {err} 个").format(
            n=len(additions), skip=sum(r.state == "skip" for r in self.rows),
            err=sum(r.state == "error" for r in self.rows)))
        self.confirm.hide()
        self._controls(False)
        self.close_btn.setText(tr("关闭"))
        if additions:
            core.log.info("批量导入项目：新增 %d 条", len(additions))
            self.imported.emit()
