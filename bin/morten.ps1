# morten: start, stop and update the desktop dog on Windows. Run `morten help` for the list.
param([string]$Cmd = "start", [Parameter(ValueFromRemainingArguments)]$Rest)
$Dir = Split-Path -Parent $PSScriptRoot
$App = Join-Path $Dir "pet\app.py"
$Py = Join-Path $Dir ".venv\Scripts\python.exe"
$PyW = Join-Path $Dir ".venv\Scripts\pythonw.exe"
$Log = Join-Path $HOME ".morten\morten.log"

function Get-Morten {
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($App) }
}

function Start-Morten {
    if (Get-Morten) { "Morten is already running."; return }
    if (-not (Test-Path $PyW)) { "Morten isn't installed yet. Run: $Dir\install.ps1"; exit 1 }
    New-Item -ItemType Directory -Force (Split-Path $Log) | Out-Null
    Remove-Item Env:HC_SCOPE, Env:HC_TERMINAL_SOCKET, Env:HC_TERMINAL_ID -ErrorAction SilentlyContinue
    Start-Process -FilePath $PyW -ArgumentList "`"$App`"" -WorkingDirectory $Dir
    "Morten started."
}

function Stop-Morten {
    $p = Get-Morten
    if (-not $p) { "Morten isn't running."; return }
    $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 20 -and (Get-Morten); $i++) { Start-Sleep -Milliseconds 100 }
    "Morten stopped."
}

switch ($Cmd) {
    "start"   { Start-Morten }
    "stop"    { Stop-Morten }
    "restart" { Stop-Morten; Start-Morten }
    "status"  {
        if (Get-Morten) { "Morten is running." } else { "Morten isn't running." }
        "Folder:  $Dir"
        "Version: $(git -C $Dir log -1 --format='%h  %s  (%cr)' 2>$null)"
        "Log:     $Log"
    }
    "update"  {
        "Checking GitHub for updates..."
        $old = git -C $Dir rev-parse HEAD
        git -C $Dir pull --ff-only -q
        if ($LASTEXITCODE -ne 0) {
            "Couldn't update automatically (your copy has local changes or a different history)."
            exit 1
        }
        if ($old -eq (git -C $Dir rev-parse HEAD)) { "Already up to date."; exit 0 }
        git -C $Dir log --format='  * %s' "$old..HEAD"
        & $Py -m pip install -q -r (Join-Path $Dir "requirements.txt")
        & $Py (Join-Path $Dir "bin\morten-setup") | Out-Null
        Stop-Morten | Out-Null; Start-Morten
        "Updated."
    }
    "logs"    { if (Test-Path $Log) { Get-Content $Log -Tail 50 } else { "No log yet: $Log" } }
    "setup"   { & $Py (Join-Path $Dir "bin\morten-setup") @Rest }
    "uninstall" {
        Stop-Morten
        & $Py (Join-Path $Dir "bin\morten-setup") --remove
        $shim = Join-Path $HOME ".local\bin\morten.cmd"
        if (Test-Path $shim) { Remove-Item $shim; "removed $shim" }
        "Morten is uninstalled. Delete $Dir to remove the files too."
    }
    { $_ -in "help", "-h", "--help" } {
@"
morten              start him
morten stop         stop him
morten restart      restart him
morten status       is he running, which version
morten update       get the latest version from GitHub and restart
morten logs         show the end of his log
morten setup        re-add the Claude Code hooks and start-at-login
morten uninstall    remove hooks, start-at-login and the morten command
"@
    }
    default { "Unknown command: $Cmd. Try: morten help"; exit 1 }
}
