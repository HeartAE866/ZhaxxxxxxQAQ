"""RC1 发布前检查。离屏窗口、临时存储、本地模拟的更新响应。"""
import hashlib
import io
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from test_beta1 import BetaTest, qt, settle
from qt_compat.QtCore import QRect
from qt_compat.QtWidgets import QWidget
import core
import i18n
import main
from main_window import FloatWindow, visible_geometry
from release import package_name
import settings
import theme
import updater
from widgets import Toast


class LayoutTest(BetaTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(i18n.set_lang, "zh")
        a = self.app
        theme.apply_desktop_style(qt, a.t)
        a.config.get("window").update(x=5200, y=-980, w=370, h=350, user_resized=True)
        a.win = FloatWindow(a)
        settle()

    def test_negative_coordinates_and_unplug(self):
        primary = QRect(0, 0, 1536, 824)
        secondary = QRect(-1920, -300, 1920, 1040)
        on_left = QRect(-600, -180, 340, 410)
        self.assertEqual(visible_geometry(on_left, [primary, secondary]), on_left)
        self.assertEqual(visible_geometry(on_left, [primary]), QRect(0, 0, 340, 410))
        self.assertEqual(visible_geometry(QRect(-260, 80, 410, 340), [primary, secondary]),
                         QRect(-410, 80, 410, 340))

    def test_undersized_work_area_and_taskbar(self):
        area = QRect(40, 32, 720, 440)
        for rect in (QRect(0, 0, 500, 580), QRect(1100, -120, 900, 640), QRect(-500, 420, 300, 220)):
            self.assertTrue(area.contains(visible_geometry(rect, [area])))

    def test_real_window_recovers_and_remembers_position(self):
        w = self.app.win
        area = w.screen().availableGeometry()
        self.assertTrue(area.contains(w.geometry()))
        w.set_compact(True)
        w.move(4000, 1700)
        w.set_compact(False)
        settle()
        self.assertTrue(area.contains(w.geometry()))
        cfg = core.Config(self.app.config.path)
        self.assertEqual((cfg.get("window", "x"), cfg.get("window", "y")), (w.x(), w.y()))

    def test_settings_and_release_notes_on_small_screens(self):
        a = self.app
        a.settings_win = settings.SettingsWindow(a)
        a.settings_win.show()
        settle()
        area = a.win.screen().availableGeometry()
        self.assertLessEqual(a.settings_win.width(), area.width())
        self.assertLessEqual(a.settings_win.height(), area.height())
        for lang in ("zh", "en"):
            i18n.set_lang(lang)
            d = updater.ChangelogDialog(a.win, a.t, core.APP_VERSION)
            d.show()
            d.resize(d.width(), 298)
            settle()
            self.assertTrue(area.contains(d.geometry()))
            bar = d.scroll.verticalScrollBar()
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(bar.maximum())
            self.assertTrue(d.no_more.isVisible())
            self.assertTrue(d.rect().contains(d.no_more.mapTo(d, d.no_more.rect().center())))
            d.reject()


class ReleaseTest(BetaTest):
    def setUp(self):
        super().setUp()
        self.app.win = QWidget()
        self.root = Path(self.app.config.path).parent
        self.fixture = b"MZ" + bytes(range(256)) * 450
        self.sha = hashlib.sha256(self.fixture).hexdigest()

    def test_version_sequence_and_edition_names(self):
        versions = ["1.3.0", "1.4.0-beta7", "1.4.0-RC1", "1.4.0-RC2", "1.4.0"]
        keys = list(map(updater.version_tuple, versions))
        self.assertEqual(keys, sorted(set(keys)))
        self.assertEqual(updater.changelog_versions("1.4.0"),
                         ["1.4.0", "1.3.0", "1.2.1"])
        self.assertEqual(updater.changelog_versions("1.4.0-RC1")[0], "1.3.0")
        self.assertEqual(len({package_name("v1.4.0-RC1", win7, portable)
                              for win7 in (False, True) for portable in (False, True)}), 4)

    def test_match_release_and_mirror_hashes(self):
        tag = "v1.4.0"
        def asset(legacy):
            name = package_name(tag, legacy)
            url = updater.asset_url(tag, legacy)
            return dict(name=name, url=url, browser_download_url=url, sha256=self.sha)
        data = dict(asset(False), win7=asset(True), tag=tag)
        assets = [dict(asset(l), digest="sha256:" + self.sha) for l in (True, False)]
        for legacy in (False, True):
            with patch.object(updater, "QT5", legacy):
                releases = [dict(tag_name=tag, assets=assets), dict(tag_name=tag+"-win7", assets=assets)]
                with patch.object(updater, "_fetch_json", side_effect=releases):
                    result = updater.check_latest()
                    self.assertEqual(result[2], package_name(tag, legacy))
                    self.assertEqual(result[-2:], (self.sha, "github"))
                with patch.object(updater, "_fetch_json", side_effect=[OSError()] * 3 + [data]):
                    result = updater.check_latest()
                    self.assertEqual(result[2], package_name(tag, legacy))
                    self.assertEqual(result[-2:], (self.sha, "mirror"))

    def test_drafts_and_prereleases_do_not_enter_stable_channel(self):
        for flag in ("prerelease", "draft"):
            tag = "v1.4.0-RC1"
            name = package_name(tag, updater.QT5)
            asset = dict(name=name, browser_download_url=f"https://github.com/{updater.REPO}/releases/download/{tag}/{name}")
            data = dict(tag_name=tag, assets=[asset], **{flag: True})
            with patch.object(updater, "_fetch_json", return_value=data):
                self.assertIsNone(updater.check_latest())

    def test_right_name_wrong_source_or_tag_is_rejected(self):
        tag = "v1.4.0"
        name = package_name(tag, updater.QT5)
        for prefix in ("https://example.invalid/", f"https://github.com/{updater.REPO}/releases/download/v1.2.1/"):
            self.assertIsNone(updater._installer(tag, dict(name=name, browser_download_url=prefix+name), "github"))

    def test_portable_suggests_matching_zip_cancel_does_not_download(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "executable", str(self.root / "app.exe")), \
                patch.object(updater.QFileDialog, "getSaveFileName", return_value=("", "")) as save, \
                patch.object(updater.UpdateDownload, "run") as install:
            name = package_name("1.4.0", updater.QT5, True)
            d = updater.UpdateDialog(self.app.win, self.app.t, "v1.4.0",
                                     updater.asset_url("1.4.0", updater.QT5, True), name)
            d.btn_now.click()
            self.assertTrue(save.call_args.args[2].endswith(name))
            install.assert_not_called()
            d.reject()

    def transfer(self, payload, length, digest, cancel=False):
        folder = self.root / "临时更新"
        folder.mkdir(exist_ok=True)
        dest = folder / "test.exe"
        reply = io.BytesIO(payload)
        reply.headers = {"Content-Length": str(length)}
        dl = updater.UpdateDownload("https://example.invalid/test.exe", str(dest), digest)
        done, error = [], []
        dl.done.connect(done.append)
        dl.error.connect(error.append)
        if cancel:
            dl.cancelled.set()
        with patch.object(updater.urllib.request, "urlopen", return_value=reply):
            dl._work()
        self.assertFalse(Path(str(dest) + ".part").exists())
        return dest, done, error

    def test_complete_file_only_after_validation(self):
        dest, done, error = self.transfer(self.fixture, len(self.fixture), self.sha)
        self.assertEqual(done, [str(dest)])
        self.assertFalse(error)
        self.assertEqual(dest.read_bytes(), self.fixture)

    def test_truncated_wrong_hash_or_html_cannot_install(self):
        for payload, length, digest in [(self.fixture[:-1], len(self.fixture), ""),
                                        (self.fixture, len(self.fixture), "0" * 64),
                                        (b"<html>", 6, ""), (b"", 0, ""), (b"MZ", 0, "")]:
            dest, done, error = self.transfer(payload, length, digest)
            self.assertFalse(done)
            self.assertTrue(error)
            self.assertFalse(dest.exists())

    def test_cancel_drops_download(self):
        dest, done, error = self.transfer(self.fixture, len(self.fixture), self.sha, True)
        self.assertFalse(dest.exists() or done or error)

    def test_cancel_and_launch_failure_keep_app_open(self):
        d = updater.UpdateDialog(self.app.win, self.app.t, "v1.4.0",
                                 updater.asset_url("1.4.0", updater.QT5), package_name("1.4.0", updater.QT5))
        d.show()
        exits = []
        d.install_requested.connect(lambda: exits.append(True))
        with patch.object(updater.UpdateDownload, "run", autospec=True) as run, \
                patch.object(updater.subprocess, "Popen", side_effect=OSError()) as launch:
            d._download()
            d._download()
            run.assert_called_once()
            d._install(d.dl.dest)
            self.assertTrue(d.btn_now.isEnabled() and d.isVisible())
            d._download()
            d.reject()
            d._install(d.dl.dest)
            launch.assert_called_once()
            self.assertFalse(exits)

    def test_check_coalesces_and_offline_does_not_claim_latest(self):
        a = self.app
        a._update_nagged = a._update_check_manual = a._update_pending = False
        a._update_dialog = None
        a.update_checker = Mock()
        with patch.object(Toast, "show_text") as show:
            main.App.check_updates(a)
            main.App.check_updates(a, True)
            a.update_checker.run.assert_called_once()
            main.App._update_result(a, None)
            self.assertFalse(a._update_pending)
            self.assertIn("未能获取", show.call_args.args[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
