"""用本地便携包和同源的隔离安装器验证覆盖升级。所有操作仅在临时目录内执行。"""
import argparse
import os
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

from build_release import BUILD, ISCC, OUTPUT, VERSION, check_bundle, compile_installer, package_name


def install(exe, home):
    subprocess.run([exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                    "/LANG=english", "/TASKS=desktopicon", f"/DIR={home}"], check=True, timeout=90)


def legacy_log(base, target, win7):
    """只生成旧式卸载记录。唯一的删除指令仅指向新建的临时哨兵文件。"""
    app_id = ("C2BCAD70-6B75-45B0-ABA2-5E16B971A7A9" if win7 else
              "8F2B4E7A-3C1D-4E5F-9A0B-6D2C3E4F5A6B")
    script = base / "fixture.iss"
    script.write_text(r"""[Setup]
AppId={{%s}
AppName=ZhaxxxxxxQAQ%s
AppVersion=1.3.0
DefaultDirName={localappdata}\RCFixture
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CreateUninstallRegKey=no
UsePreviousAppDir=no
CloseApplications=no
[UninstallDelete]
Type: files; Name: "{app}\legacy-marker.txt"
""" % (app_id, " Win7" if win7 else ""), encoding="utf-8-sig")
    subprocess.run([ISCC, "/Q", f"/O{base}", "/Ffixture", script], check=True)
    install(base / "fixture.exe", target)
    assert (target / "unins000.dat").exists()


def uninstall(target):
    unins, = target.glob("unins*.exe")
    subprocess.run([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                   check=True, timeout=90)
    for _ in range(50):
        if not unins.exists():
            break
        time.sleep(.1)
    assert not (target / "ZhaxxxxxxQAQ.exe").exists()
    assert not list(target.glob("unins*"))
    assert not list(target.glob("TestLinks/*.lnk"))


def verify_restart(base, target, edition, legacy):
    args = [base / "test.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    if legacy:
        assert target == base / "legacy-app"
    else:
        args.extend([f"/DIR={target}", "/RESTARTAPP=1"])
    log = target / "logs/app.log"
    before = log.read_bytes() if log.exists() else b""
    subprocess.run(args, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), check=True, timeout=90)
    after = log.read_bytes()
    assert after.startswith(before)
    added = after[len(before):].decode("utf8")
    assert f"{VERSION} {edition} Python" in added and added.count("自检通过") == 1
    assert not (target / "logs/error.log").stat().st_size
    print("PASS", edition, "restart", "legacy" if legacy else "explicit directory", flush=True)


def verify(edition, previous):
    win7 = edition == "win7"
    old = OUTPUT.parent / ("v" + previous) / package_name(previous, win7, True)
    current = OUTPUT / package_name(VERSION, win7, True)
    with tempfile.TemporaryDirectory(prefix="升级测试 ", dir=BUILD) as tmp:
        base = Path(tmp)
        source = base / "payload"
        with ZipFile(current) as package:
            package.extractall(source)
        (source / "installed.txt").write_text(edition, encoding="ascii")
        compile_installer(source, base, "test.exe", win7, isolated=True)
        fresh = base / "全新 安装"
        install(base / "test.exe", fresh)
        assert not (fresh / "logs/app.log").exists()
        assert (fresh / "config.json").read_text("utf-8-sig") == '{"language":"en"}'
        assert len(list(fresh.glob("TestLinks/*.lnk"))) == 1
        check_bundle(fresh, edition)
        uninstall(fresh)
        assert (fresh / "config.json").exists()
        print("PASS", edition, "clean install, shortcut, uninstall", flush=True)
        for mode in ("便携", "安装"):
            target = base / ("legacy-app" if mode == "安装" else mode)
            with ZipFile(old) as package:
                package.extractall(target)
            if mode == "安装":
                legacy_log(base, target, win7)
                (target / "installed.txt").write_text("installed", encoding="ascii")
            fixtures = {"config.json": '{"language":"zh","window":{"w":376}}',
                        "data/data.json": '{"items":[{"id":"old","type":"record","title":"旧事项"}]}',
                        "data/theme_assets/old.txt": "旧主题文件", "工作文件夹/项目甲/记录.txt": "保留",
                        "导出/历史.csv": "type,title\nrecord,项目", "legacy-marker.txt": "保留"}
            for rel, data in fixtures.items():
                p = target / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data.encode("utf8"))
            if mode == "便携":
                with ZipFile(current) as package:
                    package.extractall(target)
                assert not (target / "installed.txt").exists()
            else:
                verify_restart(base, target, edition, True)
                verify_restart(base, target, edition, False)
                assert (target / "installed.txt").read_text("ascii") == edition
            check_bundle(target, edition)
            for rel in ("LICENSE", "使用说明.md"):
                assert (target / rel).read_bytes() == (source / rel).read_bytes()
            assert len(list((target / "_internal/resources/folder_help").rglob("*.png"))) == 32
            if mode == "安装":
                uninstall(target)
            for rel, data in fixtures.items():
                assert (target / rel).read_bytes() == data.encode("utf8"), rel
            print("PASS", edition, mode, previous, "->", VERSION, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", help="本地旧版本号，如 1.4.0-beta6")
    args = parser.parse_args()
    for name in ("standard", "win7"):
        verify(name, args.previous)
