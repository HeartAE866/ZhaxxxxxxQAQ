"""beta4 文件夹帮助，使用临时配置、示例事项和真实 Qt 事件。"""
import runpy
import shutil
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from test_beta1 import BetaTest, qt, settle
from qt_compat.QtCore import QPoint, Qt
from qt_compat.QtGui import QPixmap
from qt_compat.QtTest import QTest
from qt_compat.QtWidgets import QFileDialog, QLabel, QScrollArea, QWidget

import core
import i18n
import settings
import theme
from folder_help import GUIDES, FolderGuide, HelpButton, Screenshot, screenshot_path
from widgets import ConfirmDialog, Toast


def layout():
    for _ in range(4):
        settle()


class FolderGuideTest(BetaTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(i18n.set_lang, "zh")
        a = self.app
        a.win = QWidget()
        self.root = Path(a.store.path).parent
        a.store.add(core.new_item("record", "原有工作"))
        a.config.set("base_folder", str(self.root / "工作目录"))
        theme.apply_desktop_style(qt, a.t)
        self.open_settings()

    def open_settings(self):
        a = self.app
        if a.settings_win:
            a.settings_win.close()
            a.settings_win.deleteLater()
            layout()
        a.settings_win = self.sw = settings.SettingsWindow(a)
        self.sw.goto_folder_page()
        self.sw.show()
        layout()
        self.scroll = self.sw.pages.currentWidget()
        self.buttons = {b.topic: b for b in self.scroll.findChildren(HelpButton)}

    def show_guide(self, key):
        button = self.buttons[key]
        self.scroll.ensureWidgetVisible(button)
        layout()
        QTest.mouseClick(button, Qt.LeftButton)
        layout()
        g = self.sw.folder_guide
        self.assertTrue(g.isVisible())
        self.assertEqual(g.keys[g.index], key)
        self.assertEqual(g.windowTitle(), button.accessibleName())
        return g

    def test_subtle_icon_preserves_click_target_and_follows_theme(self):
        button = self.buttons["base"]
        self.assertEqual((button.width(), button.height()), (24, 24))
        self.sw.activateWindow()
        self.sw.nav.setFocus()
        QTest.mouseMove(self.sw.nav)
        layout()
        idle = button.grab().toImage()
        button.setFocus(Qt.TabFocusReason)
        layout()
        self.assertTrue(button.hasFocus())
        self.assertNotEqual(button.grab().toImage(), idle)
        QTest.keyClick(button, Qt.Key_Space)
        layout()
        self.assertTrue(self.sw.folder_guide.isVisible())
        self.sw.folder_guide.done_btn.click()
        layout()
        self.sw.t = dict(theme.DEFAULT_THEMES["亮色磨砂"])
        self.sw.setStyleSheet(theme.build_qss(self.sw.t))
        self.sw.panel.set_panel_theme(self.sw.t)
        self.sw.nav.setFocus()
        layout()
        self.assertEqual(button.palette().buttonText().color().name(), self.sw.t["text"])
        hints = self.scroll.findChildren(QLabel, "FolderHint")
        self.assertEqual(len(hints), 3)
        for hint in hints:
            self.assertEqual(hint.palette().windowText().color().name(), self.sw.t["text"])
        QTest.mouseClick(button, Qt.LeftButton, pos=QPoint(2, 2))
        layout()
        self.assertTrue(self.sw.folder_guide.isVisible())

    def test_six_context_buttons_read_only(self):
        self.assertEqual(set(self.buttons), {"base", "import", "rules", "levels", "template", "quick"})
        self.assertIsNone(self.sw.folder_guide)
        before = deepcopy(self.app.config.data)
        files = {p: p.read_bytes() for p in self.root.glob("*.json")}
        with patch.object(QFileDialog, "getExistingDirectory") as dialog, \
                patch.object(core, "open_folder") as open_folder, \
                patch.object(self.app.config, "save") as save:
            for key, button in self.buttons.items():
                self.assertTrue(button.toolTip())
                self.assertEqual(button.text(), "?")
                self.assertFalse(button.autoDefault())
                g = self.show_guide(key)
                self.assertFalse(g.isModal())
                self.assertEqual(len(self.sw.findChildren(FolderGuide)), 1)
                shots = g.scroll.widget().findChildren(Screenshot)
                self.assertEqual(len(shots), 2 if key in ("rules", "quick") else 1)
                self.assertEqual(len(g.scroll.widget().findChildren(QLabel, "GuideNumber")), 3)
                self.assertTrue(all(not s.image.isNull() for s in shots))
            save.assert_not_called()
            dialog.assert_not_called()
            open_folder.assert_not_called()
        self.assertEqual(self.app.config.data, before)
        self.assertFalse((self.root / "工作目录").exists())
        self.assertEqual({p: p.read_bytes() for p in self.root.glob("*.json")}, files)

    def test_navigation_and_close(self):
        g = self.show_guide("base")
        self.assertFalse(g.previous.isEnabled())
        for i in range(1, 6):
            QTest.mouseClick(g.next, Qt.LeftButton)
            layout()
            self.assertEqual(g.index, i)
            self.assertEqual(g.scroll.verticalScrollBar().value(), 0)
        self.assertFalse(g.next.isEnabled())
        QTest.mouseClick(g.previous, Qt.LeftButton)
        self.assertEqual(g.index, 4)
        QTest.mouseClick(g.done_btn, Qt.LeftButton)
        self.assertFalse(g.isVisible())
        self.assertIs(g, self.show_guide("rules"))
        QTest.keyClick(g, Qt.Key_Escape)
        self.assertFalse(g.isVisible())
        self.assertTrue(self.sw.isVisible())
        self.show_guide("template")
        self.sw.close()
        self.assertFalse(g.isVisible())

    def test_enlarge_and_return(self):
        g = self.show_guide("quick")
        for shot in g.scroll.widget().findChildren(Screenshot):
            QTest.mouseClick(shot, Qt.LeftButton)
            layout()
            zoom = qt.activeModalWidget()
            self.assertIsNotNone(zoom)
            self.assertEqual(zoom.parentWidget(), g)
            area = zoom.findChild(QScrollArea)
            self.assertEqual(area.widget().pixmap().size(), shot.image.size())
            self.assertGreater(area.widget().width(), shot.width())
            self.assertLessEqual(zoom.width(), g.screen().availableGeometry().width())
            QTest.keyClick(zoom, Qt.Key_Escape)
            layout()
            self.assertIsNone(qt.activeModalWidget())
            self.assertTrue(g.isVisible())
            self.assertEqual(g.keys[g.index], "quick")

    def test_two_languages_and_both_themes(self):
        for lang in ("zh", "en"):
            i18n.set_lang(lang)
            for preset in ("深色磨砂", "亮色磨砂"):
                self.app.config.data["theme_settings"] = dict(theme.DEFAULT_THEMES[preset])
                self.open_settings()
                for key, topic in GUIDES[lang].items():
                    g = self.show_guide(key)
                    self.assertEqual(g.windowTitle(), topic.title)
                    shots = g.scroll.widget().findChildren(Screenshot)
                    names = [key] + ([key + "_bind"] if key in ("rules", "quick") else [])
                    self.assertEqual(len(shots), len(names))
                    for name, shot in zip(names, shots):
                        original = QPixmap(str(screenshot_path(name, self.app.settings_win.t)))
                        self.assertGreater(original.width(), 1100)
                        self.assertEqual(original.toImage(), shot.image.toImage())
                        self.assertEqual(shot.height(), shot.heightForWidth(shot.width()))

    def test_small_window_large_font_and_manual_resize(self):
        i18n.set_lang("en")
        self.app.config.data["theme_settings"] = dict(theme.DEFAULT_THEMES["亮色磨砂"], font_size=17)
        self.open_settings()
        g = self.show_guide("import")
        g.resize(505, 360)
        g._on_resize_end(None)
        layout()
        self.assertGreater(g.scroll.verticalScrollBar().maximum(), 0)
        g.scroll.verticalScrollBar().setValue(g.scroll.verticalScrollBar().maximum())
        for topic in self.buttons:
            self.show_guide(topic)
            self.assertEqual(g.height(), 360)
            self.assertEqual(g.scroll.horizontalScrollBar().maximum(), 0)
            self.assertEqual(g.scroll.verticalScrollBar().value(), 0)
            self.assertTrue(g.done_btn.isVisible())
            for shot in g.scroll.widget().findChildren(Screenshot):
                self.assertEqual(shot.height(), shot.heightForWidth(shot.width()))

    def test_resource_fallback_keeps_instructions(self):
        with patch.object(core, "RES_DIR", str(self.root / "missing")):
            g = self.show_guide("base")
            self.assertFalse(g.findChildren(Screenshot))
            labels = [label.text() for label in g.findChildren(QLabel)]
            for step in GUIDES["zh"]["base"].steps:
                self.assertIn(step, labels)
        self.assertTrue(self.show_guide("base").findChildren(Screenshot))

    def test_packaged_resource_layout(self):
        for mode in ("安装目录", "便携 版本"):
            home = self.root / mode
            bundle = home / "_internal"
            shutil.copytree(Path(core.RES_DIR) / "folder_help", bundle / "resources" / "folder_help")
            if mode == "安装目录":
                (home / "installed.txt").touch()
            with patch.object(sys, "frozen", True, create=True), \
                    patch.object(sys, "_MEIPASS", str(bundle), create=True), \
                    patch.object(sys, "executable", str(home / "ZhaxxxxxxQAQ.exe")):
                paths = runpy.run_path(core.__file__)
            self.assertEqual(Path(paths["RES_DIR"]), bundle / "resources")
            with patch.object(core, "RES_DIR", paths["RES_DIR"]):
                self.assertEqual(len(list(Path(core.RES_DIR).rglob("*.png"))), 32)
                for key in self.buttons:
                    g = self.show_guide(key)
                    self.assertTrue(g.scroll.widget().findChildren(Screenshot))

    def test_rule_selection_preview_and_order(self):
        w = self.sw
        w.rule_combo.setCurrentIndex(1)
        self.assertEqual(len(w._rule_levels), 4)
        w._add_rule()
        self.assertEqual(len(w._rule_levels), 3)
        edit = w.rule_tree.itemWidget(w._rule_items[2], 1)
        edit.setText("{M}.{D}-{name}")
        self.assertEqual(w._rule_items[2].text(2), "8.5-春季海报")
        w.rule_tree.setCurrentItem(w._rule_items[2])
        w._move_rule_level(-1)
        self.assertEqual(w._selected_rule_index(), 0)
        self.assertEqual(w._rule_items[1].text(2), "8.5-春季海报")
        with patch.object(ConfirmDialog, "ask", return_value=(True, False)):
            w._delete_rule()
        self.assertEqual(w._rule_levels, core.DEFAULT_FOLDER_RULES)
        w._add_rule_level()
        self.assertEqual(w._selected_rule_index(), 3)
        while len(w._rule_levels) > 1:
            w.rule_tree.setCurrentItem(w._rule_items[1])
            w._remove_rule_level()
        w.rule_tree.setCurrentItem(w._rule_items[1])
        with patch.object(Toast, "show_text") as tip:
            w._remove_rule_level()
            tip.assert_called_once()
        self.assertEqual(len(w._rule_levels), 1)

    def test_remove_multiple_keeps_folders(self):
        a, w = self.app, self.sw
        names = ["常用素材", "参考图"]
        for name in names:
            p = Path(core.ensure_custom_folder(a.config.get("base_folder"), name))
            (p / "原稿.txt").write_text(name, encoding="utf-8")
        a.config.set("custom_folders", names)
        w._reload_folder_list()
        w.folder_list.selectAll()
        with patch.object(ConfirmDialog, "ask", return_value=(True, False)), \
                patch.object(Toast, "show_text"):
            w._remove_custom_folders()
        self.assertEqual(a.config.get("custom_folders"), [])
        for name in names:
            p = Path(a.config.get("base_folder")) / name / "原稿.txt"
            self.assertEqual(p.read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
