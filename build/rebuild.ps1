# Both editions share scripts/build_release.py. Keep the existing entry point.
param([ValidateSet('standard', 'win7', 'both')][string]$Edition = 'both')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (($Edition -ne 'standard') -and -not (Test-Path -LiteralPath (Join-Path $root 'build\win7-env\tools\python.exe'))) {
    & (Join-Path $root 'scripts\prepare_win7.ps1')
}
& (Join-Path $root 'venv\Scripts\python.exe') -X utf8 (Join-Path $root 'scripts\build_release.py') $Edition
if ($LASTEXITCODE -ne 0) { throw 'Release build failed.' }
