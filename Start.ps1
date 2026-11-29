param(
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [switch]$PrepareOnly,
    [switch]$NoDemo
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Invoke-ProjectPython([string[]]$Arguments) {
    & $ProjectPython -X utf8 @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python exited with code $LASTEXITCODE." }
}

$ProjectPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $ProjectPython)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv .venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m venv .venv
    } else {
        throw 'Install Python 3.11 or later and run Start.cmd again.'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the virtual environment.' }
}

$lockHash = & $ProjectPython -c "from hashlib import sha256; from pathlib import Path; print(sha256(Path('requirements.lock').read_bytes()).hexdigest())"
if ($LASTEXITCODE -ne 0) { throw 'Could not read the dependency list.' }
$stamp = Join-Path $PSScriptRoot '.venv/requirements.sha256'
if (-not (Test-Path -LiteralPath $stamp) -or (Get-Content -LiteralPath $stamp -Raw).Trim() -ne $lockHash) {
    Invoke-ProjectPython @('-m', 'pip', 'install', '-r', 'requirements.lock')
    Set-Content -LiteralPath $stamp -Value $lockHash -Encoding ascii
}
Invoke-ProjectPython @('scripts/local_postgres.py', 'start', '--init-env')
Invoke-ProjectPython @('manage.py', 'migrate', '--noinput')
if (-not $NoDemo) {
    Invoke-ProjectPython @('manage.py', 'seed_demo')
}
Invoke-ProjectPython @('manage.py', 'collectstatic', '--noinput', '--verbosity', '0')
if (-not $PrepareOnly) {
    Write-Host "Open http://127.0.0.1:$Port/ and sign in with a demo account from README.md."
    Write-Host 'Press Ctrl+C to stop the web server.'
    Invoke-ProjectPython @('manage.py', 'runserver', "127.0.0.1:$Port", '--noreload')
}
