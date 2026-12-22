"""发布脚本与更新器共用的版本、说明与分发规则。"""
import re

REPO = "HeartAE866/ZhaxxxxxxQAQ"
GITEE_REPO = "HeartAE86/ZhaxxxxxxQAQ"
NOTES_141 = {
    "zh": (
        "统一界面图标，随主题和缩放调整。",
        "检查和下载更新支持自动切换 Gitee。",
        "自动匹配系统和安装类型，便携版可直接下载 ZIP。",
        "程序直达支持多选添加和独立保存快捷方式，已有快捷方式可批量补存。",
        "按文件夹规则自定义主页分栏层级，支持预览、改名和同级拖动排序。",
        "右键普通分栏或吸顶标题，可直接创建对应事项、登记以往工作或导入项目。",
        "批量导入可统一指定时间、沿用文件夹创建时间或逐项调整，并预览目标分栏。",
        "数据管理支持批量重新归类，保留原目录、创建时间和提醒。",
        "安装版新增保留数据和完全卸载两种模式，默认保护工作项目与导出文件。",
        "修复了一些bug和兼容性问题。",
    ),
    "en": (
        "The widget, menus, settings and dialogs share a new set of icons that adapt to your theme and display scale.",
        "Update checks and downloads automatically try Gitee if GitHub is unavailable.",
        "Updates match your Windows edition. Portable users can download the matching ZIP directly.",
        "Add multiple apps at once and save independent copies of new or existing shortcuts.",
        "Preview groups based on folder rules, choose their depth, rename them and drag siblings to reorder.",
        "Right-click a group or sticky heading to create an item, log past work or import projects.",
        "Preview imports and choose a shared filing time, folder creation times or individual times.",
        "Regroup projects in Data Management while keeping folders, creation times and reminders intact.",
        "Choose whether to keep app data during uninstall. Work and exports are protected by default.",
        "Fixed several bugs and compatibility issues.",
    ),
}
NOTES_140 = {
    "zh": (
        "搜索栏支持一键清空，清空后返回原来的列表位置。",
        "新增分栏吸顶和右侧滚动条，右键可收起或展开单个分栏及全部分栏。",
        "支持批量导入已有项目文件夹，预览并绑定原路径。",
        "新增程序直达，可绑定程序或快捷方式，自动显示程序图标并支持自定义。",
        "文件夹设置新增图文帮助，点击问号即可查看操作步骤。",
        "新增常驻桌面选项，按 Win+D 显示桌面时保留挂件。",
        "新增 Windows 7 SP1 64 位兼容版，检查更新时自动匹配版本。",
        "修复了一些bug和兼容性问题。",
    ),
    "en": (
        "Clear the search field in one click and return to your previous position.",
        "Use sticky headings and a scrollbar. Right-click to collapse or expand one or all sections.",
        "Preview and link existing project folders in bulk.",
        "Launch programs and shortcuts with their original icons or your own.",
        "Open illustrated guides from the question marks in Folder settings.",
        "Keep the widget visible when showing the desktop with Win+D.",
        "Windows 7 SP1 x64 now has its own edition with matching updates.",
        "Fixed several bugs and compatibility issues.",
    ),
}


def release_tag(version, win7):
    """旧正式版只认 Latest 中的首个 EXE，Win7 另发同版本的独立标签。"""
    if not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a stable release")
    return "v" + version.lstrip("v") + ("-win7" if win7 else "")


def asset_url(version, win7, portable=False, *, gitee=False):
    tag = release_tag(version, win7)
    origin = f"https://gitee.com/{GITEE_REPO}" if gitee else f"https://github.com/{REPO}"
    return f"{origin}/releases/download/{tag}/{package_name(version, win7, portable)}"


def package_name(version, win7, portable=False):
    if not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+(?:-(?:beta|rc|RC)[0-9]+)?", version):
        raise ValueError("Invalid release version")
    edition = "ZhaxxxxxxQAQ_Win7_x64" if win7 else "ZhaxxxxxxQAQ"
    kind, ext = ("Portable", "zip") if portable else ("Setup", "exe")
    return f"{edition}_{kind}_v{version.lstrip('v')}.{ext}"
