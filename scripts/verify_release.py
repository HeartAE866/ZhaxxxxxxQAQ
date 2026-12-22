"""用已打包的实际附件验证新旧版设置页。模拟网络和启动安装器，不修改用户数据。"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch


def verify(home, release, edition):
    sys.path.insert(0, str(home / "app"))
    import core
    import main
    import updater
    import settings
    if edition == "old":
        from PySide6.QtWidgets import QApplication, QPushButton, QWidget
    else:
        from qt_compat.QtWidgets import QApplication, QPushButton, QWidget

    manifest = json.loads((release / "update.json").read_text("utf8"))
    channels = json.loads((release / "channels.json").read_text("utf8"))
    assert [c["make_latest"] for c in channels] == ["true", "false"]
    fixtures, payloads = {}, {}
    for channel in channels:
        tag = channel["tag_name"]
        directory = release / "GitHub" / tag
        assert set(p.name for p in directory.iterdir()) == set(channel["files"])
        assert len(list(directory.glob("*.exe"))) == 1
        assets = []
        for path in sorted(directory.iterdir(), reverse=True):
            url = f"https://github.com/{updater.REPO}/releases/download/{tag}/{path.name}"
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            assets.append(dict(name=path.name, browser_download_url=url, digest="sha256:" + sha))
            payloads[url] = payloads["https://ghfast.top/" + url] = path
        fixtures[tag] = dict(tag_name=tag, assets=assets, body=manifest["body"])

    qt = QApplication([])
    class FakeApp:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    app = FakeApp(config=core.Config(), store=core.DataStore(), qapp=qt, win=QWidget(),
                          tray=Mock(), quit=Mock(), update_checker=None, _update_nagged=False,
                          _update_pending=False, _update_check_manual=False, _update_dialog=None)
    app.t = app.config.get("theme")
    app.check_updates = main.App.check_updates.__get__(app)
    app._update_result = main.App._update_result.__get__(app)
    app.settings_win = settings.SettingsWindow(app)
    button, = [b for b in app.settings_win.findChildren(QPushButton) if b.text() == "检查更新"]
    section = manifest["win7"] if edition == "win7" else manifest
    installer = section
    expected = section["name"]
    assert ("Win7_x64" in expected) == (edition == "win7")
    assert set(fixtures) == {manifest["tag"], manifest["tag"] + "-win7"}
    if edition == "old":
        assert core.APP_VERSION == "1.3.0"
    else:
        assert updater.QT5 == (edition == "win7")
        if "v" + core.APP_VERSION == manifest["tag"]:
            core.APP_VERSION = "1.4.0"  # 当前代码也走完整升级分支，旧客户端保留原版本。

    def request(url):
        if url in (getattr(updater, "GITEE_JSON", None), getattr(updater, "GITEE_CONTENTS", None)):
            if source == "gitee":
                return manifest
            raise OSError("test legacy mirror only")
        if url == updater.MIRROR_JSON:
            return manifest
        if source in ("mirror", "gitee"):
            raise OSError("offline")
        if url == updater.API_URL:
            return fixtures[channels[0]["tag_name"]]
        assert url.startswith(updater.TAG_URL)
        return fixtures[url.split("/")[-1]]

    def download(req, **kwargs):
        transfers.append(req.full_url)
        if source == "attachment" and req.full_url == section["url"]:
            raise TimeoutError("GitHub attachment unavailable")
        assert payloads[req.full_url].name == expected
        file = io.BytesIO(payloads[req.full_url].read_bytes())
        file.headers = {"Content-Length": str(file.getbuffer().nbytes)}
        file.geturl = lambda: req.full_url
        return file

    sources = ["github", "mirror"]
    if hasattr(updater, "GITEE_JSON"):
        sources.extend(["gitee", "attachment"])
        payloads[section["gitee_url"]] = release / expected
    cases = [(source, False) for source in sources]
    if "portable" in installer and hasattr(updater, "GITEE_JSON"):
        cases.extend((source, True) for source in ("github", "gitee", "attachment"))
    for source, portable in cases:
        section = installer["portable"] if portable else installer
        expected = section["name"]
        if portable:
            payloads[section["gitee_url"]] = release / expected
        transfers = []
        with patch.object(updater, "_fetch_json", side_effect=request), \
                patch.object(updater.UpdateCheck, "run", updater.UpdateCheck._work), \
                patch.object(updater.UpdateDownload, "run", updater.UpdateDownload._work), \
                patch.object(updater.urllib.request, "urlopen", side_effect=download), \
                patch.object(updater, "is_portable", return_value=portable, create=True), \
                patch.object(updater.subprocess, "Popen") as launch, \
                patch.object(tempfile, "tempdir", str(home)):
            button.click()
            qt.processEvents()
            dialog, = [w for w in qt.topLevelWidgets() if isinstance(w, updater.UpdateDialog) and w.isVisible()]
            field = {"mirror": "mirror_url", "gitee": "gitee_url"}.get(source, "url")
            assert dialog.name == expected and dialog.url == section[field]
            if portable:
                target = home / expected
                with patch.object(updater.QFileDialog, "getSaveFileName", return_value=(str(target), "")):
                    dialog.btn_now.click()
                launch.assert_not_called()
                dialog.accept()
            else:
                next(b for b in dialog.findChildren(QPushButton) if b.text() == "立即更新").click()
                launch.assert_called_once()
                params = launch.call_args.args[0]
                target = Path(params[0])
                assert home in target.parents and target.name == expected and "/VERYSILENT" in params
            qt.processEvents()
            assert transfers == [section[field]] + ([section["gitee_url"]] if source == "attachment" else [])
            assert hashlib.sha256(target.read_bytes()).hexdigest() == section["sha256"]
            print("PASS", edition, source, expected, flush=True)


def candidate_fixture(destination):
    """只在临时目录中用 RC 包模拟最终版命名。线上渠道和 RC 草稿均保持原样。"""
    from build_release import OUTPUT, VERSION
    from release import NOTES_141, asset_url, package_name, release_tag
    stable, stage = VERSION.split("-", 1)
    assert stage.startswith("RC")
    body = "\n".join("- " + line for line in NOTES_141["zh"])
    assert body in (ROOT / "docs" / f"RELEASE_NOTES_v{stable}.md").read_text("utf8")
    manifest = dict(tag="v" + stable, body=body, prerelease=False, draft=False)
    hashes = {name: digest for digest, name in
              (line.split() for line in (OUTPUT / "SHA256SUMS.txt").read_text("ascii").splitlines())}
    channels = []
    for win7 in (False, True):
        tag = release_tag(stable, win7)
        folder = destination / "GitHub" / tag
        folder.mkdir(parents=True)
        channel = dict(tag_name=tag, make_latest="false" if win7 else "true", files=[])
        channels.append(channel)
        section = manifest.setdefault("win7", {}) if win7 else manifest
        for portable in (False, True):
            source = OUTPUT / package_name(VERSION, win7, portable)
            name = package_name(stable, win7, portable)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            assert digest == hashes[source.name]
            url = asset_url(stable, win7, portable)
            entry = section.setdefault("portable", {}) if portable else section
            entry.update(name=name, url=url, gitee_url=asset_url(stable, win7, portable, gitee=True),
                         sha256=digest)
            if not portable:
                entry["mirror_url"] = "https://ghfast.top/" + url
            channel["files"].append(name)
            shutil.copyfile(source, folder / name)
            shutil.copyfile(source, destination / name)
    for name, data in (("channels", channels), ("update", manifest)):
        (destination / (name + ".json")).write_text(json.dumps(data), "utf8")


def run_clients(release):
    from zipfile import ZipFile
    from build_release import INTERPRETERS
    clients = [("old", "1.3.0"), ("standard", "current"), ("win7", "current")]
    clients.extend([("standard", "1.4.1"), ("win7", "1.4.1")])
    for edition, version in clients:
        with tempfile.TemporaryDirectory(prefix="更新模拟 ", dir=BUILD) as tmp:
            print("Client", version, edition, flush=True)
            if version == "1.4.1":
                archive = subprocess.check_output(
                    ["git", "archive", "--format=zip", "v1.4.1", "app", "resources"], cwd=ROOT)
                with ZipFile(io.BytesIO(archive)) as z:
                    z.extractall(tmp)
            else:
                base = ROOT / "版本存档/v1.3.0" if edition == "old" else ROOT
                for name in ("app", "resources"):
                    shutil.copytree(base / name, Path(tmp) / name, ignore=shutil.ignore_patterns("__pycache__"))
            python = INTERPRETERS["win7" if edition == "win7" else "standard"]
            subprocess.run([python, "-X", "utf8", Path(__file__).resolve(), release, edition, "--fixture"],
                           cwd=tmp, check=True, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), timeout=60)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[3] == "--fixture" and Path.cwd().name.startswith("更新模拟 "):
        verify(Path.cwd(), Path(sys.argv[1]), sys.argv[2])
    else:
        from build_release import BUILD, OUTPUT, ROOT
        if sys.argv[1:] == ["--candidate"]:
            with tempfile.TemporaryDirectory(prefix="候选验收 ", dir=BUILD) as folder:
                candidate_fixture(Path(folder))
                run_clients(Path(folder))
        else:
            run_clients(OUTPUT)
