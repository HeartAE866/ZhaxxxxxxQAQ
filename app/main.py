# -*- coding: utf-8 -*-
"""ZhaxxxxxxQAQ 入口：系统托盘、全局快捷键、提醒调度、窗口协调。"""
from __future__ import annotations

import os
import subprocess
import sys
import traceback

import install_session

# 必须早于 core 的日志初始化。卸载助手不创建应用数据、不参与单实例竞争。
if __name__ == "__main__" and install_session.INSTALLED:
    if sys.argv[1:2] == ["--prepare-uninstall"]:
        if not install_session.active("Uninstall"):
            sys.exit(2)
        from uninstall import prepare
        sys.exit(prepare(sys.argv[2:]))
    install_session.signal("Running")
    if install_session.active("Uninstall"):
        sys.exit(0)

from qt_compat import run_qt
from qt_compat.QtCore import QLockFile, QObject, Qt, QTimer
from qt_compat.QtGui import QCursor, QIcon
from qt_compat.QtWidgets import (QApplication, QDialog, QSystemTrayIcon)

import core
import i18n
import theme as theme_mod
from core import log
from desktop import DesktopResident
from i18n import tr
from icons import icon
from hotkeys import HotkeyPoller
from main_window import FloatWindow
from reminders import ReminderQueue
from widgets import (Toast, VK_MAP, ConfirmDialog, apply_frosted,
                     set_click_through, styled_menu)


class App(QObject):
    def __init__(self):
        super().__init__()
        core.install_excepthook()
        self.qapp = QApplication(sys.argv)
        self.qapp.setQuitOnLastWindowClosed(False)
        self.qapp.setApplicationName(core.APP_NAME)

        # 单实例（锁放在 %LOCALAPPDATA%，确保 dev/安装版互斥）
        _lock_dir = os.path.join(os.environ.get("LOCALAPPDATA", core.DATA_DIR),
                                 "ZhaxxxxxxQAQ")
        os.makedirs(_lock_dir, exist_ok=True)
        self.lock = QLockFile(os.path.join(_lock_dir, "app.lock"))
        self.lock.setStaleLockTime(3000)  # 3秒后认为锁文件过期
        if not self.lock.tryLock(3000):
            log.info("单实例锁：已有另一个实例在运行，退出。")
            # os._exit 立即终止：避免 QApplication 已创建时 sys.exit 的
            # SystemExit 被 Qt 清理阶段阻塞，导致第二实例进程残留
            os._exit(0)

        self.config = core.Config()
        i18n.set_lang(self.config.get("language", default="zh"))
        self.store = core.DataStore()
        self.t = self.config.get("theme")
        theme_mod.apply_desktop_style(self.qapp, self.t)
        self.qapp.setWindowIcon(QIcon(core.ICON_PATH))

        self.reminders = ReminderQueue(self)
        self.settings_win: object | None = None
        self._update_nagged = False
        self._update_check_manual = False
        self._update_pending = False
        self._update_dialog = None
        self.update_checker = None

        self.win = FloatWindow(self)
        self.desktop = DesktopResident(self.win)
        self.qapp.aboutToQuit.connect(self.desktop.shutdown)
        self._sync_desktop()
        self._build_tray()
        self._build_hotkeys()
        self.reload_hotkeys()

        # 提醒定时器（20s 周期：行内时间刷新 + 提醒检查，单一定时器）
        self.remind_timer = QTimer(self, interval=20000,
                                   timeout=self._periodic_tick)
        self.remind_timer.start()
        self.refresh_priorities()
        if install_session.INSTALLED:
            self._exit_requested = False
            self._exit_timer = QTimer(self, interval=750, timeout=self._check_uninstall)
            self._exit_timer.start()
            updated = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--updated-from=")), "")
            QTimer.singleShot(3500, lambda: install_session.clean_downloads(updated_from=updated))

        # 开机自启：不自动写入注册表（避免未签名程序首次运行写 Run 项
        # 被 Defender 的 ML 行为检测误报为持久化威胁）。
        # 仅当用户主动开启（安装器勾选自启，或在设置中勾选）时才写入。
        from qt_compat.QtCore import qVersion
        log.info(f"{core.APP_NAME} v{core.APP_VERSION} 启动 (Python {sys.version.split()[0]}, Qt {qVersion()})")

        # 自动更新检查（启动 4 秒后静默进行）
        QTimer.singleShot(4000, self.check_updates)
        # 更新日志（本次更新内容，仅展示一次，可勾选不再显示）
        if "-" not in core.APP_VERSION:
            QTimer.singleShot(5000, self._maybe_show_changelog)

    # ---------------------------------------------------------------- 更新日志
    def _maybe_show_changelog(self):
        import updater
        last = self.config.get("update", "last_seen_changelog", default="")
        if last == core.APP_VERSION:
            return
        if not last:
            # 全新安装：不自动弹更新日志（可在 设置→关于→查看更新日志 中浏览）
            self.config.set("update", "last_seen_changelog", core.APP_VERSION)
            return
        d = updater.ChangelogDialog(self.win, self.t, core.APP_VERSION)
        self._changelog_dialog = d              # 持有引用防止回收
        d.finished.connect(lambda _: self._changelog_finished(d))
        d.show()

    def _changelog_finished(self, d):
        if d.result() == QDialog.Accepted and d.no_more.isChecked():
            self.config.set("update", "last_seen_changelog", core.APP_VERSION)

    # ---------------------------------------------------------------- 更新
    def check_updates(self, manual: bool = False):
        """检查 GitHub Releases 是否有新版本；manual=True 时来自设置页按钮。"""
        if not manual and not self.config.get("update", "check", default=True):
            return
        if not manual and self._update_nagged:
            return
        if self._update_dialog is not None and self._update_dialog.isVisible():
            self._update_dialog.raise_()
            self._update_dialog.activateWindow()
            return
        self._update_check_manual = self._update_check_manual or manual
        if manual:
            Toast.show_text(tr("正在检查更新…"))
        if self._update_pending:
            return
        self._update_pending = True
        if self.update_checker is None:
            import updater
            self.update_checker = updater.UpdateCheck()
            self.update_checker.result.connect(self._update_result)
        self.update_checker.run()

    def _update_result(self, res):
        import updater
        manual = self._update_check_manual
        self._update_check_manual = self._update_pending = False
        if not res:
            if manual:
                Toast.show_text(tr("未能获取适用的更新信息，请稍后重试。"))
            return
        tag, url, name, body, digest, source = res

        def remember_source(value):
            self.config.set("update", "last_source", value)
            window = getattr(self, "settings_win", None)
            if window is not None:
                window.show_update_source(value)

        remember_source(source)
        if updater.version_tuple(tag) <= updater.version_tuple(core.APP_VERSION):
            if manual:
                Toast.show_text(tr("已是最新版本"))
            return
        if not manual and tag == self.config.get("update", "ignored_version", default=""):
            return
        self._update_nagged = True
        log.info(f"发现新版本: {tag}（来源: {source}）")
        self._update_dialog = d = updater.UpdateDialog(self.win, self.t, tag, url, name, body, digest)
        d.downloaded_from.connect(remember_source)
        d.ignored.connect(
            lambda: self.config.set("update", "ignored_version", tag))
        d.install_requested.connect(self.quit)
        d.show()

    # ---------------------------------------------------------------- 托盘
    def _build_tray(self):
        self.tray = QSystemTrayIcon(QIcon(core.TRAY_ICON_PATH), self.qapp)
        self.tray.setToolTip(core.APP_NAME)
        self.menu = styled_menu()
        self._rebuild_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _rebuild_menu(self):
        m = self.menu
        self._tray_color = self.t["text"]
        m.clear()
        wcfg = self.config.get("window", default={})

        label = tr("隐藏主界面") if self.win.isVisible() else tr("显示主界面")
        act_show = m.addAction(icon("eye", self.t["text"]), label)
        act_show.triggered.connect(self.toggle_visible)
        m.addSeparator()
        m.addAction(icon("bolt", self.t["text"]), tr("来活了")).triggered.connect(self.quick_record_menu)
        m.addSeparator()

        def chk(text, key, fn):
            a = m.addAction(tr(text))
            a.setCheckable(True)
            a.setChecked(bool(wcfg.get(key)))
            a.triggered.connect(fn)
            return a

        chk("紧凑模式", "compact", lambda v: self.toggle_compact(v))
        chk("锁定位置", "locked", self.set_locked)
        chk("窗口置顶", "topmost", self.set_topmost)
        desktop = chk("常驻桌面", "desktop_resident", self.set_desktop_resident)
        desktop.setEnabled(not wcfg.get("topmost"))
        desktop.setChecked(desktop.isEnabled() and wcfg.get("desktop_resident", True))
        chk("鼠标穿透", "click_through", self.set_click_through)
        m.addSeparator()
        m.addAction(icon("settings", self.t["text"]), tr("设置  Ctrl+Shift+Z+X")).triggered.connect(self.show_settings)
        m.addAction(icon("restart", self.t["text"]), tr("重启应用")).triggered.connect(self.restart)
        m.addAction(icon("power", self.t["text"]), tr("退出程序")).triggered.connect(self.quit)

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.toggle_visible()

    # ---------------------------------------------------------------- 基本动作
    def toggle_visible(self):
        if self.win.isVisible():
            self.win.hide()
        else:
            self.win.show()
            if not self.config.get("window", "topmost"):
                self.win.raise_()
        self._rebuild_menu()

    def toggle_compact(self, on: bool | None = None):
        cur = self.config.get("window", "compact", default=False)
        new = (not cur) if on is None else on
        self.win.set_compact(new)
        self._rebuild_menu()

    def set_locked(self, v: bool):
        self.config.set("window", "locked", v)
        Toast.show_text(tr("位置已锁定") if v else tr("位置已解锁"))
        self._rebuild_menu()

    def set_topmost(self, v: bool):
        self.desktop.enable(False)
        self.config.set("window", "topmost", v)
        self.win.save_geometry()
        self.win.apply_window_state(show=self.win.isVisible())
        self._sync_desktop()
        self._rebuild_menu()

    def _sync_desktop(self):
        cfg = self.config.get("window")
        self.desktop.enable(cfg.get("desktop_resident", True) and not cfg.get("topmost"))

    def set_desktop_resident(self, enabled: bool):
        self.config.set("window", "desktop_resident", enabled)
        self._sync_desktop()
        if not enabled and not self.config.get("window", "topmost"):
            self.desktop.restore_bottom()
        self._rebuild_menu()

    def set_click_through(self, v: bool | None = None):
        cur = self.config.get("window", "click_through", default=False)
        new = (not cur) if v is None else v
        self.config.set("window", "click_through", new)
        set_click_through(self.win, new)
        Toast.show_text(tr("鼠标穿透：开（Ctrl+Shift+Z+P 恢复）") if new
                        else tr("鼠标穿透：关"))
        self._rebuild_menu()

    # ---------------------------------------------------------------- 事项操作
    def quick_record_menu(self):
        """“来活了”：添加待办、登记以往工作或循环任务。"""
        m = styled_menu(self.win)
        m.addAction(icon("plus", self.t["text"]), tr("开始新工作")).triggered.connect(
            lambda: self.add_item("todo"))
        m.addAction(icon("clock", self.t["text"]), tr("登记以往工作（选择时间）")).triggered.connect(
            lambda: self.quick_record(True))
        m.addAction(icon("repeat", self.t["text"]), tr("添加循环任务")).triggered.connect(
            lambda: self.add_item("recur"))
        m.addAction(icon("link", self.t["text"]), tr("添加网址直达")).triggered.connect(
            lambda: self.add_item("link"))
        m.addAction(icon("play", self.t["text"]), tr("添加程序直达")).triggered.connect(
            lambda: self.add_item("program"))
        m.addAction(icon("bell", self.t["text"]), tr("添加提醒")).triggered.connect(
            lambda: self.add_reminder())
        run_qt(m, QCursor.pos())
        m.deleteLater()

    def add_reminder(self):
        """添加一次性提醒（仅名称 + 时间，不绑定文件夹）。"""
        from editor import ReminderEditDialog
        d = ReminderEditDialog(self.win, self.t)
        d.saved.connect(self._commit_new_item)
        d.show()

    def edit_reminder(self, item: dict):
        from editor import ReminderEditDialog
        d = ReminderEditDialog(self.win, self.t, item)
        d.saved.connect(self._commit_edit_item)
        d.show()

    def reminder_context_menu(self, item: dict, gpos):
        m = styled_menu(self.win)
        m.addAction(icon("edit", self.t["text"]), tr("编辑")).triggered.connect(lambda: self.edit_reminder(item))
        m.addAction(icon("check", self.t["text"]), tr("标记完成")).triggered.connect(
            lambda: self._complete_reminder(item))
        m.addSeparator()
        m.addAction(icon("trash", self.t["text"]), tr("删除")).triggered.connect(
            lambda: self._delete_reminder(item))
        self.win.add_group_actions(m)
        run_qt(m, gpos)
        m.deleteLater()

    def _complete_reminder(self, item: dict):
        item["done"] = True
        item["notified_for"] = item.get("remind_time")
        log.info(f"提醒完成: {item['title']}")
        self.store.save()
        self.items_changed()

    def _delete_reminder(self, item: dict):
        ok, _ = ConfirmDialog.ask(self.win, self.t, tr("删除提醒"),
                                  tr("删除提醒「{title}」？").replace("{title}", item["title"]),
                                  ok_text=tr("删除"))
        if ok:
            self.store.delete([item["id"]])
            self.items_changed()

    def quick_record(self, custom_time: bool):
        self.add_item("record", record_now=not custom_time)

    def create_in_group(self, parts, action):
        try:
            target = core.GroupTarget(self.config, self.store.items, parts)
        except ValueError:
            Toast.show_text(tr("分栏已变化，请重新选择。"))
            return
        if action != "import":
            self.add_item(action, target)
            return
        from projects import ProjectImportDialog
        from qt_compat.QtWidgets import QFileDialog
        source = QFileDialog.getExistingDirectory(
            self.win, tr("选择项目所在的父目录"), self.config.get("base_folder"))
        if source:
            dialog = ProjectImportDialog(self.win, self.t, self.store, source, target=target)
            dialog.imported.connect(self.items_changed)
            if self.settings_win:
                dialog.imported.connect(self.settings_win._reload_data_list)
            run_qt(dialog)
            dialog.deleteLater()

    def add_item(self, item_type: str, target=None, *, record_now=True):
        from editor import ItemEditDialog
        d = ItemEditDialog(self.win, self.t, item_type, config=self.config,
                           record_now=record_now, target=target)
        d.saved.connect(self._commit_new_item)
        d.programs_saved.connect(self.win.refresh)
        d.show()

    def _commit_new_item(self, it):
        if it["type"] == "todo":
            it["order"] = self.store.next_order()
        if not self.store.add(it):
            Toast.show_text(tr("保存失败，原数据未改动。请检查磁盘空间和写入权限后重试。"))
            return
        self.win.refresh()
        Toast.show_text(tr("已添加：{title}").replace("{title}", it["title"]))

    def edit_item(self, item: dict):
        from editor import ItemEditDialog
        d = ItemEditDialog(self.win, self.t, item["type"], item, config=self.config)
        d.saved.connect(self._commit_edit_item)
        d.programs_saved.connect(self.win.refresh)
        d.show()

    def _commit_edit_item(self, it):
        self.store.update(it)
        self.items_changed()

    def show_detail(self, item: dict):
        from editor import DetailDialog
        self.win.clear_highlight()
        d = DetailDialog(self.win, self.t, self.store, item, self.config)
        d.changed.connect(self.items_changed)
        d.show()

    def item_context_menu(self, item: dict, gpos):
        m = styled_menu(self.win)
        m.addAction(icon("notes", self.t["text"]), tr("详情")).triggered.connect(lambda: self.show_detail(item))
        m.addAction(icon("edit", self.t["text"]), tr("编辑")).triggered.connect(lambda: self.edit_item(item))
        if item["type"] == "todo":
            text = tr("取消完成") if item.get("done") else tr("标记完成")
            name = "undo" if item.get("done") else "check"
            m.addAction(icon(name, self.t["text"]), text).triggered.connect(lambda: self._toggle_todo(item))
        if item["type"] == "recur" and core.pending_instance(item):
            m.addAction(icon("check", self.t["text"]), tr("完成当期")).triggered.connect(
                lambda: self._complete_instance(item))
        if item["type"] == "link":
            m.addAction(icon("globe", self.t["text"]), tr("打开网址")).triggered.connect(
                lambda: self.open_link(item))
        elif item["type"] == "program":
            m.addAction(icon("play", self.t["text"]), tr("打开程序")).triggered.connect(
                lambda: self.open_program(item))
        m.addSeparator()
        m.addAction(icon("trash", self.t["text"]), tr("删除")).triggered.connect(
            lambda: self.delete_item(item))
        if item["type"] not in core.SHORTCUT_TYPES:
            m.addAction(icon("folder", self.t["text"]), tr("打开工作目录")).triggered.connect(
                lambda: self.open_folder_flow(item))
        self.win.add_group_actions(m)
        run_qt(m, gpos)
        m.deleteLater()

    def delete_item(self, item: dict):
        """右键删除事项；绑定文件夹的可勾选同时删除对应文件夹。"""
        folders = core.removable_folders([item], self.store.items)
        msg = tr("删除事项「{title}」？").replace("{title}", item["title"])
        checkbox = None
        if folders:
            msg += "\n\n" + tr("已绑定工作文件夹，可勾选同时删除：\n{path}") \
                .replace("{path}", folders[0])
            checkbox = tr("同时删除绑定的工作文件夹（不可恢复！）")
        elif item.get("folder") or item["type"] == "program":
            msg += "\n" + tr("仅移除记录，保留原文件和文件夹。")
        ok, del_folder = ConfirmDialog.ask(
            self.win, self.t, tr("确认删除"), msg,
            checkbox=checkbox, ok_text=tr("删除"))
        if not ok:
            return
        if not self.store.delete([item["id"]]):
            Toast.show_text(tr("保存失败，原数据未改动。请检查磁盘空间和写入权限后重试。"))
            return
        if del_folder:
            core.delete_folders(folders)
        self.items_changed()
        Toast.show_text(tr("已删除 {n} 条").replace("{n}", "1"))

    def _toggle_todo(self, item):
        item["done"] = not item.get("done", False)
        item["priority"] = core.auto_priority(item)
        log.info(f"待办{'完成' if item['done'] else '取消完成'}: {item['title']}")
        self.store.save()
        self.items_changed()

    def _complete_instance(self, item):
        pend = core.pending_instance(item)
        if pend:
            item.setdefault("completed_instances", []).append(pend)
            log.info(f"循环任务完成当期: {item['title']} @ {pend}")
            self.store.save()
            self.items_changed()
            Toast.show_text(tr("已完成当期：{title}").replace("{title}", item["title"]))

    def open_link(self, item: dict):
        core.open_url(item.get("url"))

    def open_program(self, item: dict):
        from editor import launch_program
        launch_program(self.win, self.t, item, lambda: self.edit_item(item))

    def open_folder_flow(self, item: dict, parent=None):
        if item["type"] in core.SHORTCUT_TYPES:
            return
        parent = parent or self.win
        folder = item.get("folder")
        if item.get("folder_source") in ("imported", "manual") and (
                not folder or not os.path.isdir(folder)):
            from editor import choose_folder
            ok, _ = ConfirmDialog.ask(
                parent, self.t, tr("工作目录不可用"),
                tr("原目录不可用或已解除绑定。请选择已有的项目文件夹。\n{path}").format(
                    path=folder or ""),
                ok_text=tr("重新绑定"))
            if ok and choose_folder(parent, item):
                self.store.save()
                self.win.refresh()
                core.open_folder(item["folder"])
            return
        if not folder or not os.path.isdir(folder):
            base = self.config.get("base_folder", default=core.DEFAULT_BASE_FOLDER)
            try:
                if not os.path.isdir(base):
                    raise OSError(f"父目录不存在: {base}")
                rules = self.config.get("folder_rules", default={})
                idx = core.folder_rule_index(rules, item.get("folder_rule"))
                folder = core.create_bound_folder(item, base, rules, rule_index=idx)
                item.update(folder=folder, folder_source="generated")
                self.store.save()
                self.win.refresh()
            except OSError:
                # 父目录无效（路径不存在/盘符不存在/权限不足）：引导去设置修正
                ok, _ = ConfirmDialog.ask(
                    self.win, self.t, tr("父目录不可用"),
                    tr("设置的父目录不存在或无法访问：\n{path}\n\n"
                       "请到「设置 → 文件夹」中设置正确的父目录。")
                    .replace("{path}", str(base)),
                    ok_text=tr("去设置"))
                if ok:
                    self.show_settings(page="folder")
                return
        core.open_folder(folder)

    # ---------------------------------------------------------------- 设置 / 主题
    def show_settings(self, page=None):
        from settings import SettingsWindow
        if self.settings_win is None:
            self.settings_win = SettingsWindow(self)
            self.settings_win.setAttribute(Qt.WA_DeleteOnClose)
            self.settings_win.finished.connect(self._settings_closed)
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()
        if page == "folder":
            self.settings_win.goto_folder_page()

    def _settings_closed(self, *_):
        self.settings_win = None

    def apply_theme(self, kind="all"):
        if kind in ("theme", "all"):
            self.t = self.config.get("theme")
            theme_mod.apply_desktop_style(self.qapp, self.t)
            self.win.refresh_theme()
            if getattr(self, "_tray_color", self.t["text"]) != self.t["text"]:
                self._rebuild_menu()
        if kind in ("theme_settings", "all") and self.settings_win:
            ts = self.config.get("theme_settings")
            self.settings_win.t = ts
            qss = theme_mod.build_qss(ts)
            if self.settings_win.styleSheet() != qss:
                self.settings_win.setStyleSheet(qss)
            apply_frosted(self.settings_win, ts)
            self.settings_win.apply_diy_settings(ts.get("diy_bg"))
        if kind == "compact_style":
            self.win._apply_compact_style()
            if self.config.get("window", "compact"):
                self.win._update_compact_text()
                self.win._fit_timer.start()

    # ---------------------------------------------------------------- 快捷键
    def _build_hotkeys(self):
        self.hk = HotkeyPoller(self)
        self.hk.fired.connect(self._hotkey_fired)
        self.hk.desktop_requested.connect(self.desktop.prepare_switch, Qt.QueuedConnection)

    def reload_hotkeys(self):
        hk = self.config.get("hotkeys", default={})
        combos = {}
        for action in ("settings", "click_through"):
            keys = hk.get(action) or []
            if keys and all(k in VK_MAP for k in keys):
                combos[action] = tuple(frozenset(VK_MAP[k]) for k in keys)
        for action, keys in (hk.get("custom") or {}).items():
            if keys and all(k in VK_MAP for k in keys):
                combos[action] = tuple(frozenset(VK_MAP[k]) for k in keys)
        self.hk.combos = combos

    def _hotkey_fired(self, action: str):
        if action == "settings":
            self.show_settings()
        elif action == "click_through":
            self.set_click_through(None)
        elif action == "quick_record":
            self.add_item("record")
        elif action == "quick_todo":
            self.add_item("todo")
        elif action == "quick_recur":
            self.add_item("recur")
        elif action == "search":
            self.win.show()
            self.win.raise_()
            self.win.search.setFocus()
            self.win.search.selectAll()
        elif action == "toggle_compact":
            self.toggle_compact(None)
        elif action == "show_hide":
            self.toggle_visible()

    # ---------------------------------------------------------------- 提醒
    def check_reminders(self):
        self.refresh_priorities()
        self.reminders.check()

    def items_changed(self):
        self.reminders.reconcile()
        self.win.refresh()

    def _periodic_tick(self):
        """20s 周期：行内时间刷新
        + 提醒检查（含优先级刷新）。"""
        self.win._tick()
        self.check_reminders()

    def refresh_priorities(self):
        changed = False
        # 快速路径：无任何未完成且设了截止时间的待办时直接跳过
        if not any(it.get("type") == "todo" and not it.get("done")
                   and it.get("deadline") for it in self.store.items):
            return
        for it in self.store.items:
            # 自动优先级只对「未完成且设了截止时间」的待办有意义，收窄扫描
            if it.get("type") == "todo" and not it.get("done") \
                    and it.get("deadline"):
                p = core.auto_priority(it)
                if it.get("priority") != p:
                    it["priority"] = p
                    changed = True
        if changed:
            self.store.save()
            self.win.refresh()

    # ---------------------------------------------------------------- 退出 / 重启
    def _check_uninstall(self):
        if not install_session.active("Stop"):
            self._exit_requested = False
            return
        if self._exit_requested or not install_session.active("Uninstall"):
            return
        self._exit_requested = True
        # 包含非模态编辑框和设置窗口。不能替用户选择保存还是放弃表单。
        if (self.qapp.activeModalWidget() or any(isinstance(w, QDialog) and w.isVisible()
                                                for w in self.qapp.topLevelWidgets())):
            return
        self.quit(uninstall=True)

    def quit(self, *, uninstall=False):
        """退出应用：确保事件循环与进程真正结束（失败也兜底强制退出）。"""
        if uninstall:
            try:
                self.win.save_geometry()
                if not self.store.save() or not self.config.save():
                    return
            except Exception:
                log.exception("卸载前保存失败")
                return
        else:
            for save in (self.win.save_geometry, self.config.save, self.store.save):
                try:
                    save()
                except Exception:
                    log.exception("退出前保存失败")
        log.info("程序退出")
        try:
            self.hk.shutdown()
        except Exception:
            pass
        finally:
            try:
                self.tray.hide()
            except Exception:
                pass
            try:
                self.qapp.quit()
            except Exception:
                pass
            # 兜底：事件循环若未正常退出，1.5s 后强制结束进程
            QTimer.singleShot(1500, lambda: os._exit(0))

    def restart(self):
        """重启应用：启动新实例后退出当前进程（供出现异常时手动恢复）。"""
        log.info("重启应用")
        try:
            if getattr(sys, "frozen", False):
                cmd = [sys.executable]
            else:
                # 保持当前源码运行环境，兼容版重启时不切换到标准版 venv。
                cmd = [os.path.join(os.path.dirname(sys.executable), "pythonw.exe"),
                       "-X", "utf8", os.path.abspath(__file__)]
            subprocess.Popen(cmd)
        except Exception:
            log.error("重启启动失败:\n" + traceback.format_exc())
        self.quit()

    def run(self):
        Toast.show_text(tr("ZhaxxxxxxQAQ 已在桌面运行"))
        sys.exit(run_qt(self.qapp))


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-runtime"]:
        from runtime_check import check
        sys.exit(check())
    App().run()
