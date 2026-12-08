param(
    [switch]$WithSubscriptionAuth,
    [switch]$Launch
)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (-not (Test-Path 'pyproject.toml')) { throw 'Run from the VectorStudio Pro source checkout.' }
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv .venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -c "import sys,tkinter; assert sys.version_info[:2]==(3,12), 'Python 3.12 required'"
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 x64 with Tcl/Tk, then retry.' }
        & python -m venv .venv
    } else {
        throw 'Install Python 3.12 x64 with Tcl/Tk, then retry. This source installer does not build an EXE.'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 virtual environment creation failed.' }
}
& $python -c "import sys,tkinter; assert sys.version_info[:2]==(3,12), 'Python 3.12 required for this test setup'"
if ($LASTEXITCODE -ne 0) { throw 'Check Python 3.12 and Tk installation.' }
$target = '.'
if ($WithSubscriptionAuth) { $target = '.[siwc]' }
& $python -m pip install -c requirements-stage1.lock $target
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. See pip output.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency consistency check failed.' }
& $python -m compileall -q vectorstudio
if ($LASTEXITCODE -ne 0) { throw 'Source compilation failed.' }
Write-Host 'Source environment ready. No model login, paid call or SAM installation performed.'
Write-Host 'Use an existing native codex.exe and log in separately with your account.'
Write-Host 'Launch: .\.venv\Scripts\python.exe -m vectorstudio.desktop'
if ($Launch) {
    & $python -m vectorstudio.desktop
    if ($LASTEXITCODE -ne 0) { throw 'Desktop launch failed.' }
}
