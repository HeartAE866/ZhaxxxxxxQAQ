"""安装包自检。使用独立临时数据，不获取正式单实例锁、不注册热键、不联网。"""
import logging
import os
import sys
import tempfile
from types import SimpleNamespace

import core
import theme
from qt_compat import QT5, run_qt
from qt_compat.QtCore import QEventLoop, QLockFile, QTimer, qVersion
from qt_compat.QtGui import QIcon, QImage
from qt_compat.QtWidgets import QApplication, QSystemTrayIcon


def check():
    from folder_help import HelpButton
    from icons import PATHS, icon
    from main_window import FloatWindow
    from program_icons import _windows_icon
    from settings import SettingsWindow
    from updater import CHANGELOGS, changelog_versions
    from projects import ProjectImportDialog
    from programs import ProgramBatchDialog

    core.install_excepthook()
    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    core.log.info("自检 %s %s Python %s Qt %s %s Windows %s", core.APP_VERSION,
                  "win7" if QT5 else "standard", sys.version.split()[0], qVersion(),
                  qt.platformName(), sys.getwindowsversion()[:3])
    with tempfile.TemporaryDirectory(prefix="兼容 自检") as folder:
        path = os.path.join(folder, "app.lock")
        lock = QLockFile(path)
        if not lock.tryLock(0) or QLockFile(path).tryLock(0):
            raise RuntimeError("Single-instance lock failed")
        lock.unlock()
        app = SimpleNamespace(qapp=qt, config=core.Config(os.path.join(folder, "config.json")),
                              store=core.DataStore(os.path.join(folder, "data.json")))
        app.store.add(core.new_item("record", "测试事项"))
        app.t = app.config.get("theme")
        theme.apply_desktop_style(qt, app.t)
        app.tray = QSystemTrayIcon(QIcon(os.path.join(core.RES_DIR, "tray.png")), qt)
        app.win = FloatWindow(app)
        sw = app.settings_win = SettingsWindow(app)
        sw.goto_folder_page()
        sw.show()
        regroup = ProjectImportDialog(sw, app.t, app.store, items=app.store.items)
        if not regroup.confirm.isEnabled() or not regroup.tree.topLevelItem(0).text(3):
            raise RuntimeError("Grouping preview failed")
        regroup.reject()
        batch = ProgramBatchDialog(app.win, app.t, app.store, [sys.executable])
        if not batch.confirm.isEnabled():
            raise RuntimeError("Program preview failed")
        batch.reject()
        loop = QEventLoop()
        QTimer.singleShot(80, loop.quit)
        run_qt(loop)
        if (app.win.btn_huo.icon().isNull() or sw.nav.currentItem().icon().isNull()
                or any(icon(name, app.t["text"]).pixmap(16, 16).isNull() for name in PATHS)):
            raise RuntimeError("Interface icon check failed")
        if (app.tray.icon().isNull() or QImage(core.ICON_PATH).isNull()
                or _windows_icon(sys.executable).isNull()
                or len(sw.findChildren(HelpButton)) != 6
                or app.win.grab().isNull() or sw.grab().isNull()
                or not changelog_versions(core.APP_VERSION)
                or core.APP_VERSION.split("-")[0] not in CHANGELOGS
                or core.DataStore(app.store.path).items != app.store.items):
            raise RuntimeError("Runtime or resources check failed")
        sw.close()
        app.win.hide()
        qt.processEvents()
        core.log.info("自检通过")
        logging.shutdown()
    return 0
