param(
    [ValidateRange(1,65535)][int]$Port = 8000,
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$tmbPython = Join-Path $PSScriptRoot 'venv/Scripts/python.exe'
$tmbArguments = @((Join-Path $PSScriptRoot 'serve_game.py'), '--port', $Port)
if ($NoBrowser) { $tmbArguments += '--no-browser' }
if (Test-Path -LiteralPath $tmbPython) {
    & $tmbPython @tmbArguments
} else {
    & py -3 @tmbArguments
}
exit $LASTEXITCODE
