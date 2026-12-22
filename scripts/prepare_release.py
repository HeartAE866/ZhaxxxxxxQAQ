"""校验本地发行包，生成离线分发清单、各渠道附件和校验文件。不会上传文件。"""
import hashlib
import json
import shutil
from zipfile import ZipFile

from build_release import NAME, OUTPUT, ROOT, VERSION, check_installer, package_name
from release import NOTES_141, asset_url, release_tag


def check_zip(path, win7):
    with ZipFile(path) as z:
        names = z.namelist()
        if z.testzip() or len(set(names)) != len(names):
            raise ValueError(f"Invalid ZIP: {path.name}")
        allowed = {NAME + ".exe", "使用说明.md", "LICENSE"}
        if {n for n in names if not n.startswith("_internal/")} != allowed:
            raise ValueError("Unexpected files in portable root")
        if z.read("使用说明.md") != (ROOT / "使用说明.md").read_bytes():
            raise ValueError("Manual out of date")
        if z.read("LICENSE") != (ROOT / "LICENSE").read_bytes():
            raise ValueError("Incorrect license")
        for name in names:
            parts = name.replace("\\", "/").lower().split("/")
            if any(p in ("", ".", "..", "config.json", "data.json", "app.lock", "installed.txt")
                   or p.endswith((".log", ".tmp")) for p in parts):
                raise ValueError(f"Unexpected file: {name}")
        for binding, expected in (("PySide2", win7), ("PySide6", not win7)):
            if any(n.startswith("_internal/" + binding + "/") for n in names) != expected:
                raise ValueError("Incorrect Qt edition")
        shots = [n for n in names if n.startswith("_internal/resources/folder_help/") and n.endswith(".png")]
        if len(shots) != 32:
            raise ValueError("Missing help images")


def prepare():
    tag = "v" + VERSION
    stable = "-" not in VERSION
    notes = ROOT / "docs" / f"RELEASE_NOTES_{tag}.md"
    if not notes.is_file() or tag not in notes.read_text("utf8").splitlines()[0]:
        raise ValueError(f"Release notes missing or out of date: {notes}")
    checks = {}
    manifest = {"tag": tag, "prerelease": not stable, "draft": not stable}
    channels = []
    for win7 in (False, True):
        name = package_name(tag, win7)
        archive = package_name(tag, win7, True)
        check_installer(OUTPUT / name, win7)
        check_zip(OUTPUT / archive, win7)
        for file in (name, archive):
            with (OUTPUT / file).open("rb") as f:
                checks[file] = hashlib.file_digest(f, "sha256").hexdigest()
        if stable:
            url = asset_url(tag, win7)
            channels.append(dict(tag_name=release_tag(tag, win7), make_latest="false" if win7 else "true",
                                 prerelease=False, files=[name, archive]))
        else:
            url = f"https://github.com/HeartAE866/{NAME}/releases/download/{tag}/{name}"
        section = manifest.setdefault("win7", {}) if win7 else manifest
        section.update(name=name, url=url, mirror_url="https://ghfast.top/" + url, sha256=checks[name])
        if stable:
            # 旧客户端仍按原规则解析 url 和 mirror_url。新版另读 Gitee 和 ZIP。
            section["gitee_url"] = asset_url(tag, win7, gitee=True)
            section["portable"] = {
                "name": archive, "url": asset_url(tag, win7, True),
                "gitee_url": asset_url(tag, win7, True, gitee=True), "sha256": checks[archive],
            }
    if stable:
        body = "\n".join("- " + entry for entry in NOTES_141["zh"])
        if body not in notes.read_text("utf8") or len(body) > 300:
            raise ValueError("Release notes out of sync or too long for older clients")
        manifest["body"] = body
        for channel in channels:
            folder = OUTPUT / "GitHub" / channel["tag_name"]
            folder.mkdir(parents=True, exist_ok=True)
            if set(p.name for p in folder.iterdir()) - set(channel["files"]):
                raise ValueError(f"Unexpected assets in {folder}")
            for filename in channel["files"]:
                shutil.copyfile(OUTPUT / filename, folder / filename)
                with (folder / filename).open("rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != checks[filename]:
                        raise ValueError("Staging checksum mismatch")
        (OUTPUT / "channels.json").write_text(json.dumps(channels, indent=2) + "\n", "utf8")
    else:
        manifest["body"] = tag
    target = OUTPUT / ("update.json" if stable else "update.draft.json")
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", "utf8")
    (OUTPUT / "SHA256SUMS.txt").write_text("".join(f"{sha}  {name}\n" for name, sha in checks.items()), "ascii")
    shutil.copyfile(ROOT / "scripts/verify_target.ps1", OUTPUT / "verify_target.ps1")
    shutil.copyfile(notes, OUTPUT / "RELEASE_NOTES.md")
    print(f"PASS {tag}: {len(checks)} artifacts, hashes, private files, editions and documentation")


if __name__ == "__main__":
    prepare()
