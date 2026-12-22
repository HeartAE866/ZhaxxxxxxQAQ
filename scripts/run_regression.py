"""运行稳定回归集。旧脚本也在临时副本运行，不读取或写入用户数据。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
LEGACY = """bug_fixes compact_bg_switch compact_diy_binding compact_theme_repro
fit_fix input_dialog refresh_ops reminder_sort theme_binding theme_sync_repro
theme_triple unified_themes user_height""".split()


def run():
    failures = []
    scripts = sorted(p for stage in ("beta", "rc")
                     for p in (ROOT / "scripts").glob(f"test_{stage}[0-9]*.py"))
    names = [p.name for p in scripts] + ["test_release.py", "test_gitee.py", "test_icons.py"]
    names.extend(f"test_{name}.py" for name in LEGACY)
    with TemporaryDirectory(prefix="回归 ") as tmp:
        folder = Path(tmp)
        for source in ("app", "resources", "scripts"):
            shutil.copytree(ROOT / source, folder / source, ignore=shutil.ignore_patterns("__pycache__"))
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", TEMP=tmp, TMP=tmp, PYTHONUTF8="1")
        for name in names:
            try:
                p = subprocess.run([sys.executable, "-X", "utf8", folder / "scripts" / name],
                                   cwd=folder, env=env, capture_output=True, encoding="utf-8",
                                   errors="replace", timeout=90)
            except subprocess.TimeoutExpired:
                failures.append(name)
                print("TIMEOUT", name, flush=True)
                continue
            log = p.stdout + "\n" + p.stderr
            if p.returncode or any(s in log for s in ("Traceback (most recent call last)", "FAILED", "FAIL:", "❌")):
                failures.append(name)
                print("FAIL", name, log[-3000:], flush=True)
            else:
                print("PASS", name, next((s for s in log.splitlines() if s.startswith("Ran ")), ""), flush=True)
    print(f"Passed {len(names)-len(failures)}/{len(names)}", failures)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(run())
