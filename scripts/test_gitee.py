"""隔离验证：检查版本与下载文件各自回退，保留摘要、版本类型和取消语义。"""
import base64
import hashlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from test_beta1 import BetaTest, settle
from qt_compat.QtWidgets import QPushButton, QWidget
import main
from release import asset_url, package_name
import settings
import updater


TAG = "v1.4.2"
LEGACY = updater.QT5
EXE = b"MZ" + bytes(range(256)) * 400


def make_zip(win7=LEGACY):
    f = io.BytesIO()
    with ZipFile(f, "w") as z:
        z.writestr("ZhaxxxxxxQAQ.exe", EXE)
        z.writestr("_internal/" + ("PySide2" if win7 else "PySide6") + "/QtCore.pyd", b"test")
    return f.getvalue()


ZIP = make_zip()


def asset(win7, portable=False):
    url = asset_url(TAG, win7, portable)
    return dict(name=package_name(TAG, win7, portable), url=url,
                gitee_url=asset_url(TAG, win7, portable, gitee=True),
                sha256=hashlib.sha256(ZIP if portable else EXE).hexdigest())


def manifest():
    return dict(tag=TAG, **asset(False), portable=asset(False, True),
                win7=dict(**asset(True), portable=asset(True, True)))


def response(payload, url="https://foruda.gitee.com/file", size=None):
    stream = io.BytesIO(payload)
    stream.headers = {"Content-Length": str(len(payload) if size is None else size)}
    stream.geturl = lambda: url
    return stream


class GiteeTests(BetaTest):
    def setUp(self):
        super().setUp()
        a = self.app
        a.win = QWidget()
        self.root = Path(a.store.path).parent
        a._update_nagged = a._update_check_manual = a._update_pending = False
        a.update_checker = a._update_dialog = None
        a.check_updates = main.App.check_updates.__get__(a)
        a._update_result = main.App._update_result.__get__(a)
        a.quit = Mock()

    @patch.object(main.core, "APP_VERSION", "1.4.1")
    def check_from_settings(self, portable, github_online):
        a = self.app
        a.settings_win = settings.SettingsWindow(a)
        data = asset(LEGACY, portable)
        calls = []

        def metadata(url):
            if url == updater.GITEE_JSON:
                return manifest()
            if not github_online:
                raise TimeoutError()
            tag = TAG if url == updater.API_URL else TAG + "-win7"
            return dict(tag_name=tag, assets=[dict(data, browser_download_url=data["url"])])

        def transfer(req, timeout):
            calls.append(req.full_url)
            if req.full_url == data["url"]:
                raise TimeoutError()
            return response(ZIP if portable else EXE)

        file = self.root / data["name"]
        if not portable:
            (self.root / "installed.txt").touch()
        with patch.object(sys, "executable", str(self.root / "app.exe")), \
                patch.object(sys, "frozen", True, create=True), \
                patch.object(updater, "_fetch_json", side_effect=metadata), \
                patch.object(updater.QFileDialog, "getSaveFileName", return_value=(str(file), "")), \
                patch.object(updater.UpdateCheck, "run", updater.UpdateCheck._work), \
                patch.object(updater.UpdateDownload, "run", updater.UpdateDownload._work), \
                patch.object(updater.urllib.request, "urlopen", side_effect=transfer), \
                patch.object(updater.subprocess, "Popen") as start:
            next(b for b in a.settings_win.findChildren(QPushButton) if b.text() == "检查更新").click()
            settle()
            d = a._update_dialog
            self.assertEqual(d.name, data["name"])
            d.btn_now.click()
            settle()
            self.assertEqual(calls, ([data["url"]] if github_online else []) + [data["gitee_url"]])
            self.assertIn("Gitee", a.settings_win.upd_source_lbl.text())
            self.assertEqual(a.config.get("update", "last_source"), "gitee")
            if portable:
                start.assert_not_called()
                a.quit.assert_not_called()
                self.assertEqual(file.read_bytes(), ZIP)
            else:
                self.addCleanup(d.dl.cleanup)
                start.assert_called_once()
                args = start.call_args.args[0]
                self.assertIn("/DIR=" + str(self.root), args)
                self.assertIn("/RESTARTAPP=1", args)
                self.assertEqual(Path(args[0]).read_bytes(), EXE)
                a.quit.assert_called_once()

    def test_settings_gitee_only_install(self):
        self.check_from_settings(False, False)

    def test_settings_gitee_only_zip(self):
        self.check_from_settings(True, False)

    def test_settings_only_github_attachment_blocked_install(self):
        self.check_from_settings(False, True)

    def test_settings_only_github_attachment_blocked_zip(self):
        self.check_from_settings(True, True)

    def test_contents_api_when_raw_unreachable(self):
        packed = base64.b64encode(json.dumps(manifest()).encode()).decode()
        item = dict(content=packed, path="update.json", encoding="base64")
        with patch.object(updater, "_fetch_json", side_effect=[OSError(), OSError(), item]) as get:
            result = updater.check_latest()
        self.assertEqual(get.call_args.args[0], updater.GITEE_CONTENTS)
        self.assertEqual(result[1], asset(LEGACY)["gitee_url"])
        self.assertEqual(result[4], asset(LEGACY)["sha256"])

    def test_existing_manifest_without_gitee_fields(self):
        data = manifest()
        for part in (data, data["win7"]):
            part.pop("gitee_url")
            part.pop("portable")
            part["mirror_url"] = "https://ghfast.top/" + part["url"]
        for portable in (True, False):
            with patch.object(updater, "is_portable", return_value=portable), \
                    patch.object(updater, "_fetch_json", side_effect=[TimeoutError(), data]):
                result = updater.check_latest()
            self.assertEqual(result[1], asset(LEGACY, portable)["gitee_url"])
            self.assertEqual(result[4], "" if portable else asset(LEGACY)["sha256"])

    def test_untrusted_manifest_is_never_used(self):
        for bad in ({"name": asset(not LEGACY)["name"]}, {"gitee_url": "https://evil.invalid/file"},
                    {"gitee_url": asset(not LEGACY)["gitee_url"]}, {"sha256": ""}, {"sha256": "zz"},
                    {"url": asset(not LEGACY)["url"]}, {"mirror_url": "https://evil.invalid/" }):
            data = manifest()
            (data["win7"] if LEGACY else data).update(bad)
            with patch.object(updater, "_fetch_json", side_effect=[TimeoutError(), data, {}, {}]):
                self.assertIsNone(updater.check_latest())

    def test_draft_missing_and_cross_edition_zip(self):
        data = manifest()
        (data["win7"] if LEGACY else data)["portable"] = asset(not LEGACY, True)
        for bad in (data, dict(manifest(), draft=True), dict(manifest(), prerelease=True),
                    dict(manifest(), tag="v1.4.2-win7"), dict(manifest(), tag="v1.4.2-beta1")):
            with patch.object(updater, "is_portable", return_value=True), \
                    patch.object(updater, "_fetch_json", side_effect=[TimeoutError(), bad, {}, {}]):
                self.assertIsNone(updater.check_latest())

    def test_interrupted_download_restarts_without_partial_bytes(self):
        data = asset(LEGACY)
        target = self.root / data["name"]
        job = updater.UpdateDownload(data["url"], str(target), data["sha256"], alternatives=[data["gitee_url"]])
        with patch.object(updater.urllib.request, "urlopen", side_effect=[response(EXE[:500], size=len(EXE)), response(EXE)]):
            job._work()
        self.assertEqual(target.read_bytes(), EXE)
        self.assertFalse(list(self.root.glob("*.part")))

    def test_mismatched_digest_or_redirect_cannot_install(self):
        data = asset(LEGACY)
        target = self.root / data["name"]
        for reply in (response(EXE + b"x"), response(EXE, "https://evil.invalid/substitute"),
                      response(EXE, "http://foruda.gitee.com/file"), response(b"<html>")):
            job = updater.UpdateDownload(data["url"], str(target), data["sha256"], alternatives=[data["gitee_url"]])
            with patch.object(updater.urllib.request, "urlopen", side_effect=[TimeoutError(), reply]):
                job._work()
            self.assertFalse(target.exists())
            self.assertFalse(list(self.root.glob("*.part")))

    def test_bad_zip_and_cancellation_preserve_existing_file(self):
        target = self.root / "old.zip"
        target.write_bytes(b"keep")
        url = asset(LEGACY, True)["gitee_url"]
        for cancel in (True, False):
            job = updater.UpdateDownload(url, str(target), portable=True)
            if cancel:
                job.cancelled.set()
            with patch.object(updater.urllib.request, "urlopen", return_value=response(b"PK\x03\x04bad")) as get:
                job._work()
            self.assertEqual(get.call_count, int(not cancel))
            self.assertEqual(target.read_bytes(), b"keep")
            self.assertFalse(list(self.root.glob("*.part")))

    def test_cancel_before_failover_stops_new_request(self):
        data = asset(LEGACY)
        job = updater.UpdateDownload(data["url"], str(self.root / data["name"]), data["sha256"],
                                     alternatives=[data["gitee_url"]])
        def interrupted(*args, **kwargs):
            job.cancelled.set()
            raise TimeoutError()
        with patch.object(updater.urllib.request, "urlopen", side_effect=interrupted) as get:
            job._work()
        get.assert_called_once()

    def test_legacy_zip_checks_runtime_and_crc_without_exe_digest(self):
        target = self.root / "legacy.zip"
        url = asset(LEGACY, True)["gitee_url"]
        for body in (make_zip(not LEGACY), ZIP.replace(b"MZ", b"XX", 1), ZIP):
            job = updater.UpdateDownload(url, str(target), portable=True)
            with patch.object(updater.urllib.request, "urlopen", return_value=response(body)):
                job._work()
            self.assertEqual(target.exists(), body == ZIP)

    def test_no_cross_host_executable_without_digest(self):
        data = asset(LEGACY)
        job = updater.UpdateDownload(data["url"], str(self.root / data["name"]), "",
                                     alternatives=[data["gitee_url"]])
        with patch.object(updater.urllib.request, "urlopen", side_effect=TimeoutError()) as get:
            job._work()
        get.assert_called_once()

    def test_transient_gitee_timeout_retries_once(self):
        data = asset(LEGACY)
        dest = self.root / data["name"]
        job = updater.UpdateDownload(data["url"], str(dest), data["sha256"],
                                     alternatives=[data["gitee_url"]])
        with patch.object(updater.urllib.request, "urlopen",
                          side_effect=[TimeoutError(), TimeoutError(), response(EXE)]) as get:
            job._work()
        self.assertEqual([c.args[0].full_url for c in get.call_args_list],
                         [data["url"], data["gitee_url"], data["gitee_url"]])
        self.assertEqual(dest.read_bytes(), EXE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
