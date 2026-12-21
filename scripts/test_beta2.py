"""主窗交互回归。复用 beta1 的隔离环境和 FakeApp，直接运行本脚本即可。"""
import unittest
from unittest.mock import Mock, patch

from test_beta1 import BetaTest, qt, settle
from qt_compat import QT5
from qt_compat.QtCore import QEvent, QPoint, Qt, QTimer
from qt_compat.QtGui import QContextMenuEvent, QMouseEvent, QWheelEvent
from qt_compat.QtTest import QTest
from qt_compat.QtWidgets import QMenu, QStyle, QStyleOptionSlider

import core
import main
import theme


def drag_to(widget, point):
    if QT5:
        # Qt 5 离屏 QTest.mouseMove 不保留按下的鼠标键。
        qt.sendEvent(widget, QMouseEvent(QEvent.MouseMove, point, widget.mapToGlobal(point),
                                         Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    else:
        QTest.mouseMove(widget, point)


def layout():
    # Qt 分多轮处理内容尺寸、滚动范围及吸顶索引。
    for _ in range(4):
        settle()


class DesktopTest(BetaTest):
    def setUp(self):
        super().setUp()
        a = self.app
        a.config.get("window").update(x=10, y=10, w=340, h=360, user_resized=True)
        theme.apply_desktop_style(qt, a.t)
        a.item_context_menu = main.App.item_context_menu.__get__(a)
        a.reminder_context_menu = main.App.reminder_context_menu.__get__(a)
        a.open_folder_flow = Mock()
        a.open_link = Mock()
        for y, m in ((2026, 11), (2026, 10), (2025, 8)):
            for i in range(12):
                item = core.new_item("todo", f"资料 {y}/{m} 第{i}项")
                item["created"] = f"{y}-{m:02d}-{i+1:02d} 09:00"
                if i == 2:
                    item["tags"] = ["Review"]
                a.store.items.append(item)
        for i in range(12):
            a.store.items.append(core.new_item("recur", f"循环{i}", recur={"period": "long"}))
            a.store.items.append(core.new_item("link", f"网站{i}", url="example.com"))
        a.win = self.w = main.FloatWindow(a)
        self.w.activateWindow()
        self.bar = self.w.scroll.verticalScrollBar()
        layout()

    def offset(self, key):
        return self.w._group_headers[key].mapTo(self.w.content, QPoint()).y()

    def visible_rows(self):
        return [r for r in self.w._rows if r.isVisible()]

    def test_clear_and_restore(self):
        w = self.w
        x = w.search.clear_button
        self.assertFalse(x.isVisible())
        self.bar.setValue(self.offset("m2026_10") + 70)
        start = self.bar.value()
        with patch.object(w, "_do_rebuild", wraps=w._do_rebuild) as rebuild:
            w.search.setText("review")
            QTest.qWait(200)
            self.assertEqual(len(self.visible_rows()), 3)
            self.assertEqual(self.bar.value(), 0)
            self.assertFalse(w.sticky.isVisible())
            w.search.setText("完全不匹配")
            QTest.qWait(200)
            self.assertTrue(w._hint.isVisible())
            self.assertFalse(self.bar.isVisible())
            self.assertTrue(x.isVisible())
            w.search.setText("资料")
            QTest.mouseClick(x, Qt.LeftButton)
            layout()
            self.assertEqual(w.search.text(), "")
            self.assertFalse(x.isVisible())
            self.assertTrue(w.search.hasFocus())
            self.assertFalse(w._search_timer.isActive())
            self.assertEqual(self.bar.value(), start)
            self.assertEqual(w._sticky_key, "m2026_10")
            self.assertEqual(len(self.visible_rows()), 60)
            rebuild.assert_not_called()
        start = w.pos()
        QTest.mousePress(w.search, Qt.LeftButton, pos=QPoint(15, 10))
        drag_to(w.search, QPoint(45, 20))
        QTest.mouseRelease(w.search, Qt.LeftButton, pos=QPoint(45, 20))
        self.assertNotEqual(w.pos(), start)
        self.assertIsNone(w._search_drag)

    def test_sticky_sections_and_resize(self):
        w = self.w
        self.assertFalse(w.sticky.isVisible())
        with patch.object(w, "_do_rebuild", wraps=w._do_rebuild) as rebuild:
            for key, text in (("m2026_11", "2026年  ›  11月"), ("m2026_10", "2026年  ›  10月"),
                              ("m2025_08", "2025年  ›  8月"), ("recur", "循环任务"),
                              ("link", "网址直达"), ("m2026_10", "2026年  ›  10月")):
                self.bar.setValue(self.offset(key) + 36)
                self.assertEqual(w._sticky_key, key)
                self.assertIn(text, w.sticky.text())
                self.assertEqual(w.sticky.y(), 0)
            w.resize(285, 330)
            layout()
            self.assertEqual(w.sticky.width(), w.scroll.viewport().width())
            self.bar.setValue(self.offset("m2025_08") + 48)
            QTest.mouseClick(w.sticky, Qt.LeftButton)
            layout()
            self.assertFalse(w.expanded["m2025_08"])
            self.assertTrue(w._find_group_container("m2025_08").isHidden())
            self.assertFalse(w.sticky.isVisible())
            self.bar.setValue(0)
            self.assertFalse(w.sticky.isVisible())
            rebuild.assert_not_called()

    def test_scrollbar_and_wheel(self):
        w, bar = self.w, self.bar
        old_geo = w.geometry()
        self.assertTrue(bar.isVisible())
        opt = QStyleOptionSlider()
        bar.initStyleOption(opt)
        handle = bar.style().subControlRect(QStyle.CC_ScrollBar, opt,
                                             QStyle.SC_ScrollBarSlider, bar)
        bottom = QPoint(handle.center().x(), bar.height() - 1)
        QTest.mousePress(bar, Qt.LeftButton, pos=handle.center())
        self.assertTrue(bar.isSliderDown())
        drag_to(bar, bottom)
        QTest.mouseRelease(bar, Qt.LeftButton, pos=bottom)
        layout()
        self.assertEqual(bar.value(), bar.maximum())
        self.assertEqual(w._sticky_key, "link")
        self.assertEqual(w.geometry(), old_geo)
        self.assertIsNone(w._resize_dir)
        self.assertIsNone(w._drag_row)
        vp = w.scroll.viewport()
        pos = vp.rect().center()
        wheel = QWheelEvent(pos, vp.mapToGlobal(pos), QPoint(), QPoint(0, 120),
                            Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        qt.sendEvent(vp, wheel)
        self.assertLess(bar.value(), bar.maximum())

    def select_menu(self, widget, text):
        labels = []

        def choose():
            menu = qt.activePopupWidget()
            if isinstance(menu, QMenu):
                labels.extend(a.text() for a in menu.actions())
                for action in menu.actions():
                    if action.text() == text:
                        QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center())
                        break
                menu.close()

        pos = widget.rect().center()
        event = QContextMenuEvent(QContextMenuEvent.Mouse, pos, widget.mapToGlobal(pos))
        QTimer.singleShot(20, choose)
        qt.sendEvent(widget, event)
        layout()
        self.assertIn(text, labels)
        return labels

    def test_menu_persistence_and_reminders(self):
        w, a = self.w, self.app
        a.store.items.append(core.new_item("remind", "出门", remind_time="2026-08-05 13:00"))
        w.refresh()
        layout()
        h = w.height()
        with patch.object(a.config, "save", wraps=a.config.save) as save:
            labels = self.select_menu(w._rows[0].title_lbl, "全部收起")
            self.assertIn("✏ 编辑", labels)
            self.assertNotIn("收起此分栏", labels)
            save.assert_called_once()
        self.assertTrue(w.reminder_panel.isVisible())
        self.assertEqual(w.height(), h)
        self.assertFalse(w.sticky.isVisible())
        self.assertFalse(self.bar.isVisible())
        self.assertFalse(any(w.expanded.values()))
        saved = core.Config(a.config.path).get("window", "expanded")
        self.assertEqual(set(saved), set(w._group_headers))
        self.assertFalse(any(saved.values()))
        self.select_menu(w._group_headers["y2026"].title, "全部展开")
        self.assertTrue(all(w.expanded.values()))
        self.assertEqual(len(self.visible_rows()), 60)
        self.bar.setValue(100)
        self.select_menu(w.sticky, "全部收起")
        self.assertNotIn("展开此分栏", self.select_menu(w.content, "全部展开"))
        self.assertTrue(all(w.expanded.values()))
        self.assertTrue(self.bar.isVisible())
        self.assertEqual(w.height(), h)
        a.open_folder_flow.assert_not_called()
        a.open_link.assert_not_called()
        self.select_menu(w._chips[0].lbl, "全部收起")
        self.assertTrue(w.reminder_panel.isVisible())
        self.assertFalse(any(w.expanded.values()))

    def test_single_group_menu_preserves_siblings_and_children(self):
        w = self.w
        month, year = w._group_headers["m2026_11"], w._group_headers["y2026"]
        before = dict(w.expanded)
        with patch.object(w, "_do_rebuild", wraps=w._do_rebuild) as rebuild:
            labels = self.select_menu(month.title, "收起此分栏")
            self.assertEqual([s for s in labels if s], ["收起此分栏", "全部收起", "全部展开"])
            self.assertEqual(w.expanded, dict(before, m2026_11=False))
            self.assertEqual(len(self.visible_rows()), 48)
            self.select_menu(year, "收起此分栏")
            self.assertEqual(len(self.visible_rows()), 36)
            self.select_menu(year.title, "展开此分栏")
            self.assertEqual(len(self.visible_rows()), 48)
            saved = core.Config(self.app.config.path).get("window", "expanded")
            self.assertEqual(saved, dict(before, m2026_11=False))
            labels = self.select_menu(month, "展开此分栏")
            self.assertNotIn("收起此分栏", labels)
            self.assertEqual(w.expanded, before)
            self.assertEqual(len(self.visible_rows()), 60)
            rebuild.assert_not_called()

    def test_single_group_menu_on_sticky_and_independent_sections(self):
        w = self.w
        before = dict(w.expanded)
        for key in ("m2026_10", "recur", "link"):
            self.bar.setValue(self.offset(key) + 80)
            layout()
            self.assertEqual(w._sticky_key, key)
            self.select_menu(w.sticky, "收起此分栏")
            self.assertEqual(w.expanded, {**before, key: False})
            header = w._group_headers[key]
            self.assertFalse(header.container.isVisible())
            self.assertTrue(w.scroll.viewport().rect().contains(
                header.mapTo(w.scroll.viewport(), header.rect().center())))
            self.select_menu(header.title, "展开此分栏")
            self.assertEqual(w.expanded, before)

    def test_single_group_menu_during_search(self):
        w = self.w
        w.toggle_group("m2026_11")
        before = dict(w.expanded)
        w.search.setText("资料 2026")
        QTest.qWait(200)
        self.assertEqual(len(self.visible_rows()), 24)
        with patch.object(w, "_save_groups") as save:
            self.select_menu(w._group_headers["m2026_11"], "收起此分栏")
            self.assertEqual(len(self.visible_rows()), 12)
            self.select_menu(w._group_headers["m2026_11"], "展开此分栏")
            self.assertEqual(len(self.visible_rows()), 24)
            w.search.clear()
            layout()
            save.assert_not_called()
        self.assertEqual(w.expanded, before)
        self.assertFalse(w._group_headers["m2026_11"].container.isVisible())

    def test_group_state_after_reopen(self):
        a = self.app
        a.store.save()
        for opened in (False, True):
            a.win.set_all_groups(opened)
            a.win.hide()
            a.win.deleteLater()
            layout()
            a.config = core.Config(a.config.path)
            a.store = core.DataStore(a.store.path)
            a.win = self.w = main.FloatWindow(a)
            layout()
            self.assertEqual(len(self.visible_rows()), 60 if opened else 0)
            self.assertTrue(all(value == opened for value in a.win.expanded.values()))
            self.assertEqual(a.win.height(), 360)

    def test_filter_on_collapsed_groups(self):
        w = self.w
        w.set_all_groups(False)
        layout()
        w.search.setText("资料 2025")
        QTest.qWait(200)
        self.assertEqual(len(self.visible_rows()), 12)
        w.search.clear_button.click()
        layout()
        self.assertEqual(len(self.visible_rows()), 0)
        self.assertFalse(any(w.expanded.values()))
        w.search.setText("网站")
        QTest.qWait(200)
        w.set_all_groups(True)
        w.search.clear_button.click()
        layout()
        self.assertEqual(len(self.visible_rows()), 60)
        self.assertEqual(self.bar.value(), 0)

    def test_reorder_while_filtering(self):
        w = self.w
        initial = [r.item["id"] for r in w._rows[:12]]
        for i in (1, 4, 6):
            w._rows[i].item["tags"] = ["重点"]
        w.search.setText("重点")
        QTest.qWait(200)
        first, middle, last = self.visible_rows()
        w._drag_start(first)
        w._drag_move(last.mapToGlobal(QPoint(5, last.height())))
        w._drag_end()
        layout()
        self.assertEqual([r.item["id"] for r in self.visible_rows()],
                         [initial[4], initial[6], initial[1]])
        w.search.clear_button.click()
        layout()
        initial[1], initial[4], initial[6] = initial[4], initial[6], initial[1]
        self.assertEqual([r.item["id"] for r in w._rows[:12]], initial)

    def test_narrow_window_after_font_change(self):
        a, w = self.app, self.w
        w.resize(250, 400)
        a.config.data["theme"] = dict(theme.DEFAULT_THEMES["亮色磨砂"], font_size=17)
        a.apply_theme("theme")
        layout()
        self.bar.setValue(self.offset("m2026_11") + 64)
        layout()
        self.assertIn("11月", w.sticky.text())
        self.assertIn("2026", w.sticky.text())
        self.assertFalse(w._layout_timer.isActive())
        self.assertEqual(self.bar.width(), 12)

    def test_short_list_and_compact_mode(self):
        w = self.w
        w._user_resized = False
        self.app.store.items = self.app.store.items[:3]
        w.refresh()
        layout()
        self.assertFalse(self.bar.isVisible())
        self.assertEqual(self.bar.maximum(), 0)
        w.set_compact(True)
        layout()
        self.assertFalse(w.sticky.isVisible())
        self.assertFalse(self.bar.isVisible())
        w.set_compact(False)
        layout()
        self.assertEqual(len(self.visible_rows()), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
