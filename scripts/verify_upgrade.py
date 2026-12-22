"""用本地便携包和同源的隔离安装器验证覆盖升级。所有操作仅在临时目录内执行。"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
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


def uninstall(target, purge=False, blocked=False):
    unins, = target.glob("unins*.exe")
    log = target.parent / "uninstall.log"
    result = subprocess.run([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                             f"/LOG={log}", f"/TESTPURGE={int(purge)}"], timeout=90)
    # 入口进程可能早于 usPostUninstall 返回。等实际卸载进程关闭日志后再断言。
    for _ in range(150):
        if log.exists() and "Log closed." in log.read_text("utf-8-sig", errors="replace")[-150:]:
            break
        time.sleep(.1)
    else:
        raise TimeoutError("Uninstaller did not close its log")
    if blocked:
        assert unins.exists() and (target / "ZhaxxxxxxQAQ.exe").exists()
        return
    if result.returncode or (target / "ZhaxxxxxxQAQ.exe").exists():
        print(log.read_text("utf-8-sig", errors="replace")[-1600:], flush=True)
        raise RuntimeError(f"Uninstall failed: {result.returncode}")
    for _ in range(50):
        if not unins.exists():
            break
        time.sleep(.1)
    assert not (target / "ZhaxxxxxxQAQ.exe").exists()
    assert not list(target.glob("unins*"))
    assert not list(target.glob("TestLinks/*.lnk"))
    assert not (target / "_internal").exists(), list((target / "_internal").rglob("*"))[:8]
    assert not (target / "logs").exists()


def live_uninstall(base, target, edition):
    local = Path(os.environ["LOCALAPPDATA"]) / "ZhaxxxxxxQAQ"
    lock = local / "app.lock"
    config = target / "config.json"
    config.write_text(json.dumps(dict(language="en", window=dict(desktop_resident=False),
                                      update=dict(check=False), hotkeys={})), "utf8")
    data = target / "data/data.json"
    data.parent.mkdir(exist_ok=True)
    items = [{"type": "record", "title": "卸载后保留", "id": "a", "created": "2026-12-01 10:00"}]
    data.write_text(json.dumps(dict(items=items)), "utf8")
    exe = target / "ZhaxxxxxxQAQ.exe"
    process = subprocess.Popen([exe], cwd=target)
    try:
        for _ in range(160):
            log = target / "logs/app.log"
            if log.exists() and f"v{VERSION} 启动" in log.read_text("utf8"):
                break
            assert process.poll() is None
            time.sleep(.1)
        assert lock.read_text("utf8").splitlines()[0] == str(process.pid)
        uninstall(target)
        assert process.wait(timeout=10) == 0
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
    assert not local.exists(), list(local.rglob("*"))[:8]
    assert json.loads(data.read_text("utf8"))["items"][0]["title"] == items[0]["title"]
    assert json.loads(config.read_text("utf8"))["language"] == "en"
    print("PASS", edition, "running instance saved, exited and kept data", flush=True)

    before = data.read_bytes()
    install(base / "test.exe", target)
    assert before == data.read_bytes()
    local.mkdir()
    lock.write_text("4294967294\nZhaxxxxxxQAQ.exe\n\n", "utf8")
    key = hashlib.sha256(str(target).lower().encode("utf-16-le")).hexdigest()[:16]
    cache = Path(os.environ["TEMP"]) / f"ZhaxxxxxxQAQ-{key}-ab34cd78"
    cache.mkdir()
    (cache / "ZhaxxxxxxQAQ_Setup_v1.4.2.exe").write_bytes(b"fixture")
    uninstall(target, purge=True)
    assert not cache.exists() and not lock.exists()
    assert not target.exists(), list(target.rglob("*"))[:10]
    print("PASS", edition, "reinstall, crash lock, temporary update, full removal", flush=True)


def verify_restart(base, target, edition, legacy):
    args = [base / "test.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    if legacy:
        assert target != base / "legacy-app" and not (base / "legacy-app").exists()
    else:
        args.extend([f"/DIR={target}", "/RESTARTAPP=1"])
    log = target / "logs/app.log"
    before = log.read_bytes() if log.exists() else b""
    subprocess.run(args, cwd=target, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), check=True, timeout=90)
    after = log.read_bytes()
    assert after.startswith(before)
    added = after[len(before):].decode("utf8")
    assert f"{VERSION} {edition} Python" in added and added.count("自检通过") == 1
    assert not (target / "logs/error.log").stat().st_size
    print("PASS", edition, "restart", "legacy" if legacy else "explicit directory", flush=True)


def verify_legacy_refusal(base, target, case, explicit=False, registered=None):
    """The no-/DIR legacy invocation must never create a new default install."""
    args = [base / "test.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    if explicit:
        args.extend([f"/DIR={target}", "/RESTARTAPP=1"])
    if registered is not None:
        args.append(f"/TESTREGISTERED={registered}")
    result = subprocess.run(args, cwd=target if target.is_dir() else base, timeout=60)
    assert result.returncode != 0, case
    assert not (base / "legacy-app").exists(), case
    print("PASS fail-closed", case, flush=True)


def verify(edition, previous, old_portable=None):
    win7 = edition == "win7"
    old = Path(old_portable).resolve() if old_portable else OUTPUT.parent / ("v" + previous) / package_name(previous, win7, True)
    current = OUTPUT / package_name(VERSION, win7, True)
    with tempfile.TemporaryDirectory(prefix="升级测试 ", dir=BUILD) as tmp, patch.dict(
            os.environ, LOCALAPPDATA=tmp, TEMP=tmp, TMP=tmp, QT_QPA_PLATFORM="offscreen"):
        base = Path(tmp)
        source = base / "payload"
        with ZipFile(current) as package:
            package.extractall(source)
        (source / "installed.txt").write_text(edition, encoding="ascii")
        compile_installer(source, base, "test.exe", win7, isolated=True)
        unknown = base / "没有旧软件的目录"
        unknown.mkdir()
        verify_legacy_refusal(base, unknown, "unregistered unknown origin")
        verify_legacy_refusal(base, base / "不存在的更新路径", "invalid explicit update path", explicit=True)
        assert not (base / "不存在的更新路径").exists()
        fresh = base / "全新 安装"
        install(base / "test.exe", fresh)
        verify_legacy_refusal(base, unknown, "stale registry pointing to modern installation", registered=fresh)
        assert not (fresh / "logs/app.log").exists()
        assert (fresh / "config.json").read_text("utf-8-sig") == '{"language":"en"}'
        assert len(list(fresh.glob("TestLinks/*.lnk"))) == 1
        check_bundle(fresh, edition)
        uninstall(fresh)
        assert (fresh / "config.json").exists()
        print("PASS", edition, "clean install, shortcut, uninstall", flush=True)
        install(base / "test.exe", fresh)
        live_uninstall(base, fresh, edition)
        for mode in ("便携", "安装"):
            target = base / ("旧 自定义安装 非默认目录" if mode == "安装" else mode)
            with ZipFile(old) as package:
                package.extractall(target)
            if mode == "安装":
                legacy_log(base, target, win7)
                # Actual v1.3.0 setup lacks installed.txt; the uninstall pair
                # is its installation evidence. Modern releases use the marker.
                if previous != "1.3.0":
                    (target / "installed.txt").write_text("installed", encoding="ascii")
            fixtures = {"config.json": '{"language":"zh","window":{"w":376}}',
                        "data/data.json": '{"items":[{"id":"old","type":"record","title":"旧事项"}]}',
                        "data/theme_assets/old.txt": "旧主题文件",
                        "data/program_shortcuts/00000000000000000000000000000000.lnk": "快捷方式占位文件",
                        "工作文件夹/项目甲/记录.txt": "保留",
                        "导出/历史.csv": "type,title\nrecord,项目", "legacy-marker.txt": "保留"}
            for rel, data in fixtures.items():
                p = target / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data.encode("utf8"))
            if mode == "便携":
                before = (target / "data/data.json").read_bytes()
                verify_legacy_refusal(base, target, "legacy portable does not become installed")
                assert (target / "data/data.json").read_bytes() == before and not (target / "installed.txt").exists()
                with ZipFile(current) as package:
                    package.extractall(target)
                assert not (target / "installed.txt").exists()
            else:
                if previous == "1.3.0":
                    # The former installer is not registered on the host. Test the same
                    # validated registration choice with a temporary fixture path.
                    with tempfile.TemporaryDirectory(prefix="registry-origin-", dir=base) as folder:
                        sibling = Path(folder) / "registered old"
                        shutil.copytree(target, sibling)
                        args = [base / "test.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/TESTREGISTERED={sibling}"]
                        subprocess.run(args, cwd=unknown, check=True, timeout=90)
                        assert (sibling / "data/data.json").read_bytes() == (target / "data/data.json").read_bytes()
                        assert not (base / "legacy-app").exists()
                        assert (sibling / "installed.txt").read_text("ascii") == edition
                        print("PASS validated legacy registry fallback", flush=True)
                verify_restart(base, target, edition, True)
                assert not (base / "legacy-app").exists()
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
            if mode == "安装":
                install(base / "test.exe", target)
                data = target / "data/data.json"
                data.write_bytes(b"broken")
                uninstall(target, purge=True, blocked=True)
                assert data.read_bytes() == b"broken"
                data.write_text(fixtures["data/data.json"], "utf8")
                uninstall(target, purge=True)
                for rel, content in fixtures.items():
                    if rel in ("config.json", "data/data.json") or "program_shortcuts" in rel:
                        assert not (target / rel).exists()
                    else:
                        assert (target / rel).read_bytes() == content.encode("utf8")
                print("PASS", edition, "damaged data blocked, projects, exports and unknown files protected", flush=True)
        # Inno 的临时卸载进程晚于入口进程退出，不能抢先删掉它还在用的完成标记。
        for _ in range(100):
            if not list(base.glob("is-*-uninstall.tmp/_unins-done.tmp")):
                break
            time.sleep(.1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", help="本地旧版本号，如 1.4.0-beta6")
    parser.add_argument("--edition", choices=("standard", "win7", "both"), default="both")
    parser.add_argument("--old-portable", type=Path, help="用于测试的已发布旧便携包（单一系统版本）")
    args = parser.parse_args()
    if args.old_portable and args.edition == "both":
        parser.error("--old-portable requires one --edition")
    for name in (("standard", "win7") if args.edition == "both" else (args.edition,)):
        verify(name, args.previous, args.old_portable)
