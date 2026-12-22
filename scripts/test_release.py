"""正式渠道、设置按钮和更新交互。全程使用临时配置及模拟响应。"""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_beta1 import BetaTest, settle
from qt_compat.QtWidgets import QLabel, QPushButton, QWidget
import core
import main
import settings
import updater
from release import NOTES_140, NOTES_141, asset_url, package_name
from widgets import Toast


def github(version, win7):
    tag = "v" + version
    name = package_name(version, win7)
    channel = tag + ("-win7" if win7 else "")
    base = "https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/"
    return dict(tag_name=channel, assets=[dict(name=name, digest="sha256:" + "a" * 64,
                                               browser_download_url=base + channel + "/" + name)])


class ChannelTests(unittest.TestCase):
    def test_stable_notes(self):
        self.assertTrue(all("-" not in v for v in updater.CHANGELOGS))
        for version, notes in (("1.4.0", NOTES_140), ("1.4.1", NOTES_141)):
            text = updater.CHANGELOGS[version]["zh"]
            self.assertEqual(text.count("修复"), 1)
            self.assertTrue(text.endswith("修复了一些bug和兼容性问题。"))
            self.assertEqual(len(notes["zh"]), len(notes["en"]))
        self.assertIn("Gitee", updater.CHANGELOGS["1.4.1"]["zh"])

    def test_distinct_tags_from_latest(self):
        standard, legacy = github("1.4.0", False), github("1.4.0", True)
        for old in (True, False):
            with patch.object(updater, "QT5", old), patch.object(
                    updater, "_fetch_json", side_effect=[standard, legacy]) as get:
                result = updater.check_latest()
                self.assertEqual(result[0], "v1.4.0")
                self.assertEqual(result[1], asset_url("1.4.0", old))
                self.assertEqual(get.call_count, 2 if old else 1)
                if old:
                    self.assertTrue(get.call_args.args[0].endswith("/tags/v1.4.0-win7"))

    def test_missing_mismatched_or_unpublished_compatibility_build(self):
        standard = github("1.4.0", False)
        legacy = github("1.4.0", True)
        for invalid in (OSError(), {}, standard, github("1.4.1", True), dict(legacy, draft=True),
                        dict(legacy, prerelease=True), dict(legacy, assets=standard["assets"])):
            with patch.object(updater, "QT5", True), patch.object(
                    updater, "_fetch_json", side_effect=[standard, invalid, {}, {}, {}]):
                self.assertIsNone(updater.check_latest())

    def test_legacy_mirror_or_missing_win7_payload(self):
        data = dict(tag="v1.4.0", name=package_name("1.4.0", False), url=asset_url("1.4.0", False))
        with patch.object(updater, "QT5", True), patch.object(
                updater, "_fetch_json", side_effect=[github("1.4.0", False), OSError(), data, {}, data]):
            self.assertIsNone(updater.check_latest())

    def test_unflagged_preview_and_win7_as_latest_rejected(self):
        for tag in ("v1.4.0-RC1", "v1.4.0-beta7", "v1.4.0-win7", "1.4.0", "../v1.4.0"):
            data = dict(github("1.4.0", False), tag_name=tag)
            with patch.object(updater, "_fetch_json", side_effect=[data, {}, {}, {}]):
                self.assertIsNone(updater.check_latest())


class SettingsTests(BetaTest):
    def setUp(self):
        super().setUp()
        a = self.app
        a.win = QWidget()
        a._update_nagged = a._update_check_manual = a._update_pending = False
        a._update_dialog = None
        a.update_checker = Mock()
        a.check_updates = main.App.check_updates.__get__(a)
        a.config.set("update", "check", False)
        a.settings_win = settings.SettingsWindow(a)

    @patch.object(core, "APP_VERSION", "1.4.1")
    def test_click_check_then_update_in_existing_directory(self):
        a = self.app
        a.config.set("update", "ignored_version", "v1.4.2")
        exe = Path(a.store.path).parent / "ZhaxxxxxxQAQ.exe"
        exe.with_name("installed.txt").write_text("installed")
        with patch.object(Toast, "show_text"), patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "executable", str(exe)), patch.object(
                    updater, "_fetch_json", side_effect=[github("1.4.2", False), github("1.4.2", True)]), \
                patch.object(updater.UpdateDownload, "run"), patch.object(updater.subprocess, "Popen") as run:
            a.quit = Mock()
            next(b for b in a.settings_win.findChildren(QPushButton) if b.text() == "检查更新").click()
            a.update_checker.run.assert_called_once()
            main.App._update_result(a, updater.check_latest())
            settle()
            d = a._update_dialog
            self.assertEqual(d.url, asset_url("1.4.2", updater.QT5))
            edition = "Win7 兼容版" if updater.QT5 else "标准版"
            self.assertTrue(any(edition in label.text() for label in d.findChildren(QLabel)))
            d.btn_now.click()
            self.addCleanup(d.dl.cleanup)
            d._install(d.dl.dest)
            args = run.call_args.args[0]
            self.assertEqual(Path(args[0]).name, package_name("1.4.2", updater.QT5))
            self.assertIn("/DIR=" + str(exe.parent), args)
            self.assertIn("/RESTARTAPP=1", args)
            a.quit.assert_called_once()

    def test_portable_current_channel(self):
        dest = str(Path(self.app.store.path).with_suffix(".zip"))
        url = asset_url("1.4.2", updater.QT5, True)
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "executable", self.app.store.path), \
                patch.object(updater.QFileDialog, "getSaveFileName", return_value=(dest, "")), \
                patch.object(updater.UpdateDownload, "run"):
            d = updater.UpdateDialog(self.app.win, self.app.t, "v1.4.2", url, package_name("1.4.2", updater.QT5, True))
            d.btn_now.click()
            self.assertEqual(d.dl.urls[0], url)
            self.assertTrue(d.dl.portable)
            d.reject()

    def test_no_downgrade(self):
        a = self.app
        with patch.object(Toast, "show_text") as show:
            for tag in ("v1.3.0", "v1.4.0-RC1", "v" + core.APP_VERSION):
                a._update_check_manual = True
                main.App._update_result(a, (tag, "", "", "", "", "github"))
                self.assertIsNone(a._update_dialog)
                show.assert_called_with("已是最新版本")


if __name__ == "__main__":
    unittest.main(verbosity=2)
