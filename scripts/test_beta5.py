"""标准版和 Win7 兼容版共用的离屏回归，不创建正式 App。"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_beta1 import BetaTest, qt, settle
import core
import main
import settings
import theme
import updater
from hotkeys import HotkeyPoller
from qt_compat import QT5, block_signals, run_qt
from qt_compat.QtCore import QLockFile, QTimer, qVersion
from qt_compat.QtWidgets import QDialog, QLabel, QWidget
from release import package_name
from widgets import styled_menu


def asset(legacy, version="v1.4.0", portable=False):
    name = package_name(version, legacy, portable)
    url = updater.asset_url(version, legacy, portable)
    return dict(name=name, browser_download_url=url, mirror_url=url)


class EditionTest(unittest.TestCase):
    def test_github_order_and_wrong_editions(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy), patch.object(updater, "QT5", legacy):
                good = asset(legacy)
                wrong = [asset(not legacy), asset(legacy, portable=True),
                         asset(legacy, "v1.3.0"),
                         dict(good, browser_download_url=asset(not legacy)["browser_download_url"])]
                response = {"tag_name": updater.release_tag("1.4.0", legacy), "assets": wrong}

                def lookup(url):
                    if url == updater.MIRROR_JSON:
                        return {}
                    if legacy and url == updater.API_URL:
                        return {"tag_name": "v1.4.0", "assets": [asset(False)]}
                    return response

                with patch.object(updater, "_fetch_json", side_effect=lookup):
                    self.assertIsNone(updater.check_latest())
                    wrong.append(good)
                    result = updater.check_latest()
                    self.assertEqual(result[2], good["name"])
                    self.assertEqual(result[-1], "github")

    def test_mirror_fallback_never_crosses_editions(self):
        data = dict(asset(False), tag="v1.4.0")
        for legacy in (False, True):
            with patch.object(updater, "QT5", legacy):
                with patch.object(updater, "_fetch_json", side_effect=[OSError()] * 3 + [data]):
                    result = updater.check_latest()
                    if legacy:
                        self.assertIsNone(result)
                    else:
                        self.assertEqual(result[2], data["name"])
                with patch.object(updater, "_fetch_json",
                                  side_effect=[OSError()] * 3 + [dict(data, win7=asset(True))]):
                    result = updater.check_latest()
                    self.assertEqual(result[2], asset(legacy)["name"])
                    self.assertEqual(result[-1], "mirror")

    def test_release_filenames(self):
        self.assertEqual(package_name("v1.3.0", False), "ZhaxxxxxxQAQ_Setup_v1.3.0.exe")
        self.assertEqual(package_name("1.4.0", True, True), "ZhaxxxxxxQAQ_Win7_x64_Portable_v1.4.0.zip")
        for version in ("", "v1/2/3", "v1.4.0/../test", "1.4.0.exe"):
            with self.assertRaises(ValueError):
                package_name(version, QT5)


class RuntimeTest(BetaTest):
    def setUp(self):
        super().setUp()
        self.app.win = QWidget()
        self.root = Path(self.app.store.path).parent

    def test_correct_binding_and_settings(self):
        self.assertEqual(QT5, sys.version_info[:2] == (3, 8))
        self.assertTrue(qVersion().startswith("5.15." if QT5 else "6."))
        self.assertNotIn("PySide6" if QT5 else "PySide2", sys.modules)
        theme.apply_desktop_style(qt, self.app.t)
        self.app.settings_win = sw = settings.SettingsWindow(self.app)
        sw.show()
        settle()
        self.assertEqual(sw.pages.count(), 7)
        label = "Win7 兼容版" if QT5 else "标准版"
        self.assertTrue(any(label in x.text() and core.APP_VERSION in x.text()
                            for x in sw.findChildren(QLabel)))

    def test_lock_in_chinese_directory_and_dialog_exit(self):
        sub = self.root / "锁 测试"
        sub.mkdir()
        lock, second = [QLockFile(str(sub / "app.lock")) for _ in range(2)]
        self.assertTrue(lock.tryLock(0))
        self.assertFalse(second.tryLock(0))
        lock.unlock()
        self.assertTrue(second.tryLock(0))
        second.unlock()
        d = QDialog(self.app.win)
        QTimer.singleShot(0, d.accept)
        self.assertEqual(run_qt(d), QDialog.Accepted)

    def test_signal_state_restored_after_error(self):
        old = self.app.win
        old.blockSignals(True)
        new = QWidget(old)
        with self.assertRaises(RuntimeError):
            with block_signals(new, old):
                self.assertTrue(new.signalsBlocked())
                raise RuntimeError("interrupted")
        self.assertTrue(old.signalsBlocked())
        self.assertFalse(new.signalsBlocked())

    def test_shortcut_events_and_shutdown(self):
        with patch.object(HotkeyPoller, "_install_hook", return_value=False):
            hk = HotkeyPoller()
        self.addCleanup(hk.shutdown)
        hk.combos = {"settings": ((65,), (66,))}
        fired = []
        hk.fired.connect(fired.append)
        for key in (65, 66, 66):
            hk._key_down(key)
        hk._key_up(66)
        hk._key_down(66)
        self.assertEqual(fired, ["settings", "settings"])
        hk.shutdown()
        self.assertFalse(hk._poll_timer.isActive())

    def test_tray_menu_actions(self):
        a = self.app
        a.menu = styled_menu(a.win)
        for name in ("toggle_visible", "quick_record_menu", "toggle_compact", "set_locked",
                     "set_topmost", "set_desktop_resident", "set_click_through", "show_settings", "restart", "quit"):
            setattr(a, name, Mock())
        locked = []
        a.set_locked = lambda checked: locked.append(checked)
        main.App._rebuild_menu(a)
        actions = a.menu.actions()
        next(act for act in actions if act.text() == "锁定位置").trigger()
        self.assertEqual(locked, [True])
        actions[-1].trigger()
        a.quit.assert_called_once()

    def test_exe_keeps_working_directory(self):
        path = str(self.root / "中文 空格.exe")
        if QT5:
            with patch("ctypes.WinDLL") as dll:
                execute = dll.return_value.ShellExecuteW
                execute.return_value = 33
                core._start_exe(path, str(self.root))
                execute.assert_called_once_with(None, "open", path, None, str(self.root), 1)
                execute.return_value = 31
                with self.assertRaises(OSError):
                    core._start_exe(path, str(self.root))
        else:
            with patch.object(os, "startfile") as execute:
                core._start_exe(path, str(self.root))
                execute.assert_called_once_with(path, cwd=str(self.root))

    def test_reparse_point_protected(self):
        path = str(self.root / "项目")
        item = core.new_item("record", "项目", folder=path, folder_source="generated")
        info = Mock(st_mode=0o040755, st_file_attributes=0x400)
        with patch.object(os, "lstat", return_value=info):
            self.assertEqual(core.removable_folders([item], [item]), [])


if __name__ == "__main__":
    unittest.main()
