param(
  [string]$TaskName = "Benchmark1C-EdtDaemon",
  [string]$EdtCli = "",
  [string]$Workspace = "C:\ci-cache\edt-daemon-ws",
  [string]$SeedRepo = "",
  [int]$Port = 17836,
  [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

if ($Uninstall) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Removed scheduled task: $TaskName"
  return
}

if (-not $EdtCli) {
  $edtDir = Get-ChildItem "C:\Program Files\1C\1CE\components\1c-edt-20*" -Directory -ErrorAction SilentlyContinue |
    Sort-Object Name -Descending | Select-Object -First 1
  if (-not $edtDir) { throw "1cedtcli.exe not found; pass -EdtCli explicitly" }
  $EdtCli = Join-Path $edtDir.FullName "1cedtcli.exe"
}
if (-not (Test-Path $EdtCli -PathType Leaf)) { throw "1cedtcli.exe not found at $EdtCli" }

$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { throw "python not found in PATH" }
$scriptPath = (Resolve-Path (Join-Path $PSScriptRoot "ci-edt-daemon.py")).Path

$argList = @(
  "`"$scriptPath`"",
  "--edt-cli", "`"$EdtCli`"",
  "--workspace", "`"$Workspace`"",
  "--port", "$Port"
)
if ($SeedRepo) {
  $argList += @("--seed-repo", "`"$SeedRepo`"")
}

$action = New-ScheduledTaskAction -Execute $py -Argument ($argList -join " ")
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null

Write-Host "Registered scheduled task '$TaskName' -> http://127.0.0.1:$Port"
Write-Host "Start now: Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "Enable in CI: gh variable set CI_EDT_DAEMON_URL --body 'http://127.0.0.1:$Port'"
