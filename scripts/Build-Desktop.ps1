<#
.SYNOPSIS
    Build the crashwhy desktop app (crashwhy-desktop.exe) and, optionally, its installer.

.DESCRIPTION
    Freezes `crashwhy gui` into a windowed program with PyInstaller. Unlike crashwhy.exe
    this is a one-folder build: a Qt app unpacked into %TEMP% on every start would take
    seconds to open, and opening fast is the point of having a desktop app.

      --onedir      dist/crashwhy-desktop/ holds the exe and its _internal folder. It
                    starts at once because nothing is unpacked.
      --windowed    No console window behind the app. desktop.main() sends output
                    nowhere when there is no console.
      --exclude     Qt's modules the window does not import are left out. Of the data
                    files only crash_map.html is laid down, for the Crash map button.

    The build is then run once with --smoke, offscreen: it builds the whole window and
    quits. A frozen build that is missing a Qt plugin or a module fails here.

    With -Installer, Inno Setup (iscc.exe) packs the folder and crashwhy.exe (the
    command-line server and browser viewer, built by Build-Exe.ps1) into one setup file:
    dist/crashwhy-setup-<version>.exe. It installs per user, with no admin prompt.

.PARAMETER Installer
    Also build the installer. Needs dist/crashwhy.exe (run Build-Exe.ps1 first) and
    Inno Setup 6 (winget install JRSoftware.InnoSetup, or choco install innosetup).

.EXAMPLE
    pwsh scripts/Build-Desktop.ps1
    Build dist/crashwhy-desktop/crashwhy-desktop.exe.

.EXAMPLE
    pwsh scripts/Build-Exe.ps1; pwsh scripts/Build-Desktop.ps1 -Installer
    Build both programs and the setup file.
#>
[CmdletBinding()]
param(
    [string]$OutputPath,
    [switch]$Installer
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $OutputPath) {
    $OutputPath = Join-Path $repo "dist"
}

$version = (Select-String -Path (Join-Path $repo "pyproject.toml") -Pattern 'version = "([^"]+)"').Matches[0].Groups[1].Value
Write-Host "INFO: building crashwhy-desktop $version" -ForegroundColor Cyan

$workPath = Join-Path $repo "build\desktop"
New-Item -ItemType Directory -Force -Path $workPath | Out-Null

$fileVersion = ($version -split '[.+-]')[0..2] -join ','
$versionFile = Join-Path $workPath "version-info.txt"
@"
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=($fileVersion,0),
    prodvers=($fileVersion,0),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'jhtrace'),
      StringStruct('Comments', 'Based on mcp-windbg by Sven Scharmentke (MIT).'),
      StringStruct('FileDescription', 'crashwhy desktop: crash dump viewer'),
      StringStruct('FileVersion', '$version'),
      StringStruct('InternalName', 'crashwhy-desktop'),
      StringStruct('LegalCopyright', 'Copyright (c) 2025 Sven Scharmentke, 2026 jhtrace. MIT License.'),
      StringStruct('OriginalFilename', 'crashwhy-desktop.exe'),
      StringStruct('ProductName', 'crashwhy'),
      StringStruct('ProductVersion', '$version')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -Path $versionFile -Encoding utf8NoBOM

$pyinstallerArgs = @(
    "--noconfirm"
    "--onedir"
    "--windowed"
    "--noupx"
    "--name", "crashwhy-desktop"
    "--paths", (Join-Path $repo "src")
    # viewer.py opens the backends; they import their sessions lazily.
    "--hidden-import", "mcp_windbg.viewer"
    "--hidden-import", "mcp_windbg.viewer_commands"
    "--hidden-import", "mcp_windbg.debugger_setup"
    "--hidden-import", "mcp_windbg.cdb_session"
    "--hidden-import", "mcp_windbg.kd_session"
    "--hidden-import", "PySide6.QtSvg"
    # Crash map: the 3D page is written from this template and opened in the browser.
    "--add-data", ("{0};mcp_windbg" -f (Join-Path $repo "src\mcp_windbg\crash_map.html"))
    "--exclude-module", "tkinter"
    "--exclude-module", "PySide6.QtNetwork"
    "--exclude-module", "PySide6.QtQml"
    "--exclude-module", "PySide6.QtQuick"
    "--exclude-module", "PySide6.QtOpenGL"
    "--version-file", $versionFile
    "--icon", (Join-Path $repo "assets\mcp-windbg.ico")
    "--distpath", $OutputPath
    "--workpath", $workPath
    "--specpath", $workPath
    (Join-Path $repo "src\mcp_windbg\desktop\__main__.py")
)

Push-Location $repo
try {
    & uv run --group dist pyinstaller @pyinstallerArgs
    if ($LASTEXITCODE -ne 0) {
        throw "pyinstaller failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}

$folder = Join-Path $OutputPath "crashwhy-desktop"
$exe = Join-Path $folder "crashwhy-desktop.exe"
if (-not (Test-Path $exe)) {
    throw "pyinstaller reported success but $exe does not exist"
}
$sizeMb = (Get-ChildItem $folder -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("INFO: {0} ({1:N1} MB in the folder)" -f $exe, $sizeMb) -ForegroundColor Green

# The check: the frozen window builds and quits. A windowed exe has no console to print
# to, so the exit code is the whole answer.
$env:QT_QPA_PLATFORM = "offscreen"
try {
    $p = Start-Process -FilePath $exe -ArgumentList "--smoke" -Wait -PassThru
}
finally {
    $env:QT_QPA_PLATFORM = $null
}
if ($p.ExitCode -ne 0) {
    throw "the desktop build did not start: $exe --smoke exited with $($p.ExitCode)"
}
Write-Host "INFO: the desktop build starts and draws its window" -ForegroundColor Green

if ($Installer) {
    $console = Join-Path $OutputPath "crashwhy.exe"
    if (-not (Test-Path $console)) {
        throw "$console is missing: run scripts/Build-Exe.ps1 first"
    }
    $iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
    if (-not $iscc) {
        $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
                  "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (-not $iscc) {
        throw "Inno Setup 6 is not installed (winget install JRSoftware.InnoSetup)"
    }
    & $iscc "/DAppVersion=$version" "/DDist=$OutputPath" "/DRepo=$repo" "/O$OutputPath" `
        (Join-Path $repo "scripts\installer\crashwhy.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "iscc failed with exit code $LASTEXITCODE"
    }
    $setup = Join-Path $OutputPath "crashwhy-setup-$version.exe"
    $hash = (Get-FileHash -Path $setup -Algorithm SHA256).Hash
    Write-Host "INFO: $setup" -ForegroundColor Green
    Write-Host "INFO: SHA256 $hash" -ForegroundColor Green
}
