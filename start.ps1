param(
    [ValidateRange(1,65535)][int]$Port = 8000,
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$tmbPython = Join-Path $PSScriptRoot 'venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $tmbPython)) {
    py -3 -m venv (Join-Path $PSScriptRoot 'venv')
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ is required.' }
}
& $tmbPython -c 'import importlib.util,sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in ("fastapi","uvicorn","websockets","segno")) else 1)'
if ($LASTEXITCODE -ne 0) {
    & $tmbPython -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
}
$tmbArguments = @((Join-Path $PSScriptRoot 'main.py'), '--port', $Port)
if ($NoBrowser) { $tmbArguments += '--no-browser' }
& $tmbPython @tmbArguments
exit $LASTEXITCODE
