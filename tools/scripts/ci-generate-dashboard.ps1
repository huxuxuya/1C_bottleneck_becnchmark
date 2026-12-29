param(
  [switch]$Finalize
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$reports = Join-Path $env:RUN_DIR "reports"
$dashDir = Join-Path $reports "dashboard"
$timingsPath = Join-Path $reports "timings.json"
$changedPath = Join-Path $reports "changed-files.txt"
$baseShotsDir = Join-Path $reports "baseline-shots"
$currShotsDir = Join-Path $reports "screenshots"
$cachedBaseShots = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "screenshots-main" } else { "" }
$baselinePath = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "metrics-main.json" } else { "" }
$historyPath = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "metrics-history.json" } else { "" }
$edtBaseDir = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "edt-baseline" } else { "" }

$hasLiveShots = (Test-Path $currShotsDir) -and ([bool](Get-ChildItem $currShotsDir -Filter "*.png" -ErrorAction SilentlyContinue))
$usePairs = $false

if (-not $Finalize) {
  $hasJunit = Test-Path (Join-Path $reports "junit-windows.xml")
  "has_junit=$($hasJunit.ToString().ToLower())" | Out-File -FilePath $env:GITHUB_OUTPUT -Append -Encoding utf8
  New-Item -ItemType Directory -Force -Path $dashDir | Out-Null

  try {
    $h = @{ Authorization = "Bearer $env:GH_TOKEN"; "User-Agent" = "ci" }
    $j = Invoke-RestMethod -Headers $h -Uri "https://api.github.com/repos/$env:GITHUB_REPOSITORY/actions/runs/$env:GITHUB_RUN_ID/attempts/$env:GITHUB_RUN_ATTEMPT/jobs"
    $rows = foreach ($s in $j.jobs[0].steps) {
      if ($s.started_at -and $s.completed_at) {
        $sec = [math]::Round((([datetime]$s.completed_at) - ([datetime]$s.started_at)).TotalSeconds, 1)
        $conc = if ($s.conclusion) { $s.conclusion } else { "running" }
        @{ name = $s.name; conclusion = $conc; seconds = $sec }
      }
    }
    [System.IO.File]::WriteAllText($timingsPath, (@($rows) | ConvertTo-Json -Depth 3), [System.Text.UTF8Encoding]::new($false))
  } catch {
    Write-Host "timing fetch unavailable: $_"
  }

  $changedList = @()
  if (Test-Path $changedPath) {
    $changedList = @(Get-Content $changedPath -Encoding UTF8 | ForEach-Object { $_.TrimStart([char]0xFEFF) } | Where-Object { $_ })
  }
  if ($changedList.Count -eq 0 -and $env:BASE_SHA) {
    $prevEAP = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    git fetch --quiet --depth=1 origin $env:BASE_SHA *>$null
    $changedList = @(git -c core.quotepath=false diff --name-only $env:BASE_SHA HEAD 2>$null)
    $ErrorActionPreference = $prevEAP
    $global:LASTEXITCODE = 0
    [System.IO.File]::WriteAllLines($changedPath, [string[]]$changedList, [System.Text.UTF8Encoding]::new($false))
  }
  $hasFormOrImgChanges = ($changedList.Count -gt 0) -and [bool]($changedList | Where-Object { $_ -match '\.form"?$' -or $_ -match '^docs/images/.*\.(png|jpg|jpeg|webp)"?$' })

  if ($hasLiveShots -and $cachedBaseShots -and (Test-Path $cachedBaseShots)) {
    $baseShotsDir = $cachedBaseShots
    $usePairs = $true
  } elseif ($hasFormOrImgChanges -and $env:BASE_SHA) {
    New-Item -ItemType Directory -Force -Path $baseShotsDir | Out-Null
    foreach ($img in (git ls-tree --name-only "$($env:BASE_SHA):docs/images" 2>$null)) {
      if ($img -match '\.(png|jpg|jpeg|webp)$') {
        $outImg = Join-Path $baseShotsDir $img
        cmd /c "git show $($env:BASE_SHA):docs/images/$img > `"$outImg`"" 2>$null
      }
    }
    if (-not $hasLiveShots -and (Test-Path "docs/images")) { $currShotsDir = (Resolve-Path "docs/images").Path }
    $usePairs = (Test-Path $baseShotsDir) -and (Test-Path $currShotsDir)
  }
} else {
  if ((Test-Path $currShotsDir) -and $cachedBaseShots -and (Test-Path $cachedBaseShots)) {
    $baseShotsDir = $cachedBaseShots
  }
  $usePairs = (Test-Path $baseShotsDir) -and (Test-Path $currShotsDir)
}

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) {
  if (-not $Finalize) { Write-Host "python not found on runner; skipping rich dashboard generation" }
  return
}

$pagesUrl = if ($env:ENABLE_PAGES_DASHBOARD -eq 'true') {
  "https://$($env:GITHUB_REPOSITORY_OWNER).github.io/$(($env:GITHUB_REPOSITORY -split '/')[1])/"
} else { "" }

$argsList = @(
  "tools/scripts/ci_report.py",
  "--out-dir", $dashDir,
  "--scope", $env:TEST_SCOPE,
  "--effective-scope", $(if ($env:EFFECTIVE_SCOPE) { $env:EFFECTIVE_SCOPE } else { $env:TEST_SCOPE }),
  "--run-id", "$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)",
  "--v8-ver", $(if ($env:V8_VER) { $env:V8_VER } else { "" }),
  "--xml-cache-hit", $(if ($env:CACHE_HIT) { $env:CACHE_HIT } else { "false" }),
  "--ib-cache-hit", $(if ($env:IB_CACHE_HIT) { $env:IB_CACHE_HIT } else { "false" }),
  "--run-url", "$env:GITHUB_SERVER_URL/$env:GITHUB_REPOSITORY/actions/runs/$env:GITHUB_RUN_ID",
  "--junit", (Join-Path $reports "junit-windows.xml"),
  "--yaxunit-exit-file", (Join-Path $reports "yaxunit-exit.txt"),
  "--designer-exit-file", (Join-Path $reports "designer-check-exit.txt"),
  "--designer-log", (Join-Path $reports "designer-check.log"),
  "--edt-tsv", (Join-Path $reports "edt-validate-benchmark.tsv"),
  "--edt-tsv", (Join-Path $reports "edt-validate-BenchmarkTests.tsv"),
  "--log-file", (Join-Path $reports "yaxunit.log"),
  "--screenshots-dir", $reports
)
if ($Finalize) {
  $argsList += @("--summary-file", $env:GITHUB_STEP_SUMMARY)
  if ($env:PREVIEW_BASE_URL) { $argsList += @("--preview-base-url", $env:PREVIEW_BASE_URL) }
} else {
  $argsList += "--emit-annotations"
}
if ($pagesUrl) { $argsList += @("--report-url", $pagesUrl) }
if ($usePairs) { $argsList += @("--baseline-screenshots-dir", $baseShotsDir, "--current-screenshots-dir", $currShotsDir) }
if (Test-Path $timingsPath) { $argsList += @("--timings-json", $timingsPath) }
if (Test-Path $changedPath) { $argsList += @("--changed-files", $changedPath) }
$skipReasonPath = Join-Path $reports "screenshots-skip-reason.txt"
if (Test-Path $skipReasonPath) {
  $skipReason = (Get-Content -LiteralPath $skipReasonPath -Raw -Encoding UTF8).TrimStart([char]0xFEFF).Trim()
  if ($skipReason) { $argsList += @("--screenshots-skip-reason", $skipReason) }
}
if ($baselinePath -and (Test-Path $baselinePath)) { $argsList += @("--baseline-json", $baselinePath) }
if ($historyPath -and (Test-Path $historyPath)) { $argsList += @("--history-json", $historyPath) }
if ($edtBaseDir -and (Test-Path $edtBaseDir)) {
  foreach ($bf in @("edt-validate-benchmark.tsv", "edt-validate-BenchmarkTests.tsv")) {
    $bp = Join-Path $edtBaseDir $bf
    if (Test-Path $bp) { $argsList += @("--baseline-edt-tsv", $bp) }
  }
}

& $py.Source @argsList
if ($LASTEXITCODE -ne 0) { Write-Host "ci_report.py exited with $LASTEXITCODE (non-fatal)" }

if (-not $Finalize -and $env:GITHUB_EVENT_NAME -eq 'push' -and $env:GITHUB_REF -eq 'refs/heads/main' -and $env:CI_CACHE) {
  foreach ($pair in @(@("metrics.json", $baselinePath), @("history.json", $historyPath))) {
    $src = Join-Path $dashDir $pair[0]
    if (Test-Path $src) { Copy-Item $src $pair[1] -Force }
  }
  if ($edtBaseDir) {
    New-Item -ItemType Directory -Force -Path $edtBaseDir | Out-Null
    foreach ($bf in @("edt-validate-benchmark.tsv", "edt-validate-BenchmarkTests.tsv")) {
      $src = Join-Path $reports $bf
      if (Test-Path $src) { Copy-Item $src (Join-Path $edtBaseDir $bf) -Force }
    }
  }
  if ($hasLiveShots) {
    New-Item -ItemType Directory -Force -Path $cachedBaseShots | Out-Null
    Copy-Item (Join-Path $currShotsDir "*.png") $cachedBaseShots -Force
  }
}
