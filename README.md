# ZhaxxxxxxQAQ —— 轻量桌面工作记事录 / Lightweight Desktop Work Journal

一个贴在桌面上的无边框磨砂悬浮记事挂件：自动创建项目文件夹、工作记录、待办事项、循环任务、定时提醒、下班倒计时。
A frameless, frosted-glass floating widget on your desktop: auto-created project folders, work logs, todos, recurring tasks, reminders, and an off-work countdown.

**项目和设置保存在本机，日常记事可离线使用。**
可在「设置 → 关于」关闭启动检查更新。检查版本和下载更新包时，若 GitHub 无法连接，程序会自动尝试 Gitee。

![Version](https://img.shields.io/badge/source-v1.4.1-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/Python-3.14+-8A2BE2)
![PySide6](https://img.shields.io/badge/UI-PySide6-4fc3f7)

---

## v1.4.1 · 下载

本版包含程序多选、规则分栏、批量归类、安全卸载、统一图标和 Gitee 更新回退。已安装早期 v1.4.1 的用户请先备份数据、退出托盘，再手动下载对应版本覆盖原目录。同版本号不会触发自动更新，请勿先卸载。[查看更新日志](docs/RELEASE_NOTES_v1.4.1.md)

| Windows 64 位系统 | 安装版 | 便携版 |
| --- | --- | --- |
| Windows 10 (1809+) / Windows 11 | [Gitee 直下](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Setup_v1.4.1.exe) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Setup_v1.4.1.exe) | [Gitee 直下](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Portable_v1.4.1.zip) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Portable_v1.4.1.zip) |
| Windows 7 SP1 | [Gitee 直下](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Setup_v1.4.1.exe) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Setup_v1.4.1.exe) | [Gitee 直下](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Portable_v1.4.1.zip) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Portable_v1.4.1.zip) |

[使用说明](使用说明.md) · [系统兼容性与常见问题](docs/COMPATIBILITY.md)

[Gitee](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases) · [GitHub Releases](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases)

---

![English UI](docs/screenshots/main_en.png)

![中文界面](docs/screenshots/main_zh.png)

---

## English

### ✨ Killer Feature: Auto-Created Project Folders, One-Click Access

**A blessing for working people.** No more manual folder creation:

- When you log a task, a folder structure is auto-created: `Work Folder\2026\07\2026.7.31TaskName` (year/month/project levels are fully customizable; duplicates get auto-numbered)
- Recurring tasks go to `Work Folder\Recurring\TaskName`
- Click the **📁 icon** next to any item to open its folder instantly — bound folders open directly, unbound ones are created on the fly
- **Multiple parallel rules**: create several rules (e.g. Finance / Operations) and pick the right one per task — finance items go to the finance path, operations to the operations path
- Manual binding, custom subfolders, rebinding and unbinding are all supported
- Everything stays organized by Year → Month → Project automatically

![Auto-created folders](docs/screenshots/folder_en.png)

### Features

- **Frameless frosted floating window**: sits on the desktop layer, no taskbar entry, tray-only; drag, 8-direction edge resize, position memory
- **⚡ Get to Work**: one-click add todos, log past work (pick the time), recurring tasks, one-time reminders
- **Year → Month → Task grouping**: collapsible sections, window height auto-fits content
- **Recurring tasks**: daily/weekly/monthly/quarterly/yearly, with "complete current" and history
- **Reminders**: todo deadline reminders (with advance time), recurring task alerts, one-time reminder popups (Done / Snooze 5·30·60 min / custom)
- **Off-work countdown**: live clock + time-until-off-work (customizable text & format, workday-aware)
- **DIY backgrounds**: per-component background (solid color or image + opacity) for panel/header/reminder bar/clock/dialogs
- **Theming**: independent themes for the desktop window and settings window, on-screen color picker (eyedropper), fonts, opacity, corner radius, light/dark presets, theme import/export
- **Global hotkeys**: `Ctrl+Shift+Z+X` opens settings, `Ctrl+Shift+Z+P` toggles click-through; custom 4-key combos
- **Compact mode**: collapse into a mini bar showing the most urgent item; click to expand, drag to move
- **Data management**: full-text search, type filters, JSON/CSV export/import (duplicate-safe), guarded deletion, tag manager, recurring history
- **🌐 Bilingual**: Simplified Chinese / English UI, switchable in Settings → Personalization
- **🔄 Auto-update**: updates use GitHub with Gitee fallback. Use Settings → About to check manually or turn off startup checks.
- **v1.4.1 installers** weigh 27.9 MiB for standard x64 and 26.8 MiB for the Windows 7 x64 edition.

![Settings](docs/screenshots/settings_en.png)

### Install

Download the installer from [Gitee Releases](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases) or [GitHub Releases](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases)
(`ZhaxxxxxxQAQ_Setup_v1.4.1.exe`) and run it.

**If GitHub is unavailable:** use the direct Gitee file links above or [Gitee Releases](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases). These downloads do not require GitHub. Starting with v1.4.1 both checks and downloads can switch to Gitee. If an older client cannot reach its update sources, download the matching package once and upgrade in place without uninstalling.

> Before upgrading, exit from the tray and back up your data and projects. If you already use an earlier v1.4.1 build, download the matching package and upgrade in place.

---

## 简体中文

### ✨ 核心亮点：自动创建项目文件夹，一键直达

**打工人福音。** 记录一项工作时，无需再手动建文件夹：

- 添加事项时自动按规则生成文件夹结构：`工作文件夹\2026年\7月\2026.7.31事项名`（年份/月份/项目层级可自定义，重名自动加序号）
- 循环任务自动归入 `工作文件夹\循环任务\任务名`
- 点击事项右侧的 **📁 图标一键打开**对应文件夹——已绑定直接进，未绑定自动创建
- **多条平行规则**：可创建如「财务规则」「运营规则」等多条规则，创建事项时自主选择——财务项目进财务路径，运营工作进运营路径
- 也可手动绑定任意文件夹 / 绑定自定义子文件夹，随时改绑、解绑
- 归档从此有条理：所有资料自动按 年 → 月 → 项目 归档，找东西再也不靠回忆

![自动创建的文件夹结构](docs/screenshots/folder_zh.png)

### 功能特性

- **无边框磨砂悬浮窗**：贴在桌面层、不进任务栏，仅系统托盘驻留；支持拖拽、八向边缘缩放、位置记忆
- **⚡ 来活了**：一键添加待办（开始新工作）、登记以往工作（自定义历史时间）、循环任务、一次性提醒
- **三层收纳**：工作记录/待办按「年 → 月 → 当月任务」折叠展开，窗口高度随内容自适应
- **循环任务**：每天/每周/每月/每季/每年，独立分区，支持"完成当期"与完成历史
- **定时提醒**：待办截止提醒（可提前）、循环任务提醒、一次性提醒弹窗（完成/稍后 5/30/60 分钟/自定义）
- **下班倒计时**：窗口底部时钟 + 距下班时间（可定制文案与格式，工作日自动识别）
- **DIY 背景**：每个部件（主面板/头部/提醒栏/时钟/对话框）可单独设置纯色或图片背景 + 透明度
- **个性化主题**：主窗口与设置窗独立配色，屏幕吸管取色、字体字号、背景透明度、圆角、明暗双主题、主题导入导出
- **全局快捷键**：默认 `Ctrl+Shift+Z+X` 呼出设置、`Ctrl+Shift+Z+P` 切换鼠标穿透；可自定义四键组合
- **紧凑模式**：缩成迷你悬浮条只显示最紧急事项，点击展开；长按拖拽移动、边缘横向缩放
- **数据管理**：全文搜索、类型筛选、JSON/CSV 导出导入（防重复）、防误删确认、标签管理、循环完成历史
- **🌐 中英双语**：设置 → 个性化 可切换简体中文 / English，全球用户均可使用
- **🔄 自动更新**：安装版自动匹配安装程序，便携版下载对应 ZIP。可在「设置 → 关于」关闭启动检查或手动检查。
- **轻量**：空闲时按需刷新时钟，拖动排序只移动对应行

![设置界面](docs/screenshots/settings_zh.png)

### 安装

在 [Gitee 发行版](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases) 或 [GitHub Releases](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases) 下载最新版安装包
（`ZhaxxxxxxQAQ_Setup_v1.4.1.exe`），双击安装即可。
安装时可选择简体中文 / English、自定义安装路径、选择是否创建桌面快捷方式与开机自启。

**无法访问 GitHub 时**：使用上表的 Gitee 直下链接，或从 [Gitee 发行版](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases) 选择附件，无须连接 GitHub。从 v1.4.1 开始，检查和下载更新都可自动切换到 Gitee。旧版可先在「设置 → 关于」中检查更新。若原更新源不可达，手动下载对应版本覆盖升级一次即可，请勿先卸载。

**Portable 版**：同时提供免安装的 `ZhaxxxxxxQAQ_Portable_v1.4.1.zip`，解压即可运行，数据保存在解压目录内，方便携带。

> 升级或卸载前请先从托盘退出并备份 config.json、data、项目目录和导出记录。
> v1.3.0 的卸载程序会清理安装目录中的数据和工作文件夹。v1.4.0 安装器已移除这项清理规则。

---

## Run from Source / 源码运行（开发）

```bash
# Python 3.14 x64
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# 日常静默启动（无黑窗口） / Silent launch (no console window)
wscript.exe ZhaxxxxxxQAQ.vbs

# 调试启动（带控制台） / Debug launch (with console)
启动 ZhaxxxxxxQAQ.bat
```

The tray icon prefers a `图标.png` on the user's Desktop and falls back to `resources\tray.png`; same for the donation QR (`赞赏码.png` on Desktop, fallback `resources\donation.png` — delete to hide the donation entry).
托盘图标默认优先读取用户桌面上的 `图标.png`，不存在时回退到打包内 `resources\tray.png`；打赏码同理回退 `resources\donation.png`，删除即可移除"关于"页打赏入口。

## Packaging / 打包发布

先按[构建指南](docs/BUILD.md)准备 Python、PyInstaller 和 Inno Setup 6，然后在项目根目录运行。

```powershell
.\build\rebuild.ps1 both
.\venv\Scripts\python.exe -X utf8 scripts\run_regression.py
.\build\win7-env\tools\python.exe -X utf8 scripts\run_regression.py
```

## Directory Layout / 目录结构

```
ZhaxxxxxxQAQ\
├── ZhaxxxxxxQAQ.vbs         Silent launcher / 静默启动器（开机自启指向它）
├── 启动 ZhaxxxxxxQAQ.bat     Debug launcher / 调试用启动器（带控制台）
├── requirements.txt          Python dependencies
├── app\                     Source code / 程序源码（main.py 入口）
├── resources\               Icons, logo / 图标、logo、默认打赏码
├── config.json              Settings (runtime) / 全部设置（运行时生成，不入库）
├── data\data.json           Item data (runtime) / 全部事项数据（运行时生成，不入库）
├── logs\                    Logs (runtime) / 运行/错误日志（运行时生成，不入库）
└── 工作文件夹\                Default work folder (runtime) / 事项绑定的默认工作目录（运行时生成，不入库）
```

## License / 许可证

[MIT](LICENSE) © ZhaxxxxxxQAQ

本应用采用 MIT 许可证开源，官方发行版免费下载。
This app is open source under the MIT license. Official releases are free to download.
