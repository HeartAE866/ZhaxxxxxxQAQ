# v1.4.0-beta5 双版本说明

**验收状态**　两个版本已经在 Windows 11 x64 通过测试。Win7 SP1 x64 的实际安装、启动和长期使用仍待实机或虚拟机验证。当前构建机账号无法列出 Hyper-V 虚拟机。兼容版按测试版分发，尚未公开发布。

| 发行类型 | 目标系统 | 运行环境 | 安装包与便携包文件名前缀 |
| --- | --- | --- | --- |
| 标准版 | Windows 10 1809 及以上、Windows 11，64 位 | Python 3.14.6、PySide6 6.11.1 | `ZhaxxxxxxQAQ_Setup_`、`ZhaxxxxxxQAQ_Portable_` |
| Win7 兼容版 | 已更新的 Windows 7 SP1，64 位 | Python 3.8.10、PySide2 5.15.2.1、Qt 5.15.2 | `ZhaxxxxxxQAQ_Win7_x64_` |

## 在 Win7 上试用

1. 确认系统为 Windows 7 SP1 64 位。系统需具备 [通用 C 运行库更新 KB2999226](https://support.microsoft.com/en-us/servicing/os/windows/2020/04/update-for-universal-c-runtime-in-windows) 和 [DLL 目录加载支持 KB2533623](https://learn.microsoft.com/zh-cn/windows/win32/api/libloaderapi/nf-libloaderapi-adddlldirectory)，包含相同功能的后续补丁也可以。无需另装 Python 或 Qt。兼容环境采用的 [Python 3.8 已结束维护](https://devguide.python.org/versions/)，仅建议在有旧系统需求时使用。
2. 从托盘退出已有版本，完整解压 Win7 便携包到可写的新目录，保留 `_internal`。先用空目录测试。两版使用相同的数据格式和单实例锁，分别保存配置和数据。跨电脑迁移时请先备份 `data`、`config.json` 和实际项目目录，确认旧电脑的绝对路径在新电脑上仍然有效。
3. 如需诊断，在解压目录的命令提示符运行 `start /wait "" ZhaxxxxxxQAQ.exe --check-runtime`。窗口短暂出现后自动关闭，在 `logs/app.log` 末尾查看“自检通过”和运行环境。诊断使用临时事项和锁，程序目录会创建日志和默认目录。发生错误时另查 `logs/error.log`。若完全没有日志，记录 Windows 加载提示和缺失的 DLL 名称。
4. 正常双击应用。核对透明窗口、拖动、圆角、中文字体、文件夹图文帮助和托盘。再启动一次确认没有第二个主窗口。分别检查系统快捷键、提醒、目录导入、程序快捷方式和自选图标，最后从托盘退出。
5. 另选目录验证安装版，核对安装、覆盖更新、快捷方式、可选自启和卸载后数据保留。两个发行类型使用各自的安装标识，安装器阻止混装到对方的目录。便携版和安装版各自使用所在目录的数据。

## 构建与测试

业务源码共用 `app/`。兼容层 `app/qt_compat/` 在 Python 3.8 使用 PySide2，标准环境使用 PySide6。两套依赖和构建目录隔离。开发机准备 Inno Setup 6 和简体中文语言文件，非默认位置通过 `ISCC` 环境变量指定编译器。以下命令在 Windows 开发机的项目根目录运行。

```powershell
.\venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt PyInstaller==6.21.0
.\scripts\prepare_win7.ps1
.\build\rebuild.ps1 both
```

标准环境是 Python 3.14 x64。独立构建环境从 NuGet 下载固定版本的 Python 3.8 x64，校验归档后安装 `requirements-win7.txt`。也可单独指定 `standard` 或 `win7`。产物在 `安装包\v1.4.0-beta5\`。构建会检查两套安装器的版本标识、Qt 插件、图文资源及解压后自检结果。兼容包还检查 PE 架构、子系统版本、库依赖和部分不兼容 API，仍需在目标系统运行。

两套解释器分别执行 `scripts/test_beta1.py` 至 `scripts/test_beta5.py`，使用 `-X utf8` 和 `QT_QPA_PLATFORM=offscreen`。单元测试以 FakeApp 和临时数据运行，不持有正式应用锁。旧回归脚本应在临时源码副本内执行。

## 此次结果

- 两套环境各通过 60 项 beta 测试和 13 个既有回归脚本。两个便携包均在 Windows 11 的原生窗口插件上通过 100%、125%、150%、200% 缩放启动自检。
- 100 条临时事项和图标从标准版写入，经兼容版读写后返回标准版，已有内容保持一致。跨版本进程互斥通过。EXE 及 LNK 真实启动测试保留中文空格路径、工作目录及快捷方式参数。
- 两个安装脚本均在临时目录通过安装、同版本覆盖、程序自检、卸载和数据保留验证。测试副本禁用系统注册、快捷方式和安装后启动，未验证这些系统集成。真实 Win7 桌面、系统快捷键和更新联网均待目标机核验。

## 发布与更新

版本号取自 `app/core.py`。两种安装包在同一个 GitHub Release 内按完整文件名精确匹配。国内镜像的 `update.json` 保留顶层标准包字段，另加 `win7` 对象存放同版本兼容安装包的 `name`、`url` 和可选的 `mirror_url`。缺包时不会跨版推荐。beta5 没有改动正式更新清单，也没有上传安装包。早期客户端会选第一个 EXE，发布时需先核对旧客户端升级路径。
