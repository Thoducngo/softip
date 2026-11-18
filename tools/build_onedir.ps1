param([Parameter(Mandatory=$true)][string]$Python,
      [Parameter(Mandatory=$true)][string]$Dependencies,
      [Parameter(Mandatory=$true)][string]$BuildRoot)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$env:PYTHONUTF8='1'
$env:PYTHONPATH=@((Join-Path $projectRoot 'app'),$Dependencies,$env:PYTHONPATH) -join ';'
& $Python -c "import sys,PyInstaller,numpy,ctranslate2,sentencepiece; assert sys.version_info[:2]==(3,12); assert PyInstaller.__version__=='6.16.0'; assert (numpy.__version__,ctranslate2.__version__,sentencepiece.__version__)==('2.5.4','4.6.3','0.2.1')"
if ($LASTEXITCODE) { throw 'Build dependency check failed. No implicit installation or version change.' }
& $Python -m PyInstaller --noconfirm --distpath "$BuildRoot/updater" --workpath "$BuildRoot/work-updater" SoftIPUpdater.spec
if ($LASTEXITCODE) { throw 'Updater build failed' }
Copy-Item -LiteralPath "$BuildRoot/updater/SoftIPUpdater.exe" -Destination 'app/update_runtime/SoftIPUpdater.exe'
& $Python -m PyInstaller --noconfirm --distpath "$BuildRoot/prepare" --workpath "$BuildRoot/work-prepare" Prepare-OnedirTransition.spec
if ($LASTEXITCODE) { throw 'Preparation tool build failed' }
foreach ($packageMode in @('onedir','bootstrap')) {
    $env:SOFTIP_PACKAGE_MODE=$packageMode
    & $Python -m PyInstaller --noconfirm --distpath "$BuildRoot/$packageMode" --workpath "$BuildRoot/work-$packageMode" SoftIP.spec
    if ($LASTEXITCODE) { throw "$packageMode build failed" }
}
Remove-Item Env:SOFTIP_PACKAGE_MODE
