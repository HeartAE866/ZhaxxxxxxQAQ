# ZhaxxxxxxQAQ — Lightweight Desktop Work Journal

A frameless, frosted-glass floating widget that sits on your desktop: work logs, todos, recurring tasks, reminders, and an off-work countdown.
Tasks and settings stay in the app folder. You can work offline. Disable startup update checks in Settings → About to avoid automatic requests to GitHub or the backup mirror.

![Version](https://img.shields.io/badge/source-v1.4.1-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/Python-3.14+-8A2BE2)
![PySide6](https://img.shields.io/badge/UI-PySide6-4fc3f7)

> 🌐 中文介绍请看 [README.md](README.md)

---

## v1.4.1 · Download

Custom project groups, multi-select shortcuts, batch regrouping, data-preserving uninstall, unified icons and Gitee update fallback. See the [release notes](docs/RELEASE_NOTES_v1.4.1.md).

| Windows x64 | Installer | Portable |
| --- | --- | --- |
| Windows 10 (1809+) / Windows 11 | [Gitee direct](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Setup_v1.4.1.exe) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Setup_v1.4.1.exe) | [Gitee direct](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Portable_v1.4.1.zip) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1/ZhaxxxxxxQAQ_Portable_v1.4.1.zip) |
| Windows 7 SP1 | [Gitee direct](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Setup_v1.4.1.exe) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Setup_v1.4.1.exe) | [Gitee direct](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Portable_v1.4.1.zip) · [GitHub](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases/download/v1.4.1-win7/ZhaxxxxxxQAQ_Win7_x64_Portable_v1.4.1.zip) |

[User manual](使用说明.md) · [System compatibility and troubleshooting](docs/COMPATIBILITY.md)

[Gitee](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases) · [GitHub Releases](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases)

---

![Main Window](docs/screenshots/main_en.png)

## ✨ Killer Feature: Auto-Created Project Folders, One-Click Access

**A blessing for working people.** No more manual folder creation:

- When you log a task, a folder structure is auto-created: `Work Folder\2026\07\2026.7.31TaskName` (year/month/project levels are fully customizable; duplicates get auto-numbered)
- Recurring tasks go to `Work Folder\Recurring\TaskName`
- Click the **📁 icon** next to any item to open its folder instantly — bound folders open directly, unbound ones are created on the fly
- **Multiple parallel rules**: create several rules (e.g. Finance / Operations) and pick the right one per task — finance items go to the finance path, operations to the operations path
- Manual binding, custom subfolders, rebinding and unbinding are all supported
- Everything stays organized by Year → Month → Project automatically

![Auto-created folders](docs/screenshots/folder_en.png)

## Features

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
- **Auto-start**: registry Run key, toggleable in settings
- **🌐 Bilingual**: Simplified Chinese / English UI, switchable in Settings → Personalization
- **v1.4.1 installers** weigh 27.9 MiB for standard x64 and 26.8 MiB for the Windows 7 x64 edition.

![Settings](docs/screenshots/settings_en.png)

## Install

Download the installer from [Gitee Releases](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases) or [GitHub Releases](https://github.com/HeartAE866/ZhaxxxxxxQAQ/releases)
(`ZhaxxxxxxQAQ_Setup_v1.4.1.exe`) and run it.
During install you can choose Simplified Chinese / English, pick the install path,
and decide whether to create a desktop shortcut or enable auto-start.

**If GitHub is unavailable:** use the direct Gitee file links above or [Gitee Releases](https://gitee.com/HeartAE86/ZhaxxxxxxQAQ/releases). These downloads do not require GitHub. Starting with v1.4.1, update checks and downloads automatically try Gitee when GitHub is unavailable. If an older client cannot access its update sources, download the matching package from Gitee and upgrade in place. The same manual upgrade applies to earlier v1.4.1 builds.

**Portable build**: a no-install `ZhaxxxxxxQAQ_Portable_v1.4.1.zip` is also provided —
extract and run; data lives inside the extracted folder.

> Back up data and projects before removing or upgrading v1.3.0.
> The v1.3.0 uninstaller deletes data and project folders inside the installation directory.
> v1.4.0 removed that cleanup rule. Exit via the tray and back up your configuration, data, projects and exports before upgrading.

## Run from Source (Development)

```bash
# Python 3.14 x64
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# Silent launch (no console window)
wscript.exe ZhaxxxxxxQAQ.vbs

# Debug launch (with console)
启动 ZhaxxxxxxQAQ.bat
```

The tray icon prefers a `图标.png` on the user's Desktop and falls back to `resources\tray.png`;
same for the donation QR (`赞赏码.png` on Desktop, fallback `resources\donation.png` — delete to hide the donation entry).

## Packaging

Prepare the two Python environments, PyInstaller and Inno Setup 6 using the [build guide](docs/BUILD.md). Run from the project root.

```powershell
.\build\rebuild.ps1 both
.\venv\Scripts\python.exe -X utf8 scripts\run_regression.py
.\build\win7-env\tools\python.exe -X utf8 scripts\run_regression.py
```

## Directory Layout

```
ZhaxxxxxxQAQ\
├── ZhaxxxxxxQAQ.vbs         Silent launcher (used by auto-start)
├── 启动 ZhaxxxxxxQAQ.bat     Debug launcher (with console)
├── requirements.txt          Python dependencies
├── app\                     Source code (main.py entry; core/settings/editor/widgets modules)
├── resources\               Icons, logo, default donation QR
├── config.json              All settings (generated at runtime, not tracked)
├── data\data.json           All item data (generated at runtime, not tracked)
├── logs\                    Runtime/error logs (generated at runtime, not tracked)
└── 工作文件夹\                Default work folder for bound items (generated at runtime, not tracked)
```

## License

[MIT](LICENSE) © ZhaxxxxxxQAQ

Open source under the MIT license. Official releases are free to download.
