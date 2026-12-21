# ZhaxxxxxxQAQ v1.4.0-RC1

此版本用于发布前试用。标准版面向 Windows 10 1809 及以上和 Windows 11 x64。`Win7_x64` 是 Windows 7 SP1 64 位兼容测试版。Win7 和 Win10 实机验证尚未完成。

## 试用重点

- 搜索框右侧的 × 可清空搜索并返回原位置。滚动时分栏标题吸顶，右侧滚动条支持拖动。右键标题可收展单栏或全部分栏。
- 在「设置 → 文件夹」批量绑定已有子目录。点旁边的问号可查看离线图文帮助。移除导入的记录会保留原项目文件。
- 在「来活了」绑定程序或快捷方式。程序直达默认显示系统图标，也可以自行更换。
- 托盘的「常驻桌面」控制 Win+D 切换时的显示。多个到期提醒合并到同一个窗口，个性化设置分别保留桌面、设置栏和紧凑模式的样式。
- RC1 改善屏幕切换后的窗口位置和小屏更新日志，区分便携与安装更新，并检查下载文件完整性。

## 升级前

1. 从托盘退出，先备份整个旧目录及外部项目。**请勿先卸载 v1.3.0**，旧卸载器会清理安装目录中的数据和工作文件夹。
2. 建议先把便携 ZIP 完整解压到新的可写目录，保留 `_internal`。不同版本类型放在不同目录。使用安装版时选对应的 Setup 文件。
3. 在「设置 → 关于」核对版本和运行环境。检查项目路径、提醒和图标。若需回退，退出后恢复完整备份。

## English

Use the standard build on Windows 10 1809 or later and Windows 11 x64. The separate Win7 build targets Windows 7 SP1 x64. Testing on Windows 7 and 10 is pending.

Try sticky headings, right-click collapse controls, search clearing, bulk folder linking, illustrated help and app shortcuts with custom icons. Reminders share a single window. The tray menu controls desktop visibility during Win+D. RC1 improves screen placement and update handling.

Exit from the tray and back up your application folder and external projects. **Avoid uninstalling v1.3.0 first.** Its uninstaller deletes data and work folders in the installation directory. Extract the entire portable ZIP into a new writable folder for testing. Keep the two editions separate. Check the version in Settings → About.
