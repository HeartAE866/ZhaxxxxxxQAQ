"""Win+D 常驻桌面回归。离屏验证层级、宿主重建与应用生命周期。"""
import unittest
from unittest.mock import Mock, patch

from test_beta1 import BetaTest, qt, settle
from qt_compat.QtWidgets import QWidget
import core
import desktop
import main
from widgets import styled_menu
from hotkeys import HotkeyPoller


class ShortcutTest(unittest.TestCase):
    def test_only_plain_win_d_requests_a_transition(self):
        with patch.object(HotkeyPoller, "_install_hook", return_value=False):
            hk = HotkeyPoller()
        self.addCleanup(hk.shutdown)
        pressed = set()
        hk._u32 = Mock()
        hk._u32.GetAsyncKeyState.side_effect = lambda k: 0x8000 if k in pressed else 0
        seen = []
        hk.desktop_requested.connect(lambda: seen.append(1))
        for keys in ((), (91, 17), (92, 16), (91, 18), (91,), (92,)):
            pressed.clear()
            pressed.update(keys)
            hk._key_down(68)
            hk._key_down(68)
            hk._key_up(68)
        self.assertEqual(len(seen), 2)


class PositionTest(unittest.TestCase):
    def setUp(self):
        self.api = desktop.WindowsDesktop()
        self.u = self.api.user = Mock()
        self.u.GetShellWindow.return_value = 100
        self.u.FindWindowExW.return_value = 101
        self.u.IsWindowVisible.return_value = True
        self.u.IsIconic.return_value = False
        self.u.GetWindowLongW.return_value = 0
        self.hwnd = 0x100000012

    def test_desktop_and_restore_do_not_activate_or_move(self):
        self.u.GetWindow.side_effect = [42, self.hwnd, 43]
        self.api.sync(self.hwnd)
        self.api.sync(self.hwnd)
        self.api.sync(self.hwnd)
        calls = self.u.SetWindowPos.call_args_list
        self.assertEqual([args[0][1] for args in calls], [42, 43])
        for args, _ in calls:
            self.assertEqual(args[0], self.hwnd)
            self.assertEqual(args[-1] & 0x13, 0x13)
            self.assertFalse(args[-1] & 0x40)  # 不强制显示隐藏的主窗口

    def test_never_borrow_topmost(self):
        self.u.GetWindow.return_value = 22
        self.u.GetWindowLongW.return_value = 8
        self.api.sync(self.hwnd)
        self.assertEqual(self.u.SetWindowPos.call_args.args[1], 0)

    def test_temporary_layer_does_not_override_user_topmost(self):
        self.u.GetWindowLongW.return_value = 8
        self.assertFalse(self.api.protect(self.hwnd))
        self.u.SetWindowPos.assert_not_called()
        self.u.GetWindowLongW.return_value = 0
        self.assertTrue(self.api.protect(self.hwnd))
        self.api.release(self.hwnd)
        self.assertEqual([c.args[1] for c in self.u.SetWindowPos.call_args_list], [-1, -2])
        for call in self.u.SetWindowPos.call_args_list:
            self.assertTrue(call.args[-1] & 0x10)

    def test_hidden_minimized_and_missing_shell(self):
        self.u.IsWindowVisible.return_value = False
        self.api.sync(self.hwnd)
        self.u.IsWindowVisible.return_value = True
        self.u.IsIconic.return_value = True
        self.api.sync(self.hwnd)
        self.u.IsIconic.return_value = False
        self.u.GetShellWindow.return_value = None
        self.api.sync(self.hwnd)
        self.u.SetWindowPos.assert_not_called()

    def test_explorer_rebuilt_and_foreign_worker_ignored(self):
        self.u.GetShellWindow.side_effect = [100, None, 200]
        self.u.FindWindowExW.side_effect = [101, None, 400, 500, 501]
        self.api._owner_pid = Mock(side_effect=[80, 42, 80])
        self.u.GetWindow.return_value = 42
        for _ in range(3):
            self.api.sync(self.hwnd)
        self.assertEqual([c.args[0] for c in self.u.GetWindow.call_args_list], [100, 500])
        self.assertEqual(self.u.SetWindowPos.call_count, 2)


class DesktopTest(BetaTest):
    def setUp(self):
        super().setUp()
        a = self.app
        a.win = QWidget()
        a.win.show()
        a.win.save_geometry = Mock()
        a.win.apply_window_state = Mock()
        a.menu = styled_menu(a.win)
        for name in ("toggle_visible", "quick_record_menu", "toggle_compact", "set_locked",
                     "set_click_through", "show_settings", "restart", "quit"):
            setattr(a, name, Mock())
        for name in ("_sync_desktop", "_rebuild_menu", "set_topmost", "set_desktop_resident"):
            setattr(a, name, getattr(main.App, name).__get__(a))
        self.api = Mock()
        self.api.watch.return_value = 26
        self.api.desktop_active.return_value = False
        self.api.desktop_raised.return_value = False
        self.api.exposed.return_value = True
        self.api.protect.return_value = True
        a.desktop = self.layer = desktop.DesktopResident(a.win, self.api)
        a._sync_desktop()
        a._rebuild_menu()
        settle()

    def tearDown(self):
        self.layer.shutdown()
        super().tearDown()

    def menu_entry(self):
        return next(action for action in self.app.menu.actions() if action.text() == "常驻桌面")

    def test_repeat_events_coalesce_and_hook_removed_on_shutdown(self):
        self.api.sync.reset_mock()
        callback = self.api.watch.call_args.args[0]
        for _ in range(50):
            callback(26, 3, 202, 0, 0, 0, 0)
        self.api.sync.assert_not_called()
        settle()
        self.api.sync.assert_called_once_with(int(self.app.win.winId()))
        self.layer.shutdown()
        callback(26, 3, 202, 0, 0, 0, 0)
        settle()
        self.api.unwatch.assert_called_once_with(26)
        self.assertFalse(any(t.isActive() for t in (self.layer.guard, self.layer.settled,
                                                     self.layer.pending)))
        self.assertEqual(self.api.sync.call_count, 1)

    def test_hide_then_show(self):
        self.app.win.hide()
        self.api.sync.reset_mock()
        self.layer.sync()
        self.api.sync.assert_not_called()
        self.api.unwatch.assert_called_once_with(26)
        self.app.win.show()
        settle()
        self.assertTrue(self.layer.guard.isActive())
        self.assertEqual(self.api.watch.call_count, 2)
        self.api.sync.assert_called()

    def test_checkable_preference_saved_and_restored(self):
        self.assertTrue(self.menu_entry().isChecked())
        self.menu_entry().trigger()
        self.assertFalse(self.layer.enabled)
        self.api.place.assert_called_once_with(int(self.app.win.winId()), 1)
        self.assertFalse(core.Config(self.app.config.path).get("window", "desktop_resident"))
        self.app.set_topmost(True)
        self.app.set_topmost(False)
        self.assertFalse(self.menu_entry().isChecked())
        self.menu_entry().trigger()
        self.assertTrue(self.layer.enabled)

    def test_topmost_overrides_without_changing_preference_or_visibility(self):
        self.app.win.hide()
        self.app.set_topmost(True)
        self.assertFalse(self.menu_entry().isEnabled())
        self.assertFalse(self.layer.enabled)
        self.app.set_topmost(False)
        self.app.win.apply_window_state.assert_called_with(show=False)
        self.assertTrue(self.menu_entry().isChecked())
        self.assertTrue(self.layer.enabled)
        self.assertFalse(self.layer.guard.isActive())

    def test_hook_failure_uses_timer(self):
        self.layer.enable(False)
        self.api.watch.return_value = None
        self.layer.enable(True)
        self.assertTrue(self.layer.guard.isActive())
        self.assertEqual(self.layer.guard.interval(), 250)
        self.layer.guard.timeout.emit()
        self.api.sync.assert_called()

    def test_exposed_protected_before_foreground_and_released_on_timeout(self):
        self.api.sync.reset_mock()
        self.layer.prepare_switch()
        self.api.protect.assert_called_once()
        self.layer.sync()
        self.api.desktop_active.return_value = True
        self.layer.sync()
        self.api.sync.assert_not_called()
        self.assertTrue(self.layer.restore.isActive())
        self.layer._finish_switch()
        self.api.release.assert_called_once()
        self.api.sync.assert_called_once()
        self.assertFalse(self.layer.restore.isActive())

    def test_occluded_waits_for_desktop_and_releases_early_for_other_app(self):
        self.api.exposed.return_value = False
        self.layer.prepare_switch()
        self.layer._check_switch()
        self.api.protect.assert_not_called()
        self.api.desktop_active.return_value = True
        self.layer.sync()
        self.api.protect.assert_called_once()
        self.assertFalse(self.layer.transition.isActive())
        self.api.desktop_active.return_value = False
        self.layer.sync()
        self.api.release.assert_called_once()
        self.assertFalse(self.layer.restore.isActive())

    def test_rapid_restore_hide_and_mode_changes_clear_protection(self):
        self.layer.prepare_switch()
        self.api.desktop_raised.return_value = True
        self.layer.prepare_switch()
        self.api.release.assert_called_once()
        self.api.protect.assert_called_once()
        self.api.desktop_raised.return_value = False
        self.layer.prepare_switch()
        self.app.win.hide()
        self.layer.prepare_switch()
        self.assertEqual(self.api.release.call_count, 2)
        self.app.win.show()
        self.layer.prepare_switch()
        self.app.set_topmost(True)
        self.layer.prepare_switch()
        self.assertEqual(self.api.release.call_count, 3)
        self.assertEqual(self.api.protect.call_count, 3)
        self.assertFalse(self.layer.restore.isActive())
        self.assertFalse(self.layer.transition.isActive())

    def test_ordinary_focus_and_expired_request_do_not_raise(self):
        self.api.desktop_active.return_value = True
        self.layer.sync()
        self.api.exposed.return_value = False
        with patch.object(desktop, "monotonic", side_effect=[1, 2]):
            self.layer.prepare_switch()
            self.layer._check_switch()
        self.api.protect.assert_not_called()
        self.assertFalse(self.layer.transition.isActive())


if __name__ == "__main__":
    unittest.main()
