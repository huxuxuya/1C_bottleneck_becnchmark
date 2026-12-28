param(
  [string]$TaskName = "Benchmark1C-BslLsDaemon",
  [string]$JavaExe = "",
  [string]$JarPath = "C:\ci-cache\deps\bsl-language-server-1.0.7-exec.jar",
  [string]$ConfigPath = "",
  [int]$Port = 17837,
  [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

if ($Uninstall) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Removed scheduled task: $TaskName"
  return
}

if (-not $JavaExe) {
  $javaCmd = Get-Command java -ErrorAction SilentlyContinue
  if ($javaCmd) {
    $JavaExe = $javaCmd.Source
  } else {
    $found = Get-ChildItem "C:\Program Files\Axiom", "C:\Program Files\1C\1CE\components" -Recurse -Filter "java.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $JavaExe = $found.FullName }
  }
}
if (-not $JavaExe -or -not (Test-Path $JavaExe -PathType Leaf)) { throw "java.exe not found; pass -JavaExe explicitly" }
if (-not (Test-Path $JarPath -PathType Leaf)) { throw "BSL LS jar not found at $JarPath" }

$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { throw "python not found in PATH" }
$scriptPath = (Resolve-Path (Join-Path $PSScriptRoot "ci-bsl-ls-daemon.py")).Path

$argList = @(
  "`"$scriptPath`"",
  "--java", "`"$JavaExe`"",
  "--jar", "`"$JarPath`"",
  "--port", "$Port"
)
if ($ConfigPath) {
  $argList += @("--config", "`"$ConfigPath`"")
}

$action = New-ScheduledTaskAction -Execute $py -Argument ($argList -join " ")
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null

Write-Host "Registered scheduled task '$TaskName' -> http://127.0.0.1:$Port"
Write-Host "Start now: Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "Enable in CI: gh variable set CI_BSL_LS_DAEMON_URL --body 'http://127.0.0.1:$Port'"
