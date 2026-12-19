$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path -LiteralPath '.state/gateway.json')) {
    throw 'Pair the K230 using python -m cloud.pair first. See README.'
}
$python = Join-Path (Get-Location) '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = (Get-Command python).Source
}
& $python -m cloud.main
exit $LASTEXITCODE
