"""跨功能验收。复用临时应用副本，所有文件、系统打开动作均隔离。"""
import json
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from test_beta1 import FakeApp
from test_beta2 import layout
from test_beta3 import AppCase, wait_until
from qt_compat.QtCore import QDateTime, QPoint, Qt
from qt_compat.QtTest import QTest
from qt_compat.QtWidgets import QFileDialog, QLabel, QListWidget, QPushButton
import core
import editor
import main
import main_window
import theme
from reminders import due_event
from widgets import ConfirmDialog, Toast


class Acceptance(AppCase):
    def test_group_quick_creation(self):
        a, w = self.app, self.w
        a.create_in_group = main.App.create_in_group.__get__(a)
        rule = a.config.get("folder_rules", "rules")[1]
        original = core.new_item("record", "旧项目", folder_rule=rule["name"])
        original["filing"] = core.make_filing(rule, self.now.date().replace(year=2024, month=2), "旧项目")
        a.store.add(original)
        key = "g:财务/2024年/2月"
        a.config.set("window", "group_names", {key: "结算"})
        w.refresh()
        layout()

        def choose(name):
            with patch.object(main_window, "run_qt", side_effect=lambda m, p: next(
                    act for act in m.actions() if act.text() == name).trigger()):
                w.show_group_menu(QPoint(), key)
            return next(d for d in w.findChildren(editor.ItemEditDialog) if d.isVisible())

        self.now = self.now.replace(day=31)
        d = choose("在这里开始新工作")
        self.assertIn("结算", d.group_preview.text())
        self.assertEqual(d.archive_date.dateTime().toString("yyyy-MM-dd"), "2024-02-29")
        d.title_edit.setText("报表")
        d._save()
        todo = a.store.items[-1]
        self.assertEqual(todo["created"], core.dt_str(self.now))
        self.assertEqual(core.group_path(todo), core.group_path(original))
        self.assertEqual(todo["folder_rule"], rule["name"])
        self.assertFalse(todo["deadline"])
        a.config.get("folder_rules", "rules").pop(1)
        d = choose("登记以往工作（选择时间）")
        self.assertTrue(d.time_custom.isChecked())
        self.assertIn("快照", d.folder_mode.currentText())
        d.record_time.setDateTime(QDateTime(self.now))
        self.assertIn("其他分栏", d.group_preview.text())
        d.record_time.setDateTime(QDateTime(self.now.replace(year=2024, month=2, day=20)))
        d.title_edit.setText("凭证")
        d._save()
        self.assertEqual(core.group_path(a.store.items[-1]), core.group_path(original))
        self.assertTrue(a.store.items[-1]["created"].startswith("2024-02-20"))

    def test_group_import_and_special_menus(self):
        a, w = self.app, self.w
        a.create_in_group = main.App.create_in_group.__get__(a)
        a.store.items[0]["created"] = "2023-04-01 08:00"
        for kind in ("recur", "link", "program", "remind"):
            a.store.items.append(core.new_item(kind, "测试"))
        w.refresh()
        layout()

        def choose(key, name):
            with patch.object(main_window, "run_qt", side_effect=lambda m, p: next(
                    act for act in m.actions() if act.text() == name).trigger()):
                w.show_group_menu(QPoint(), key)

        a.add_item = Mock()
        for key, label in (("recur", "添加循环任务"), ("link", "添加网址直达"), ("program", "添加程序直达")):
            choose(key, label)
            a.add_item.assert_called_with(key)
        a.add_reminder = Mock()
        choose("reminder", "添加提醒")
        a.add_reminder.assert_called_once()
        for name in ("甲", "乙"):
            (self.base / name).mkdir()

        def preview(dialog):
            wait_until(dialog.browse.isEnabled)
            self.assertIn("2023年  ›  4月", dialog.tree.topLevelItem(0).text(3))
            self.submit(dialog)

        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.base)), \
                patch.object(main, "run_qt", side_effect=preview):
            choose("m2023_04", "批量导入项目…")
        for it in a.store.items[-2:]:
            self.assertEqual(core.group_path(it), ["2023年", "4月"])
            self.assertTrue(Path(it["folder"]).is_dir())

    def test_rule_groups_preview_and_snapshot(self):
        a = self.app
        sw = self.settings()
        sw.rule_combo.setCurrentIndex(1)
        self.assertIn("财务  ›  2026年  ›  8月", sw.group_preview.text())
        d = editor.ItemEditDialog(self.w, a.t, "record", record_now=False)
        d.folder_mode.setCurrentIndex(d.folder_mode.findData("rule:1"))
        d.title_edit.setText("海报")
        d.record_time.setDateTime(QDateTime(self.now.replace(year=2025, month=10)))
        self.assertIn("财务  ›  2025年  ›  10月  ›  海报", d.group_preview.text())
        d.saved.connect(a._commit_new_item)
        d._save()
        work = a.store.items[-1]
        sw.group_depth.setCurrentIndex(sw.group_depth.findData(2))
        sw.rule_combo.setCurrentIndex(0)
        self.assertEqual(sw.group_depth.currentData(), -1)
        sw.rule_combo.setCurrentIndex(1)
        self.assertEqual(sw.group_depth.currentData(), 2)
        d = editor.ItemEditDialog(self.w, a.t, "todo")
        d.folder_mode.setCurrentIndex(d.folder_mode.findData("rule:1"))
        d.title_edit.setText("短分栏")
        d.saved.connect(a._commit_new_item)
        d._save()
        self.assertEqual(core.group_path(a.store.items[-1]), ["财务", "2026年"])
        a.config.get("folder_rules", "rules").pop(1)
        d = editor.ItemEditDialog(self.w, a.t, "record", work)
        d._save()
        for fmt in ("json", "csv"):
            saved, = core.import_file(core.export_items([work], fmt))
            self.assertEqual(core.group_path(saved), ["财务", "2025年", "10月"])
        path = core.create_bound_folder(work, str(self.base), a.config.get("folder_rules"))
        self.assertEqual(Path(path), self.base / "财务" / "2025年" / "10月" / "海报")

    def test_nested_groups_search_and_sticky(self):
        w, a = self.w, self.app
        for month in (2, 10):
            for n in range(14):
                item = core.new_item("todo", f"海报{month}-{n}")
                item["filing"] = core.make_filing(core.EXAMPLE_FOLDER_RULES[0],
                                                  self.now.date().replace(month=month), item["title"])
                a.store.items.append(item)
        item = core.new_item("todo", "直接显示")
        item["filing"] = core.make_filing({"levels": [{"template": "{name}"}]},
                                          self.now.date(), item["title"])
        a.store.items.append(item)
        w.refresh()
        layout()
        self.assertEqual(w._rows[0].group_key, "root")
        keys = list(w._group_headers)
        key = "g:财务/2026年/10月"
        self.assertLess(keys.index(key), keys.index("g:财务/2026年/2月"))
        w.scroll.verticalScrollBar().setValue(w._group_headers[key].mapTo(w.content, QPoint()).y() + 4)
        layout()
        self.assertEqual(w._sticky_key, key)
        self.assertIn("财务  /  2026年  /  10月", w.sticky.toolTip())
        w.toggle_group("g:财务")
        w.search.setText("海报10-1")
        QTest.qWait(200)
        layout()
        self.assertTrue(w._group_headers[key].container.isVisible())
        w.search.clear()
        layout()
        self.assertFalse(w._group_headers[key].container.isVisible())

    def test_recur_context_details_and_completion(self):
        a = self.app
        a.show_detail = main.App.show_detail.__get__(a)

        def details(menu, _pos):
            next(act for act in menu.actions() if act.text() == "详情").trigger()

        for period in ("long", "day", "week", "month", "quarter", "year"):
            with self.subTest(period=period):
                item = core.new_item("recur", "周期验证", recur={"period": period, "time": "13:00"})
                item["completed_instances"] = ["2025-06-01 09:00"]
                with patch.object(main, "run_qt", side_effect=details):
                    a.item_context_menu(item, QPoint(10, 10))
                layout()
                dialog, = [d for d in self.w.findChildren(editor.DetailDialog) if d.isVisible()]
                texts = [l.text() for l in dialog.findChildren(QLabel)]
                expected = "不提醒" if period == "long" else core.dt_str(core.next_occur(item, self.now))
                self.assertTrue(any(expected in text for text in texts))
                self.assertEqual(dialog.findChild(QListWidget).item(0).text(), "2025-06-01 09:00")
                dialog.close()
                dialog.deleteLater()
                layout()

        item = core.new_item("recur", "每日", recur={"period": "day", "time": "09:00"})
        item["created"] = core.dt_str(self.now - timedelta(days=1))
        a.store.add(item)
        dialog = editor.DetailDialog(self.w, a.t, a.store, item, a.config)
        dialog.show()
        next(b for b in dialog.findChildren(QPushButton) if b.text() == "完成当期任务").click()
        layout()
        self.assertEqual(item["completed_instances"], ["2026-08-05 09:00"])
        self.assertTrue(any("2026-08-06 09:00" in label.text() for label in dialog.findChildren(QLabel)))
        dialog.close()

    def test_compact_start_has_transparency_before_native_corners(self):
        self.w.hide()
        self.w.deleteLater()
        layout()
        a = self.app
        a.config.get("window")["compact"] = True
        states = []
        corners = main_window.apply_window_corners

        def inspect(win, style):
            # winId() 建立原生窗口。离屏图像即便正常，也要检查此前的透明属性。
            states.append(win.testAttribute(Qt.WA_TranslucentBackground))
            corners(win, style)

        with patch.object(main_window, "apply_window_corners", inspect):
            a.win = self.w = w = main.FloatWindow(a)
            layout()
        self.assertTrue(states and all(states))
        w.set_compact(False)
        layout()
        self.assertTrue(w.clock_panel.isVisible())
        mid = (w.panel.geometry().bottom() + w.clock_panel.y()) // 2
        image = w.grab().toImage()
        ratio = image.devicePixelRatio()
        self.assertEqual(image.pixelColor(image.width() // 2, round(mid * ratio)).alpha(), 0)

    def test_hover_matches_items_and_clears_on_leave(self):
        a, w = self.app, self.w
        a.store.items = [core.new_item("todo", str(i)) for i in range(32)]

        def pixel(widget):
            p = widget.mapTo(w, QPoint(widget.width() - 52, widget.height() // 2))
            image = w.grab().toImage()
            scale = image.devicePixelRatio()
            return image.pixelColor(round(p.x() * scale), round(p.y() * scale)).getRgb()

        def hover(widget):
            QTest.mouseMove(w.search, QPoint(14, 12))
            layout()
            before = pixel(widget)
            QTest.mouseMove(getattr(widget, "title", widget))
            layout()
            over = pixel(widget)
            self.assertNotEqual(over, before)
            QTest.mouseMove(w.search, QPoint(12, 12))
            layout()
            self.assertEqual(pixel(widget), before)
            return over

        for palette in ("亮色磨砂", "深色磨砂"):
            a.t.update(theme.DEFAULT_THEMES[palette])
            a.apply_theme("theme")
            w.scroll.verticalScrollBar().setValue(0)
            layout()
            with patch.object(w, "_do_rebuild", wraps=w._do_rebuild) as rebuild:
                row_color = hover(w._rows[0])
                for header in w._group_headers.values():
                    self.assertEqual(hover(header), row_color)
                w.scroll.verticalScrollBar().setValue(110)
                layout()
                self.assertTrue(w.sticky.isVisible())
                hover(w.sticky)
                rebuild.assert_not_called()

    def test_projects_through_restart(self):
        a, w = self.app, self.w
        src = self.root / "历史目录"
        for i in range(50):
            (src / f"项目 {i:02d}").mkdir(parents=True)
        d = self.preview(src)
        d.imported.connect(a.items_changed)
        self.submit(d)
        d.close()
        layout()
        self.assertEqual(len(w._rows), 51)
        w.search.setText("项目")
        QTest.qWait(200)
        bar = w.scroll.verticalScrollBar()
        bar.setValue(bar.maximum() // 2)
        layout()
        self.assertEqual(len([r for r in w._rows if r.isVisible()]), 50)
        self.assertTrue(w.sticky.isVisible())
        self.assertEqual(w._sticky_key, next(r.group_key for r in w._rows
                                            if r.item["title"] == "项目 09"))
        w.set_all_groups(False)
        w.search.clear_button.click()
        layout()
        w.hide()
        other = FakeApp(self.root)
        other.win = main.FloatWindow(other)
        self.addCleanup(other.win.deleteLater)
        self.addCleanup(other.win.hide)
        layout()
        self.assertFalse(any(r.isVisible() for r in other.win._rows))
        other.win.set_all_groups(True)
        layout()
        row = next(r for r in other.win._rows if r.item["title"] == "项目 09")
        self.assertTrue(row.isVisible())
        main.App.open_folder_flow(other, row.item)
        self.start.assert_called_once_with(str(src / "项目 09"))
        self.assertFalse(any(self.base.iterdir()))

    def test_csv_and_json_edit_and_dispatch(self):
        prefs = {"todo_advance_minutes": 15}
        when = core.dt_str(self.now + timedelta(minutes=10))
        for fmt in ("csv", "json"):
            for advance in (None, -1, 0, 5, 15, 45):
                with self.subTest(fmt=fmt, advance=advance):
                    item = core.new_item("todo", "待办", deadline=when, remind_advance=advance)
                    item, = core.import_file(core.export_items([item], fmt))
                    self.assertEqual(item["remind_advance"], advance)
                    d = editor.ItemEditDialog(self.w, self.app.t, "todo", item)
                    d.title_edit.setText("改名")
                    d._save()
                    self.assertEqual(item["remind_advance"], advance)
                    self.assertEqual(bool(due_event(item, self.now, prefs)), advance in (None, 15, 45))
                    self.assertEqual(bool(due_event(item, core.parse_dt(when), prefs)), advance != -1)

    def test_new_todo_inherits_default_and_can_override(self):
        d = editor.ItemEditDialog(self.w, self.app.t, "todo")
        self.assertIsNone(d.advance.currentData())
        d.advance.setCurrentIndex(d.advance.findData(0))
        self.assertEqual(d.advance.currentData(), 0)
        d.close()

    def test_folder_rule_retained_until_folder_is_created(self):
        rule = self.app.config.get("folder_rules", "rules")[1]["name"]
        item = core.new_item("todo", "原名", folder_rule=rule)
        d = editor.ItemEditDialog(self.w, self.app.t, "todo", item)
        d.title_edit.setText("新名")
        d._save()
        self.assertEqual(item["folder_rule"], rule)
        self.assertIsNone(item["folder"])

    def test_year_day_selection_and_leap_year(self):
        item = core.new_item("recur", "年检", recur={"period": "year", "month": 2,
                                                "monthday": 1, "time": "09:00"})
        d = editor.ItemEditDialog(self.w, self.app.t, "recur", item)
        self.assertFalse(d.day_row.isHidden())
        d.monthday.setCurrentText("29")
        d._save()
        self.assertEqual(core.dt_str(core.next_occur(item, self.now)), "2027-02-28 09:00")
        after = self.now.replace(year=2027)
        self.assertEqual(core.dt_str(core.next_occur(item, after)), "2028-02-29 09:00")

    def test_config_write_failure_leaves_original_and_no_temp(self):
        cfg = self.app.config
        cfg.save()
        path = Path(cfg.path)
        before = path.read_bytes()
        with patch.object(core.os, "replace", side_effect=PermissionError("只读")):
            cfg.set("window", "locked", True)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(list(path.parent.glob("*.tmp")))

    def test_no_background_ticks_or_rebuilds_on_compact_switch(self):
        a, w = self.app, self.w
        self.assertTrue(w.clock_panel.isVisible())
        self.assertTrue(w._clock_timer.isActive())
        self.assertIn("font-size:", w.compact_lbl.styleSheet())
        a.config.get("compact_style")["components"] = []
        with patch.object(w, "_do_rebuild", wraps=w._do_rebuild) as rebuild:
            for _ in range(5):
                w.set_compact(True)
                layout()
                self.assertFalse(w._clock_timer.isActive())
                w.set_compact(False)
                layout()
                self.assertTrue(w._clock_timer.isActive())
            rebuild.assert_not_called()
            w.set_compact(True)
            a.store.items.append(core.new_item("todo", "紧凑期间新增"))
            a.items_changed()
            w.set_compact(False)
            layout()
            rebuild.assert_called_once()
            self.assertEqual(len(w._rows), 2)
            self.assertFalse(w._fit_timer.isActive())

    def test_save_reminders_once_without_touching_autostart(self):
        with patch.object(core, "autostart_enabled", return_value=True), \
                patch.object(core, "set_autostart") as startup:
            sw = self.settings()
            sw.todo_advance.setCurrentIndex(sw.todo_advance.findData(30))
            with patch.object(self.app.config, "save", wraps=self.app.config.save) as save:
                sw._save_remind()
                save.assert_called_once()
            startup.assert_not_called()
            self.assertEqual(core.Config(self.app.config.path).get("reminder", "todo_advance_minutes"), 30)

    def test_legacy_theme_and_rules(self):
        a = self.app
        old = {"folder_rules": {"levels": [{"template": "{name}"}]},
               "saved_themes": {"旧配色": {"name": "旧配色", "text": "#234567"}},
               "compact_style": {"text_color": "#345678"},
               "theme": {"diy_bg": {"enabled": True, "components": {
                   "compact": {"color": "#456789", "alpha": 90}}}}}
        Path(a.config.path).write_text(json.dumps(old), encoding="utf-8-sig")
        a.config = core.Config(a.config.path)
        self.assertEqual(a.config.get("folder_rules", "rules")[0]["levels"], old["folder_rules"]["levels"])
        self.assertEqual(a.config.get("compact_style", "text"), "#345678")
        self.assertEqual(a.config.get("compact_style", "diy_bg", "components", "compact", "color"), "#456789")
        self.assertTrue(a.config.get("compact_style", "diy_bg", "enabled"))
        sw = self.settings()
        sw.theme_combo.setCurrentText("旧配色")
        sw._load_theme()
        self.assertEqual(a.t["text"], "#234567")
        self.assertIn("done_text", a.t)
        self.assertEqual(core.Config(a.config.path).get("theme"), a.t)

    def test_partial_theme_from_settings_only(self):
        sw = self.settings()
        self.app.config.get("saved_themes")["局部"] = {"theme_settings": {"text": "#123456"}}
        sw._refresh_theme_combo()
        sw.theme_combo.setCurrentText("局部")
        sw._load_theme()
        self.assertIn("done_text", self.app.t)
        self.assertEqual(sw.t["text"], "#123456")

    def test_compact_urgent_reminder_and_legacy_timer(self):
        a = self.app
        a.config.get("compact_style")["components"] = ["recent"]
        a.store.items = [core.new_item("remind", "接人", remind_time=core.dt_str(
            self.now + timedelta(minutes=1))), core.new_item("todo", "开会",
            deadline=core.dt_str(self.now + timedelta(minutes=2)))]
        self.w.set_compact(True)
        layout()
        self.assertIn("接人", self.w.compact_lbl.text())
        self.assertTrue(self.w._clock_timer.isActive())
        self.w.hide()
        self.assertFalse(self.w._clock_timer.isActive())

    def test_compact_reapply_and_geometry(self):
        a, w = self.app, self.w
        a._rebuild_menu = Mock()
        initial = w.height()
        with patch.object(a.config, "save", wraps=a.config.save) as save:
            main.App.toggle_compact(a, True)
            self.assertEqual(save.call_count, 1)
        w.apply_window_state()
        w.set_compact(False)
        layout()
        self.assertEqual(w.height(), initial)

    def test_overdue_chip_updates_without_rebuild(self):
        self.app.store.items = [core.new_item("remind", "复查", remind_time=core.dt_str(self.now))]
        self.w.refresh()
        chip, = self.w._chips
        self.now += timedelta(minutes=1)
        self.w._tick()
        self.assertIn(self.app.t["high"], chip.lbl.styleSheet())
        self.assertIs(self.w._chips[0], chip)

    def test_drag_retains_widgets_and_saves_once(self):
        a, w = self.app, self.w
        a.store.items = [core.new_item("todo", str(i)) for i in range(50)]
        w.refresh()
        layout()
        original = list(w._rows)
        with patch.object(w, "_do_rebuild", wraps=w._do_rebuild) as rebuilt, \
                patch.object(a.store, "save", wraps=a.store.save) as save:
            w._drag_start(original[0])
            w._drag_end()
            save.assert_not_called()
            w._drag_start(original[0])
            w._drag_move(original[3].mapToGlobal(QPoint(5, original[3].height())))
            w._drag_end()
            layout()
            save.assert_called_once()
            rebuilt.assert_not_called()
        self.assertEqual(w._rows[:4], original[1:4] + original[:1])
        self.assertIs(w._rows[-1], original[-1])
        self.assertEqual(core.DataStore(a.store.path).items, a.store.items)
        self.assertIsNone(w._indicator)

    def test_drag_write_error_restores_order(self):
        a, w = self.app, self.w
        a.store.items = [core.new_item("todo", str(i)) for i in range(3)]
        w.refresh()
        layout()
        with patch.object(a.store, "save", return_value=False):
            w._drag_start(w._rows[0])
            w._drag_move(w._rows[-1].mapToGlobal(QPoint(5, w._rows[-1].height())))
            w._drag_end()
        self.assertEqual([it["order"] for it in a.store.items], [0, 0, 0])
        Toast.show_text.assert_called_once()

    def test_cancel_or_skip_import_does_not_refresh(self):
        a = self.app
        sw = self.settings()
        path = core.export_items(a.store.items)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(path, "")), \
                patch.object(ConfirmDialog, "ask", side_effect=[(False, False), (True, False)]), \
                patch.object(a, "items_changed") as changed:
            sw._import()
            sw._import()
            changed.assert_not_called()

    def test_invalid_import_rejected_before_save(self):
        path = self.root / "数据.json"
        for bad in [dict(tags=[1]), dict(order="foo"), dict(id=[]), dict(created=[]),
                    dict(remind_advance="never"), dict(recur={"period": "week", "weekday": 7}),
                    dict(recur={"period": "day", "time": "27:00"}), dict(recur={"period": "year", "month": 0})]:
            with self.subTest(bad=bad):
                path.write_text(json.dumps([dict(core.new_item("recur", "测试"), **bad)]), encoding="utf-8")
                with self.assertRaises(ValueError):
                    core.import_file(path)

    def test_shared_generated_folder_not_removed(self):
        folder = self.base / "共同目录"
        folder.mkdir()
        one, two = [core.new_item("record", name, folder_source="generated", folder=str(folder))
                    for name in ("甲", "乙")]
        self.assertEqual(core.removable_folders([one], [one, two]), [])
        self.assertEqual(core.removable_folders([one, two], [one, two]), [str(folder)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
