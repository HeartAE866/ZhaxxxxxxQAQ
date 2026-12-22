# -*- coding: utf-8 -*-
"""事项编辑对话框、详情面板、提醒弹窗。"""
from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime, timedelta

from qt_compat import run_qt
from qt_compat.QtCore import QDateTime, Qt, QTimer, Signal
from qt_compat.QtGui import QColor
from qt_compat.QtWidgets import (QCheckBox, QDialog,
                               QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPushButton, QWidget)
import core
from i18n import tr, current_lang
from icons import icon, IconButton
from program_icons import ProgramIcon, encode_icon
from widgets import FramelessDialog, ColorDialog, ConfirmDialog, ComboBox, CalendarEdit, Toast

ADVANCE_OPTIONS = [("截止时提醒", 0), ("提前5分钟", 5), ("提前15分钟", 15),
                   ("提前30分钟", 30), ("提前1小时", 60), ("提前1天", 1440)]


def advance_combo(value, *, todo=False):
    """待办的空值跟随全局设置，0 表示明确选择截止时提醒。保留导入的自定义提前量。"""
    box = ComboBox()
    if todo:
        box.addItem(tr("跟随全局设置"), None)
    for label, minutes in ADVANCE_OPTIONS:
        box.addItem(tr(label), minutes)
    if todo or value == -1:
        box.addItem(tr("不提醒"), -1)
    if value is not None:
        index = box.findData(value)
        if index < 0:
            index = box.count()
            box.addItem(tr("提前{n}分钟").format(n=value), value)
        box.setCurrentIndex(index)
    return box


def _form_row(label: str, widget: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    lbl = QLabel(tr(label))
    lbl.setFixedWidth(64)
    row.addWidget(lbl)
    row.addWidget(widget, 1)
    return row


def _find_config(widget):
    """从任意父级控件向上查找 Config 对象（窗口或对话框）。"""
    w = widget
    while w is not None:
        c = getattr(w, "config", None)
        if c is None and hasattr(w, "app"):
            c = getattr(getattr(w, "app", None), "config", None)
        if c is not None:
            return c
        w = w.parentWidget()
    return None


def launch_program(parent, t, item, edit):
    store = parent.store if isinstance(parent, DetailDialog) else parent.app.store
    if core.open_program(store.program_target(item)):
        return
    path = item.get("program_path") or "—"
    ok, _ = ConfirmDialog.ask(
        parent, t, tr("无法打开程序"),
        tr("请检查程序或快捷方式是否可用，或重新选择文件。\n{path}").format(path=path),
        ok_text=tr("重新绑定"))
    if ok:
        edit()


def choose_folder(parent, item):
    folder = QFileDialog.getExistingDirectory(parent, tr("选择要绑定的文件夹"))
    if not folder:
        return False
    item.update(folder=os.path.normpath(folder), folder_source="manual", folder_rule=None)
    return True


class ItemEditDialog(FramelessDialog):
    """添加 / 编辑 工作记录、待办事项、循环任务。非模态，不阻塞其他窗口。"""
    saved = Signal(object)          # 保存成功时发出 result_item
    programs_saved = Signal()      # 程序直达已连同副本一次写入

    def __init__(self, parent, t: dict, item_type: str, item: dict | None = None,
                 record_now: bool = True, config=None, target=None):
        if item_type == "todo":
            title = tr("开始新工作") if item is None else tr("编辑待办事项")
        else:
            base = core.type_name(item_type)
            title = (tr("编辑{name}") if item else tr("添加{name}")) \
                .replace("{name}", base)
        super().__init__(parent, t, title, width=490 if item_type == "program" else 400)
        self.setWindowModality(Qt.NonModal)
        self.item_type = item_type
        self.item = item
        self.config = config or _find_config(parent)
        self.target = target
        if target:
            selected = QLabel(tr("所选分栏  {path}").format(path=target.display(target.parts)),
                              wordWrap=True, objectName="FolderHint")
            selected.setTextFormat(Qt.PlainText)
            self.body.addWidget(selected)

        self.title_edit = QLineEdit(item["title"] if item else "")
        self.title_edit.setPlaceholderText(tr("请输入事项名称…"))
        self.body.addLayout(_form_row("名称", self.title_edit))

        # ---- 工作记录：时间（支持登记以往工作）
        if item_type == "record":
            self.time_custom = QCheckBox(tr("自定义时间（登记以往工作）"))
            created_dt = target.when if target else core.parse_dt(item["created"]) if item else core.now()
            self.record_time = CalendarEdit(QDateTime(created_dt))
            self.record_time.setDisplayFormat("yyyy-MM-dd HH:mm")
            self.record_time.setCalendarPopup(True)
            self.record_time.setEnabled(False)
            self.time_custom.toggled.connect(self.record_time.setEnabled)
            if (target or not record_now) and item is None:
                self.time_custom.setChecked(True)
            self.body.addWidget(self.time_custom)
            self.body.addLayout(_form_row("时间", self.record_time))
        elif target and item_type == "todo":
            self.archive_date = CalendarEdit(QDateTime(target.when))
            self.archive_date.setDisplayFormat("yyyy-MM-dd")
            self.archive_date.setCalendarPopup(True)
            self.body.addLayout(_form_row("归档日期", self.archive_date))

        # ---- 直达项目
        if item_type == "link":
            self.url_edit = QLineEdit((item or {}).get("url") or "")
            self.url_edit.setPlaceholderText("https://…")
            self.body.addLayout(_form_row("网址", self.url_edit))
        elif item_type == "program":
            self.store = parent.store if isinstance(parent, DetailDialog) else parent.app.store
            self.refresh_copy = False
            self.title_edit.setPlaceholderText(tr("选择文件后自动填入名称，可修改"))
            self.program_edit = QLineEdit((item or {}).get("program_path") or "")
            self.program_edit.setPlaceholderText(tr("选择或粘贴 .exe / .lnk 文件路径"))
            self.program_edit.setClearButtonEnabled(True)
            path_row = _form_row("程序", self.program_edit)
            browse = QPushButton(tr("浏览…") if item else tr("浏览（可多选）…"))
            browse.clicked.connect(self._browse_program)
            path_row.addWidget(browse)
            self.body.addLayout(path_row)
            self.program_error = QLabel(tr("请选择有效的 .exe 程序或 .lnk 快捷方式。"), wordWrap=True)
            self.program_error.setStyleSheet(f"color:{t['high']};")
            self.program_error.hide()
            self.program_edit.textChanged.connect(self.program_error.hide)
            self.body.addWidget(self.program_error)
            note = QHBoxLayout()
            note.addWidget(QLabel(tr("快捷方式将独立保存，移动或删除原文件后仍可使用。"),
                                  wordWrap=True), 1)
            if item:
                if os.path.isfile(self.store.shortcut_copy(item)):
                    self.refresh_btn = QCheckBox(tr("从原文件更新副本"))
                    self.refresh_btn.toggled.connect(self._refresh_source)
                    note.addWidget(self.refresh_btn)
            elif self._uncopied():
                backup = QPushButton(tr("补存旧快捷方式"))
                backup.clicked.connect(lambda: self._batch_programs([], self._uncopied()))
                note.addWidget(backup)
            self.body.addLayout(note)
            self.program_icon = (item or {}).get("program_icon")
            self.icon_preview = ProgramIcon(32, t["text"])
            icon_row = QHBoxLayout()
            icon_row.addWidget(QLabel(tr("图标"), fixedWidth=64))
            icon_row.addWidget(self.icon_preview)
            self.pick_icon = QPushButton(tr("选择图标…"))
            self.pick_icon.clicked.connect(self._choose_icon)
            icon_row.addWidget(self.pick_icon)
            self.reset_icon = QPushButton(tr("恢复默认图标"))
            self.reset_icon.clicked.connect(self._reset_icon)
            icon_row.addWidget(self.reset_icon)
            icon_row.addStretch()
            self.body.addLayout(icon_row)
            self._preview_timer = QTimer(self, singleShot=True, interval=160,
                                         timeout=self._preview_icon)
            self.program_edit.textChanged.connect(lambda _: self._preview_timer.start())
            self._preview_icon()

        if item_type in core.SHORTCUT_TYPES:
            crow = QHBoxLayout()
            lbl_color = QLabel(tr("名称前竖条颜色"))
            crow.addWidget(lbl_color)
            self.bar_color = (item or {}).get("bar_color") or t["accent"]
            self.color_btn = QPushButton(fixedWidth=64, fixedHeight=26)
            self.color_btn.clicked.connect(self._pick_bar_color)
            self._update_color_btn()
            crow.addWidget(self.color_btn)
            crow.addStretch()
            self.body.addLayout(crow)

        else:
            self.priority = ComboBox()
            self.priority.addItem(tr("自动（推荐）"), "auto")
            for k in ("high", "mid", "low"):
                self.priority.addItem(core.priority_name(k), k)
            cur = (item or {}).get("priority")
            idx = self.priority.findData(cur if cur in ("high", "mid", "low") else "auto")
            self.priority.setCurrentIndex(max(0, idx))
            self.priority.setToolTip(tr("自动：已完成→低；剩余两天以内→高；其他→中"))
            self.body.addLayout(_form_row("优先级", self.priority))

        # ---- 待办：截止时间 + 提前提醒
        if item_type == "todo":
            self.has_deadline = QCheckBox(tr("设置截止时间"))
            self.body.addWidget(self.has_deadline)
            self.deadline = CalendarEdit(QDateTime.currentDateTime().addSecs(3600))
            self.deadline.setDisplayFormat("yyyy-MM-dd HH:mm")
            self.deadline.setCalendarPopup(True)
            self.deadline.setEnabled(False)
            self.has_deadline.toggled.connect(self.deadline.setEnabled)
            if item and item.get("deadline"):
                self.has_deadline.setChecked(True)
                d = core.parse_dt(item["deadline"])
                self.deadline.setDateTime(QDateTime(d))
            self.body.addLayout(_form_row("截止时间", self.deadline))

            self.advance = advance_combo((item or {}).get("remind_advance"), todo=True)
            self.body.addLayout(_form_row("提醒", self.advance))

        # ---- 循环任务：周期 + 时间
        if item_type == "recur":
            r = (item or {}).get("recur") or {}
            self.period = ComboBox()
            for k, v in core.PERIODS.items():
                self.period.addItem(core.period_name(k), k)
            self.period.setCurrentIndex(
                list(core.PERIODS).index(r.get("period", "day")))
            self.body.addLayout(_form_row("循环周期", self.period))

            self.time_row = QWidget()
            tl = QHBoxLayout(self.time_row)
            tl.setContentsMargins(0, 0, 0, 0)
            _th, _tm = core.parse_hm(r.get("time"))
            self.recur_hour = ComboBox()
            self.recur_hour.addItems([f"{i:02d}" for i in range(24)])
            self.recur_hour.setCurrentIndex(_th)
            self.recur_min = ComboBox()
            self.recur_min.addItems([f"{i:02d}" for i in range(60)])
            self.recur_min.setCurrentIndex(_tm)
            lbl_time = QLabel(tr("提醒时间"))
            lbl_time.setFixedWidth(64)
            tl.addWidget(lbl_time)
            tl.addWidget(self.recur_hour)
            tl.addWidget(self.recur_min)
            tl.addStretch()
            self.body.addWidget(self.time_row)

            # 每周 → 星期
            self.week_row = QWidget()
            wl = QHBoxLayout(self.week_row)
            wl.setContentsMargins(0, 0, 0, 0)
            self.weekday = ComboBox()
            wd_items = (("Mon", 0), ("Tue", 1), ("Wed", 2), ("Thu", 3),
                        ("Fri", 4), ("Sat", 5), ("Sun", 6)) if current_lang() == "en" \
                else (("星期一", 0), ("星期二", 1), ("星期三", 2), ("星期四", 3),
                      ("星期五", 4), ("星期六", 5), ("星期日", 6))
            for text, i in wd_items:
                self.weekday.addItem(text, i)
            wd = r.get("weekday")
            self.weekday.setCurrentIndex(
                wd if isinstance(wd, int) and 0 <= wd <= 6
                else datetime.now().weekday())
            lbl = QLabel(tr("星期"))
            lbl.setFixedWidth(64)
            wl.addWidget(lbl)
            wl.addWidget(self.weekday, 1)
            self.body.addWidget(self.week_row)

            # 每月、每季及每年共用日期选择框
            self.day_row = QWidget()
            dl = QHBoxLayout(self.day_row)
            dl.setContentsMargins(0, 0, 0, 0)
            self.monthday = ComboBox()
            self.monthday.addItems([str(i) for i in range(1, 32)])
            md = r.get("monthday")
            self.monthday.setCurrentIndex(
                max(0, int(md) - 1) if isinstance(md, int) and 1 <= md <= 31
                else datetime.now().day - 1)
            lbl2 = QLabel(tr("日期(日)"))
            lbl2.setFixedWidth(64)
            dl.addWidget(lbl2)
            dl.addWidget(self.monthday, 1)

            # 每年 → 月+日
            self.ym_row = QWidget()
            yl = QHBoxLayout(self.ym_row)
            yl.setContentsMargins(0, 0, 0, 0)
            self.month = ComboBox()
            self.month.addItems([str(i) for i in range(1, 13)])
            mo = r.get("month")
            self.month.setCurrentIndex(
                max(0, int(mo) - 1) if isinstance(mo, int) and 1 <= mo <= 12
                else datetime.now().month - 1)
            lbl3 = QLabel(tr("月份(月)"))
            lbl3.setFixedWidth(64)
            yl.addWidget(lbl3)
            yl.addWidget(self.month, 1)
            self.body.addWidget(self.ym_row)
            self.body.addWidget(self.day_row)

            self.period.currentIndexChanged.connect(self._period_changed)
            self._period_changed()

        # ---- 标签
        self.tags_edit = QLineEdit(", ".join((item or {}).get("tags", [])))
        self.tags_edit.setPlaceholderText(tr("多个标签用逗号分隔，如：紧急, 周报"))
        self.body.addLayout(_form_row("标签", self.tags_edit))

        # ---- 文件夹绑定（可选用任意一条平行生成规则，规则在 设置→文件夹 中自定义）
        if item_type not in core.SHORTCUT_TYPES:
            self.folder_mode = ComboBox()
            existing_folder = (item or {}).get("folder")
            if existing_folder:
                short = existing_folder if len(existing_folder) <= 34 \
                    else "…" + existing_folder[-33:]
                self.folder_mode.addItem(
                    tr("保持绑定：{path}").replace("{path}", short), "keep")
            base = (self.config.get("base_folder") if self.config else None) \
                or core.DEFAULT_BASE_FOLDER
            rules = self.config.get("folder_rules", default={}) if self.config else {}
            # 非模态编辑期间，设置页可能删除或重排行，保存始终与当前预览一致。
            self.folder_rules = target.rules if target else deepcopy(core.folder_rules_list(rules))
            for i, rule in enumerate(self.folder_rules):
                name = tr(rule.get("name") or f"规则{i + 1}")
                self.folder_mode.addItem(
                    tr("按规则「{name}」创建").replace("{name}", name), f"rule:{i}")
            for name in ((self.config.get("custom_folders") if self.config else None) or []):
                self.folder_mode.addItem(icon("folder", self.t["text"]), name,
                                         core.custom_folder_path(base, name))
            self.folder_mode.addItem(tr("自定义选择文件夹…"), "manual")
            if existing_folder:
                self.folder_mode.setCurrentIndex(0)          # 保持绑定
            elif (item or {}).get("folder_source") in ("imported", "manual"):
                self.folder_mode.insertItem(0, tr("未绑定文件夹"), "keep")
                self.folder_mode.setCurrentIndex(0)
            elif item and item_type in ("record", "todo"):
                self.folder_mode.insertItem(0, tr("保留原分栏和目录规则"), "keep")
                self.folder_mode.setCurrentIndex(0)
            else:
                idx = target.index if target else core.folder_rule_index(rules, (item or {}).get("folder_rule"))
                self.folder_mode.setCurrentIndex(self.folder_mode.findData(f"rule:{idx}"))
            self.body.addLayout(_form_row("文件夹", self.folder_mode))

            self.folder_row = QWidget()
            fl = QHBoxLayout(self.folder_row)
            fl.setContentsMargins(0, 0, 0, 0)
            self.folder_edit = QLineEdit(placeholderText=tr("选择要绑定的已有文件夹"))
            btn_browse = QPushButton(tr("浏览…"), fixedWidth=64)

            def _browse():
                d = QFileDialog.getExistingDirectory(self, tr("选择要绑定的文件夹"))
                if d:
                    self.folder_edit.setText(d)
            btn_browse.clicked.connect(_browse)
            fl.addWidget(self.folder_edit, 1)
            fl.addWidget(btn_browse)
            self.folder_row.setVisible(self.folder_mode.currentData() == "manual")
            self.folder_mode.currentIndexChanged.connect(
                lambda _: self._folder_mode_changed())
            self.body.addWidget(self.folder_row)
            if item_type in ("todo", "record"):
                self.manual_rule = ComboBox()
                for i, rule in enumerate(self.folder_rules):
                    self.manual_rule.addItem(tr(rule.get("name") or f"规则{i + 1}"), i)
                if target:
                    self.manual_rule.setCurrentIndex(target.index)
                self.manual_rule_row = QWidget()
                line = _form_row("分栏规则", self.manual_rule)
                line.setContentsMargins(0, 0, 0, 0)
                self.manual_rule_row.setLayout(line)
                self.body.addWidget(self.manual_rule_row)
                self.group_preview = QLabel(wordWrap=True, objectName="FolderHint")
                self.group_preview.setTextFormat(Qt.PlainText)
                self.body.addWidget(self.group_preview)
                self.title_edit.textChanged.connect(self._preview_filing)
                self.folder_edit.textChanged.connect(self._preview_filing)
                self.manual_rule.currentIndexChanged.connect(self._preview_filing)
                if item_type == "record":
                    self.time_custom.toggled.connect(self._preview_filing)
                    self.record_time.dateTimeChanged.connect(self._preview_filing)
                elif target:
                    self.archive_date.dateTimeChanged.connect(self._preview_filing)
                self._preview_filing()

        # ---- 按钮
        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton(tr("取消"))
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton(tr("保存"), objectName="AccentButton")
        btn_ok.setDefault(True)              # 回车 = 保存
        btn_ok.clicked.connect(self._save)
        row.addWidget(btn_cancel)
        row.addWidget(btn_ok)
        self.body.addLayout(row)
        self.title_edit.setFocus()

    def _browse_program(self):
        choose = QFileDialog.getOpenFileName if self.item else QFileDialog.getOpenFileNames
        result, _ = choose(
            self, tr("选择程序或快捷方式"), "",
            tr("程序与快捷方式 (*.exe *.lnk)"), options=QFileDialog.DontResolveSymlinks)
        if result:
            if not self.item and len(result) > 1:
                self._batch_programs(result)
                return
            path = result if self.item else result[0]
            previous = os.path.splitext(os.path.basename(self.program_edit.text()))[0]
            self.program_edit.setText(os.path.normpath(path))
            if hasattr(self, "refresh_btn"):
                self.refresh_btn.setChecked(True)
            if not self.title_edit.text().strip() or self.title_edit.text() == previous:
                self.title_edit.setText(os.path.splitext(os.path.basename(path))[0])

    def _uncopied(self):
        return [it for it in self.store.items if it.get("type") == "program"
                and (it.get("program_path") or "").lower().endswith(".lnk")
                and not os.path.isfile(self.store.shortcut_copy(it))]

    def _batch_programs(self, paths, existing=None):
        from programs import ProgramBatchDialog
        dialog = ProgramBatchDialog(self, self.t, self.store, paths, existing)
        if run_qt(dialog) == QDialog.Accepted:
            self.programs_saved.emit()
            self.accept()
        dialog.deleteLater()

    def _refresh_source(self, checked):
        self.refresh_copy = checked
        self._preview_icon()

    def _program_source(self):
        path = self.program_edit.text().strip().strip('"')
        if self.item and not self.refresh_copy and path == self.item.get("program_path"):
            return self.store.program_target(self.item)
        return path

    def _preview_icon(self):
        self._preview_timer.stop()
        self.icon_preview.set_source(self._program_source(), self.program_icon)
        self.reset_icon.setEnabled(bool(self.program_icon))

    def _choose_icon(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("选择图标"), "", tr("图标和图片 (*.ico *.png *.jpg *.jpeg *.bmp *.webp)"))
        if not path:
            return
        data = encode_icon(path)
        if not data:
            Toast.show_text(tr("无法读取图标，请选择有效的图标或较小的图片。"))
            return
        self.program_icon = data
        self._preview_icon()

    def _reset_icon(self):
        self.program_icon = None
        self._preview_icon()

    def _folder_mode_changed(self):
        self.folder_row.setVisible(self.folder_mode.currentData() == "manual")
        if hasattr(self, "group_preview"):
            self._preview_filing()
        self.adjustSize()

    def _filing(self, title):
        mode = self.folder_mode.currentData()
        day = core.item_date(self.item) if self.item else core.now().date()
        if self.item_type == "record" and self.time_custom.isChecked():
            day = self.record_time.dateTime().toPython().date()
        elif self.target and self.item_type == "todo":
            day = self.archive_date.dateTime().toPython().date()
        if mode.startswith("rule:"):
            rule = self.folder_rules[int(mode.split(":")[1])]
        elif not self.item:
            rule = self.folder_rules[self.manual_rule.currentData()]
        else:
            old = self.item.get("filing")
            if old and self.item_type == "record" and self.time_custom.isChecked():
                depth = len(old["groups"])
                return dict(old, date=day.isoformat(), time=self.record_time.dateTime().toString("HH:mm"),
                            groups=core.folder_segments(old["templates"][:depth], day, title))
            return old
        return core.make_filing(rule, day, title)

    def _preview_filing(self):
        mode = self.folder_mode.currentData()
        by_rule = mode.startswith("rule:")
        self.manual_rule_row.setVisible(not self.item and not by_rule)
        title = self.title_edit.text().strip() or tr("项目名称")
        filing = self._filing(title)
        if filing:
            groups = filing["groups"]
        else:
            source = self.item
            if self.item_type == "record" and self.time_custom.isChecked():
                source = dict(source, created=core.dt_str(self.record_time.dateTime().toPython()))
            groups = core.group_path(source)
        path = "  ›  ".join(core.group_display_path(self.config, groups) + [title])
        text = tr("主页  {path}").format(path=path)
        if self.target and not self.target.contains(groups):
            text = tr("当前选择将归入其他分栏。") + "\n" + text
        folder = (self.item or {}).get("folder") if mode == "keep" else mode
        if mode == "manual":
            folder = self.folder_edit.text().strip()
        elif by_rule or (mode == "keep" and not folder and filing
                         and self.item.get("folder_source") not in ("manual", "imported")):
            plan = filing.get("directory") or filing
            parts = core.folder_segments(plan["templates"], core.item_date({"filing": plan}), title)
            folder = os.path.join(*parts)
        if folder:
            text += "\n" + tr("目录  {path}").format(path=folder)
        self.group_preview.setText(text)
        self.group_preview.setToolTip(text)

    def _update_color_btn(self):
        self.color_btn.setStyleSheet(
            f"background-color:{self.bar_color};"
            f"border:1px solid rgba(128,128,128,120);border-radius:4px;")

    def _pick_bar_color(self):
        d = ColorDialog(self, self.t, QColor(self.bar_color), with_alpha=False)
        if run_qt(d) == QDialog.Accepted:
            self.bar_color = d.color.name(QColor.HexArgb).upper()
            self._update_color_btn()

    def _period_changed(self):
        p = self.period.currentData()
        # 长期：无周期、无提醒时间，隐藏全部时间/星期/日期行
        self.time_row.setVisible(p != "long")
        self.week_row.setVisible(p == "week")
        self.day_row.setVisible(p in ("month", "quarter", "year"))
        self.ym_row.setVisible(p == "year")
        self.adjustSize()

    def _tags(self):
        return [s.strip() for s in self.tags_edit.text().replace("，", ",").split(",") if s.strip()]

    def program_fields(self):
        return dict(tags=self._tags(), bar_color=self.bar_color, priority="mid")

    def _save(self):
        title = self.title_edit.text().strip()
        if self.item_type == "program":
            path = os.path.normpath(self.program_edit.text().strip().strip('"'))
            if not core.program_path(self._program_source()):
                self.program_error.setText(tr("请选择有效的 .exe 程序或 .lnk 快捷方式。"))
                self.program_error.show()
                self.program_edit.setFocus()
                self.adjustSize()
                return
            if not self.item and any(i.get("type") == "program" and i.get("program_path")
                                     and core.path_key(i["program_path"]) == core.path_key(path)
                                     for i in self.store.items):
                self.program_error.setText(tr("这个程序或快捷方式已添加。"))
                self.program_error.show()
                return
            title = title or os.path.splitext(os.path.basename(path))[0]
            fields = {} if self.item else core.new_item("program", title)
            fields.update(self.program_fields(), title=title, program_path=path,
                          program_icon=self.program_icon)
            if not self.store.save_programs([(self.item, fields)], self.refresh_copy):
                self.program_error.setText(tr("保存失败，请检查文件和写入权限后重试。"))
                self.program_error.show()
                return
            self.programs_saved.emit()
            if not self.item:
                Toast.show_text(tr("已添加：{title}").replace("{title}", title))
            self.accept()
            return
        elif self.item_type not in core.SHORTCUT_TYPES and self.folder_mode.currentData() == "manual":
            folder = self.folder_edit.text().strip().strip('"')
            if not os.path.isabs(folder) or not os.path.isdir(folder):
                Toast.show_text(tr("请选择有效的文件夹"))
                self.folder_edit.setFocus()
                return
        if not title:
            self.title_edit.setFocus()
            self.title_edit.setPlaceholderText(tr("名称不能为空"))
            return
        tags = self._tags()
        filing = self._filing(title) if self.item_type in ("todo", "record") else None
        if self.item:
            it = self.item
        else:
            it = core.new_item(self.item_type, title)
        it["title"] = title
        it["tags"] = tags
        if filing:
            it["filing"] = filing
        if self.item_type == "record":
            if self.time_custom.isChecked():
                qdt = self.record_time.dateTime().toPython()
                it["created"] = core.dt_str(qdt.replace(second=0, microsecond=0))
            elif self.item is None:
                it["created"] = core.dt_str(core.now())
        if self.item_type == "link":
            it["url"] = self.url_edit.text().strip()
            it["bar_color"] = self.bar_color
            it["priority"] = "mid"
        else:
            # 文件夹绑定方式（默认按所选生成规则，规则在 设置→文件夹 中自定义）
            fmode = self.folder_mode.currentData()
            if fmode == "manual":
                it.update(folder=os.path.normpath(folder), folder_source="manual", folder_rule=None)
            elif isinstance(fmode, str) and fmode.startswith("rule:"):
                idx = int(fmode.split(":", 1)[1])
                it["folder"] = None
                it["folder_source"] = None
                it["folder_rule"] = self.folder_rules[idx].get("name") or None
            elif fmode != "keep":
                it.update(folder=fmode, folder_source="manual", folder_rule=None)
        if self.item_type == "todo":
            when = core.dt_str(self.deadline.dateTime().toPython()) if self.has_deadline.isChecked() else None
            if core.parse_dt(when) != core.parse_dt(it.get("deadline")):
                it["notified_for"] = None
                it["deadline"] = when
            it["remind_advance"] = self.advance.currentData()
        if self.item_type == "recur":
            p = self.period.currentData()
            if p == "long":
                it["recur"] = {"period": "long"}
            else:
                r = {"period": p, "time": f"{self.recur_hour.currentText()}:{self.recur_min.currentText()}"}
                if p == "week":
                    r["weekday"] = self.weekday.currentData()
                if p in ("month", "quarter", "year"):
                    r["monthday"] = int(self.monthday.currentText())
                if p == "year":
                    r["month"] = int(self.month.currentText())
                it["recur"] = r
        if self.item_type not in core.SHORTCUT_TYPES:
            p = self.priority.currentData()
            it["priority"] = core.auto_priority(it) if p == "auto" else p
        self.saved.emit(it)
        self.accept()


class ReminderEditDialog(FramelessDialog):
    """添加 / 编辑 一次性提醒：仅「名称 + 时间」，不绑定文件夹。非模态。"""
    saved = Signal(object)

    def __init__(self, parent, t: dict, item: dict | None = None):
        super().__init__(parent, t, tr("编辑提醒") if item else tr("添加提醒"),
                         width=400)
        self.setWindowModality(Qt.NonModal)
        self.item = item

        self.title_edit = QLineEdit(item["title"] if item else "")
        self.title_edit.setPlaceholderText(tr("请输入提醒内容，如：开周会…"))
        self.body.addLayout(_form_row("提醒", self.title_edit))

        rt = core.parse_dt(item["remind_time"]) if item else \
            core.now() + timedelta(hours=1)
        self.remind_time = CalendarEdit(QDateTime(rt))
        self.remind_time.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.remind_time.setCalendarPopup(True)
        self.body.addLayout(_form_row("时间", self.remind_time))

        self.advance = advance_combo((item or {}).get("remind_advance"))
        self.body.addLayout(_form_row("提前提醒", self.advance))

        tip = QLabel(tr("到点后将在右下角弹窗提醒，无需绑定文件夹。"))
        tip.setWordWrap(True)
        self.body.addWidget(tip)

        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton(tr("取消"))
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton(tr("保存"), objectName="AccentButton")
        btn_ok.setDefault(True)              # 回车 = 保存
        btn_ok.clicked.connect(self._save)
        row.addWidget(btn_cancel)
        row.addWidget(btn_ok)
        self.body.addLayout(row)
        self.title_edit.setFocus()

    def _save(self):
        title = self.title_edit.text().strip()
        if not title:
            self.title_edit.setFocus()
            self.title_edit.setPlaceholderText(tr("内容不能为空"))
            return
        if self.item:
            it = self.item
        else:
            it = core.new_item("remind", title)
        it["title"] = title
        qdt = self.remind_time.dateTime().toPython()
        when = core.dt_str(qdt.replace(second=0, microsecond=0))
        if when != it.get("remind_time"):
            it["notified_for"] = None
        it["remind_time"] = when
        it["remind_advance"] = self.advance.currentData()
        self.saved.emit(it)
        self.accept()


class DetailDialog(FramelessDialog):
    """详情面板：查看 / 编辑 / 完成 / 文件夹绑定 / 标签。非模态。"""
    changed = Signal()

    def __init__(self, parent, t: dict, store: core.DataStore, item: dict,
                 config: core.Config):
        super().__init__(parent, t, tr("事项详情"), width=440)
        self.setWindowModality(Qt.NonModal)
        self.store, self.item, self.config = store, item, config
        self._build()

    def _build(self):
        it = self.item
        # 清空 body
        while self.body.count():
            w = self.body.takeAt(0)
            if w.widget():
                w.widget().deleteLater()
            elif w.layout():
                sub = w.layout()
                while sub.count():
                    w2 = sub.takeAt(0)
                    if w2.widget():
                        w2.widget().deleteLater()

        type_name = core.type_name(it["type"])
        prio_name = core.priority_name(it.get("priority", "mid"))
        info = QLabel(tr("类型：{t}    优先级：{p}\n创建：{c}")
                      .replace("{t}", type_name).replace("{p}", prio_name)
                      .replace("{c}", it.get("created", "-")))
        self.body.addWidget(info)
        if it.get("filing") and it["type"] in ("record", "todo"):
            groups = core.group_display_path(self.config, core.group_path(it))
            path = "  ›  ".join(groups) or tr("直接显示项目")
            archive = QLabel(tr("归档时间") + "  " + core.archive_time(it) + "\n" +
                             tr("主页  {path}").format(path=path), wordWrap=True)
            archive.setTextFormat(Qt.PlainText)
            self.body.addWidget(archive)

        title = QLabel(it["title"], wordWrap=True)
        title.setStyleSheet("font-size:13pt;font-weight:bold;")
        if it["type"] == "program":
            heading = QHBoxLayout()
            icon = ProgramIcon(28, self.t["text"])
            heading.addWidget(icon)
            heading.addWidget(title, 1)
            self.body.addLayout(heading)
            icon.set_source(self.store.program_target(it), it.get("program_icon"))
        else:
            self.body.addWidget(title)

        if it["type"] == "todo":
            dl = core.parse_dt(it.get("deadline"))
            self.body.addWidget(QLabel(
                tr("截止时间：{d}").replace("{d}", it['deadline'] if dl else tr("未设置"))))
            self.chk_done = QCheckBox(tr("已完成"))
            self.chk_done.setChecked(it.get("done", False))
            self.chk_done.toggled.connect(self._todo_done)
            self.body.addWidget(self.chk_done)

        if it["type"] == "recur":
            self.body.addWidget(QLabel(
                tr("周期：{desc}").replace("{desc}", core.recur_desc(it))))
            pend = core.pending_instance(it)
            if pend:
                self.body.addWidget(QLabel(
                    tr("当期应完成：{p}（未完成）").replace("{p}", pend)))
                btn = IconButton("check", tr("完成当期任务"), objectName="AccentButton")
                btn.clicked.connect(self._complete_instance)
                self.body.addWidget(btn)
            else:
                upcoming = core.next_occur(it, core.now())
                # 长期任务没有下次触发时间，仍可查看历史、编辑和绑定文件夹。
                value = core.dt_str(upcoming) if upcoming is not None else tr("不提醒")
                self.body.addWidget(QLabel(tr("下一次提醒：{n}").format(n=value)))
            hist = it.get("completed_instances", [])
            self.body.addWidget(QLabel(
                tr("历史完成次数：{n}").replace("{n}", str(len(hist)))))
            if hist:
                lw = QListWidget(maximumHeight=110)
                for h in sorted(hist, reverse=True)[:30]:
                    lw.addItem(h)
                self.body.addWidget(lw)

        if it["type"] == "link":
            self.body.addWidget(QLabel(
                tr("网址：{u}").replace("{u}", it.get("url") or "-")))
            btn_open = IconButton("globe", tr("打开网址"), objectName="AccentButton")
            btn_open.clicked.connect(
                lambda: core.open_url(it.get("url")))
            self.body.addWidget(btn_open)
        elif it["type"] == "program":
            path = QLineEdit(it.get("program_path") or "")
            path.setReadOnly(True)
            path.setToolTip(path.text())
            self.body.addLayout(_form_row("程序", path))
            if os.path.isfile(self.store.shortcut_copy(it)):
                self.body.addWidget(QLabel(tr("已保存独立副本，启动时使用副本。"), wordWrap=True))
            btn_open = IconButton("play", tr("打开程序"), objectName="AccentButton")
            btn_open.setAutoDefault(False)
            btn_open.clicked.connect(lambda: launch_program(self, self.t, it, self._edit))
            self.body.addWidget(btn_open)

        # 标签
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("标签")))
        self.tags_edit = QLineEdit(", ".join(it.get("tags", [])))
        self.tags_edit.editingFinished.connect(self._tags_changed)
        row.addWidget(self.tags_edit, 1)
        self.body.addLayout(row)

        if it["type"] not in core.SHORTCUT_TYPES:
            folder = it.get("folder")
            self.folder_lbl = QLabel(folder or tr("未绑定文件夹"), wordWrap=True)
            if folder:
                self.folder_lbl.setStyleSheet(f"color:{self.t['accent']};")
            self.body.addWidget(self.folder_lbl)
            frow = QHBoxLayout()
            external = it.get("folder_source") in ("imported", "manual")
            btn_open = IconButton("folder", tr("打开工作目录") if external else tr("打开/创建"))
            btn_open.clicked.connect(self._open_folder)
            btn_bind = QPushButton(tr("重新绑定"))
            btn_bind.clicked.connect(self._rebind)
            btn_unbind = QPushButton(tr("解除绑定"))
            btn_unbind.clicked.connect(self._unbind)
            frow.addWidget(btn_open)
            frow.addWidget(btn_bind)
            frow.addWidget(btn_unbind)
            frow.addStretch()
            self.body.addLayout(frow)

        brow = QHBoxLayout()
        btn_edit = IconButton("edit", tr("编辑"), objectName="AccentButton")
        btn_edit.setDefault(True)            # 回车 = 编辑
        btn_edit.clicked.connect(self._edit)
        brow.addStretch()
        brow.addWidget(btn_edit)
        self.body.addLayout(brow)

    # ---------------- 操作
    def _refresh(self):
        self.store.save()
        self._redisplay()

    def _redisplay(self):
        self.changed.emit()
        self._build()
        self.adjustSize()

    def _todo_done(self, checked):
        self.item["done"] = checked
        self.item["priority"] = core.auto_priority(self.item)
        core.log.info(f"待办{'完成' if checked else '取消完成'}: {self.item['title']}")
        self._refresh()

    def _complete_instance(self):
        pend = core.pending_instance(self.item)
        if pend:
            self.item.setdefault("completed_instances", []).append(pend)
            core.log.info(f"循环任务完成当期: {self.item['title']} @ {pend}")
        self._refresh()

    def _tags_changed(self):
        tags = [s.strip() for s in self.tags_edit.text().replace("，", ",").split(",")
                if s.strip()]
        if self.item.get("tags") != tags:
            self.item["tags"] = tags
            self.store.save()
            self.changed.emit()

    def _open_folder(self):
        previous = self.item.get("folder")
        self.parentWidget().app.open_folder_flow(self.item, parent=self)
        if previous != self.item.get("folder"):
            self._build()
            self.adjustSize()

    def _rebind(self):
        if choose_folder(self, self.item):
            self._refresh()

    def _unbind(self):
        self.item["folder"] = None
        self._refresh()

    def _edit(self):
        d = ItemEditDialog(self, self.t, self.item["type"], self.item)
        d.saved.connect(lambda it: self._refresh())
        d.programs_saved.connect(self._redisplay)
        d.show()


class ReminderDialog(FramelessDialog):
    """单个非模态提醒窗口，队列在处理完最后一条后释放它。"""
    action = Signal(str, int)

    def __init__(self, parent, t: dict):
        super().__init__(parent, t, tr("提醒"), width=360, title_icon="bell")
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self._display = None
        self.message = QLabel(wordWrap=True)
        self.message.setStyleSheet("font-size:11pt;")
        self.body.addWidget(self.message)
        self.name = QLabel(wordWrap=True)
        self.name.setTextFormat(Qt.PlainText)
        self.name.setStyleSheet(f"font-weight:bold;color:{t['accent']};")
        self.body.addWidget(self.name)

        btn_done = IconButton("check", tr("完成"), objectName="AccentButton")
        btn_done.clicked.connect(lambda: self.action.emit("done", 0))
        self.body.addWidget(btn_done)

        row = QHBoxLayout()
        for text, mins in [("5分钟后", 5), ("30分钟后", 30), ("1小时后", 60)]:
            b = QPushButton(tr(text))
            b.clicked.connect(lambda _=False, m=mins: self.action.emit("snooze", m))
            row.addWidget(b)
        self.body.addLayout(row)

        row2 = QHBoxLayout()
        self.custom_combo = ComboBox()
        for m in (5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240):
            self.custom_combo.addItem(f"{m}{tr(' 分钟后')}", m)
        self.custom_combo.setCurrentIndex(2)     # 默认 15 分钟
        btn_custom = QPushButton(tr("自定义稍后"))
        btn_custom.clicked.connect(
            lambda: self.action.emit("snooze", self.custom_combo.currentData()))
        row2.addWidget(self.custom_combo, 1)
        row2.addWidget(btn_custom)
        self.body.addLayout(row2)

        footer = QHBoxLayout()
        self.close_all = QPushButton(tr("全部关闭"), objectName="FlatButton")
        self.close_all.setToolTip(tr("关闭本批提醒，保留未完成状态"))
        self.close_all.clicked.connect(lambda: self.action.emit("close_all", 0))
        footer.addWidget(self.close_all)
        btn_close = QPushButton(tr("关闭"), objectName="FlatButton")
        btn_close.clicked.connect(self.reject)
        footer.addWidget(btn_close)
        self.body.addLayout(footer)

    def reject(self):
        # 标题栏、Esc 和系统关闭都与“关闭”使用同一条处理路径。
        self.action.emit("close", 0)

    def set_reminder(self, key, title, message, count):
        display = (key, title, message, count)
        if self._display == display:
            return False
        if self._display and self._display[0] != key:
            self.custom_combo.setCurrentIndex(2)
        self._display = display
        self.title_label.setText(tr("提醒（剩余 {n} 条）").format(n=count)
                                 if count > 1 else tr("提醒"))
        self.close_all.setVisible(count > 1)
        self.message.setText(message)
        self.name.setText(title)
        old_bottom = self.geometry().bottomRight()
        self.adjustSize()
        if self.isVisible():
            self.move(self.pos() + old_bottom - self.geometry().bottomRight())
        return True
