$ErrorActionPreference = 'Stop'

if ($env:ENABLE_BSL_OVERLAY -ne 'true') {
  return
}
if ($env:GITHUB_EVENT_NAME -ne 'pull_request' -or $env:IB_CACHE_HIT -eq 'true') {
  return
}

$baselineFile = Join-Path $env:CI_CACHE "main-baseline.json"
if (-not (Test-Path $baselineFile -PathType Leaf)) {
  Write-Host "[bsl-overlay] No main-baseline.json yet; using standard path."
  return
}

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) { return }

try {
  $base = Get-Content -LiteralPath $baselineFile -Raw -Encoding UTF8 | ConvertFrom-Json
  $baseCfXml = Join-Path $base.xml_cf_cache "cf"
  $baseCfeXml = Join-Path $base.xml_cfe_cache "BenchmarkTests"
  $baseIb = $base.ib_cache
  if (-not (Test-Path (Join-Path $baseIb "1Cv8.1CD") -PathType Leaf) -or
      -not (Test-Path (Join-Path $baseCfXml "Configuration.xml") -PathType Leaf) -or
      -not (Test-Path (Join-Path $baseCfeXml "Configuration.xml") -PathType Leaf)) {
    Write-Host "[bsl-overlay] Baseline cache incomplete; using standard path."
    return
  }

  $reports = Join-Path $env:RUN_DIR "reports"
  New-Item -ItemType Directory -Force -Path $reports | Out-Null
  $changedFile = Join-Path $reports "overlay-changed.txt"
  if (Test-Path (Join-Path $reports "changed-files.txt")) {
    Copy-Item (Join-Path $reports "changed-files.txt") $changedFile -Force
  } elseif ($env:PR_NUM -and $env:GH_TOKEN -and $env:GITHUB_REPOSITORY) {
    $headers = @{
      Authorization = "Bearer $($env:GH_TOKEN)"
      "User-Agent"  = "ci-1c"
      Accept        = "application/vnd.github+json"
    }
    $apiFiles = @()
    for ($page = 1; $page -le 3; $page++) {
      $uri = "https://api.github.com/repos/$($env:GITHUB_REPOSITORY)/pulls/$($env:PR_NUM)/files?per_page=100&page=$page"
      $resp = Invoke-RestMethod -Headers $headers -Uri $uri -Method Get
      $items = @($resp)
      if ($items.Count -eq 1 -and $items[0] -is [System.Array]) { $items = $items[0] }
      if ($items.Count -eq 0) { break }
      foreach ($item in $items) {
        if ($item -and $item.filename) { $apiFiles += [string]$item.filename }
      }
      if ($items.Count -lt 100) { break }
    }
    [System.IO.File]::WriteAllLines($changedFile, [string[]]$apiFiles, [System.Text.UTF8Encoding]::new($false))
  } else {
    $prevEAP = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    git fetch --quiet --depth=50 origin $env:GITHUB_BASE_REF *>$null
    $diffFiles = @(git -c core.quotepath=false diff --name-only "origin/$($env:GITHUB_BASE_REF)...HEAD" 2>$null)
    $ErrorActionPreference = $prevEAP
    $global:LASTEXITCODE = 0
    [System.IO.File]::WriteAllLines($changedFile, [string[]]$diffFiles, [System.Text.UTF8Encoding]::new($false))
  }

  $manifestPath = Join-Path $reports "overlay-manifest.json"
  & $py.Source "tools\scripts\ci_bsl_overlay.py" plan `
    --repo $PWD.Path `
    --changed-files $changedFile `
    --base-cf-xml $baseCfXml `
    --base-cfe-xml $baseCfeXml `
    --out $manifestPath | Out-Null
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path $manifestPath)) {
    Write-Host "[bsl-overlay] Plan failed; using standard path."
    return
  }
  $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
  if (-not $manifest.eligible) {
    Write-Host "[bsl-overlay] Not eligible ($($manifest.reason)); using standard path."
    return
  }

  $cfList = @($manifest.cf_files)
  $cfeList = @($manifest.cfe_files)
  if ($cfList.Count -eq 0 -and $cfeList.Count -eq 0) {
    return
  }

  $sw = [Diagnostics.Stopwatch]::StartNew()
  $ib = Join-Path $env:RUN_DIR "ib"
  $srvData = Join-Path $env:RUN_DIR "server-data"
  $ovCf = Join-Path $env:RUN_DIR "overlay-cf"
  $ovCfe = Join-Path $env:RUN_DIR "overlay-cfe"
  New-Item -ItemType Directory -Force -Path $srvData, $ovCf, $ovCfe | Out-Null

  & $py.Source "tools\scripts\ci_bsl_overlay.py" apply `
    --repo $PWD.Path `
    --manifest $manifestPath `
    --cf-xml-dst $ovCf `
    --cfe-xml-dst $ovCfe | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "overlay apply failed ($LASTEXITCODE)" }

  robocopy "$baseIb" "$ib" /E /XF .complete /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy baseline IB failed ($LASTEXITCODE)" }
  $global:LASTEXITCODE = 0

  if ($cfList.Count -gt 0) {
    $relArgs = @($cfList | ForEach-Object { $_.xml_rel })
    & $env:IBCMD_EXE infobase config import files --db-path="$ib" --data="$srvData" --base-dir="$ovCf" @relArgs
    if ($LASTEXITCODE -ne 0) { throw "ibcmd import files (cf) failed ($LASTEXITCODE)" }
    & $env:IBCMD_EXE infobase config apply --db-path="$ib" --data="$srvData" --force
    if ($LASTEXITCODE -ne 0) { throw "ibcmd apply (cf) failed ($LASTEXITCODE)" }
  }
  if ($cfeList.Count -gt 0) {
    $relArgs = @($cfeList | ForEach-Object { $_.xml_rel })
    & $env:IBCMD_EXE infobase config import files --db-path="$ib" --data="$srvData" --extension="BenchmarkTests" --base-dir="$ovCfe" @relArgs
    if ($LASTEXITCODE -ne 0) { throw "ibcmd import files (BenchmarkTests) failed ($LASTEXITCODE)" }
    & $env:IBCMD_EXE infobase config apply --db-path="$ib" --data="$srvData" --extension="BenchmarkTests" --force
    if ($LASTEXITCODE -ne 0) { throw "ibcmd apply (BenchmarkTests) failed ($LASTEXITCODE)" }
  }

  "BSL_OVERLAY_HIT=true" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
  "IB_BUILT_OVERLAPPED=true" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
  Write-Host ("[bsl-overlay] Incremental IB updated in {0:N1}s (cf={1}, cfe={2})" -f $sw.Elapsed.TotalSeconds, $cfList.Count, $cfeList.Count)
} catch {
  Write-Host "[bsl-overlay] Fast-path failed ($_), falling back to standard IB build."
  $global:LASTEXITCODE = 0
}
