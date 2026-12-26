$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$reports = Join-Path $env:RUN_DIR "reports"
$dashDir = Join-Path $reports "dashboard"
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) { return }

$v8Ver = if ($env:V8_VER) { $env:V8_VER } else { "" }
$effScope = if ($env:EFFECTIVE_SCOPE) { $env:EFFECTIVE_SCOPE } else { $env:TEST_SCOPE }
$runTag = "$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
$xmlHit = if ($env:CACHE_HIT) { $env:CACHE_HIT } else { "false" }
$ibHit = if ($env:IB_CACHE_HIT) { $env:IB_CACHE_HIT } else { "false" }
$pagesUrl = if ($env:ENABLE_PAGES_DASHBOARD -eq 'true') {
  $owner = $env:GITHUB_REPOSITORY_OWNER
  $repoName = ($env:GITHUB_REPOSITORY -split '/')[1]
  "https://$owner.github.io/$repoName/"
} else { "" }
$timingsPath = Join-Path $reports "timings.json"
$changedPath = Join-Path $reports "changed-files.txt"
$baselinePath = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "metrics-main.json" } else { "" }
$historyPath = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "metrics-history.json" } else { "" }
$edtBaseDir = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "edt-baseline" } else { "" }
$baseShotsDir = Join-Path $reports "baseline-shots"
$currShotsDir = Join-Path $reports "screenshots"
$cachedBaseShots = if ($env:CI_CACHE) { Join-Path $env:CI_CACHE "screenshots-main" } else { "" }
if ((Test-Path $currShotsDir) -and $cachedBaseShots -and (Test-Path $cachedBaseShots)) {
  $baseShotsDir = $cachedBaseShots
}

$argsList = @(
  "tools/scripts/ci_report.py",
  "--out-dir", $dashDir,
  "--summary-file", $env:GITHUB_STEP_SUMMARY,
  "--scope", $env:TEST_SCOPE,
  "--effective-scope", $effScope,
  "--run-id", $runTag,
  "--v8-ver", $v8Ver,
  "--xml-cache-hit", $xmlHit,
  "--ib-cache-hit", $ibHit,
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
if ($pagesUrl) { $argsList += @("--report-url", $pagesUrl) }
if ($env:PREVIEW_BASE_URL) { $argsList += @("--preview-base-url", $env:PREVIEW_BASE_URL) }
if ((Test-Path $baseShotsDir) -and (Test-Path $currShotsDir)) {
  $argsList += @("--baseline-screenshots-dir", $baseShotsDir, "--current-screenshots-dir", $currShotsDir)
}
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
if ($LASTEXITCODE -ne 0) { Write-Host "ci_report.py finalize exited with $LASTEXITCODE (non-fatal)" }
