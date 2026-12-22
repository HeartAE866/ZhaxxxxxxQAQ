# -*- coding: utf-8 -*-
"""检查版本和下载文件分别回退。备用清单和附件都可独立从 Gitee 获取。"""
from __future__ import annotations

import base64
import hashlib
from http.client import HTTPException
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.request
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from qt_compat import QT5
from qt_compat.QtCore import QObject, QStandardPaths, Qt, Signal
from qt_compat.QtGui import QGuiApplication
from qt_compat.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from i18n import tr, current_lang
from release import GITEE_REPO, NOTES_140, NOTES_141, REPO, asset_url, package_name, release_tag
from widgets import FramelessDialog

API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
TAG_URL = f"https://api.github.com/repos/{REPO}/releases/tags/"
GITEE_JSON = f"https://gitee.com/{GITEE_REPO}/raw/master/update.json"
GITEE_CONTENTS = f"https://gitee.com/api/v5/repos/{GITEE_REPO}/contents/update.json?ref=master"
# 保留既有 jsDelivr / ghfast 作为第三路，旧版清单字段不改含义。
MIRROR_JSON = "https://fastly.jsdelivr.net/gh/HeartAE866/ZhaxxxxxxQAQ@main/update.json"
USER_AGENT = "ZhaxxxxxxQAQ-Updater/1.0"
TIMEOUT = 8

# 各版本更新日志（zh / en），新版本发布时在此追加条目；弹窗展示最近三个版本
CHANGELOGS = {
    **{version: {lang: "\n".join("· " + row for row in rows) for lang, rows in notes.items()}
       for version, notes in (("1.4.1", NOTES_141), ("1.4.0", NOTES_140))},
    "1.3.0": {
        "zh": "主题系统大升级与稳定性优化：\n"
              "· 三合一主题：一个主题同时保存桌面+设置栏+紧凑模式全部设置，切换主题三者同步生效\n"
              "· 记忆窗口尺寸与展开状态：自定义高度、项目栏/循环任务/网址直达收展状态重启后保持\n"
              "· 新增网址直达：行首自定义颜色色条、一键打开（无协议自动补全 https://）\n"
              "· 提醒、循环任务、网址直达支持自由拖拽排序（持久保存）\n"
              "· 设置栏滚轮防误触、紧凑模式体验完善（背景图片/透明度/内容自定义）\n"
              "· 修复：幽灵窗口、提醒「不提醒」选项失效、拖拽排序错乱、编辑循环任务崩溃等\n"
              "· 全新主题化输入对话框（保存主题/重命名规则等），告别白底白字",
        "en": "Theme system overhaul & stability improvements:\n"
              "· 3-in-1 themes: one theme saves desktop+settings+compact styles; switch applies all\n"
              "· Window size & collapse state memory across restarts\n"
              "· New Quick Link type: custom color strip, one-click open (auto https://)\n"
              "· Reminders, recurring tasks & quick links support drag-sorting (persisted)\n"
              "· Wheel guard in Settings; polished compact mode (bg image/opacity/content)\n"
              "· Fixed: ghost windows, \"no reminder\" option, drag-sort glitch, recurring edit crash\n"
              "· Themed input dialogs — no more white-on-white",
    },
    "1.2.1": {
        "zh": "国内镜像与多项修复：\n"
              "· 新增国内镜像源：GitHub 无法访问时自动切换（jsDelivr + ghfast 加速），无需科学上网即可更新\n"
              "· 安装时可选语言（简体中文 / English），安装器直接写入应用\n"
              "· 卸载彻底：自动关闭运行中的软件，清理全部数据与开机自启项\n"
              "· 修复：高 DPI 缩放（125%/150%）下所有窗口显示不全\n"
              "· 修复：启动更新日志弹窗遮挡主窗口、拦截点击\n"
              "· 修复：设置窗口内容超出屏幕被截断（7 页全部支持滚动）\n"
              "· 修复：新建项目的文件夹按创建时间归档（不再用截止时间）",
        "en": "China mirror & multiple fixes:\n"
              "· China mirror source: auto-switches when GitHub is unreachable (jsDelivr + ghfast), update without a VPN\n"
              "· Language selection during install (Simplified Chinese / English)\n"
              "· Complete uninstall: auto-closes the running app, removes all data & auto-start entry\n"
              "· Fixed: windows clipped on high-DPI scaling (125%/150%)\n"
              "· Fixed: startup changelog dialog covering/blocking the main window\n"
              "· Fixed: Settings window content cut off on small screens (all 7 pages scrollable)\n"
              "· Fixed: new project folders archived by creation time (not deadline)",
    },
    "1.2.0": {
        "zh": "进入联网更新新阶段：\n"
              "· 新增自动更新：启动时检查 GitHub 新版本，发现更新后一键下载安装\n"
              "· 新增更新日志：每次更新后展示本次更新内容（可勾选不再显示）\n"
              "· 关于页改版：版本号移至「软件更新」区域",
        "en": "A new stage with online updates:\n"
              "· Auto-update: checks GitHub Releases on startup; one-click download & install\n"
              "· Changelog dialog: shown after each update (can be disabled)\n"
              "· About page revamp: version moved to the Software Update section",
    },
    "1.1.4": {
        "zh": "· 中英双语界面：设置 → 个性化 可切换简体中文 / English\n"
              "· 平行文件夹生成规则：可建「财务」「运营」等多条规则，创建事项时自主选用\n"
              "· 恢复出厂设置：双重确认 + 10 秒倒计时，可勾选同时删除项目文件夹\n"
              "· 修复：窗口置顶无效；自定义子文件夹支持批量删除\n"
              "· 性能深度优化，安装包精简至约 19MB",
        "en": "· Bilingual UI: Simplified Chinese / English in Settings → Personalization\n"
              "· Multiple parallel folder rules (e.g. Finance / Operations), pick per task\n"
              "· Factory reset: double confirmation + 10s countdown, optional folder deletion\n"
              "· Fixed: Always-on-Top; batch delete for custom subfolders\n"
              "· Deep performance optimization, ~19 MB installer",
    },
    "1.1.3": {
        "zh": "· 全面界面美化与体验优化\n"
              "· 修复：屏幕吸管取色保存无效、设置界面回车误关、紧凑模式首次启动展开为空\n"
              "· 安装包由 37MB 精简至 19MB",
        "en": "· UI polish & experience improvements\n"
              "· Fixed: eyedropper color not saving, Enter closing Settings, empty panel after first compact launch\n"
              "· Installer slimmed from 37 MB to 19 MB",
    },
}


def changelog_versions(current: str) -> list:
    """返回应展示的版本列表（含当前版本在内，最多 3 个，新→旧）。"""
    cur = version_tuple(current)
    vers = [v for v in CHANGELOGS if "-" not in v and version_tuple(v) <= cur]
    vers.sort(key=version_tuple, reverse=True)
    return vers[:3]


def version_tuple(v) -> tuple:
    """同一版本按 beta1、beta2、rc1、正式版的顺序比较。"""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)(?:-?(beta|rc)(\d*))?", (v or "").lower())
    if not m:
        return (0, 0, 0, 0, 0)
    stage = {"beta": 0, "rc": 1, None: 2}[m[4]]
    return (int(m[1]), int(m[2]), int(m[3]), stage, int(m[5] or 0))


def is_portable():
    return bool(getattr(sys, "frozen", False)) and not os.path.isfile(
        os.path.join(os.path.dirname(sys.executable), "installed.txt"))


def _check_gitee_response(response, cdn):
    # 原始文件和发行附件分别使用不同 CDN，不信任响应里返回的任意下载地址。
    final = urlsplit(response.geturl())
    if final.scheme != "https" or final.netloc not in ("gitee.com", cdn):
        raise ValueError("Unexpected Gitee redirect")


def _fetch_json(url: str, timeout: int = TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if url in (GITEE_JSON, GITEE_CONTENTS):
            _check_gitee_response(r, "raw.giteeusercontent.com")
        raw = r.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError("Oversized release metadata")
        return json.loads(raw.decode("utf-8-sig"))


def _installer(tag, asset, source, portable=False):
    """校验文件名、标签和固定仓库。清单不能任意指定下载主机。"""
    name = package_name(tag, QT5, portable)
    if asset.get("name") != name:
        return None
    expected = asset_url(tag, QT5, portable)
    gitee = asset_url(tag, QT5, portable, gitee=True)
    if source == "github":
        url = asset.get("browser_download_url")
        if url != expected:
            return None
    else:
        if asset.get("url", expected) != expected or asset.get("gitee_url", gitee) != gitee:
            return None
        mirror = asset.get("mirror_url") or asset.get("url")
        if mirror not in (expected, "https://ghfast.top/" + expected):
            return None
        url = gitee if source == "gitee" else mirror
    digest = asset.get("digest") or asset.get("sha256") or ""
    if digest.startswith("sha256:"):
        digest = digest[7:]
    if digest and not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        return None
    if source == "gitee" and not digest:
        return None
    return url, name, digest.lower()


def _published(data, tag):
    return (not data.get("prerelease") and not data.get("draft")
            and data.get("tag_name") == tag)


def _github_latest():
    data = _fetch_json(API_URL)
    tag = data.get("tag_name", "")
    if not _published(data, release_tag(tag, False)):
        return None
    if QT5:
        channel = release_tag(tag, True)
        data = _fetch_json(TAG_URL + channel)
        if not _published(data, channel):
            return None
    for asset in data.get("assets") or []:
        match = _installer(tag, asset, "github", is_portable())
        if match:
            return (tag, *match[:2], (data.get("body") or "").strip()[:300], match[2], "github")
    return None


def _manifest_latest(url, source):
    data = _fetch_json(url)
    if url == GITEE_CONTENTS:
        if data.get("encoding") != "base64" or data.get("path") != "update.json":
            return None
        raw = base64.b64decode("".join(data["content"].split()), validate=True)
        data = json.loads(raw.decode("utf-8-sig"))
    tag = data.get("tag", "")
    if data.get("prerelease") or data.get("draft") or tag != release_tag(tag, False):
        return None
    section = (data.get("win7") or {}) if QT5 else data
    match = _installer(tag, section, source)
    if not match:
        return None
    if is_portable():
        if "portable" in section:
            match = _installer(tag, section["portable"], source, True)
            if not match or not match[2]:
                return None
        else:
            # v1.4.0 旧清单只带 EXE 摘要。ZIP 走同版固定地址，校验长度、目录和 CRC。
            archive = asset_url(tag, QT5, True, gitee=source == "gitee")
            if source == "mirror":
                archive = "https://ghfast.top/" + archive
            match = archive, package_name(tag, QT5, True), ""
    return (tag, *match[:2], (data.get("body") or "").strip()[:300], match[2], source)


def check_latest():
    """GitHub → Gitee 原始文件及内容 API → 旧镜像。错误和缺包均不跨版本。"""
    for lookup in (_github_latest, lambda: _manifest_latest(GITEE_JSON, "gitee"),
                   lambda: _manifest_latest(GITEE_CONTENTS, "gitee"),
                   lambda: _manifest_latest(MIRROR_JSON, "mirror")):
        try:
            result = lookup()
            if result:
                return result
        except (OSError, HTTPException, ValueError, TypeError, AttributeError, KeyError):
            continue
    return None


def download_sources(tag, url, portable):
    """只替换同一版本、同一运行环境、同一类型的来源，不切换版本号或摘要。"""
    github = asset_url(tag, QT5, portable)
    gitee = asset_url(tag, QT5, portable, gitee=True)
    mirror = "https://ghfast.top/" + github
    if url not in (github, gitee, mirror):
        raise ValueError("Unexpected update URL")
    return tuple(dict.fromkeys((url, gitee, github, mirror)))


class UpdateCheck(QObject):
    """后台线程查询最新版本。"""
    result = Signal(object)

    def run(self):
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        self.result.emit(check_latest())


def _validate_archive(path):
    with ZipFile(path) as archive:
        names = archive.namelist()
        expected, other = ("PySide2", "PySide6") if QT5 else ("PySide6", "PySide2")
        if (names.count("ZhaxxxxxxQAQ.exe") != 1 or "installed.txt" in names
                or not any(n.startswith(f"_internal/{expected}/") for n in names)
                or any(n.startswith(f"_internal/{other}/") for n in names)
                or archive.testzip()):
            raise BadZipFile("Invalid portable package")


def _temporary_network_error(error):
    if isinstance(error, HTTPError):
        return error.code in (408, 500, 502, 503, 504)
    if isinstance(error, URLError):
        error = error.reason
    return isinstance(error, (socket.timeout, TimeoutError, ConnectionError, HTTPException))


class UpdateDownload(QObject):
    """下载失败时从空文件开始切源，始终使用检查版本时确认的同一摘要。"""
    progress = Signal(int)
    done = Signal(str)
    error = Signal(str)
    switching = Signal(str)

    def __init__(self, url: str, dest: str, digest="", *, alternatives=(), portable=False):
        super().__init__()
        # 未提供摘要的 EXE 只允许原下载地址，防止换源时降低校验要求。
        self.urls = (url, *alternatives) if digest or portable else (url,)
        self.dest = dest
        self.digest = digest
        self.portable = portable
        self.source = ""
        self.cancelled = threading.Event()

    def run(self):
        threading.Thread(target=self._work, daemon=True).start()

    def _transfer(self, url, partial):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        digest = hashlib.sha256()
        expected = b"PK\x03\x04" if self.portable else b"MZ"
        invalid = tr("更新包校验失败，请重试。")
        with urllib.request.urlopen(req, timeout=15) as r:
            if self.source == "gitee":
                _check_gitee_response(r, "foruda.gitee.com")
            total = int(r.headers.get("Content-Length") or 0)
            if total < 0 or not (total or self.digest):
                raise ValueError(invalid)
            done = 0
            with open(partial, "wb") as f:
                while not self.cancelled.is_set():
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    if not done and not chunk.startswith(expected):
                        raise ValueError(invalid)
                    digest.update(chunk)
                    done += len(chunk)
                    if total and done > total:
                        raise ValueError(invalid)
                    f.write(chunk)
                    if total:
                        self.progress.emit(int(done * 100 / total))
        if self.cancelled.is_set():
            return
        if (not done or (total and total != done)
                or (self.digest and digest.hexdigest() != self.digest)):
            raise ValueError(invalid)
        if self.portable and not self.digest:
            _validate_archive(partial)

    def _work(self):
        partial = None
        try:
            if self.cancelled.is_set():
                return
            with tempfile.NamedTemporaryFile(dir=os.path.dirname(self.dest), suffix=".part",
                                             delete=False) as f:
                partial = f.name
            attempts = list(self.urls)
            retried_gitee = False
            for index, url in enumerate(attempts):
                if self.cancelled.is_set():
                    return
                host = urlsplit(url).hostname
                self.source = {"gitee.com": "gitee", "github.com": "github"}.get(host, "mirror")
                if index:
                    self.progress.emit(0)
                    self.switching.emit(self.source)
                try:
                    self._transfer(url, partial)
                    break
                except (OSError, HTTPException, ValueError, BadZipFile) as exc:
                    if self.source == "gitee" and not retried_gitee and _temporary_network_error(exc):
                        retried_gitee = True
                        if self.cancelled.wait(0.5):
                            return
                        attempts.insert(index + 1, url)
                    elif index + 1 == len(attempts) or isinstance(exc, PermissionError):
                        raise
            if self.cancelled.is_set():
                return
            os.replace(partial, self.dest)
            partial = None
            self.done.emit(self.dest)
        except Exception as e:
            if not self.cancelled.is_set():
                self.error.emit(str(e))
        finally:
            if partial:
                try:
                    os.remove(partial)
                except OSError:
                    pass
            if self.cancelled.is_set() or not os.path.exists(self.dest):
                self.cleanup()

    def cleanup(self):
        if self.portable:
            return
        try:
            if os.path.isfile(self.dest):
                os.remove(self.dest)
            os.rmdir(os.path.dirname(self.dest))
        except OSError:
            pass


def center_on_screen(win):
    """以挂件所在的屏幕为准，避免把对话框放到任务栏下方。"""
    scr = win.parentWidget().screen() if win.parentWidget() else QGuiApplication.primaryScreen()
    g = scr.availableGeometry()
    win.setMaximumSize(g.width() - 24, g.height() - 24)
    win.adjustSize()
    win.move(g.center().x() - win.width() // 2,
              g.center().y() - win.height() // 2)


class ChangelogDialog(FramelessDialog):
    """更新日志：每次更新后展示最近三个版本的更新内容；「以后不再显示」默认勾选。
    非模态 + 置顶 + 屏幕居中：避免遮挡主窗口、避免拦截主窗口点击。"""

    def __init__(self, parent, t: dict, version: str):
        super().__init__(parent, t, tr("更新日志"), width=480)
        self.setModal(False)                     # 不阻塞主窗口
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        lang = "en" if current_lang() == "en" else "zh"
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        notes = QVBoxLayout(content)
        notes.setContentsMargins(0, 0, 8, 0)
        for v in changelog_versions(version):
            vtitle = QLabel(f"v{v}")
            vtitle.setStyleSheet("font-size:12pt;font-weight:bold;margin-top:6px;")
            notes.addWidget(vtitle)
            text = (CHANGELOGS.get(v) or {}).get(lang) or ""
            lbl = QLabel(text, wordWrap=True)
            lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            notes.addWidget(lbl)
        notes.addStretch()
        self.scroll.setWidget(content)
        self.body.addWidget(self.scroll, 1)

        self.no_more = QCheckBox(tr("以后不再显示更新日志"))
        self.no_more.setChecked(True)      # 默认勾选：以后不再打扰
        self.body.addWidget(self.no_more)

        row = QHBoxLayout()
        row.addStretch()
        btn_ok = QPushButton(tr("知道了"), objectName="AccentButton")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        row.addWidget(btn_ok)
        self.body.addLayout(row)
        center_on_screen(self)


def source_name(source):
    return {"github": "GitHub", "gitee": "Gitee", "mirror": "jsDelivr / ghfast"}.get(source, "—")


class UpdateDialog(FramelessDialog):
    """发现新版本：一键下载并安装更新。非模态 + 置顶 + 屏幕居中。"""
    ignored = Signal()                    # 用户选择忽略此版本
    install_requested = Signal()          # 安装器已启动，主程序应退出
    downloaded_from = Signal(str)

    def __init__(self, parent, t: dict, tag: str, url: str, name: str,
                 body: str = "", digest: str = ""):
        super().__init__(parent, t, tr("发现新版本"), width=460)
        self.setModal(False)                     # 不阻塞主窗口
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.url, self.name, self.digest = url, name, digest
        self.tag = tag
        self.dl = None
        self.rejected.connect(self._cancel_download)
        edition = tr("Win7 兼容版") if QT5 else tr("标准版")
        info = QLabel(tr("发现新版本 {v}，是否立即更新？").replace("{v}", f"{tag} · {edition}"))
        info.setWordWrap(True)
        info.setStyleSheet("font-size:12pt;font-weight:bold;")
        self.body.addWidget(info)
        if body:
            b = QLabel(body, wordWrap=True)
            b.setTextFormat(Qt.PlainText)
            b.setStyleSheet("color:#8a8aa0;font-size:9pt;")
            self.body.addWidget(b)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.body.addWidget(self.progress)
        self.status = QLabel("")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)

        row = QHBoxLayout()
        row.addStretch()
        btn_later = QPushButton(tr("稍后"))
        btn_later.clicked.connect(self.reject)
        btn_ignore = QPushButton(tr("忽略此版本"))
        btn_ignore.clicked.connect(self._ignore)
        self.portable = is_portable()
        label = tr("下载便携版") if self.portable else tr("立即更新")
        self.btn_now = btn_now = QPushButton(label, objectName="AccentButton")
        btn_now.setDefault(True)
        if self.portable:
            self.status.setText(tr("备份数据并退出应用后，将同版本类型的 ZIP 完整解压到原目录。"))
        btn_now.clicked.connect(self._download)
        row.addWidget(btn_later)
        row.addWidget(btn_ignore)
        row.addWidget(btn_now)
        self.body.addLayout(row)
        center_on_screen(self)

    def _ignore(self):
        self.ignored.emit()
        self.reject()

    def _download(self):
        if self.dl is not None:
            return
        try:
            if self.name != package_name(self.tag, QT5, self.portable):
                raise ValueError
            urls = download_sources(self.tag, self.url, self.portable)
        except ValueError:
            self._failed(tr("更新包校验失败，请重试。"))
            return
        if self.portable:
            downloads = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
            dest, _ = QFileDialog.getSaveFileName(self, tr("下载便携版"),
                                                   os.path.join(downloads, self.name), "ZIP (*.zip)")
            if not dest:
                return
            if not dest.lower().endswith(".zip"):
                self._failed(tr("请使用 .zip 文件名。"))
                return
        else:
            try:
                from install_session import PREFIX
                dest = os.path.join(tempfile.mkdtemp(prefix=PREFIX), self.name)
            except OSError as e:
                self._failed(str(e))
                return
        self.btn_now.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.status.setText(tr("正在下载更新…"))
        self.dl = UpdateDownload(self.url, dest, self.digest, alternatives=urls[1:], portable=self.portable)
        self.dl.progress.connect(self.progress.setValue)
        self.dl.switching.connect(self._switching)
        self.dl.error.connect(self._failed)
        self.dl.done.connect(self._install)
        self.dl.run()

    def _switching(self, source):
        self.status.setText(tr("正在切换至 {source} 重试…").format(source=source_name(source)))

    def _cancel_download(self):
        if self.dl is not None:
            self.dl.cancelled.set()

    def _failed(self, message):
        self.dl = None
        self.btn_now.setEnabled(True)
        self.progress.setVisible(False)
        self.status.setText(tr("下载失败：{e}").replace("{e}", message))

    def _install(self, path: str):
        if self.dl is None:
            return
        if self.dl.cancelled.is_set():
            self.dl.cleanup()
            return
        self.downloaded_from.emit(self.dl.source)
        if self.portable:
            self.progress.setValue(100)
            self.status.setText(tr("已保存至 {path}。备份数据并退出应用后，将 ZIP 完整解压到原目录。").format(path=path))
            self.btn_now.setText(tr("关闭"))
            self.btn_now.clicked.disconnect(self._download)
            self.btn_now.clicked.connect(self.accept)
            self.btn_now.setEnabled(True)
            self.dl = None
            return
        self.status.setText(tr("下载完成，正在启动安装…"))
        try:
            args = [path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
            if getattr(sys, "frozen", False):
                args.extend(["/DIR=" + os.path.dirname(sys.executable), "/RESTARTAPP=1"])
            subprocess.Popen(args)
        except OSError:
            self.dl.cleanup()
            self.dl = None
            self.btn_now.setEnabled(True)
            self.status.setText(tr("安装器启动失败，请重试。"))
            return
        self.accept()
        self.install_requested.emit()
