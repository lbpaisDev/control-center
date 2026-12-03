# Copies the dashboard code from this repo (in WSL) to the Windows folder the
# background task runs from, updates the venv when requirements.txt changed,
# and restarts the "Control Center" task. Run after changing code in the repo.
#
# The task runs from %USERPROFILE%\.control-center because the \\wsl.localhost
# share isn't available before you log in. Layout there:
#   app\          copy of server.py, static\, requirements.txt (replaced on deploy)
#   config.json   YOUR settings (created on first deploy, never overwritten)
#   data\         Spotify login, location, server.log (never overwritten)
#   venv\         Python environment
param([switch]$NoRestart)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$base = Join-Path $env:USERPROFILE '.control-center'
$app = Join-Path $base 'app'
$venv = Join-Path $base 'venv'

if ((Test-Path (Join-Path $env:USERPROFILE '.ipad-dashboard')) -and -not (Test-Path $base)) {
    throw 'Found an older install in %USERPROFILE%\.ipad-dashboard. Run install-service.ps1 once from an admin PowerShell: it moves it over.'
}

New-Item -ItemType Directory -Force -Path $app | Out-Null
foreach ($f in 'server.py', 'requirements.txt', 'config.example.json') {
    Copy-Item -Path (Join-Path $repo $f) -Destination $app -Force
}
foreach ($dir in 'static', 'hooks', 'mac') {
    robocopy (Join-Path $repo $dir) (Join-Path $app $dir) /MIR /XD __pycache__ /NJH /NJS /NP /NFL /NDL | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy $dir failed with code $LASTEXITCODE" }
}
$global:LASTEXITCODE = 0  # robocopy uses 1-7 for success; don't leak it as the script's exit code

# First deploy only: bring over the settings and data from the repo.
$cfg = Join-Path $base 'config.json'
if (-not (Test-Path $cfg)) {
    $src = Join-Path $repo 'config.json'
    if (-not (Test-Path $src)) { $src = Join-Path $repo 'config.example.json' }
    Copy-Item -Path $src -Destination $cfg
    Write-Host "Created $cfg (edit this one from now on)."
}
$data = Join-Path $base 'data'
if (-not (Test-Path $data)) {
    $src = Join-Path $repo 'data'
    if (Test-Path $src) { Copy-Item -Path $src -Destination $data -Recurse }
    else { New-Item -ItemType Directory -Path $data | Out-Null }
}

# Python environment.
$py = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $py)) { python -m venv $venv }
$req = Join-Path $app 'requirements.txt'
$stamp = Join-Path $venv 'requirements.sha'
$hash = (Get-FileHash $req -Algorithm SHA256).Hash
$old = if (Test-Path $stamp) { Get-Content $stamp } else { '' }
if ($hash -ne $old) {
    Write-Host 'Installing Python packages...'
    & $py -m pip install --disable-pip-version-check -q -r $req
    if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
    Set-Content -Path $stamp -Value $hash -Encoding ascii
}
Write-Host "Deployed to $app"

# Idle agent: runs in your desktop session (the server runs before login and can't
# see keyboard/mouse input), so the dashboard knows when this PC is on the KVM.
$agentTask = 'Control Center agent'
$pyw = Join-Path $venv 'Scripts\pythonw.exe'
$agentPy = Join-Path $app 'hooks\agent.py'
if (-not (Get-ScheduledTask -TaskName $agentTask -ErrorAction SilentlyContinue)) {
    $user = "$env:USERDOMAIN\$env:USERNAME"
    $action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$agentPy`"" -WorkingDirectory (Join-Path $app 'hooks')
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $agentTask -Action $action -Trigger $trigger -Settings $settings `
        -Principal $principal -Description 'Tells the Control Center when this PC was last used (KVM switching).' | Out-Null
    Write-Host "Registered the '$agentTask' task (runs at logon)."
}
if (-not $NoRestart -or (Get-ScheduledTask -TaskName $agentTask).State -ne 'Running') {
    Stop-ScheduledTask -TaskName $agentTask -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $agentTask
}

if (-not $NoRestart) {
    $task = Get-ScheduledTask -TaskName 'Control Center' -ErrorAction SilentlyContinue
    if ($task) {
        Stop-ScheduledTask -TaskName 'Control Center'
        Start-Sleep -Seconds 2
        Start-ScheduledTask -TaskName 'Control Center'
        Write-Host 'Restarted the Control Center task.'
    }
}
