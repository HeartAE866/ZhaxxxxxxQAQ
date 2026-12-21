"""在 Windows 开发机上按发行类型独立冻结、检查、打包。"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from release import package_name

NAME = "ZhaxxxxxxQAQ"
VERSION = re.search(r'^APP_VERSION = "([^"]+)"', (ROOT / "app/core.py").read_text("utf8"), re.M)[1]
BUILD = ROOT / "build"
OUTPUT = ROOT / "安装包" / ("v" + VERSION)
ISCC = Path(os.environ.get("ISCC", Path.home() / "AppData/Local/Programs/Inno Setup 6/ISCC.exe"))
INTERPRETERS = {"win7": BUILD / "win7-env/tools/python.exe", "standard": ROOT / "venv/Scripts/python.exe"}
WINDOWS = os.environ["SystemRoot"]
SYSTEM_PATH = os.pathsep.join([str(Path(WINDOWS) / "System32"), WINDOWS])


def file_version(version):
    # Windows 数字版本也要保持 beta < RC < 正式版。
    release, _, stage = version.lower().partition("-")
    revision = 65535
    if stage:
        number = int(re.search(r"\d+$", stage)[0])
        if not 0 < number < 1000:
            raise ValueError("Invalid release counter")
        revision = number + (1000 if stage.startswith("rc") else 0)
    return (*map(int, release.split(".")), revision)


def version_info(win7):
    parts = file_version(VERSION)
    desc = NAME + (" - Windows 7 SP1 x64" if win7 else " - Standard x64")
    return f"""VSVersionInfo(
        ffi=FixedFileInfo(filevers={parts}, prodvers={parts}, OS=0x40004, fileType=1),
        kids=[StringFileInfo([StringTable('080404b0', [
            StringStruct('CompanyName', 'HeartAE866'),
            StringStruct('FileDescription', '{desc}'),
            StringStruct('ProductName', '{NAME}'),
            StringStruct('OriginalFilename', '{NAME}.exe'),
            StringStruct('FileVersion', '{VERSION}'),
            StringStruct('ProductVersion', '{VERSION}')])]),
            VarFileInfo([VarStruct('Translation', [2052, 1200])])])"""


def freeze(temp, edition):
    win7 = edition == "win7"
    python = INTERPRETERS[edition]
    if win7 and not python.with_name("qt.conf").exists():
        # PyInstaller 自己的 Qt 5 探针也会丢失路径中的中文，改用解释器相对路径。
        python.with_name("qt.conf").write_text("[Paths]\nPrefix=Lib/site-packages/PySide2\n",
                                               encoding="ascii")
    binding = "PySide2" if win7 else "PySide6"
    other = "PySide6" if win7 else "PySide2"
    expected = (3, 8) if win7 else (3, 14)
    verify = (f"import sys,struct,{binding}; "
              f"assert sys.version_info[:2]=={expected} and struct.calcsize('P')==8; "
              f"print(sys.version, {binding}.__version__)")
    subprocess.run([python, "-X", "utf8", "-c", verify], check=True)
    info = temp / "version.txt"
    info.write_text(version_info(win7), encoding="utf8")
    cmd = [python, "-X", "utf8", "-m", "PyInstaller", "--windowed", "--noupx",
           "--log-level", "WARN", "--name", NAME, "--version-file", info,
           "--specpath", temp, "--workpath", temp / "work", "--distpath", temp / "dist",
           "--icon", ROOT / "resources/tray_round.ico", "--add-data", f"{ROOT / 'resources'};resources",
           "--exclude-module", other, "--exclude-module", "qt_compat.QtTest"]
    for sub in ("Quick", "Qml", "Pdf", "OpenGL", "OpenGLWidgets", "Network", "Svg", "Test",
                "VirtualKeyboard", "WebSockets", "WebEngine", "PrintSupport", "Multimedia", "Sql"):
        cmd.extend(["--exclude-module", binding + ".Qt" + sub])
    # 不从其他桌面软件的 PATH 搜索 DLL。UCRT 由系统提供，安装前检查。
    subprocess.run(cmd + [ROOT / "app/main.py"], check=True, cwd=ROOT,
                   env=dict(os.environ, PATH=SYSTEM_PATH, PYINSTALLER_CONFIG_DIR=str(temp / "cache")))
    bundle = temp / "dist" / NAME
    internal = bundle / "_internal"
    # Qt 插件只保留窗口、离屏自检、原生风格与业务支持的图片格式。
    plugins = internal / binding / "plugins"
    keep = {"qwindows.dll", "qoffscreen.dll", "qjpeg.dll", "qico.dll", "qwebp.dll",
            "qmodernwindowsstyle.dll", "qwindowsvistastyle.dll"}
    for p in plugins.rglob("*.dll"):
        if p.name.lower() not in keep:
            p.unlink()
    qt = "Qt5" if win7 else "Qt6"
    required = {qt + x + ".dll" for x in ("Core", "Gui", "Widgets")}
    if win7:
        # pyside2.abi3.dll 直接导入 Qt5Qml，而 Qt5Qml 又依赖 Qt5Network。
        required.update({"Qt5Qml.dll", "Qt5Network.dll"})
    for p in (internal / binding).glob("*.dll"):
        if p.name == "opengl32sw.dll" or (p.name.startswith(qt)
                and p.name not in required):
            p.unlink()
    for dll in required:
        if not (internal / binding / dll).is_file():
            raise RuntimeError(f"Missing {dll}")
    if win7:
        # 不引入开发机 System32 中的新版运行库，使用 PySide2 自带的 VC++ 运行库。
        vendor = python.parent / "Lib/site-packages/PySide2"
        for dll in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
                    "vcruntime140.dll", "vcruntime140_1.dll", "concrt140.dll"):
            shutil.copyfile(vendor / dll, internal / dll)
        check_win7(bundle)
    for component in ("qwindows.dll", "qoffscreen.dll", "qjpeg.dll", "qico.dll"):
        if not list(plugins.rglob(component)):
            raise RuntimeError(f"Missing Qt plugin: {component}")
    if (internal / other).exists() or len(list((internal / "resources/folder_help").rglob("*.png"))) != 32:
        raise RuntimeError("Mixed bindings or missing tutorial resources")
    return bundle


def check_win7(bundle):
    """拒绝混入新版系统 DLL、架构不符、子系统版本过高及已知的不兼容导入。"""
    import pefile
    binaries = [p for p in bundle.rglob("*") if p.suffix.lower() in {".exe", ".pyd", ".dll"}]
    names = {p.name.lower() for p in binaries}
    system = {"advapi32", "bcrypt", "comctl32", "crypt32", "d3d11", "d3d9", "dnsapi", "dwmapi",
              "dxgi", "gdi32", "imm32", "iphlpapi", "kernel32", "mpr", "msvcrt", "netapi32", "ntdll",
              "ole32", "oleaut32", "rpcrt4", "shell32", "shlwapi", "user32", "userenv", "uxtheme",
              "version", "winmm", "ws2_32", "wtsapi32", "ucrtbase"}
    incompatible = {b"GetSystemTimePreciseAsFileTime", b"GetDpiForWindow", b"SetThreadDescription",
                    b"SetProcessDpiAwarenessContext", b"GetDpiForSystem", b"GetTempPath2W",
                    b"SetThreadDpiAwarenessContext", b"WaitOnAddress", b"CreateFile2"}
    for p in binaries:
        if p.name.lower().startswith("api-ms-") or p.name.lower() == "ucrtbase.dll":
            raise RuntimeError(f"Unexpected system DLL: {p.name}")
        with pefile.PE(str(p), fast_load=True) as image:
            h = image.OPTIONAL_HEADER
            if (image.FILE_HEADER.Machine != 0x8664 or
                    (h.MajorSubsystemVersion, h.MinorSubsystemVersion) > (6, 1)):
                raise RuntimeError(f"Wrong target: {p.name}")
            image.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
            for entry in getattr(image, "DIRECTORY_ENTRY_IMPORT", []):
                dll = entry.dll.decode("ascii").lower()
                if dll in names or dll.startswith("api-ms-win-crt-"):
                    continue
                if dll[:-4] not in system or any(item.name in incompatible for item in entry.imports):
                    raise RuntimeError(f"Check Win7 imports: {p.name} -> {dll}")
    print("Win7 x64 PE checks:", len(binaries), flush=True)


def check_bundle(bundle, edition):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    for name in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env["PATH"] = SYSTEM_PATH
    result = subprocess.run([bundle / (NAME + ".exe"), "--check-runtime"],
                            cwd=bundle, env=env, timeout=30)
    log = (bundle / "logs/app.log").read_text("utf8")
    print(log, flush=True)
    if (result.returncode or (bundle / "logs/error.log").stat().st_size
            or f"{VERSION} {edition} Python" not in log or "自检通过" not in log):
        raise RuntimeError("Frozen app failed self-test")


def check_installer(path, win7):
    import pefile
    with pefile.PE(str(path), fast_load=True) as pe:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        strings = next(info.StringTable[0].entries for group in pe.FileInfo for info in group
                       if info.Key == b"StringFileInfo")
        expected = NAME + (" Win7" if win7 else "")
        version = pe.VS_FIXEDFILEINFO[0]
        parts = (version.FileVersionMS >> 16, version.FileVersionMS & 65535,
                 version.FileVersionLS >> 16, version.FileVersionLS & 65535)
        if (strings[b"ProductName"].decode().strip() != expected
                or strings[b"ProductVersion"].decode().strip() != VERSION
                or parts != file_version(VERSION)):
            raise RuntimeError(f"Installer metadata mismatch: {path.name}")


def compile_installer(bundle, folder, name, win7, *, isolated=False):
    numeric = ".".join(map(str, file_version(VERSION)))
    subprocess.run([ISCC, "/Q", f"/O{folder}", "/F" + name[:-4],
                    f"/DSourceDir={bundle}", f"/DAppVersion={VERSION}", f"/DFileVersion={numeric}",
                    *(["/DWin7"] if win7 else []), *(["/DUpgradeTest"] if isolated else []),
                    ROOT / "scripts/installer.iss"], check=True)
    check_installer(folder / name, win7)


def build(edition):
    win7 = edition == "win7"
    installer = package_name(VERSION, win7)
    archive = package_name(VERSION, win7, portable=True)
    print("Building", edition, VERSION, flush=True)
    with tempfile.TemporaryDirectory(prefix=edition + "-", dir=BUILD) as work:
        temp = Path(work)
        bundle = freeze(temp, edition)
        for file in ("LICENSE", "使用说明.md"):
            shutil.copyfile(ROOT / file, bundle / file)
        with ZipFile(temp / archive, "w", compression=ZIP_DEFLATED) as z:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(bundle))
        check_dir = temp / "便携 自检"
        with ZipFile(temp / archive) as z:
            z.extractall(check_dir)
        check_bundle(check_dir, edition)
        (bundle / "installed.txt").write_text(edition, encoding="ascii")
        compile_installer(bundle, temp, installer, win7)
        for name in (installer, archive):
            file = OUTPUT / name
            (temp / name).replace(file)
            print(file, round(file.stat().st_size / (1024 * 1024), 1), "MiB", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", choices=["win7", "standard", "both"], default="both", nargs="?")
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if not ISCC.is_file():
        raise SystemExit("Set ISCC to the Inno Setup 6 compiler path")
    for edition in (INTERPRETERS if args.edition == "both" else [args.edition]):
        build(edition)
