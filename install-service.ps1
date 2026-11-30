#Requires -RunAsAdministrator
# Runs the dashboard in the background from Windows startup, before anyone
# logs in. Run ONCE from an elevated PowerShell (Run as administrator), signed
# in as yourself:
#
#   powershell -ExecutionPolicy Bypass -File \\wsl.localhost\ubuntu\home\lbpais\ipad-dashboard\install-service.ps1
#
# What it does:
#   1. deploy.ps1: copies the code to %USERPROFILE%\.ipad-dashboard\app,
#      moves config.json + data\ there on first run, sets up the venv.
#   2. Replaces the "iPad dashboard" task with one that starts 30 s after
#      boot, runs as you without storing your password (S4U, no window), retries
#      every minute if it fails, and never times out.
#   3. Allows TCP 8765 through Windows Firewall on PRIVATE networks only
#      (skip with -NoFirewall).
#   4. Starts it.
# Remove later:  Unregister-ScheduledTask -TaskName 'iPad dashboard' -Confirm:$false
param([switch]$NoFirewall)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$base = Join-Path $env:USERPROFILE '.ipad-dashboard'
$taskName = 'iPad dashboard'
$port = 8765

& (Join-Path $repo 'deploy.ps1') -NoRestart

$cfg = Get-Content (Join-Path $base 'config.json') -Raw | ConvertFrom-Json
if ($cfg.port) { $port = [int]$cfg.port }

if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

$pyw = Join-Path $base 'venv\Scripts\pythonw.exe'
$app = Join-Path $base 'app'
$action = New-ScheduledTaskAction -Execute $pyw -WorkingDirectory $app `
    -Argument ('"{0}" --home "{1}"' -f (Join-Path $app 'server.py'), $base)
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = 'PT30S'
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force `
    -Description "Serves the iPad wall dashboard on port $port. Code: $app, deployed from ~/ipad-dashboard (WSL)." | Out-Null
Write-Host "Registered task '$taskName' (starts at boot, runs as $env:USERNAME)."

if (-not $NoFirewall) {
    if (-not (Get-NetFirewallRule -DisplayName 'iPad dashboard' -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName 'iPad dashboard' -Direction Inbound -Protocol TCP `
            -LocalPort $port -Action Allow -Profile Private | Out-Null
        Write-Host "Firewall: allowed TCP $port on private networks."
    }
}

$busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Warning "Port $port is already in use (PID $($busy[0].OwningProcess)). Close that server, then: Start-ScheduledTask -TaskName '$taskName'"
    return
}
Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 6
try {
    $s = Invoke-RestMethod "http://127.0.0.1:$port/api/state" -TimeoutSec 5
    Write-Host "Running. Weather: $($s.weather.status), PC: $($s.pc.status). iPad URL is in $base\data\server.log"
} catch {
    Write-Warning "Started, but no answer yet. Check $base\data\server.log"
}
