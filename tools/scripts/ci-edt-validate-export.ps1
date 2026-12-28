$ErrorActionPreference = 'Stop'

$root = ($PWD.Path -replace '\\', '/')
$log = Join-Path $env:RUN_DIR "reports\edt-batch.log"
$errLog = Join-Path $env:RUN_DIR "reports\edt-batch.err.log"
$ibLog = Join-Path $env:RUN_DIR "reports\ib-overlap.log"
$ibErrLog = Join-Path $env:RUN_DIR "reports\ib-overlap.err.log"
$batchFile = Join-Path $env:RUN_DIR "edt-batch.txt"
$exportCmds = @()
$validateCmds = @()
$cfTmp = "$($env:XML_CF_CACHE).tmp"
$cfeTmp = "$($env:XML_CFE_CACHE).tmp"
$valTmp = "$($env:VAL_CFE_CACHE).tmp"

function Finalize-XmlCache([string]$tmpDir, [string]$finalDir, [string]$subDir) {
  $xmlDir = Join-Path $tmpDir $subDir
  if (-not (Test-Path (Join-Path $xmlDir "Configuration.xml"))) {
    throw "EDT export did not produce Configuration.xml in $xmlDir"
  }
  foreach ($name in @("Configuration.xml", "ConfigDumpInfo.xml")) {
    $f = Join-Path $xmlDir $name
    if (Test-Path $f) {
      (Get-Content $f -Raw) -replace 'format="2\.(19|2[0-9])"', 'format="2.18"' | Set-Content $f -Encoding utf8 -NoNewline
    }
  }
  "ok" | Out-File (Join-Path $tmpDir ".complete") -Encoding ascii
  if (Test-Path $finalDir) { Remove-Item $finalDir -Recurse -Force }
  Move-Item $tmpDir $finalDir
}

function Finalize-ValCache([string]$tmpDir, [string]$finalDir, [string]$tsvName) {
  if (-not (Test-Path (Join-Path $tmpDir $tsvName) -PathType Leaf)) {
    throw "EDT validate did not produce $tsvName in $tmpDir"
  }
  "ok" | Out-File (Join-Path $tmpDir ".complete") -Encoding ascii
  if (Test-Path $finalDir) { Remove-Item $finalDir -Recurse -Force }
  Move-Item $tmpDir $finalDir
}

# Opt-in warm 1cedtcli daemon (#236). Transparently falls back to cold CLI on any miss/error.
if ($env:CI_EDT_DAEMON_URL) {
  try {
    $daemonBase = $env:CI_EDT_DAEMON_URL.TrimEnd('/')
    $health = Invoke-RestMethod -Uri "$daemonBase/health" -TimeoutSec 1 -ErrorAction Stop
    if ($health.ready) {
      if ($env:CF_HIT -ne 'true') {
        if (Test-Path $cfTmp) { Remove-Item $cfTmp -Recurse -Force }
        New-Item -ItemType Directory -Force -Path "$cfTmp\cf" | Out-Null
      }
      if ($env:CFE_XML_HIT -ne 'true') {
        if (Test-Path $cfeTmp) { Remove-Item $cfeTmp -Recurse -Force }
        New-Item -ItemType Directory -Force -Path "$cfeTmp\BenchmarkTests" | Out-Null
      }
      if ($env:CFE_VAL_HIT -ne 'true') {
        if (Test-Path $valTmp) { Remove-Item $valTmp -Recurse -Force }
        New-Item -ItemType Directory -Force -Path $valTmp | Out-Null
      }
      $payload = @{
        repo_root    = $PWD.Path
        need_cf      = ($env:CF_HIT -ne 'true')
        need_cfe_xml = ($env:CFE_XML_HIT -ne 'true')
        need_cfe_val = ($env:CFE_VAL_HIT -ne 'true')
        xml_cf_out   = (Join-Path $cfTmp "cf")
        val_cf_out   = (Join-Path $cfTmp "edt-validate-benchmark.tsv")
        xml_cfe_out  = (Join-Path $cfeTmp "BenchmarkTests")
        val_cfe_out  = (Join-Path $valTmp "edt-validate-BenchmarkTests.tsv")
      } | ConvertTo-Json -Depth 3
      $headers = @{ "Content-Type" = "application/json; charset=utf-8" }
      if ($env:CI_EDT_DAEMON_TOKEN) { $headers["X-CI-Token"] = $env:CI_EDT_DAEMON_TOKEN }
      $resp = Invoke-RestMethod -Method Post -Uri "$daemonBase/run" -Headers $headers -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 240 -ErrorAction Stop
      if ($resp.ok) {
        if ($env:CF_HIT -ne 'true') { Finalize-XmlCache $cfTmp $env:XML_CF_CACHE "cf" }
        if ($env:CFE_XML_HIT -ne 'true') { Finalize-XmlCache $cfeTmp $env:XML_CFE_CACHE "BenchmarkTests" }
        if ($env:CFE_VAL_HIT -ne 'true') { Finalize-ValCache $valTmp $env:VAL_CFE_CACHE "edt-validate-BenchmarkTests.tsv" }
        Write-Host "[daemon] Warm 1cedtcli completed in $($resp.elapsed_s)s (changed=$($resp.changed), commands=$($resp.commands))"
        return
      }
    }
  } catch {
    Write-Host "[daemon] Warm 1cedtcli unavailable or requested fallback ($_); running cold CLI."
  }
}

# Put exports BEFORE validates so ibcmd can build the File IB in parallel
# while 1cedtcli finishes validating both projects (#235).
# BenchmarkTests XML export depends only on CFE_TREE; validation depends on CFE_TREE + CF_TREE (#231).
if ($env:CF_HIT -ne 'true') {
  if (Test-Path $cfTmp) { Remove-Item $cfTmp -Recurse -Force }
  New-Item -ItemType Directory -Force -Path "$cfTmp\cf" | Out-Null
  $cfFwd = ($cfTmp -replace '\\', '/')
  $exportCmds += "export --project $root/edt/benchmark --configuration-files $cfFwd/cf"
  $validateCmds += "validate --file $cfFwd/edt-validate-benchmark.tsv --project-list $root/edt/benchmark"
}
if ($env:CFE_XML_HIT -ne 'true') {
  if (Test-Path $cfeTmp) { Remove-Item $cfeTmp -Recurse -Force }
  New-Item -ItemType Directory -Force -Path "$cfeTmp\BenchmarkTests" | Out-Null
  $cfeFwd = ($cfeTmp -replace '\\', '/')
  $exportCmds += "export --project $root/edt/BenchmarkTests --configuration-files $cfeFwd/BenchmarkTests"
}
if ($env:CFE_VAL_HIT -ne 'true') {
  if (Test-Path $valTmp) { Remove-Item $valTmp -Recurse -Force }
  New-Item -ItemType Directory -Force -Path $valTmp | Out-Null
  $valFwd = ($valTmp -replace '\\', '/')
  $validateCmds += "validate --file $valFwd/edt-validate-BenchmarkTests.tsv --project-list $root/edt/BenchmarkTests"
}
$cmds = @($exportCmds) + @($validateCmds)

$sw = [Diagnostics.Stopwatch]::StartNew()
Write-Host "Running EDT batch (cf_hit=$($env:CF_HIT), cfe_xml_hit=$($env:CFE_XML_HIT), cfe_val_hit=$($env:CFE_VAL_HIT)): $($cmds.Count) command(s) (export-first for ibcmd overlap)"
[System.IO.File]::WriteAllText($batchFile, (($cmds -join "`n") + "`n"), [System.Text.UTF8Encoding]::new($false))
if (Test-Path $log) { Remove-Item $log -Force }
if (Test-Path $errLog) { Remove-Item $errLog -Force }

$ibProc = $null
$finalized = $false
$ibScript = Join-Path $PWD.Path "tools\scripts\ci-build-file-ib.ps1"
$edtDir = Split-Path $env:EDT_CLI

Push-Location $edtDir
$edtProc = Start-Process -FilePath $env:EDT_CLI `
  -ArgumentList @("-data", "`"$($env:EDT_WS)`"", "-timeout", "1800", "-file", "`"$batchFile`"") `
  -RedirectStandardOutput $log `
  -RedirectStandardError $errLog `
  -NoNewWindow -PassThru
$null = $edtProc.Handle
Pop-Location

$exportsReady = {
  $needCf = ($env:CF_HIT -ne 'true')
  $needCfe = ($env:CFE_XML_HIT -ne 'true')
  $okCf = (-not $needCf) -or ((Test-Path (Join-Path $cfTmp "cf\Configuration.xml")) -and (Test-Path (Join-Path $cfTmp "cf\ConfigDumpInfo.xml")))
  $okCfe = (-not $needCfe) -or ((Test-Path (Join-Path $cfeTmp "BenchmarkTests\Configuration.xml")) -and (Test-Path (Join-Path $cfeTmp "BenchmarkTests\ConfigDumpInfo.xml")))
  if (-not ($okCf -and $okCfe)) { return $false }
  if (Test-Path $log) {
    $txt = Get-Content -LiteralPath $log -Raw -ErrorAction SilentlyContinue
    if ($txt -and $txt -match '(?i)(validate|edt-validate-)') {
      return $true
    }
  }
  return $false
}

while (-not $edtProc.HasExited) {
  if (-not $finalized -and $exportCmds.Count -gt 0 -and $validateCmds.Count -gt 0 -and (& $exportsReady)) {
    try {
      if ($env:CF_HIT -ne 'true') { Finalize-XmlCache $cfTmp $env:XML_CF_CACHE "cf" }
      if ($env:CFE_XML_HIT -ne 'true') { Finalize-XmlCache $cfeTmp $env:XML_CFE_CACHE "BenchmarkTests" }
      $finalized = $true
      Write-Host ("[overlap] Exports finished at {0:N1}s; starting ci-build-file-ib.ps1 in parallel with EDT validate..." -f $sw.Elapsed.TotalSeconds)
      $ibProc = Start-Process -FilePath "powershell.exe" `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$ibScript`"") `
        -RedirectStandardOutput $ibLog `
        -RedirectStandardError $ibErrLog `
        -NoNewWindow -PassThru
      $null = $ibProc.Handle
    } catch {
      Write-Host "[overlap] Could not start overlapped ibcmd (will fall back to sequential step): $_"
    }
  }
  Start-Sleep -Milliseconds 500
}

$rc = $edtProc.ExitCode
if (Test-Path $log) { Get-Content -LiteralPath $log -Encoding UTF8 | Write-Host }
if (Test-Path $errLog) {
  $errTxt = Get-Content -LiteralPath $errLog -Raw -ErrorAction SilentlyContinue
  if ($errTxt) { Write-Host $errTxt }
}

if ($null -ne $ibProc) {
  Write-Host ("[overlap] EDT finished at {0:N1}s (exit=$rc); waiting for overlapped ibcmd..." -f $sw.Elapsed.TotalSeconds)
  $ibProc.WaitForExit()
  $ibRc = $ibProc.ExitCode
  if (Test-Path $ibLog) { Get-Content -LiteralPath $ibLog -Encoding UTF8 | Write-Host }
  if (Test-Path $ibErrLog) {
    $ibErrTxt = Get-Content -LiteralPath $ibErrLog -Raw -ErrorAction SilentlyContinue
    if ($ibErrTxt) { Write-Host $ibErrTxt }
  }
  if ($ibRc -eq 0 -and (Test-Path (Join-Path $env:RUN_DIR "ib\1Cv8.1CD"))) {
    "IB_BUILT_OVERLAPPED=true" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
    Write-Host ("[overlap] File IB built in parallel (total EDT+IB step: {0:N1}s)" -f $sw.Elapsed.TotalSeconds)
  } else {
    Write-Host "[overlap] Overlapped ibcmd failed (exit=$ibRc); normal step will report or rebuild."
    if ($rc -eq 0 -and $ibRc -ne 0) {
      throw "Overlapped ci-build-file-ib.ps1 failed with exit code $ibRc"
    }
  }
}

if ($rc -ne 0) {
  $metaLog = Join-Path $env:EDT_WS ".metadata\.log"
  if (Test-Path $metaLog) {
    Write-Host "--- .metadata/.log (tail 40) ---"
    Get-Content $metaLog -Tail 40 | Write-Host
  }
  throw "EDT batch (export+validate) failed with exit code $rc"
}
Write-Host ("EDT batch finished in {0:N1}s" -f $sw.Elapsed.TotalSeconds)

if (-not $finalized) {
  if ($env:CF_HIT -ne 'true') { Finalize-XmlCache $cfTmp $env:XML_CF_CACHE "cf" }
  if ($env:CFE_XML_HIT -ne 'true') { Finalize-XmlCache $cfeTmp $env:XML_CFE_CACHE "BenchmarkTests" }
}
if ($env:CFE_VAL_HIT -ne 'true') {
  Finalize-ValCache $valTmp $env:VAL_CFE_CACHE "edt-validate-BenchmarkTests.tsv"
}
