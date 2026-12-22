"""Qt 5 和 Qt 6 共用的界面图标回归，数据均来自临时目录。"""
import re
import unittest
from unittest.mock import Mock, patch

from test_beta1 import BetaTest, qt
from test_beta2 import layout
from qt_compat.QtCore import QPoint, QSize, Qt
from qt_compat.QtTest import QTest
from qt_compat.QtWidgets import QComboBox, QPushButton
import core
import i18n
import icons
import main
import settings
import theme
from main_window import TargetButton
from widgets import ComboBox


GLYPH = re.compile(r"[\U0001F000-\U0001FFFF\u2600-\u27ff≡＋▲▼▶↻↩]")


class VectorTest(unittest.TestCase):
    def test_shape_rasterization(self):
        for name, path in icons.PATHS.items():
            self.assertFalse(path.isEmpty(), name)
            for size in (16, 20, 24, 32):
                with self.subTest(name=name, size=size):
                    pm = icons.icon(name, "#336699").pixmap(size, size)
                    self.assertFalse(pm.isNull())
                    image = pm.toImage()
                    pixels = [image.pixelColor(x, y) for x in range(image.width())
                              for y in range(image.height())]
                    self.assertTrue(any(p.alpha() > 160 for p in pixels))
                    self.assertTrue(any(not p.alpha() for p in pixels))


class InterfaceTest(BetaTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(i18n.set_lang, "zh")
        a = self.app
        a.config.get("window").update(x=5, y=5, w=310, h=400, user_resized=True)
        for kind in ("todo", "link", "program"):
            a.store.items.append(core.new_item(kind, "测试" + kind))
        a.open_folder_flow, a.open_link, a.open_program = Mock(), Mock(), Mock()
        theme.apply_desktop_style(qt, a.t)
        a.win = main.FloatWindow(a)
        a.win.show()
        layout()

    def test_targets_aligned_and_clickable(self):
        a = self.app
        actions = {"todo": ("folder", a.open_folder_flow), "program": ("play", a.open_program),
                   "link": ("globe", a.open_link)}
        self.assertEqual(len(a.win._rows), len(actions))
        centers = []
        for row in a.win._rows:
            name, callback = actions[row.item["type"]]
            btn = row.findChild(TargetButton)
            self.assertEqual(btn.symbol, name)
            self.assertEqual(btn.size(), QSize(24, 24))
            self.assertTrue(btn.accessibleName())
            centers.append(btn.mapTo(a.win, btn.rect().center()).x())
            self.assertLessEqual(abs(row.rect().center().y() - btn.geometry().center().y()), 1)
            QTest.mouseClick(btn, Qt.LeftButton, pos=QPoint(2, 2))
            callback.assert_called_once_with(row.item)
        self.assertEqual(len(set(centers)), 1)

    def test_search_margins_and_menu_text(self):
        w = self.app.win
        field = w.search
        for text in ("图标", "", "search"):
            field.setText(text)
            self.assertGreaterEqual(field.textMargins().left(), 16)
            self.assertEqual(field.textMargins().right(), 20 if text else 0)
        self.assertNotRegex(field.placeholderText(), GLYPH)
        self.assertFalse(w.btn_huo.icon().isNull())
        for language in ("zh", "en"):
            i18n.set_lang(language)
            with patch.object(main, "run_qt") as show:
                main.App.quick_record_menu(self.app)
                actions = [a for a in show.call_args.args[0].actions() if not a.isSeparator()]
                self.assertGreaterEqual(len(actions), 6)
                for action in actions:
                    self.assertFalse(action.icon().isNull(), action.text())
                    self.assertNotRegex(action.text(), GLYPH)

    def test_settings_theme_and_folder_navigation(self):
        a = self.app
        a.settings_win = sw = settings.SettingsWindow(a)
        sw.show()
        sw.goto_folder_page()
        layout()
        self.assertEqual(sw.nav.currentItem().text(), "文件夹")
        for i in range(sw.nav.count()):
            self.assertFalse(sw.nav.item(i).icon().isNull())
            self.assertNotRegex(sw.nav.item(i).text(), GLYPH)
        for button in sw.findChildren(QPushButton):
            self.assertNotRegex(button.text(), GLYPH)
        for combo in sw.findChildren(QComboBox):
            self.assertIsInstance(combo, ComboBox)
        key = sw.nav.item(0).icon().cacheKey()
        button = next(b for b in sw.findChildren(icons.IconButton) if b.text() == "添加层级")
        before = button.icon().cacheKey()
        a.config.data["theme_settings"] = dict(theme.DEFAULT_THEMES["亮色磨砂"])
        a.apply_theme("theme_settings")
        layout()
        self.assertNotEqual(key, sw.nav.item(0).icon().cacheKey())
        self.assertNotEqual(before, button.icon().cacheKey())
        self.assertTrue(sw.rb_settings_theme.isChecked())


if __name__ == "__main__":
    unittest.main()
