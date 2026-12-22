"""卸载助手。由当前安装目录的卸载器在删除运行库前调用，不导入 core。"""
import ctypes
import json
import os
import re
import stat
import time
from pathlib import Path
from ctypes import wintypes

import install_session as session
from folder_safety import removable_folders
from install_session import ordinary, remove_empty
from qt_compat import run_qt
from qt_compat.QtCore import QLockFile, Qt
from qt_compat.QtGui import QIcon
from qt_compat.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel,
                                 QListWidget, QMessageBox, QPushButton, QRadioButton, QVBoxLayout)

LOGS = r"app\.log(?:\.\d{4}-\d\d-\d\d)?|error\.log"
COPIES = r"[0-9a-f]{32}\.lnk"
THEMES = r"[0-9a-f]{16}\.(?:jpg|jpeg|bmp|png|webp|gif|ico|tif|tiff)"
EXPORTS = r"export_\d{8}_\d{6}_\d{6}\.(?:csv|json)"


def files(folder, pattern):
    if ordinary(folder, True):
        for path in folder.iterdir():
            if ordinary(path) and re.fullmatch(pattern, path.name, re.I):
                yield path


def read_data(root):
    # 不接受由 JSON 指定的清理根目录。文件损坏或存在目录联接时只允许保留数据。
    data = root / "data"
    paths = (root / "config.json", data / "data.json")
    if os.path.lexists(data) and not ordinary(data, True):
        return None
    try:
        values = []
        for path, field in zip(paths, ("language", "items")):
            if not os.path.lexists(path):
                values.append({})
                continue
            if not ordinary(path):
                return None
            obj = json.loads(path.read_text("utf-8-sig"))
            if not isinstance(obj, dict) or not (field in obj or field == "language" and "window" in obj):
                return None
            values.append(obj)
        items = values[1].get("items", [])
        if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
            return None
        return items
    except (OSError, ValueError, RecursionError):
        return None


def plain_tree(path):
    """遇到联接、符号链接、访问异常时放弃整个候选项目。"""
    if not ordinary(path, True):
        return False
    for child in path.iterdir():
        if not ordinary(child) and not plain_tree(child):
            return False
    return True


def project_targets(root, items):
    work, exports = root / "工作文件夹", root / "导出"
    result = []
    try:
        if ordinary(work, True):
            for name in removable_folders(items, items, str(work)):
                folder = Path(name)
                if not folder.is_absolute() or ".." in folder.parts or work not in folder.parents:
                    continue
                if any(not ordinary(p, True) for p in folder.parents if p != root and root in p.parents):
                    continue
                if plain_tree(folder) and not any(p in folder.parents for p in result):
                    result = [p for p in result if folder not in p.parents] + [folder]
        for export in files(exports, EXPORTS):
            if not any((i.get("program_path") and Path(i["program_path"]) == export) or
                       (i.get("folder") and Path(i["folder"]) in (export, *export.parents)) for i in items):
                result.append(export)
        return sorted(result)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return []


def remove_projects(root, items, approved):
    """只操作用户二次确认过、再次检查仍合格的本地路径。"""
    if not approved:
        return
    if project_targets(root, items) != approved:
        raise ValueError("Project list changed")
    targets, folders = [], []
    for path in approved:
        if path.parent == root / "导出":
            targets.append(path)
        elif plain_tree(path):
            folders.append(path)
            for sub in path.rglob("*"):
                if ordinary(sub, True):
                    folders.append(sub)
                else:
                    targets.append(sub)
        else:
            raise ValueError("Project changed")
    check_deletable(targets)
    for path in targets:
        path.unlink()
    for path in reversed(folders):
        path.rmdir()
    for path in approved:
        for parent in path.parents:
            if parent in (root / "工作文件夹", root / "导出", root):
                break
            remove_empty(parent)


def check_deletable(paths):
    """在删除首个文件前检查整批文件的只读属性、删除权限和共享冲突。"""
    open_file = session._kernel.CreateFileW
    open_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    open_file.restype = wintypes.HANDLE
    for path in paths:
        if not ordinary(path) or path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
            raise PermissionError(str(path))
        handle = open_file(str(path), 0x10000, 7, None, 3, 0x00200000, None)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        session._kernel.CloseHandle(handle)


def clean_local(root, full, approved=()):
    if not ordinary(root, True):
        raise ValueError("Unsafe root")
    data, logs = root / "data", root / "logs"
    targets = list(files(logs, LOGS))
    folders = [logs, root / "工作文件夹", root / "导出"]
    if full:
        items = read_data(root)
        if items is None:
            raise ValueError("Unrecognized data")
        if ordinary(data, True):
            for folder, pattern in (("program_shortcuts", COPIES), ("theme_assets", THEMES)):
                targets.extend(files(data / folder, pattern))
                folders.append(data / folder)
            folders.append(data)
        targets.extend(p for p in (root / "config.json", data / "data.json") if ordinary(p))
    check_deletable(targets)
    if full and approved:
        remove_projects(root, items, approved)
    for path in targets:
        path.unlink()
    for folder in folders:
        remove_empty(folder)
    return [str(p) for p in targets if os.path.lexists(p)]


def release_lock():
    from qt_compat.QtCore import QCoreApplication
    base = os.environ.get("LOCALAPPDATA")
    if not base or not QCoreApplication.instance():
        return
    folder = Path(base) / "ZhaxxxxxxQAQ"
    if not ordinary(folder, True):
        return
    path = folder / "app.lock"
    if ordinary(path):
        lock = QLockFile(str(path))
        # 仅由 Qt 回收确实失效的锁。便携版、开发版和另一安装目录可能正在使用它。
        lock.setStaleLockTime(0)
        if lock.tryLock(0):
            lock.unlock()
    remove_empty(folder)


def stop_app():
    session.signal("Stop")
    until = time.monotonic() + 7
    while session.active("Running"):
        if time.monotonic() >= until:
            return False
        time.sleep(.1)
    release_lock()
    return True


class Options(QDialog):
    def __init__(self, root, en, valid):
        super().__init__()
        self.en = en
        self.setWindowTitle(self.t("卸载 ZhaxxxxxxQAQ", "Uninstall ZhaxxxxxxQAQ"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(495)
        body = QVBoxLayout(self)
        body.setContentsMargins(24, 22, 24, 20)
        body.setSpacing(12)
        heading = QLabel(self.t("卸载后要保留哪些内容？", "What would you like to keep?"))
        heading.setStyleSheet("font-size: 14pt; font-weight: bold")
        body.addWidget(heading)
        path = QLabel(str(root))
        path.setTextFormat(Qt.PlainText)
        path.setWordWrap(True)
        body.addWidget(path)
        self.keep = QRadioButton(self.t("保留数据卸载", "Keep my data"))
        self.full = QRadioButton(self.t("完全卸载", "Remove app and data"))
        for button, desc in (
            (self.keep, self.t("保留事项、提醒、个人设置、背景图和快捷方式副本，方便重新安装。",
                               "Keep items, reminders, preferences, backgrounds and shortcut copies.")),
            (self.full, self.t("永久删除上述应用数据。建议先备份 config.json 和 data 文件夹。",
                               "Delete this data permanently. Back up config.json and data first."))):
            body.addWidget(button)
            label = QLabel(desc)
            label.setContentsMargins(20, 0, 0, 4)
            label.setWordWrap(True)
            body.addWidget(label)
        self.extra = QCheckBox(self.t("另外清理本目录内的项目和导出记录（下一步核对清单）",
                                      "Also review local projects and exports for deletion"))
        body.addWidget(self.extra)
        self.full.toggled.connect(self.extra.setEnabled)
        self.full.toggled.connect(lambda _: self.extra.setChecked(False))
        self.full.setEnabled(valid)
        self.extra.setEnabled(False)
        if valid and not os.path.lexists(root / "data" / "data.json"):
            self.full.setChecked(True)
        else:
            self.keep.setChecked(True)
        note = QLabel(self.t("默认保留工作项目和导出记录。外部目录和原始程序始终保留。",
                             "Work and exports are kept by default. External files are always kept.")
                      if valid else self.t("发现无法安全识别的数据，只允许保留数据卸载。",
                                           "Unrecognized data found. Only Keep my data is available."))
        note.setWordWrap(True)
        body.addWidget(note)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton(self.t("取消", "Cancel"))
        cancel.setDefault(True)
        cancel.clicked.connect(self.reject)
        self.next_btn = QPushButton(self.t("继续卸载", "Continue"))
        self.next_btn.setAutoDefault(False)
        self.next_btn.clicked.connect(self.accept)
        for button in (cancel, self.next_btn):
            button.setMinimumSize(100, 32)
            row.addWidget(button)
        body.addLayout(row)

    def t(self, zh, en):
        return en if self.en else zh

    def confirm(self, targets):
        prompt = self.t("永久删除本机事项、提醒、个人设置和应用内副本？",
                        "Permanently delete items, reminders, preferences and local copies?")
        if not targets:
            prompt += "\n" + self.t("保留所有工作项目和导出文件。", "All work and exports will be kept.")
        else:
            review = QDialog(self)
            review.setWindowTitle(self.t("请逐项核对", "Review before deletion"))
            layout = QVBoxLayout(review)
            layout.addWidget(QLabel(self.t("下列项目目录（含全部文件）和导出记录也将永久删除。",
                                           "These project folders, all their contents and exports will also be deleted.")))
            listing = QListWidget()
            listing.addItems([str(p) for p in targets])
            layout.addWidget(listing)
            consent = QCheckBox(self.t("我已核对清单并备份重要文件", "I reviewed this list and backed up my work"))
            layout.addWidget(consent)
            button = QPushButton(self.t("确认清单", "Confirm list"))
            button.setEnabled(False)
            consent.toggled.connect(button.setEnabled)
            button.clicked.connect(review.accept)
            layout.addWidget(button)
            review.resize(640, 360)
            if not run_qt(review):
                return False
            prompt += "\n" + self.t("同时删除清单中的项目与导出文件，此操作无法撤销。",
                                    "Also delete the listed work and exports. This cannot be undone.")
        return QMessageBox.warning(self, self.windowTitle(), prompt,
                                   QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes


def prepare(args):
    root = session.ROOT
    if not ordinary(root, True) or not ordinary(root / "installed.txt"):
        return 2
    app = QApplication.instance() or QApplication(["ZhaxxxxxxQAQ"])
    app.setWindowIcon(QIcon(str(root / "_internal/resources/tray_round.ico")))
    if not args or args[0] not in ("keep", "ask", "fixture"):
        return 2
    interactive = args[0] == "ask"
    # 仅隔离安装测试构建传入 fixture，并使用临时目录中的哨兵数据。
    full = (args[0] == "fixture" and session.active("Fixture")
            and root.parent.name.startswith("升级测试 ") and root.parent == Path(os.environ.get("TEMP", "")))
    approved = []
    try:
        if (os.path.lexists(root / "_internal") and not plain_tree(root / "_internal")):
            return 2
        if interactive:
            dialog = Options(root, args[-1] == "english", read_data(root) is not None)
            if not run_qt(dialog):
                return 1
            full = dialog.full.isChecked()
        if not stop_app():
            return 3
        if full:
            items = read_data(root)
            if items is None:
                return 2
            if interactive:
                approved = project_targets(root, items) if dialog.extra.isChecked() else []
                if not dialog.confirm(approved):
                    return 1
        failed = session.clean_downloads(legacy=True)
        if not failed:
            failed = clean_local(root, full, approved)
        if failed:
            return 4
        return 0
    except (OSError, ValueError, RecursionError):
        return 4
