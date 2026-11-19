param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$BuildRoot
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot
$env:PYTHONUTF8 = '1'
$app = Join-Path $projectRoot 'app'
$icon = Join-Path $app 'assets/softip-ribbon-s.ico'
$logo = Join-Path $app 'assets/softip-brand.png'
$version = Join-Path $PSScriptRoot 'server_tool_version.txt'
$entry = Join-Path $PSScriptRoot 'softip_server_tool.py'

& $Python -c "import tkinter, PyInstaller, cryptography; tkinter.Tcl(); assert PyInstaller.__version__ == '6.16.0'"
if ($LASTEXITCODE) { throw 'Python must have a working Tcl/Tk runtime and PyInstaller 6.16.0.' }

$buildArgs = @(
    '-m', 'PyInstaller', '--noconfirm', '--onefile', '--windowed', '--name', 'SoftIP_MayChu',
    '--paths', $app, '--icon', $icon, '--version-file', $version,
    '--add-data', ($icon + ':assets'), '--add-data', ($logo + ':assets'),
    '--distpath', (Join-Path $BuildRoot 'dist'), '--workpath', (Join-Path $BuildRoot 'work'),
    '--specpath', $BuildRoot, $entry
)
& $Python @buildArgs
if ($LASTEXITCODE) { throw 'SoftIP server tool build failed.' }
