# -*- coding: utf-8 -*-
"""自动更新：查询 GitHub Releases 最新版本，下载安装包并一键更新。
GitHub 不可达时使用备用镜像。不上传用户的项目和设置。"""
from __future__ import annotations

import hashlib
from http.client import HTTPException
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
import webbrowser

from qt_compat import QT5
from qt_compat.QtCore import QObject, Qt, Signal
from qt_compat.QtGui import QGuiApplication
from qt_compat.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from i18n import tr, current_lang
from release import NOTES_140, REPO, asset_url, package_name, release_tag
from widgets import FramelessDialog

API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
TAG_URL = f"https://api.github.com/repos/{REPO}/releases/tags/"
# 国内镜像：jsDelivr 托管仓库内的 update.json（国内可访问），安装包经 ghfast 加速代理
MIRROR_JSON = "https://fastly.jsdelivr.net/gh/HeartAE866/ZhaxxxxxxQAQ@main/update.json"
USER_AGENT = "ZhaxxxxxxQAQ-Updater/1.0"
TIMEOUT = 8

# 各版本更新日志（zh / en），新版本发布时在此追加条目；弹窗展示最近三个版本
CHANGELOGS = {
    "1.4.0": {lang: "\n".join("· " + row for row in rows) for lang, rows in NOTES_140.items()},
    "1.3.0": {
        "zh": "🎉 主题系统大升级与稳定性优化：\n"
              "· 🎨 三合一主题：一个主题同时保存桌面+设置栏+紧凑模式全部设置，切换主题三者同步生效\n"
              "· 📏 记忆窗口尺寸与展开状态：自定义高度、项目栏/循环任务/网址直达收展状态重启后保持\n"
              "· 🔗 新增网址直达：行首自定义颜色色条、一键打开（无协议自动补全 https://）\n"
              "· ↔ 提醒、循环任务、网址直达支持自由拖拽排序（持久保存）\n"
              "· 🖱 设置栏滚轮防误触、紧凑模式体验完善（背景图片/透明度/内容自定义）\n"
              "· 🐛 修复：幽灵窗口、提醒「不提醒」选项失效、拖拽排序错乱、编辑循环任务崩溃等\n"
              "· 🎨 全新主题化输入对话框（保存主题/重命名规则等），告别白底白字",
        "en": "🎉 Theme system overhaul & stability improvements:\n"
              "· 🎨 3-in-1 themes: one theme saves desktop+settings+compact styles; switch applies all\n"
              "· 📏 Window size & collapse state memory across restarts\n"
              "· 🔗 New Quick Link type: custom color strip, one-click open (auto https://)\n"
              "· ↔ Reminders, recurring tasks & quick links support drag-sorting (persisted)\n"
              "· 🖱 Wheel guard in Settings; polished compact mode (bg image/opacity/content)\n"
              "· 🐛 Fixed: ghost windows, \"no reminder\" option, drag-sort glitch, recurring edit crash\n"
              "· 🎨 Themed input dialogs — no more white-on-white",
    },
    "1.2.1": {
        "zh": "🇨🇳 国内镜像与多项修复：\n"
              "· 🔄 新增国内镜像源：GitHub 无法访问时自动切换（jsDelivr + ghfast 加速），无需科学上网即可更新\n"
              "· 🌐 安装时可选语言（简体中文 / English），安装器直接写入应用\n"
              "· 🧹 卸载彻底：自动关闭运行中的软件，清理全部数据与开机自启项\n"
              "· 🐛 修复：高 DPI 缩放（125%/150%）下所有窗口显示不全\n"
              "· 🐛 修复：启动更新日志弹窗遮挡主窗口、拦截点击\n"
              "· 🐛 修复：设置窗口内容超出屏幕被截断（7 页全部支持滚动）\n"
              "· 🐛 修复：新建项目的文件夹按创建时间归档（不再用截止时间）",
        "en": "🇨🇳 China mirror & multiple fixes:\n"
              "· 🔄 China mirror source: auto-switches when GitHub is unreachable (jsDelivr + ghfast), update without a VPN\n"
              "· 🌐 Language selection during install (Simplified Chinese / English)\n"
              "· 🧹 Complete uninstall: auto-closes the running app, removes all data & auto-start entry\n"
              "· 🐛 Fixed: windows clipped on high-DPI scaling (125%/150%)\n"
              "· 🐛 Fixed: startup changelog dialog covering/blocking the main window\n"
              "· 🐛 Fixed: Settings window content cut off on small screens (all 7 pages scrollable)\n"
              "· 🐛 Fixed: new project folders archived by creation time (not deadline)",
    },
    "1.2.0": {
        "zh": "🎉 进入联网更新新阶段：\n"
              "· 🔄 新增自动更新：启动时检查 GitHub 新版本，发现更新后一键下载安装\n"
              "· 📜 新增更新日志：每次更新后展示本次更新内容（可勾选不再显示）\n"
              "· 🎨 关于页改版：版本号移至「软件更新」区域",
        "en": "🎉 A new stage with online updates:\n"
              "· 🔄 Auto-update: checks GitHub Releases on startup; one-click download & install\n"
              "· 📜 Changelog dialog: shown after each update (can be disabled)\n"
              "· 🎨 About page revamp: version moved to the Software Update section",
    },
    "1.1.4": {
        "zh": "· 🌐 中英双语界面：设置 → 个性化 可切换简体中文 / English\n"
              "· ✨ 平行文件夹生成规则：可建「财务」「运营」等多条规则，创建事项时自主选用\n"
              "· ♻ 恢复出厂设置：双重确认 + 10 秒倒计时，可勾选同时删除项目文件夹\n"
              "· 🐛 修复：窗口置顶无效；自定义子文件夹支持批量删除\n"
              "· ⚡ 性能深度优化，安装包精简至约 19MB",
        "en": "· 🌐 Bilingual UI: Simplified Chinese / English in Settings → Personalization\n"
              "· ✨ Multiple parallel folder rules (e.g. Finance / Operations), pick per task\n"
              "· ♻ Factory reset: double confirmation + 10s countdown, optional folder deletion\n"
              "· 🐛 Fixed: Always-on-Top; batch delete for custom subfolders\n"
              "· ⚡ Deep performance optimization, ~19 MB installer",
    },
    "1.1.3": {
        "zh": "· 🎨 全面界面美化与体验优化\n"
              "· 🐛 修复：屏幕吸管取色保存无效、设置界面回车误关、紧凑模式首次启动展开为空\n"
              "· ⚡ 安装包由 37MB 精简至 19MB",
        "en": "· 🎨 UI polish & experience improvements\n"
              "· 🐛 Fixed: eyedropper color not saving, Enter closing Settings, empty panel after first compact launch\n"
              "· ⚡ Installer slimmed from 37 MB to 19 MB",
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


def _fetch_json(url: str, timeout: int = TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _installer(tag, asset, source):
    """来源必须同时给出对应版本、发行类型和下载文件名。"""
    name = package_name(tag, QT5)
    if asset.get("name") != name:
        return None
    url = (asset.get("browser_download_url") if source == "github" else
           asset.get("mirror_url") or asset.get("url")) or ""
    expected = asset_url(tag, QT5)
    if url not in (expected, "https://ghfast.top/" + expected):
        return None
    digest = asset.get("digest") or asset.get("sha256") or ""
    if digest.startswith("sha256:"):
        digest = digest[7:]
    if digest and not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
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
    # 两个通道使用同一正式版本号。Win7 从对应标签读取独立的安装包和摘要。
    if QT5:
        channel = release_tag(tag, True)
        data = _fetch_json(TAG_URL + channel)
        if not _published(data, channel):
            return None
    for asset in data.get("assets") or []:
        match = _installer(tag, asset, "github")
        if match:
            return (tag, *match[:2], (data.get("body") or "").strip()[:300], match[2], "github")
    return None


def _mirror_latest():
    data = _fetch_json(MIRROR_JSON)
    tag = data.get("tag", "")
    if data.get("prerelease") or data.get("draft") or tag != release_tag(tag, False):
        return None
    # v1.3.0 仅读取顶层字段，顶层始终保留标准版。兼容版只查 win7。
    section = (data.get("win7") or {}) if QT5 else data
    match = _installer(tag, section, "mirror")
    if match:
        return (tag, *match[:2], (data.get("body") or "").strip()[:300], match[2], "mirror")
    return None


def check_latest():
    """从正式渠道返回 (版本、地址、文件名、说明、SHA256、来源)，无匹配包时不跨版。"""
    for lookup in (_github_latest, _mirror_latest):
        try:
            result = lookup()
            if result:
                return result
        except (OSError, HTTPException, ValueError, TypeError, AttributeError):
            continue
    return None


class UpdateCheck(QObject):
    """后台线程查询最新版本。"""
    result = Signal(object)

    def run(self):
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        self.result.emit(check_latest())


class UpdateDownload(QObject):
    """后台线程下载安装包。"""
    progress = Signal(int)
    done = Signal(str)       # 本地文件路径
    error = Signal(str)

    def __init__(self, url: str, dest: str, digest=""):
        super().__init__()
        self.url, self.dest = url, dest
        self.digest = digest
        self.cancelled = threading.Event()

    def run(self):
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        partial = self.dest + ".part"
        try:
            req = urllib.request.Request(self.url,
                                         headers={"User-Agent": USER_AGENT})
            digest = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=60) as r:
                total = int(r.headers.get("Content-Length") or 0)
                with open(partial, "xb") as f:
                    done = 0
                    while True:
                        if self.cancelled.is_set():
                            return
                        chunk = r.read(65536)
                        if not chunk:
                            break
                        if not done and not chunk.startswith(b"MZ"):
                            raise ValueError(tr("更新包校验失败，请重试。"))
                        digest.update(chunk)
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            self.progress.emit(int(done * 100 / total))
            if self.cancelled.is_set():
                return
            if (not done or (not total and not self.digest) or (total and total != done)
                    or (self.digest and digest.hexdigest() != self.digest)):
                raise ValueError(tr("更新包校验失败，请重试。"))
            os.replace(partial, self.dest)
            self.done.emit(self.dest)
        except Exception as e:
            self.error.emit(str(e))
        finally:
            try:
                os.remove(partial)
            except OSError:
                pass
            if self.cancelled.is_set() or not os.path.exists(self.dest):
                self.cleanup()

    def cleanup(self):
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


class UpdateDialog(FramelessDialog):
    """发现新版本：一键下载并安装更新。非模态 + 置顶 + 屏幕居中。"""
    ignored = Signal()                    # 用户选择忽略此版本
    install_requested = Signal()          # 安装器已启动，主程序应退出

    def __init__(self, parent, t: dict, tag: str, url: str, name: str,
                 body: str = "", digest: str = ""):
        super().__init__(parent, t, tr("发现新版本"), width=460)
        self.setModal(False)                     # 不阻塞主窗口
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.url, self.name, self.digest = url, name, digest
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
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)

        row = QHBoxLayout()
        row.addStretch()
        btn_later = QPushButton(tr("稍后"))
        btn_later.clicked.connect(self.reject)
        btn_ignore = QPushButton(tr("忽略此版本"))
        btn_ignore.clicked.connect(self._ignore)
        portable = getattr(sys, "frozen", False) and not os.path.isfile(
            os.path.join(os.path.dirname(sys.executable), "installed.txt"))
        label = tr("下载便携版") if portable else tr("立即更新")
        self.btn_now = btn_now = QPushButton(label, objectName="AccentButton")
        btn_now.setDefault(True)
        if portable:
            self.status.setText(tr("备份数据并退出应用后，将同版本类型的 ZIP 完整解压到原目录。"))
            archive = asset_url(tag, QT5, portable=True)
            btn_now.clicked.connect(lambda: webbrowser.open(archive))
        else:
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
        self.btn_now.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.status.setText(tr("正在下载更新…"))
        try:
            dest = os.path.join(tempfile.mkdtemp(prefix="ZhaxxxxxxQAQ-"), self.name)
        except OSError as e:
            self._failed(str(e))
            return
        self.dl = UpdateDownload(self.url, dest, self.digest)
        self.dl.progress.connect(self.progress.setValue)
        self.dl.error.connect(self._failed)
        self.dl.done.connect(self._install)
        self.dl.run()

    def _cancel_download(self):
        if self.dl is not None:
            self.dl.cancelled.set()

    def _failed(self, message):
        self.dl = None
        self.btn_now.setEnabled(True)
        self.status.setText(tr("下载失败：{e}").replace("{e}", message))

    def _install(self, path: str):
        if self.dl is None:
            return
        if self.dl.cancelled.is_set():
            self.dl.cleanup()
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
