# Morten installer for Windows. Run from the cloned folder: powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Py = $null
foreach ($v in "3.12", "3.13", "3.11", "3.10") {
    $c = Join-Path $env:LOCALAPPDATA "Programs\Python\Python$($v -replace '\.')\python.exe"
    if (Test-Path $c) { $Py = $c; break }
}
if (-not $Py -and (Get-Command py -ErrorAction SilentlyContinue)) { $Py = (py -3 -c "import sys; print(sys.executable)") }
if (-not $Py) { "Morten needs Python 3.9 or newer: winget install Python.Python.3.12"; exit 1 }
"1/3  Python environment ($(& $Py --version))"
if (-not (Test-Path .venv)) { & $Py -m venv .venv }
.venv\Scripts\python -m pip install -q --upgrade pip
.venv\Scripts\pip install -q -r requirements.txt
"2/3  Connecting Claude Code"
.venv\Scripts\python bin\morten-setup
"3/3  Adding the morten command"
$bin = Join-Path $HOME ".local\bin"
New-Item -ItemType Directory -Force $bin | Out-Null
$shim = Join-Path $bin "morten.cmd"
"@powershell -NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\bin\morten.ps1`" %*" | Set-Content -Encoding ascii $shim
"     $shim"
if (-not (($env:PATH -split ";") -contains $bin)) { "     note: add $bin to your PATH to use the morten command" }
& "$PSScriptRoot\bin\morten.ps1" start
"Done. Type 'morten help' for commands. Click Morten, or press Ctrl+Alt+M."
