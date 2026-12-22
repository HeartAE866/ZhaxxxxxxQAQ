# 系统兼容性与常见问题 / System Compatibility and Troubleshooting

- **标准版 / Standard x64**：Windows 10（1809 及以上）或 Windows 11，64 位。
- **Win7 兼容版 / Legacy compatibility build**：面向已安装必要系统更新的 Windows 7 SP1 64 位。旧系统、驱动和补丁组合可能影响运行，建议优先使用仍受支持的 Windows 系统。The legacy edition is offered on a best-effort basis for fully updated Windows 7 SP1 x64. Compatibility depends on system updates and drivers; a supported Windows version is recommended.

安装包和便携包均包含应用所需的 Python 与 Qt，不需要额外安装。Both editions bundle Python and Qt.

若 Win7 提示系统运行库或 DLL 缺失，请检查 Windows SP1 及系统更新，包括通用 C 运行库更新 KB2999226 和支持 DLL 目录加载的相关系统更新。建议从微软官方渠道获取适用于系统的更新，不要从不明网站下载 DLL。

If a required runtime or DLL is missing, check Windows SP1 and applicable Microsoft updates, including Universal C Runtime update KB2999226. Do not download individual DLLs from untrusted websites.

如仍无法启动，可从命令提示符运行 `ZhaxxxxxxQAQ.exe --check-runtime`，并在仓库 Issues 反馈系统版本、程序版本和错误信息。分享日志前请删除其中的个人路径等隐私信息。
If startup still fails, run `ZhaxxxxxxQAQ.exe --check-runtime` from Command Prompt and open an issue with your Windows version, app edition and error message. Remove personal paths or other private information before sharing logs.
