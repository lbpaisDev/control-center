# Starts the iPad dashboard server with Windows Python.
# The venv lives on the Windows side (%USERPROFILE%\.ipad-dashboard) because a
# venv on the \\wsl.localhost share is slow; the code itself stays in WSL.
# The "iPad dashboard" scheduled task (install-autostart.ps1) uses the same venv.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $env:USERPROFILE '.ipad-dashboard\venv'
$py = Join-Path $venv 'Scripts\python.exe'
$req = Join-Path $here 'requirements.txt'
$stamp = Join-Path $venv 'requirements.sha'

if (-not (Test-Path $py)) {
    Write-Host 'Creating Python venv...'
    python -m venv $venv
}

$hash = (Get-FileHash $req -Algorithm SHA256).Hash
$old = if (Test-Path $stamp) { Get-Content $stamp } else { '' }
if ($hash -ne $old) {
    Write-Host 'Installing Python packages...'
    & $py -m pip install --disable-pip-version-check -q -r $req
    if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
    Set-Content -Path $stamp -Value $hash -Encoding ascii
}

# Use the same settings and data as the background task once it is installed.
$home_ = Join-Path $env:USERPROFILE '.ipad-dashboard'
if (Test-Path (Join-Path $home_ 'config.json')) {
    & $py -u (Join-Path $here 'server.py') --home $home_
} else {
    & $py -u (Join-Path $here 'server.py')
}
