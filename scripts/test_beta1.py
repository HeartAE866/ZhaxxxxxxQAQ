"""v1.4.0-beta1 回归。单独运行本文件，所有数据和日志位于临时副本。"""
import atexit
import logging
import os
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
_tmp = tempfile.TemporaryDirectory()
root = Path(_tmp.name)
src = Path(__file__).resolve().parents[1]
shutil.copytree(src / "app", root / "app", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(src / "resources", root / "resources")
sys.path.insert(0, str(root / "app"))

from qt_compat.QtCore import QCoreApplication, QEvent, Qt
from qt_compat.QtTest import QTest
from qt_compat.QtWidgets import QApplication, QPushButton, QWidget

import core
import i18n
import main
import settings
import theme
import updater
from editor import ReminderDialog

atexit.register(logging.shutdown)

qt = QApplication([])
qt.setQuitOnLastWindowClosed(False)
i18n.set_lang("zh")


def settle():
    qt.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    qt.processEvents()


class FakeApp:
    apply_theme = main.App.apply_theme
    refresh_priorities = main.App.refresh_priorities
    check_reminders = main.App.check_reminders
    items_changed = main.App.items_changed

    def __init__(self, folder):
        self.config = core.Config(os.path.join(folder, "c.json"))
        self.store = core.DataStore(os.path.join(folder, "d.json"))
        self.qapp = qt
        self.tray = Mock()
        self.t = self.config.get("theme")
        self.settings_win = None


class BetaTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(folder.cleanup)
        self.app = FakeApp(folder.name)
        self.now = datetime(2026, 8, 5, 12)
        clock = patch.object(core, "now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def tearDown(self):
        if self.app.settings_win:
            self.app.settings_win.close()
            self.app.settings_win.deleteLater()
        self.app.win.hide()
        self.app.win.deleteLater()
        settle()


class ReminderTest(BetaTest):
    def setUp(self):
        super().setUp()
        a = self.app
        a.win = QWidget()
        a.win.refresh = Mock()
        a.win.highlight_id = None
        a.reminders = main.ReminderQueue(a)

    def add(self, kind="remind", **kw):
        if kind == "remind":
            kw.setdefault("remind_time", core.dt_str(self.now))
        item = core.new_item(kind, f"事项 {len(self.app.store.items)}", **kw)
        self.app.store.items.append(item)
        return item

    def dialogs(self):
        settle()
        return self.app.win.findChildren(ReminderDialog)

    def dialog(self):
        dialogs = self.dialogs()
        self.assertEqual(len(dialogs), 1)
        self.assertTrue(dialogs[0].isVisible())
        self.assertFalse(dialogs[0].isModal())
        return dialogs[0]

    def click(self, text):
        btn = next(b for b in self.dialog().findChildren(QPushButton) if b.text() == text)
        QTest.mouseClick(btn, Qt.LeftButton)
        settle()

    def test_repeated_ticks_and_system_close(self):
        item = self.add()
        for _ in range(100):
            self.app.check_reminders()
            self.now += timedelta(seconds=20)
        self.assertEqual(self.app.tray.showMessage.call_count, 1)
        self.dialog().close()
        self.app.check_reminders()
        self.assertEqual(self.dialogs(), [])
        self.assertEqual(item["notified_for"], item["remind_time"])
        self.assertFalse(item["done"])
        self.assertIsNone(self.app.win.highlight_id)

    def test_batch_done_snooze_close(self):
        a = self.app
        one = self.add()
        todo = self.add("todo", deadline=core.dt_str(self.now))
        other = self.add()
        muted = self.add("todo", deadline=core.dt_str(self.now), remind_advance=-1)
        a.check_reminders()
        self.assertIn("3", self.dialog().title_label.text())
        self.click("完成")
        self.assertTrue(one["done"])
        self.click("5分钟后")
        self.assertFalse(todo["done"])
        QTest.keyClick(self.dialog(), Qt.Key_Escape)
        self.assertEqual(other["notified_for"], other["remind_time"])
        self.now += timedelta(minutes=4)
        a.check_reminders()
        self.assertEqual(self.dialogs(), [])
        self.now += timedelta(minutes=1)
        a.check_reminders()
        self.click("完成")
        self.assertTrue(todo["done"])
        self.assertIsNone(muted["notified_for"])
        self.assertEqual(self.dialogs(), [])

    def test_close_batch_and_stale_events(self):
        a = self.app
        items = [self.add() for _ in range(8)]
        a.check_reminders()
        a.store.items.remove(items[0])
        items[1]["remind_time"] = "2026-08-06 10:00"
        a.check_reminders()
        self.assertIn("6", self.dialog().title_label.text())
        self.click("全部关闭")
        a.check_reminders()
        self.assertEqual(self.dialogs(), [])
        self.assertTrue(all(not it["done"] for it in items))
        self.assertTrue(all(it["notified_for"] is None for it in items[:2]))
        self.assertTrue(all(it["notified_for"] for it in items[2:]))
        self.now += timedelta(days=1)
        a.check_reminders()
        items[1]["remind_time"] = "2026-08-07 10:00"
        self.click("完成")
        self.assertFalse(items[1]["done"])
        self.assertEqual(self.dialogs(), [])

    def test_resume_many_and_disable(self):
        a = self.app
        items = [self.add() for _ in range(100)]
        self.now += timedelta(hours=9)
        for _ in range(100):
            a.check_reminders()
        first = self.dialog()
        self.assertIn("100", first.title_label.text())
        a.tray.showMessage.assert_called_once()
        a.store.items.pop(0)
        a.items_changed()
        self.assertIs(self.dialog(), first)
        self.assertEqual(first.name.text(), items[1]["title"])
        a.config.set("reminder", "remind_enabled", False)
        a.reminders.reconcile()
        self.assertEqual(self.dialogs(), [])
        a.config.set("reminder", "remind_enabled", True)
        a.check_reminders()
        self.click("全部关闭")
        self.assertEqual(self.dialogs(), [])
        saved = core.DataStore(a.store.path).items
        self.assertEqual(len(saved), 99)
        self.assertTrue(all(i["notified_for"] == i["remind_time"] and not i["done"]
                            for i in saved))

    def test_recurring_rollover_and_reschedule(self):
        a = self.app
        task = self.add("recur", recur={"period": "day", "time": "12:00"})
        a.check_reminders()
        self.now += timedelta(days=1)
        self.click("完成")
        self.assertNotIn("2026-08-06 12:00", task["completed_instances"])
        a.check_reminders()
        self.click("完成")
        self.assertIn("2026-08-06 12:00", task["completed_instances"])
        item = self.add()
        a.check_reminders()
        self.click("5分钟后")
        item["remind_time"] = "2026-08-06 12:01"
        self.now += timedelta(minutes=1)
        a.check_reminders()
        self.click("关闭")
        self.assertEqual(self.dialogs(), [])


class ThemeTest(BetaTest):
    def setUp(self):
        super().setUp()
        a = self.app
        a.t.update(font_size=14, bg_alpha=207)
        a.config.get("theme_settings").update(font_size=11, radius=17)
        a.config.get("compact_style", "diy_bg")["enabled"] = True
        a.store.items = [core.new_item("todo", str(i)) for i in range(15)]
        theme.apply_desktop_style(qt, a.t)
        a.win = main.FloatWindow(a)
        a.settings_win = self.sw = settings.SettingsWindow(a)
        self.sw.show()
        settle()

    def test_switch_read_only(self):
        a, sw = self.app, self.sw
        keys = ("theme", "theme_settings", "compact_style", "saved_themes")
        before = {k: deepcopy(a.config.get(k)) for k in keys}
        with patch.object(a, "apply_theme", wraps=a.apply_theme) as apply:
            for _ in range(50):
                for button in (sw.rb_compact_theme, sw.rb_main_theme, sw.rb_settings_theme):
                    button.click()
                    settle()
            QTest.qWait(230)
            self.assertEqual({k: a.config.get(k) for k in keys}, before)
            apply.assert_not_called()
        self.assertEqual(sw.font_size_lbl.text(), "11")
        self.assertEqual(sw.rb_main_theme.font().pointSize(), 11)
        self.assertEqual(sw._color_btns["bg"][1].font().pointSize(), 11)

    def test_drag_switch_close(self):
        a, sw = self.app, self.sw
        sw.rb_main_theme.click()
        settle()
        with patch.object(a.win, "_do_rebuild", wraps=a.win._do_rebuild) as rebuild:
            for n in range(10, 19):
                sw.font_size.setValue(n)
            sw.rb_compact_theme.click()
            settle()
            self.assertEqual(a.win._rows[0].title_lbl.font().pointSize(), 18)
            self.assertEqual(sw.font_size.value(), 0)
            self.assertEqual(sw.font_size_lbl.text(), "0")
            sw.font_size.setValue(15)
            sw._compact_boxes[0][0].click()
            sw.rb_settings_theme.click()
            sw.radius_slider.setValue(7)
            sw.close()
            settle()
            rebuild.assert_not_called()
        cfg = core.Config(a.config.path)
        self.assertEqual(cfg.get("theme", "font_size"), 18)
        self.assertEqual(cfg.get("theme_settings", "radius"), 7)
        self.assertEqual(cfg.get("compact_style", "font_size"), 15)
        self.assertEqual(cfg.get("compact_style", "font_family"), "")
        self.assertNotIn("clock", cfg.get("compact_style", "components"))

    def test_style_updates_in_place(self):
        a, sw = self.app, self.sw
        original_row = a.win._rows[0]
        sw.rb_main_theme.click()
        sw.font_size.setValue(17)
        sw.alpha_slider.setValue(50)
        sw.radius_slider.setValue(0)
        QTest.qWait(200)
        self.assertEqual(a.win.panel._bg_radius, 0)
        self.assertEqual(a.win.panel._panel_fill.alpha(), 128)
        self.assertEqual(original_row.title_lbl.font().pointSize(), 17)
        self.assertEqual(sw.rb_main_theme.font().pointSize(), 11)
        sw.rb_settings_theme.click()
        sw.font_size.setValue(12)
        sw.alpha_slider.setValue(30)
        sw.rb_compact_theme.click()
        settle()
        self.assertEqual(sw.panel._panel_fill.alpha(), 76)
        self.assertEqual(sw.rb_main_theme.font().pointSize(), 12)
        self.assertEqual(sw._color_btns["bg"][1].font().pointSize(), 12)
        self.assertEqual(a.win.compact_lbl.font().pointSize(), 17)
        self.assertIs(a.win._rows[0], original_row)
        self.assertEqual(original_row.title_lbl.font().pointSize(), 17)
        sw.font_size.setValue(16)
        sw.rb_main_theme.click()
        sw.font_size.setValue(13)
        QTest.qWait(200)
        self.assertEqual(a.win.compact_lbl.font().pointSize(), 16)
        self.assertEqual(original_row.title_lbl.font().pointSize(), 13)


class VersionTest(unittest.TestCase):
    def test_beta_precedes_release(self):
        versions = ["v1.3.0", "1.4.0-beta1", "v1.4.0-beta2", "1.4.0-rc1", "1.4.0"]
        keys = [updater.version_tuple(v) for v in versions]
        self.assertTrue(all(a < b for a, b in zip(keys, keys[1:])))
        self.assertEqual(updater.changelog_versions("1.4.2-RC1")[0], "1.4.1")
        self.assertEqual(updater.changelog_versions("1.4.1")[0], "1.4.1")
        self.assertIn(core.APP_VERSION.split("-")[0], updater.CHANGELOGS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
