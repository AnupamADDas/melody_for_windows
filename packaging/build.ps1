# Build Melody.exe (PyInstaller) and MelodySetup-<version>.exe (Inno Setup).
# Usage (from windows-app):  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$version = (Select-String -Path "melody\__init__.py" -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "Building Melody for Windows $version"

# keep the exe version resource in sync
$parts = ($version.Split(".") + @("0", "0", "0"))[0..3] -join ", "
(Get-Content packaging\version_info.txt -Raw) `
    -replace "filevers=\([^)]*\)", "filevers=($parts)" `
    -replace "prodvers=\([^)]*\)", "prodvers=($parts)" `
    -replace "'(FileVersion|ProductVersion)', '[^']*'", "'`$1', '$version'" |
    Set-Content packaging\version_info.txt -NoNewline

if (-not (Test-Path data\whitelist.json) -or -not (Test-Path assets\strings.json)) {
    throw "data/ or assets/ missing - run tools\extract_whitelist.py and tools\extract_assets.py first"
}
if (-not (Test-Path packaging\melody.ico)) { & .venv\Scripts\python.exe tools\make_icon.py }

& .venv\Scripts\pyinstaller.exe packaging\melody.spec --noconfirm --clean --distpath dist --workpath build
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found (winget install JRSoftware.InnoSetup)" }
& $iscc "/DAppVersion=$version" packaging\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

Write-Host "Done: dist\MelodySetup-$version.exe"
