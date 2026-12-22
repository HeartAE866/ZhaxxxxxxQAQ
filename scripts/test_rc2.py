"""只使用临时副本验证卸载保护和界面。"""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from test_beta1 import root, qt, settle, core, main
from qt_compat.QtCore import QLockFile
from qt_compat.QtWidgets import QDialog
import install_session as session
import uninstall as u


class UninstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "中文 app"
        self.base.mkdir()
        self.write("config.json", '{"language":"en"}')
        self.write("data/data.json", '{"items":[]}')

    def write(self, name, text="fixture"):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf8")
        return path

    def test_data_choice(self):
        for en in (False, True):
            dialog = u.Options(self.base, en, True)
            dialog.show()
            settle()
            self.assertTrue(dialog.keep.isChecked())
            self.assertFalse(dialog.extra.isEnabled())
            dialog.full.click()
            dialog.extra.click()
            self.assertTrue(dialog.extra.isChecked())
            dialog.keep.click()
            self.assertFalse(dialog.extra.isEnabled() or dialog.extra.isChecked())
            dialog.reject()
            self.assertFalse(u.Options(self.base, en, False).full.isEnabled())
        self.assertTrue((self.base / "data/data.json").exists())

    def test_owned_files_only(self):
        untouched = [self.write(x) for x in ("data/theme_assets/family.png", "data/user.txt",
                    "data/program_shortcuts/private.lnk", "工作文件夹/customer/doc.txt",
                    "导出/history.csv", "logs/private.log", "config.json.bak", "manual.txt")]
        copies = [self.write("data/theme_assets/1234567890abcdfa.png"),
                  self.write("data/program_shortcuts/" + "f"*32 + ".lnk")]
        logs = [self.write("logs/" + name) for name in ("app.log", "error.log", "app.log.2026-12-22")]
        self.assertFalse(u.clean_local(self.base, False))
        self.assertTrue(all(p.exists() for p in copies))
        self.assertFalse(any(p.exists() for p in logs))
        self.assertFalse(u.clean_local(self.base, True))
        self.assertFalse(any(p.exists() for p in copies))
        self.assertTrue(all(p.read_text("utf8") == "fixture" for p in untouched))

    def test_corrupt_config_blocks_writes_and_purge(self):
        config = self.write("config.json", "broken")
        self.assertFalse(core.Config(str(config)).save())
        self.assertIsNone(u.read_data(self.base))
        with self.assertRaises(ValueError):
            u.clean_local(self.base, True)
        self.assertEqual(config.read_text(), "broken")

    def test_open_file_blocks_entire_purge(self):
        log = self.write("logs/app.log")
        with (self.base / "data/data.json").open("rb"):
            with self.assertRaises(OSError):
                u.clean_local(self.base, True)
        self.assertTrue((self.base / "config.json").exists() and log.exists())

    def test_cancel_does_not_close_running_app(self):
        with patch.object(session, "ROOT", self.base), patch.object(u, "run_qt", return_value=0), \
                patch.object(u, "stop_app") as stop:
            self.write("installed.txt")
            self.assertEqual(u.prepare(["ask", "english"]), 1)
            stop.assert_not_called()
            self.assertTrue((self.base / "data/data.json").exists())

    def test_project_allowlist(self):
        work = self.write("工作文件夹/年/项目/file").parent
        external = self.base.parent / "外部"
        external.mkdir()
        bound = self.write("工作文件夹/绑定/file").parent
        docs = self.write("工作文件夹/项目二/子项目/file").parent
        other = self.write("导出/历史.csv")
        exported = self.write("导出/export_20261222_120031_044466.csv")
        items = [dict(type="record", id=str(j), folder=str(p),
                      folder_source="generated" if j < 3 else "manual")
                 for j, p in enumerate((work, external, docs.parent, bound, docs))]
        targets = u.project_targets(self.base, items)
        self.assertEqual(set(targets), {work, exported})
        with self.assertRaises(ValueError):
            u.remove_projects(self.base, items, targets + [external])
        self.assertTrue(work.exists() and exported.exists())
        u.remove_projects(self.base, items, targets)
        self.assertFalse(work.exists() or exported.exists())
        self.assertTrue(all(p.exists() for p in (other, external, bound, docs)))

    def test_protect_live_lock(self):
        directory = self.base / "ZhaxxxxxxQAQ"
        directory.mkdir()
        file = directory / "app.lock"
        lock = QLockFile(str(file))
        self.assertTrue(lock.tryLock(0))
        try:
            with patch.dict(os.environ, LOCALAPPDATA=str(self.base)):
                u.release_lock()
                self.assertTrue(file.exists())
        finally:
            lock.unlock()

    def test_download_scope(self):
        old = self.write("ZhaxxxxxxQAQ-abcdefgh/ZhaxxxxxxQAQ_Setup_v1.4.1.exe")
        mine = self.write(session.PREFIX + "00000000/ZhaxxxxxxQAQ_Setup_v1.4.2.exe")
        partial = self.write(session.PREFIX + "00000000/tmpabcd0000.part")
        others = [old, self.write("ZhaxxxxxxQAQ-0123456789abcdef-abcdefgh/tmp12345678.part"),
                  self.write(session.PREFIX + "00000000/download.zip")]
        with patch.object(tempfile, "gettempdir", return_value=str(self.base)):
            self.assertFalse(session.clean_downloads(True))
        self.assertFalse(mine.exists() or partial.exists())
        self.assertTrue(all(p.exists() for p in others))

    def test_previous_client_upgrade_package(self):
        from qt_compat import QT5
        from release import package_name
        name = package_name(core.APP_VERSION, QT5)
        package = self.write("ZhaxxxxxxQAQ-abcdefgh/" + name)
        keep = self.write("ZhaxxxxxxQAQ-abcdefgh/download.zip")
        with patch.object(tempfile, "gettempdir", return_value=str(self.base)):
            session.clean_downloads(updated_from="a"*64)
            self.assertTrue(package.exists())
            session.clean_downloads(updated_from=hashlib.sha256(package.read_bytes()).hexdigest())
        self.assertTrue(keep.exists())
        self.assertFalse(package.exists())

    def test_active_editor_or_failed_save_blocks_quit(self):
        app = Mock(qapp=qt, _exit_requested=False)
        dialog = QDialog()
        dialog.show()
        with patch.object(session, "active", return_value=True):
            main.App._check_uninstall(app)
        dialog.reject()
        app.quit.assert_not_called()
        app = Mock()
        app.store.save.return_value = False
        main.App.quit(app, uninstall=True)
        app.qapp.quit.assert_not_called()
        app.tray.hide.assert_not_called()

    def test_different_installation_does_not_exit(self):
        app = Mock(_exit_requested=False)
        with patch.object(session, "active", side_effect=lambda role: role == "Stop"):
            main.App._check_uninstall(app)
        app.quit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
