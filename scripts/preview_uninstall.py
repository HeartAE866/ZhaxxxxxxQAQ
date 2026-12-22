"""RC 体验用。仅展示卸载对话框，不启动卸载器、不读写用户配置或事项。"""
import sys
from pathlib import Path

project = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project / "app"))

from qt_compat import run_qt
from qt_compat.QtGui import QIcon
from qt_compat.QtWidgets import QApplication, QLabel, QMessageBox
from uninstall import Options


def preview():
    app = QApplication([])
    app.setWindowIcon(QIcon(str(project / "resources/tray_round.ico")))
    folder = Path("C:/示例安装目录/ZhaxxxxxxQAQ")
    dialog = Options(folder, False, True)
    dialog.setWindowTitle("ZhaxxxxxxQAQ · RC2 卸载预览")
    hint = QLabel("仅供体验 · 使用模拟项目，不会退出应用或删除任何文件")
    hint.setStyleSheet("color:#10674d;background:#e4f5ec;padding:10px;border-radius:5px;")
    dialog.layout().insertWidget(0, hint)
    dialog.next_btn.setText("预览下一步")
    dialog.keep.setChecked(True)
    dialog.adjustSize()
    if not run_qt(dialog):
        return
    if dialog.full.isChecked():
        targets = [folder / "工作文件夹/设计/示例海报",
                   folder / "导出/export_20261222_110000_000000.csv"] if dialog.extra.isChecked() else []
        if not dialog.confirm(targets):
            return
    QMessageBox.information(None, dialog.windowTitle(), "预览结束。应用和全部文件均保持原样。")


if __name__ == "__main__":
    preview()
