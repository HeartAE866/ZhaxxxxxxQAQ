# Requires a Windows development machine. No machine-wide Python installation.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $root 'build\win7-env'
$python = Join-Path $destination 'tools\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    $package = Join-Path $destination 'python.3.8.10.zip'
    $uri = 'https://api.nuget.org/v3-flatcontainer/python/3.8.10/python.3.8.10.nupkg'
    Invoke-WebRequest -Uri $uri -OutFile $package -UseBasicParsing
    if ((Get-FileHash -LiteralPath $package -Algorithm SHA256).Hash -ne 'C63A2FC8FC62612B5ABD391FDA99AE1D90BAD42ED8A9E99B1BD81C7FFDB4FEFA') {
        throw 'Unexpected Python archive. Check the NuGet download.'
    }
    Expand-Archive -LiteralPath $package -DestinationPath $destination
}
$qtConf = Join-Path $destination 'tools\qt.conf'
Set-Content -LiteralPath $qtConf -Value "[Paths]`nPrefix=Lib/site-packages/PySide2" -Encoding ASCII
& $python -X utf8 -m pip install --disable-pip-version-check --only-binary=:all: --no-warn-script-location 'pip==25.0.1' -r (Join-Path $root 'requirements-win7.txt')
if ($LASTEXITCODE -ne 0) { throw 'Failed to install Win7 build dependencies.' }
& $python -X utf8 -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Inconsistent Win7 build environment.' }
