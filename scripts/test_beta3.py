"""beta3 离屏回归。所有目录、数据、启动替身均放在 test_beta1 的临时副本。"""
import json
import os
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from test_beta1 import BetaTest, qt, settle
from qt_compat.QtCore import QDateTime, QPoint, Qt, QTimer
from qt_compat.QtGui import QColor, QImage, QPixmapCache
from qt_compat.QtTest import QTest
from qt_compat.QtWidgets import QDialog, QFileDialog, QMenu, QPushButton

import core
import editor
import main
import program_icons
import projects
import settings
import theme
from widgets import ConfirmDialog, Toast


def wait_until(check):
    limit = time.monotonic() + 5
    while time.monotonic() < limit:
        settle()
        if check():
            return
        time.sleep(.01)
    raise AssertionError("Timed out waiting for Qt or scan worker")


class AppCase(BetaTest):
    def setUp(self):
        super().setUp()
        self.root = Path(self.app.store.path).parent
        self.base = self.root / "工作区"
        self.base.mkdir()
        a = self.app
        a.config.set("base_folder", str(self.base))
        a.config.get("window").update(x=10, y=10, w=460, h=390, user_resized=True)
        a.reminders = main.ReminderQueue(a)
        a.store.items = [core.new_item("todo", "原有记录")]
        a.store.save()
        for method in ("open_folder_flow", "open_program", "delete_item", "item_context_menu",
                       "quick_record_menu", "add_item", "_commit_new_item", "_commit_edit_item"):
            setattr(a, method, getattr(main.App, method).__get__(a))
        a.edit_item = Mock()
        theme.apply_desktop_style(qt, a.t)
        a.win = self.w = main.FloatWindow(a)
        settle()
        toast = patch.object(Toast, "show_text")
        toast.start()
        self.addCleanup(toast.stop)
        launch = patch.object(os, "startfile")
        self.start = launch.start()
        self.addCleanup(launch.stop)

    def settings(self):
        self.app.settings_win = sw = settings.SettingsWindow(self.app)
        sw.goto_folder_page()
        sw.show()
        settle()
        return sw

    def preview(self, source):
        d = projects.ProjectImportDialog(self.w, self.app.t, self.app.store, str(source))
        d.show()
        wait_until(d.browse.isEnabled)
        return d

    def submit(self, d):
        self.assertTrue(d.confirm.isEnabled())
        QTest.mouseClick(d.confirm, Qt.LeftButton)
        wait_until(d.browse.isEnabled)


class ImportTests(AppCase):
    def setUp(self):
        super().setUp()
        self.src = self.root / "旧 项目"
        self.src.mkdir()
        for name in ("甲设计", "乙 设计", "已有"):
            child = self.src / name
            (child / "子目录").mkdir(parents=True)
            (child / "子目录" / "文件.txt").write_text(name, encoding="utf-8")
        (self.src / "忽略.txt").touch()
        self.app.store.items[0]["folder"] = str(self.src / "已有").upper().replace("\\", "/") + "/."
        self.app.store.save()

    def snapshot(self):
        return {str(p): p.read_bytes() if p.is_file() else None for p in self.src.rglob("*")}

    def test_batch_times_and_order(self):
        files = self.snapshot()
        d = self.preview(self.src)
        d.rule.setCurrentIndex(1)
        self.assertEqual(d.mode.currentData(), "uniform")
        first, last = d._selected()
        first.created, last.created = "2023-04-06 10:05", "2024-05-03 14:25"
        d.mode.setCurrentIndex(d.mode.findData("source"))
        self.assertEqual(first.filing["groups"], ["财务", "2023年", "4月"])
        self.assertIn("2 个分栏", d.destination.text())
        d.mode.setCurrentIndex(d.mode.findData("uniform"))
        stamp = QDateTime(self.now.replace(year=2025, month=8, minute=16))
        d.archive_date.setDateTime(stamp)
        self.assertIn("1 个分栏", d.destination.text())
        def edit_stamp():
            dialog = qt.activeModalWidget()
            if dialog and dialog is not d:
                dialog.findChild(projects.CalendarEdit).setDateTime(QDateTime(self.now.replace(month=9)))
                dialog.accept()

        QTimer.singleShot(40, edit_stamp)
        d.tree.itemDoubleClicked.emit(d.tree.topLevelItem(d.rows.index(first)), 4)
        self.assertEqual(first.filing["groups"][-1], "9月")
        self.assertEqual(last.filing["groups"][-1], "8月")
        d.apply_time.click()
        self.submit(d)
        imported = self.app.store.items[1:]
        self.assertEqual([i["title"] for i in self.w._sorted_items(imported, False)], [first.name, last.name])
        for item in imported:
            self.assertEqual(core.group_path(item), ["财务", "2025年", "8月"])
            self.assertEqual(core.archive_time(item), "2025-08-05 12:16")
        self.assertEqual(files, self.snapshot())

    def test_regroup_selected_items(self):
        a = self.app
        files = self.snapshot()
        todo = a.store.items[0]
        todo.update(deadline="2028-01-01 08:00", remind_advance=30)
        record = core.new_item("record", "旧记录")
        reminder = core.new_item("remind", "不变")
        a.store.add(record)
        a.store.add(reminder)
        before = json.loads(json.dumps(a.store.items))
        sw = self.settings()
        sw._reload_data_list()
        sw.data_list.selectAll()

        def preview(dialog):
            self.assertEqual(len(dialog.rows), 2)
            self.assertEqual(dialog.mode.currentData(), "source")
            dialog.rule.setCurrentIndex(1)
            dialog.mode.setCurrentIndex(0)
            dialog.archive_date.setDateTime(QDateTime(self.now.replace(year=2025, month=9)))
            self.assertIn("财务", dialog.tree.topLevelItem(0).text(3))
            with patch.object(a.store, "_write", return_value=False):
                dialog.confirm.click()
            self.assertEqual(before, a.store.items)
            dialog.confirm.click()
            return dialog.result()

        with patch.object(settings, "run_qt", side_effect=preview):
            sw.regroup_btn.click()
        self.assertEqual(core.DataStore(a.store.path).items, a.store.items)
        for old, item in zip(before[:2], (todo, record)):
            self.assertEqual(core.group_path(item), ["财务", "2025年", "9月"])
            self.assertEqual({k:v for k,v in item.items() if k != "filing"}, old)
        self.assertEqual(before[-1], reminder)
        self.assertEqual(files, self.snapshot())
        for fmt in ("csv", "json"):
            saved, = core.import_file(core.export_items([record], fmt))
            self.assertEqual(saved["filing"], record["filing"])
        path = Path(core.create_bound_folder(record, str(self.base)))
        self.assertEqual(path.parent, self.base / "2026年" / "8月")

    def test_preview_filter_confirm_and_repeat(self):
        a = self.app
        files = self.snapshot()
        d = self.preview(self.src)
        self.assertEqual(len(d.rows), 3)
        self.assertEqual(len(d._selected()), 2)
        self.assertEqual(next(r for r in d.rows if r.name == "已有").reason, "已绑定")
        d.none_btn.click()
        self.assertFalse(d.confirm.isEnabled())
        d.all_btn.click()
        first = d._selected()[0]
        d.tree.topLevelItem(d.rows.index(first)).setCheckState(0, Qt.Unchecked)
        chosen, = d._selected()
        with patch.object(a.store, "_write", wraps=a.store._write) as save:
            self.submit(d)
            save.assert_called_once()
        self.assertIn("新增 1 条", d.summary.text())
        original, item = core.DataStore(a.store.path).items
        self.assertEqual(original, a.store.items[0])
        self.assertEqual(item["title"], chosen.name)
        self.assertEqual(item["created"], chosen.created)
        self.assertEqual(item["folder"], chosen.path)
        self.assertEqual(item["folder_source"], "imported")
        self.assertEqual(item["type"], "record")
        self.assertTrue(item["done"])
        self.assertEqual(a.config.get("base_folder"), str(self.base))
        self.assertEqual(self.snapshot(), files)
        d.reject()
        d = self.preview(self.src)
        self.assertEqual([row.name for row in d._selected()], [first.name])
        self.submit(d)
        d.reject()
        d = self.preview(self.src)
        self.assertFalse(d.confirm.isEnabled())
        self.assertEqual(len(a.store.items), 3)
        self.assertEqual(self.snapshot(), files)
        self.assertFalse(self.start.called)

    def test_settings_entry_and_same_title_in_other_parent(self):
        a, sw = self.app, self.settings()
        another = self.root / "同名父目录"
        (another / "甲设计").mkdir(parents=True)
        a.store.items.append(core.new_item("record", "甲设计", folder=str(self.src / "甲设计")))
        actions = []

        def click_preview():
            d = qt.activeModalWidget()
            if not isinstance(d, projects.ProjectImportDialog):
                return
            if not d.browse.isEnabled():
                QTimer.singleShot(15, click_preview)
                return
            if d.confirm.isVisible() and d.confirm.isEnabled():
                actions.append("import")
                d.confirm.click()
                QTimer.singleShot(15, click_preview)
            else:
                d.close_btn.click()

        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(another)):
            QTimer.singleShot(20, click_preview)
            guard = QTimer(sw, singleShot=True)
            guard.timeout.connect(lambda: qt.activeModalWidget() and qt.activeModalWidget().reject())
            guard.start(4000)
            sw.import_projects.click()
            guard.stop()
        settle()
        self.assertEqual(actions, ["import"])
        self.assertEqual(sw.data_list.count(), 3)
        self.assertEqual(len(self.w._rows), 3)
        self.assertEqual(a.store.items[-1]["folder"], str(another / "甲设计"))
        self.assertEqual(sw.base_edit.text(), str(self.base))

    def test_cancel_preview_and_scan(self):
        db = Path(self.app.store.path)
        old = db.read_bytes()
        self.preview(self.src).reject()
        stop = Event()
        stop.set()
        self.assertEqual(projects.scan_folders(str(self.src), [], stop), [])
        d = projects.ProjectImportDialog(self.w, self.app.t, self.app.store, str(self.src))
        d.show()
        d.reject()
        self.assertTrue(d.cancel.is_set())
        settle()
        self.assertEqual(db.read_bytes(), old)
        self.assertEqual(len(self.app.store.items), 1)

    def test_recheck_missing_replaced_and_concurrent_duplicate(self):
        a = self.app
        d = self.preview(self.src)
        first, second = d._selected()
        Path(first.path).rename(self.root / "移动后")
        a.store.items.append(core.new_item("record", second.name, folder=second.path))
        self.submit(d)
        self.assertIn("新增 0 条", d.summary.text())
        self.assertIn("失败 1 个", d.summary.text())
        self.assertEqual(len(a.store.items), 2)
        Path(first.path).mkdir()
        row = projects.inspect_folder(first.path, set(), first)
        self.assertEqual(row.state, "error")
        self.assertIn("变更", row.reason)

    def test_access_denied_empty_and_directory_link(self):
        with patch.object(projects.os, "scandir", side_effect=PermissionError("禁止访问")):
            d = self.preview(self.src)
            self.assertIn("扫描失败", d.summary.text())
            self.assertFalse(d.confirm.isEnabled())
            row = projects.inspect_folder(str(self.src / "甲设计"), set())
            self.assertEqual(row.state, "error")
        self.assertFalse(self.preview(self.base).confirm.isEnabled())
        with patch.object(projects.os, "lstat", return_value=Mock(
                st_mode=0o040755, st_file_attributes=projects.stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            row = projects.inspect_folder(str(self.src / "目录链接"), set())
            self.assertEqual(row.state, "skip")

    def test_failed_write_keeps_memory_and_disk_and_can_retry(self):
        a = self.app
        db = Path(a.store.path)
        original = db.read_bytes()
        d = self.preview(self.src)
        with patch.object(core.os, "replace", side_effect=PermissionError("只读")):
            self.submit(d)
        self.assertEqual(db.read_bytes(), original)
        self.assertEqual(a.store.items, json.loads(original)["items"])
        self.assertIn("保存失败", d.summary.text())
        self.submit(d)
        self.assertEqual(len(core.DataStore(a.store.path).items), 3)

    def test_bad_data_cannot_be_overwritten_by_import(self):
        path = self.root / "damaged.json"
        path.write_bytes(b'{"items":[')
        self.app.store = core.DataStore(str(path))
        d = self.preview(self.src)
        self.submit(d)
        self.assertIn("保存失败", d.summary.text())
        self.assertEqual(path.read_bytes(), b'{"items":[')
        self.assertFalse(self.app.store.items)

    def test_external_unbind_missing_rebind_and_open(self):
        a = self.app
        item = core.new_item("record", "旧项目", folder=str(self.src / "旧路径"),
                             folder_source="imported")
        a.store.items.append(item)
        detail = editor.DetailDialog(self.w, a.t, a.store, item, a.config)
        detail.show()
        with patch.object(ConfirmDialog, "ask", return_value=(False, False)):
            detail._open_folder()
            detail._unbind()
            a.open_folder_flow(item)
        self.assertFalse(any(self.base.iterdir()))
        self.start.assert_not_called()
        path = str(self.src / "甲设计")
        with patch.object(ConfirmDialog, "ask", return_value=(True, False)), \
                patch.object(QFileDialog, "getExistingDirectory", return_value=path):
            detail._open_folder()
        self.start.assert_called_once_with(path)
        self.assertEqual(item["folder"], path)
        self.assertEqual(core.DataStore(a.store.path).items[-1]["folder_source"], "manual")
        self.assertFalse(core.removable_folders([item], a.store.items))

    def test_deletion_and_reset_protect_source_files(self):
        a, sw = self.app, self.settings()
        a.config.set("base_folder", str(self.src))
        files = self.snapshot()
        self.submit(self.preview(self.src))
        a.store.items.append(core.new_item("program", "示例", program_path=str(self.src / "示例.lnk")))
        with patch.object(ConfirmDialog, "ask", return_value=(True, True)) as ask:
            a.delete_item(a.store.items[-2])
            self.assertIsNone(ask.call_args.kwargs["checkbox"])
            sw._reload_data_list()
            sw.data_list.selectAll()
            sw._delete_selected()
            self.assertFalse(a.store.items)
            self.assertEqual(self.snapshot(), files)
            self.submit(self.preview(self.src))
            with patch.object(settings, "run_qt", return_value=QDialog.Accepted):
                sw._factory_reset()
        self.assertEqual(self.snapshot(), files)
        self.assertFalse(a.store.items)

    def test_generated_folder_protection(self):
        a = self.app
        item = a.store.items[0]
        item["folder"] = None
        a.open_folder_flow(item)
        path = item["folder"]
        self.assertEqual(core.removable_folders([item], a.store.items, str(self.base)), [path])
        for it in (core.new_item("record", "资料", folder=os.path.join(path, "文件"), folder_source="imported"),
                   core.new_item("program", "示例", program_path=os.path.join(path, "示例.lnk"))):
            self.assertFalse(core.removable_folders([item], [item, it]))
        self.assertFalse(core.removable_folders([item], [item], str(self.src)))


class ProgramTests(AppCase):
    def setUp(self):
        super().setUp()
        self.exe = self.root / "绘图 工具.EXE"
        self.lnk = self.root / "常用 快捷方式.lnk"
        self.exe.touch()
        self.lnk.touch()

    def test_multiselect_and_independent_copy(self):
        from programs import ProgramBatchDialog
        self.lnk.write_bytes(b"shortcut + arguments")
        paths = [str(self.exe), str(self.lnk), str(self.lnk), str(self.root / "missing.exe")]
        self.app.add_item("program")
        d = self.w.findChild(editor.ItemEditDialog)
        d.tags_edit.setText("工具")

        def preview(dialog):
            self.assertIsInstance(dialog, ProgramBatchDialog)
            self.assertEqual(len(dialog.rows), 2)
            dialog._select(Qt.Unchecked)
            self.assertFalse(dialog.confirm.isEnabled())
            dialog._select(Qt.Checked)
            dialog.rows[1][1].setText("常用程序")
            dialog.confirm.click()
            return dialog.result()

        with patch.object(QFileDialog, "getOpenFileNames", return_value=(paths, "")), \
                patch.object(editor, "run_qt", side_effect=preview), \
                patch.object(self.app.store, "_write", wraps=self.app.store._write) as write:
            d._browse_program()
            write.assert_called_once()
        self.assertEqual(d.result(), QDialog.Accepted)
        self.start.assert_not_called()
        self.lnk.rename(self.root / "移走.lnk")
        store = core.DataStore(self.app.store.path)
        exe, link = store.items[1:]
        self.assertEqual(store.program_target(exe), str(self.exe))
        self.assertEqual(link["title"], "常用程序")
        self.assertEqual(link["tags"], ["工具"])
        copy = Path(store.program_target(link))
        self.assertEqual(copy.read_bytes(), b"shortcut + arguments")
        self.app.open_program(link)
        self.start.assert_called_once_with(str(copy))
        edit = editor.ItemEditDialog(self.w, self.app.t, "program", self.app.store.items[-1])
        edit.title_edit.setText("新名称")
        edit._save()
        self.assertEqual(self.app.store.items[-1]["title"], "新名称")
        self.assertTrue(self.app.store.delete([link["id"]]))
        self.assertFalse(copy.exists())
        self.assertTrue((self.root / "移走.lnk").exists())

    def test_overwrite_keeps_local_copy_without_trusting_import_path(self):
        store = self.app.store
        self.lnk.write_bytes(b"local shortcut")
        work = core.new_item("program", "本地程序", program_path=str(self.lnk))
        self.assertTrue(store.save_programs([(None, work)]))
        copy = Path(store.program_target(store.items[-1]))
        self.lnk.rename(self.root / "已移走.lnk")
        sw = self.settings()
        for fmt in ("csv", "json"):
            source = dict(store.items[-1], program_copy="a" * 32 + ".lnk")
            restored = core.import_file(core.export_items([source], fmt))
            self.assertNotIn("program_copy", restored[0])
            with patch.object(ConfirmDialog, "ask", return_value=(True, True)):
                self.assertEqual(sw._do_import(restored), 1)
            self.assertEqual(Path(store.program_target(store.items[-1])), copy)
            self.assertEqual(copy.read_bytes(), b"local shortcut")

    def test_backup_refresh_and_rollback(self):
        from programs import ProgramBatchDialog
        store = self.app.store
        old = core.new_item("program", "老项目", program_path=str(self.lnk))
        store.add(old)
        d = editor.ItemEditDialog(self.w, self.app.t, "program")
        dialog = ProgramBatchDialog(d, self.app.t, store, [], d._uncopied())
        with patch.object(store, "_write", return_value=False):
            dialog.confirm.click()
        self.assertNotIn("program_copy", old)
        self.assertFalse(list((self.root / "program_shortcuts").glob("*.lnk")))
        dialog.confirm.click()
        original = Path(store.shortcut_copy(old))
        self.assertTrue(original.is_file())
        self.lnk.write_bytes(b"new")
        edit = editor.ItemEditDialog(self.w, self.app.t, "program", old)
        edit.refresh_btn.setChecked(True)
        edit._save()
        self.assertEqual(Path(store.program_target(old)).read_bytes(), b"new")
        self.assertFalse(original.exists())
        self.assertTrue(self.lnk.exists())

    def choose_menu(self, show, name):
        labels = []

        def choose():
            menu = qt.activePopupWidget()
            if isinstance(menu, QMenu):
                labels.extend(action.text() for action in menu.actions())
                for action in menu.actions():
                    if action.text() == name:
                        QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center())
                        break
                menu.close()

        QTimer.singleShot(20, choose)
        show()
        settle()
        self.assertIn(name, labels)
        return labels

    def test_add_from_menu_edit_and_click(self):
        a, w = self.app, self.w
        self.choose_menu(w.btn_huo.click, "添加程序直达")
        d = w.findChild(editor.ItemEditDialog)
        self.assertEqual(d.item_type, "program")
        with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(self.lnk)], "")) as choose:
            d._browse_program()
            self.assertTrue(choose.call_args.kwargs["options"] & QFileDialog.DontResolveSymlinks)
        self.assertEqual(d.title_edit.text(), self.lnk.stem)
        d.title_edit.setText("图片处理")
        d.tags_edit.setText("常用，Design")
        d._save()
        settle()
        item = a.store.items[-1]
        self.assertEqual(item["program_path"], str(self.lnk))
        self.assertIsNone(item["folder"])
        row = w._rows[-1]
        self.assertEqual(row.group_key, "program")
        self.assertEqual(row.time_lbl.text(), "LNK")
        self.assertEqual(item["tags"], ["常用", "Design"])
        self.start.assert_not_called()
        QTest.mouseClick(row.findChild(QPushButton), Qt.LeftButton)
        copy = Path(a.store.shortcut_copy(item))
        self.assertTrue(copy.is_file())
        self.start.assert_called_once_with(str(copy))
        self.start.reset_mock()
        d = editor.ItemEditDialog(w, a.t, "program", item)
        d.programs_saved.connect(w.refresh)
        d.program_edit.setText(f'"{self.exe}"')
        d._save()
        settle()
        self.assertEqual(core.DataStore(a.store.path).items[-1]["program_path"], str(self.exe))
        self.assertEqual(item["title"], "图片处理")
        self.assertFalse(copy.exists())
        self.start.assert_not_called()
        with patch.object(core, "_start_exe") as launch:
            labels = self.choose_menu(lambda: a.item_context_menu(item, w.mapToGlobal(QPoint(10, 10))),
                                      "打开程序")
        self.assertNotIn("打开工作目录", labels)
        launch.assert_called_once_with(str(self.exe), cwd=str(self.root))
        with patch.object(ConfirmDialog, "ask", return_value=(True, True)) as ask:
            a.delete_item(item)
            self.assertIsNone(ask.call_args.kwargs["checkbox"])
        self.assertTrue(self.exe.exists() and self.lnk.exists())
        self.assertNotIn("program", w._group_headers)

    def test_invalid_or_missing_path_and_rebind(self):
        a = self.app
        item = core.new_item("program", "原名", program_path=str(self.root / "不存在.exe"))
        a.store.items.append(item)
        d = editor.ItemEditDialog(self.w, a.t, "program", item)
        d.show()
        d.title_edit.setText("新名字")
        for path in ("", "相对路径.exe", str(self.root), str(self.exe) + " -x", str(self.root / "不存在.exe")):
            d.program_edit.setText(path)
            d._save()
            self.assertTrue(d.program_error.isVisible())
            self.assertEqual(item["title"], "原名")
        with patch.object(ConfirmDialog, "ask", return_value=(True, False)):
            a.open_program(item)
            a.edit_item.assert_called_once_with(item)
        self.start.assert_not_called()
        d.program_edit.setText(str(self.lnk))
        d._save()
        self.assertEqual(item["program_path"], str(self.lnk))
        self.start.assert_not_called()
        detail = editor.DetailDialog(self.w, a.t, a.store, item, a.config)
        detail.show()
        buttons = {b.text(): b for b in detail.findChildren(QPushButton)}
        self.assertNotIn("打开/创建", buttons)
        self.start.side_effect = OSError("失效快捷方式")
        with patch.object(ConfirmDialog, "ask", return_value=(False, False)) as ask:
            buttons["打开程序"].click()
            ask.assert_called_once()

    def test_program_group_search_drag_and_sticky(self):
        a, w = self.app, self.w
        for i in range(25):
            a.store.items.append(core.new_item("program", f"工具 {i}", tags=["Pro"],
                                               program_path=str(self.exe)))
        w.refresh()
        settle()
        w.search.setText("pro")
        QTest.qWait(190)
        settle()
        rows = [r for r in w._rows if r.isVisible()]
        self.assertEqual(len(rows), 25)
        w._drag_start(rows[0])
        w._drag_move(rows[2].mapToGlobal(QPoint(5, rows[2].height())))
        w._drag_end()
        settle()
        self.assertEqual([r.item["title"] for r in w._rows if r.isVisible()][:3],
                         ["工具 1", "工具 2", "工具 0"])
        bar = w.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        settle()
        self.assertEqual(w._sticky_key, "program")
        w.sticky.click()
        settle()
        self.assertFalse(w.is_group_open("program"))
        w.search.clear()
        settle()
        self.assertTrue(w.is_group_open("program"))
        self.start.assert_not_called()

    def test_windows_icons_before_title_and_only_for_programs(self):
        path = os.path.join(os.environ["SystemRoot"], "System32", "notepad.exe")
        self.app.store.items.append({"type": "program", "id": "old", "title": "记事本",
                                     "program_path": path})
        self.app.store.items.append(core.new_item("link", "网址", url="example.com"))
        self.w.refresh()
        wait_until(lambda: not program_icons._pending)
        row = self.w._rows[-1]
        icon = row.findChild(program_icons.ProgramIcon)
        self.assertEqual(row.layout().indexOf(icon) + 1, row.layout().indexOf(row.title_lbl))
        self.assertEqual(len(self.w.findChildren(program_icons.ProgramIcon)), 1)
        self.assertIsNotNone(QPixmapCache.find("program:" + path))
        self.assertFalse(icon.pixmap().isNull())
        self.start.assert_not_called()

    def test_custom_icon_save_cancel_restore_and_round_trip(self):
        a = self.app
        image = QImage(380, 190, QImage.Format_ARGB32)
        image.fill(QColor("#ed204d"))
        src = self.root / "自定义 图标.png"
        self.assertTrue(image.save(str(src)))
        d = editor.ItemEditDialog(self.w, a.t, "program")
        d.programs_saved.connect(self.w.refresh)
        d.program_edit.setText(str(self.exe))
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(src), "")):
            d.pick_icon.click()
        self.assertTrue(d.reset_icon.isEnabled())
        preview = d.icon_preview.pixmap()
        # 125% 缩放时宽度可能为奇数，等比缩放后高度取整。
        self.assertAlmostEqual(preview.width(), preview.height() * 2, delta=1)
        d._save()
        src.rename(self.root / "原图已移走.png")
        settle()
        item = a.store.items[-1]
        encoded = item["program_icon"]
        self.assertTrue(encoded)
        self.assertEqual(core.DataStore(a.store.path).items[-1], item)
        for fmt in ("csv", "json"):
            self.assertEqual(core.import_file(core.export_items([item], fmt)), [item])
        for widget in (self.w._rows[-1], editor.DetailDialog(self.w, a.t, a.store, item, a.config)):
            pixmap = widget.findChild(program_icons.ProgramIcon).pixmap()
            self.assertEqual(pixmap.toImage().pixelColor(0, 0), QColor("#ed204d"))
        d = editor.ItemEditDialog(self.w, a.t, "program", item)
        d.reset_icon.click()
        d.reject()
        self.assertEqual(item["program_icon"], encoded)
        d = editor.ItemEditDialog(self.w, a.t, "program", item)
        d.programs_saved.connect(self.w.refresh)
        d.reset_icon.click()
        self.assertFalse(d.reset_icon.isEnabled())
        d._save()
        self.assertIsNone(core.DataStore(a.store.path).items[-1]["program_icon"])
        wait_until(lambda: not program_icons._pending)
        self.start.assert_not_called()

    def test_async_icon_result_cannot_replace_newer_choice(self):
        image = QImage(32, 32, QImage.Format_ARGB32)
        image.fill(QColor("red"))
        code = program_icons.encode_icon(str(Path(core.RES_DIR) / "tray_round.ico"))
        self.assertTrue(code)
        first, second = program_icons.ProgramIcon(), program_icons.ProgramIcon()
        path = str(self.lnk)
        wait_until(lambda: not program_icons._pending)
        with patch.object(program_icons, "_windows_icon", return_value=image) as read:
            first.set_source(path)
            second.set_source(path)
            first.set_source(path, code)
            old = first.pixmap().toImage()
            wait_until(lambda: not program_icons._pending)
            self.assertEqual(first.pixmap().toImage(), old)
            self.assertEqual(second.pixmap().toImage().pixelColor(0, 0), QColor("red"))
            first.set_source(path)
            self.assertEqual(first.pixmap().toImage(), second.pixmap().toImage())
            read.assert_called_once_with(path)
        self.start.assert_not_called()

    def test_icon_finishing_after_qt_teardown(self):
        from qt_compat import is_valid
        from qt_compat.QtCore import QCoreApplication, QEvent
        job = program_icons._Lookup(str(self.lnk))
        job.deleteLater()
        QCoreApplication.sendPostedEvents(job, QEvent.DeferredDelete)
        self.assertFalse(is_valid(job))
        with patch.object(program_icons, "_windows_icon", return_value=QImage()):
            job.run()

    def test_missing_program_and_invalid_picture(self):
        d = editor.ItemEditDialog(self.w, self.app.t, "program")
        d.program_edit.setText(str(self.root / "不存在.exe"))
        d._preview_icon()
        wait_until(lambda: not program_icons._pending)
        self.assertFalse(d.icon_preview.pixmap().isNull())
        d.icon_preview.set_source(None, "!!invalid")
        self.assertFalse(d.icon_preview.pixmap().isNull())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.exe), "")):
            d.pick_icon.click()
        self.assertFalse(d.program_icon)
        Toast.show_text.assert_called_once()
        self.start.assert_not_called()

    def test_json_csv_round_trip_data_filter_and_reminders(self):
        a = self.app
        items = [core.new_item("program", "剪辑", program_path=str(self.lnk), order=20,
                               bar_color="#EE1122", tags=["剪辑", "数字"]),
                 core.new_item("program", "另一个入口", program_path=str(self.lnk), order=10),
                 core.new_item("record", "历史", folder=str(self.base), folder_source="imported"),
                 core.new_item("todo", "静默", remind_advance=-1),
                 core.new_item("todo", "准时", remind_advance=0)]
        sw = self.settings()
        for fmt in ("json", "csv"):
            imported = core.import_file(core.export_items(items, fmt))
            self.assertEqual(imported, items)
            a.store.items = []
            sw._do_import(imported)
            with patch.object(ConfirmDialog, "ask", return_value=(True, False)):
                sw._do_import(imported)
            self.assertEqual(a.store.items, items)
            self.assertEqual(core.DataStore(a.store.path).items, items)
        sw.data_type.setCurrentIndex(sw.data_type.findData("program"))
        sw._reload_data_list()
        self.assertEqual(sw.data_list.count(), 2)
        self.assertIn("剪辑", sw.data_list.item(0).text())
        self.start.assert_not_called()

    def test_legacy_csv_and_json_cannot_grant_deletion(self):
        path = self.root / "old.csv"
        path.write_text("type,title,folder\nrecord,历史," + str(self.base), encoding="utf-8-sig")
        item, = core.import_file(str(path))
        self.assertIsNone(item["program_path"])
        self.assertEqual(item["folder_source"], "manual")
        item["folder_source"] = "generated"
        path = self.root / "old.json"
        path.write_text(json.dumps([item]), encoding="utf-8")
        loaded = core.import_file(str(path))
        self.assertFalse(core.removable_folders(loaded, loaded))
        self.start.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
