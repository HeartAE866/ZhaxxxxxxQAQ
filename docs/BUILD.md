# 源码构建 / Build from Source

在 Windows 开发机准备 64 位 Python、PyInstaller 和 Inno Setup 6（含简体中文语言文件）。标准版使用 Python 3.14 / PySide6；Win7 兼容版通过独立的 Python 3.8 / PySide2 环境构建。若 Inno Setup 安装在自定义目录，可设置 `ISCC` 环境变量指向 `ISCC.exe`。

From the project root on Windows, create the standard virtual environment and install dependencies. The Win7 compatibility environment is isolated from it.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt PyInstaller==6.21.0
.\scripts\prepare_win7.ps1
.\build\rebuild.ps1 both
```

`rebuild.ps1` accepts `standard`, `win7`, or `both`. The release packages are generated under the versioned `安装包` directory. To run the automated regression suite independently in both environments:

```powershell
.\venv\Scripts\python.exe -X utf8 scripts\run_regression.py
.\build\win7-env\tools\python.exe -X utf8 scripts\run_regression.py
```

普通用户无需自行安装 Python 或 Qt，可直接使用发行页提供的安装包或便携包。
End users can download an installer or portable package from the Releases page; Python and Qt are bundled.
