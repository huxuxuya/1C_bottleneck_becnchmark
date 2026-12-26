$ErrorActionPreference = 'Stop'

$ib = "$($env:RUN_DIR)\ib"
if ($env:IB_CACHE_HIT -eq 'true') {
  Write-Host "Restoring full File IB from cache: $($env:IB_CACHE)"
  robocopy "$($env:IB_CACHE)" "$ib" /E /XF .complete /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy restore IB failed ($LASTEXITCODE)" }
  $global:LASTEXITCODE = 0
  (Get-Item $env:IB_CACHE).LastWriteTime = Get-Date
  return
}

$srvData = Join-Path $env:RUN_DIR "server-data"
New-Item -ItemType Directory -Force -Path $srvData | Out-Null
$cfXml = Join-Path $env:XML_CF_CACHE "cf"
$cfeXml = Join-Path $env:XML_CFE_CACHE "BenchmarkTests"
$ibSw = [Diagnostics.Stopwatch]::StartNew()

# Tier 1: empty IB + YAxUnit.cfe loaded, updated, applied
if ($env:IB_TMPL_HIT -ne 'true') {
  $tmplTmp = "$($env:IB_TMPL_CACHE).tmp"
  if (Test-Path $tmplTmp) { Remove-Item $tmplTmp -Recurse -Force }
  New-Item -ItemType Directory -Force -Path $tmplTmp | Out-Null
  Write-Host "Building Tier-1 template IB (YAxUnit.cfe)..."
  & $env:IBCMD_EXE infobase create --db-path="$tmplTmp" --data="$srvData" --force
  if ($LASTEXITCODE -ne 0) { throw "ibcmd create tmpl failed ($LASTEXITCODE)" }
  & $env:IBCMD_EXE infobase config load --db-path="$tmplTmp" --data="$srvData" --extension="YAxUnit" "$($env:YAXUNIT_CFE)"
  if ($LASTEXITCODE -ne 0) { throw "ibcmd load YAxUnit failed ($LASTEXITCODE)" }
  & $env:IBCMD_EXE infobase config extension update --db-path="$tmplTmp" --data="$srvData" --name="YAxUnit" --safe-mode=no --unsafe-action-protection=no
  if ($LASTEXITCODE -ne 0) { throw "ibcmd extension update YAxUnit failed ($LASTEXITCODE)" }
  & $env:IBCMD_EXE infobase config apply --db-path="$tmplTmp" --data="$srvData" --extension="YAxUnit" --force
  if ($LASTEXITCODE -ne 0) { throw "ibcmd extension apply YAxUnit failed ($LASTEXITCODE)" }
  "ok" | Out-File (Join-Path $tmplTmp ".complete") -Encoding ascii
  if (Test-Path $env:IB_TMPL_CACHE) { Remove-Item $env:IB_TMPL_CACHE -Recurse -Force }
  Move-Item $tmplTmp $env:IB_TMPL_CACHE
  Write-Host ("Built ib-tmpl in {0:N1}s" -f $ibSw.Elapsed.TotalSeconds)
}

# Tier 2: ib-tmpl + main configuration (cf) imported & applied
if ($env:IB_BASE_HIT -eq 'true') {
  Write-Host "Restoring Tier-2 base IB (cf + YAxUnit): $($env:IB_BASE_CACHE)"
  robocopy "$($env:IB_BASE_CACHE)" "$ib" /E /XF .complete /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy restore ib-base failed ($LASTEXITCODE)" }
  $global:LASTEXITCODE = 0
  (Get-Item $env:IB_BASE_CACHE).LastWriteTime = Get-Date
} else {
  Write-Host "Restoring Tier-1 template IB and importing main cf..."
  robocopy "$($env:IB_TMPL_CACHE)" "$ib" /E /XF .complete /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy restore ib-tmpl failed ($LASTEXITCODE)" }
  $global:LASTEXITCODE = 0
  (Get-Item $env:IB_TMPL_CACHE).LastWriteTime = Get-Date
  & $env:IBCMD_EXE infobase config import --db-path="$ib" --data="$srvData" "$cfXml"
  if ($LASTEXITCODE -ne 0) { throw "ibcmd import cf failed ($LASTEXITCODE)" }
  & $env:IBCMD_EXE infobase config apply --db-path="$ib" --data="$srvData" --force
  if ($LASTEXITCODE -ne 0) { throw "ibcmd apply cf failed ($LASTEXITCODE)" }
  $baseTmp = "$($env:IB_BASE_CACHE).tmp"
  if (Test-Path $baseTmp) { Remove-Item $baseTmp -Recurse -Force }
  robocopy "$ib" "$baseTmp" /E /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy save ib-base failed ($LASTEXITCODE)" }
  "ok" | Out-File (Join-Path $baseTmp ".complete") -Encoding ascii
  if (Test-Path $env:IB_BASE_CACHE) { Remove-Item $env:IB_BASE_CACHE -Recurse -Force }
  Move-Item $baseTmp $env:IB_BASE_CACHE
  $global:LASTEXITCODE = 0
  Write-Host ("Built ib-base in {0:N1}s" -f $ibSw.Elapsed.TotalSeconds)
}

# Tier 3: import & apply BenchmarkTests extension only
& $env:IBCMD_EXE infobase config import --db-path="$ib" --data="$srvData" --extension="BenchmarkTests" "$cfeXml"
if ($LASTEXITCODE -ne 0) { throw "ibcmd import BenchmarkTests failed ($LASTEXITCODE)" }
& $env:IBCMD_EXE infobase config extension update --db-path="$ib" --data="$srvData" --name="BenchmarkTests" --safe-mode=no --unsafe-action-protection=no
if ($LASTEXITCODE -ne 0) { throw "ibcmd extension update BenchmarkTests failed ($LASTEXITCODE)" }
& $env:IBCMD_EXE infobase config apply --db-path="$ib" --data="$srvData" --extension="BenchmarkTests" --force
if ($LASTEXITCODE -ne 0) { throw "ibcmd extension apply BenchmarkTests failed ($LASTEXITCODE)" }
Write-Host ("Final IB ready in {0:N1}s (ibBaseHit=$($env:IB_BASE_HIT))" -f $ibSw.Elapsed.TotalSeconds)

$ibTmp = "$($env:IB_CACHE).tmp"
if (Test-Path $ibTmp) { Remove-Item $ibTmp -Recurse -Force }
robocopy "$ib" "$ibTmp" /E /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy save IB failed ($LASTEXITCODE)" }
"ok" | Out-File (Join-Path $ibTmp ".complete") -Encoding ascii
if (Test-Path $env:IB_CACHE) { Remove-Item $env:IB_CACHE -Recurse -Force }
Move-Item $ibTmp $env:IB_CACHE
$global:LASTEXITCODE = 0
