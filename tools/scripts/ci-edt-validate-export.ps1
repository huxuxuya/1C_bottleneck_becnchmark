$ErrorActionPreference = 'Stop'

$root = ($PWD.Path -replace '\\', '/')
$log = Join-Path $env:RUN_DIR "reports\edt-batch.log"
$batchFile = Join-Path $env:RUN_DIR "edt-batch.txt"
$cmds = @()
$cfTmp = "$($env:XML_CF_CACHE).tmp"
$cfeTmp = "$($env:XML_CFE_CACHE).tmp"

if ($env:CF_HIT -ne 'true') {
  if (Test-Path $cfTmp) { Remove-Item $cfTmp -Recurse -Force }
  New-Item -ItemType Directory -Force -Path "$cfTmp\cf" | Out-Null
  $cfFwd = ($cfTmp -replace '\\', '/')
  $cmds += "validate --file $cfFwd/edt-validate-benchmark.tsv --project-list $root/edt/benchmark"
  $cmds += "export --project $root/edt/benchmark --configuration-files $cfFwd/cf"
}
if ($env:CFE_HIT -ne 'true') {
  if (Test-Path $cfeTmp) { Remove-Item $cfeTmp -Recurse -Force }
  New-Item -ItemType Directory -Force -Path "$cfeTmp\BenchmarkTests" | Out-Null
  $cfeFwd = ($cfeTmp -replace '\\', '/')
  $cmds += "validate --file $cfeFwd/edt-validate-BenchmarkTests.tsv --project-list $root/edt/BenchmarkTests"
  $cmds += "export --project $root/edt/BenchmarkTests --configuration-files $cfeFwd/BenchmarkTests"
}

$sw = [Diagnostics.Stopwatch]::StartNew()
Write-Host "Running EDT batch (cf_hit=$($env:CF_HIT), cfe_hit=$($env:CFE_HIT)): $($cmds.Count) command(s)"
[System.IO.File]::WriteAllText($batchFile, (($cmds -join "`n") + "`n"), [System.Text.UTF8Encoding]::new($false))
Push-Location (Split-Path $env:EDT_CLI)
& $env:EDT_CLI -data "$($env:EDT_WS)" -timeout 1800 -file $batchFile *>&1 | Tee-Object -FilePath $log
$rc = $LASTEXITCODE
Pop-Location
if ($rc -ne 0) {
  $metaLog = Join-Path $env:EDT_WS ".metadata\.log"
  if (Test-Path $metaLog) {
    Write-Host "--- .metadata/.log (tail 40) ---"
    Get-Content $metaLog -Tail 40 | Write-Host
  }
  throw "EDT batch (validate+export) failed with exit code $rc"
}
Write-Host ("EDT batch finished in {0:N1}s" -f $sw.Elapsed.TotalSeconds)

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

if ($env:CF_HIT -ne 'true') { Finalize-XmlCache $cfTmp $env:XML_CF_CACHE "cf" }
if ($env:CFE_HIT -ne 'true') { Finalize-XmlCache $cfeTmp $env:XML_CFE_CACHE "BenchmarkTests" }
