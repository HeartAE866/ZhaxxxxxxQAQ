# Offline check on a freshly extracted x64 package. Works with Windows PowerShell 2.
param([Parameter(Mandatory=$true)][string]$Folder, [switch]$Native)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $Folder).FullName
$exe = Get-Item -LiteralPath (Join-Path $root 'ZhaxxxxxxQAQ.exe')
$version = $exe.VersionInfo.ProductVersion.Trim()
$legacy = Test-Path -LiteralPath (Join-Path $root '_internal\PySide2')
if ($legacy -eq (Test-Path -LiteralPath (Join-Path $root '_internal\PySide6'))) {
    throw 'Missing or mixed Qt builds.'
}
foreach ($personal in @('config.json', 'data\data.json', 'installed.txt', 'logs\app.log')) {
    if (Test-Path -LiteralPath (Join-Path $root $personal)) {
        throw 'Extract the portable ZIP to a new empty folder for diagnostics.'
    }
}
$edition = if ($legacy) { 'win7' } else { 'standard' }
$platform = if ($Native) { 'windows' } else { 'offscreen' }
Write-Output "Checking $version $edition ($platform), OS $([Environment]::OSVersion.Version)"
$saved = @{}
try {
    foreach ($key in @('QT_SCALE_FACTOR','QT_QPA_PLATFORM','QT_PLUGIN_PATH',
                       'QT_QPA_PLATFORM_PLUGIN_PATH','PYTHONPATH','PYTHONHOME')) {
        $saved[$key] = [Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key, $null)
    }
    $env:QT_QPA_PLATFORM = $platform
    $log = Join-Path $root 'logs\app.log'
    $errors = Join-Path $root 'logs\error.log'
    $passed = -join [char[]](0x81ea, 0x68c0, 0x901a, 0x8fc7)
    foreach ($scale in @('1','1.25','1.5','2')) {
        $env:QT_SCALE_FACTOR = $scale
        $offset = if (Test-Path -LiteralPath $log) { (Get-Item -LiteralPath $log).Length } else { 0 }
        $process = Start-Process -FilePath $exe.FullName -WorkingDirectory $root -ArgumentList '--check-runtime' -WindowStyle Hidden -PassThru
        if (-not $process.WaitForExit(30000)) { throw "Runtime check timed out at $scale." }
        if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $log)) {
            throw "Runtime failed at $scale, exit code $($process.ExitCode). Check the loader and logs."
        }
        $bytes = [IO.File]::ReadAllBytes($log)
        $latest = [Text.Encoding]::UTF8.GetString($bytes, $offset, $bytes.Length - $offset)
        if (-not $latest.Contains("$version $edition Python") -or -not $latest.Contains(" $platform Windows ") -or
            -not $latest.Contains($passed) -or (Get-Item -LiteralPath $errors).Length -gt 0) {
            throw "Runtime check failed at $scale. See logs\app.log and logs\error.log."
        }
        Write-Output "PASS $edition $platform scale $scale"
    }
} finally {
    foreach ($key in $saved.Keys) { [Environment]::SetEnvironmentVariable($key, $saved[$key]) }
}
