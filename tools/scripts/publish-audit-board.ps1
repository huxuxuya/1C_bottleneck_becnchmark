param(
  [Parameter(Mandatory=$true)][string]$WorkflowKey,
  [string]$TimelineBadge = "GITHUB ACTIONS",
  [string]$ExtraJsonPath = ""
)

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ($WorkflowKey -eq "sonar" -and (Test-Path "build/sonar/boards/board-sonar-modules.svg")) {
  Write-Host "audit-board: rich 5-board SonarQube report already published; skipping generic summary."
  exit 0
}

$outDir = Join-Path $env:RUNNER_TEMP "audit-boards-$WorkflowKey-$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

# 0. Prefetch ci-previews branch in background while fetching timings & rendering SVGs
$prevDir = Join-Path $outDir "ci-previews-work"
$prevBranch = "ci-previews-$WorkflowKey"
$prefetchProc = $null
if ($env:GH_TOKEN -and $env:GITHUB_REPOSITORY) {
  New-Item -ItemType Directory -Force -Path $prevDir | Out-Null
  $remote = "https://x-access-token:$($env:GH_TOKEN)@github.com/$($env:GITHUB_REPOSITORY).git"
  $prefetchErr = Join-Path $outDir "prefetch.err"
  Push-Location $prevDir
  try {
    git init -q
    git config user.name "github-actions[bot]"
    git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
    git remote add origin $remote
    $prefetchProc = Start-Process -FilePath "git" -ArgumentList @("fetch", "--quiet", "--depth=1", "origin", $prevBranch) -WorkingDirectory $prevDir -NoNewWindow -PassThru -RedirectStandardError $prefetchErr
  } catch {
    $prefetchProc = $null
  } finally { Pop-Location }
}

# 1. Fetch real step timings from GitHub API
$timings = @()
$failedSteps = @()
try {
  if ($env:GH_TOKEN -and $env:GITHUB_REPOSITORY -and $env:GITHUB_RUN_ID) {
    $h = @{ Authorization = "Bearer $env:GH_TOKEN"; "User-Agent" = "audit-boards" }
    $j = Invoke-RestMethod -Headers $h -Uri "https://api.github.com/repos/$env:GITHUB_REPOSITORY/actions/runs/$env:GITHUB_RUN_ID/attempts/$env:GITHUB_RUN_ATTEMPT/jobs"
    foreach ($s in $j.jobs[0].steps) {
      if ($s.name -match 'Audit Board|Publish Audit') { continue }
      if ($s.started_at -and $s.completed_at) {
        $sec = [math]::Round((([datetime]$s.completed_at) - ([datetime]$s.started_at)).TotalSeconds, 1)
        $conc = if ($s.conclusion) { $s.conclusion } else { "success" }
        $timings += @{ name = $s.name; conclusion = $conc; seconds = $sec }
        if ($conc -eq "failure") { $failedSteps += $s.name }
      }
    }
  }
} catch {
  Write-Host "audit-board: timing fetch unavailable: $_"
}

$totalSec = 0.0
foreach ($t in $timings) { $totalSec += [double]$t.seconds }
$passedCount = @($timings | Where-Object { $_.conclusion -eq "success" }).Count
$skippedCount = @($timings | Where-Object { $_.conclusion -eq "skipped" }).Count
$failCount = $failedSteps.Count
$verdict = if ($failCount -gt 0) { "FAIL" } elseif ($timings.Count -eq 0) { "WARN" } else { "PASS" }

# 2. Build honest control objectives directly from step results (ASCII-safe for PS 5.1)
$controls = @()
$idx = 1
foreach ($t in ($timings | Select-Object -First 8)) {
  $st = if ($t.conclusion -eq "success") { "PASS" } elseif ($t.conclusion -eq "failure") { "FAIL" } elseif ($t.conclusion -eq "skipped") { "SKIP" } else { "WARN" }
  $controls += @{
    id = ("CO-{0:D2}" -f $idx)
    domain = $t.name
    source = "GitHub Actions step"
    status = $st
    metric = ("{0:N0}s" -f [double]$t.seconds)
    reason = if ($st -eq "PASS") { "Completed successfully" } elseif ($st -eq "FAIL") { "Step failed" } elseif ($st -eq "SKIP") { "Skipped by condition" } else { "Status: $($t.conclusion)" }
  }
  $idx++
}
if ($controls.Count -eq 0) {
  $controls += @{
    id = "CO-01"; domain = "Workflow execution"; source = "GitHub Actions"
    status = "NOT VERIFIED"; metric = "no data"; reason = "Step API unavailable"
  }
}

$sha8 = if ($env:GITHUB_SHA) { $env:GITHUB_SHA.Substring(0, [Math]::Min(8, $env:GITHUB_SHA.Length)) } else { "local" }
$pillars = @(
  @{ label = "RUN STATUS"; status = $verdict; metric = $verdict; note = if ($failCount -gt 0) { "Failed steps: $failCount" } else { "All active steps succeeded" } },
  @{ label = "STEPS PASSED"; status = $(if ($failCount -gt 0) { "FAIL" } else { "PASS" }); metric = "$passedCount / $($timings.Count)"; note = "Skipped: $skippedCount" },
  @{ label = "TOTAL TIME"; status = "PASS"; metric = ("{0:N0}s" -f $totalSec); note = "Sum of job step durations" },
  @{ label = "SOURCE REF"; status = "PASS"; metric = $sha8; note = "Ref: $($env:GITHUB_REF_NAME)" }
)

if ($ExtraJsonPath -and (Test-Path $ExtraJsonPath)) {
  try {
    $extra = Get-Content -LiteralPath $ExtraJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($extra.pillars) { $pillars = @($extra.pillars) }
    if ($extra.controls) { $controls = @($extra.controls) }
    if ($extra.verdict) { $verdict = $extra.verdict }
  } catch {
    Write-Host "audit-board: extra json ignored: $_"
  }
}

$timingsFile = Join-Path $outDir "timings.json"
$pillarsFile = Join-Path $outDir "pillars.json"
$controlsFile = Join-Path $outDir "controls.json"
[System.IO.File]::WriteAllText($timingsFile, (@($timings) | ConvertTo-Json -Depth 4), [System.Text.UTF8Encoding]::new($false))
[System.IO.File]::WriteAllText($pillarsFile, (@($pillars) | ConvertTo-Json -Depth 4), [System.Text.UTF8Encoding]::new($false))
[System.IO.File]::WriteAllText($controlsFile, (@($controls) | ConvertTo-Json -Depth 4), [System.Text.UTF8Encoding]::new($false))

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) {
  Write-Host "python not found; skipping SVG audit board generation"
  exit 0
}

$metaLine = "WORKFLOW: $($WorkflowKey.ToUpper())  |  REF: $($env:GITHUB_REF_NAME)  |  SHA: $sha8  |  RUN: $($env:GITHUB_RUN_ID)"
$execNote = if ($failCount -gt 0) { "Failed step: $($failedSteps[0])" } else { "Workflow completed cleanly. Full logs and artifacts are available in the Artifacts tab." }

$env:PYTHONUTF8 = '1'
& $py.Source "tools/scripts/ci_audit_boards.py" `
  --workflow-key $WorkflowKey `
  --meta-line $metaLine `
  --verdict $verdict `
  --exec-note $execNote `
  --pillars-json $pillarsFile `
  --controls-json $controlsFile `
  --timings-json $timingsFile `
  --timeline-badge $TimelineBadge `
  --out-dir $outDir

# 3. Publish SVG boards to ci-previews branch (immutable SHA URL)
$subDir = if ($env:PR_NUM) { "$WorkflowKey-pr-$($env:PR_NUM)" } else { "$WorkflowKey-main" }
$svgs = @(Get-ChildItem $outDir -Filter "board-*.svg" -ErrorAction SilentlyContinue)
$baseUrl = ""
if ($svgs.Count -gt 0 -and $env:GH_TOKEN -and $env:GITHUB_REPOSITORY) {
  Push-Location $prevDir
  try {
    if ($prefetchProc) {
      $prefetchProc.WaitForExit()
      $fetchRc = $prefetchProc.ExitCode
    } else {
      git fetch --quiet --depth=1 origin $prevBranch *>$null
      $fetchRc = $LASTEXITCODE
    }
    $global:LASTEXITCODE = 0
    if ($fetchRc -eq 0) {
      git checkout -q -b $prevBranch FETCH_HEAD
    } else {
      $global:LASTEXITCODE = 0
      git checkout -q --orphan $prevBranch
    }
    $dst = Join-Path $prevDir $subDir
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    foreach ($f in $svgs) { Copy-Item $f.FullName (Join-Path $dst $f.Name) -Force }
    git add -A $subDir
    git commit -q -m "ci(previews): update $WorkflowKey audit boards ($subDir)" 2>$null
    if ($LASTEXITCODE -eq 0) { git push --quiet -f origin $prevBranch }
    if ($LASTEXITCODE -eq 0) {
      $previewSha = (git rev-parse HEAD).Trim()
      $baseUrl = "https://raw.githubusercontent.com/$($env:GITHUB_REPOSITORY)/$previewSha/$subDir"
    }
  } finally {
    Pop-Location
    $global:LASTEXITCODE = 0
  }
}

# 4. Write clean board-only summary into GITHUB_STEP_SUMMARY (read UTF-8 title from Python output)
$titlePath = Join-Path $outDir "board-title.txt"
$boardTitle = if (Test-Path $titlePath) { (Get-Content -LiteralPath $titlePath -Raw -Encoding UTF8).Trim() } else { $WorkflowKey }
$vTag = "$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
$md = @()
$md += "## $boardTitle - **$verdict**"
$md += ""
if ($baseUrl) {
  $md += "![Executive Board]($baseUrl/board-scorecard.svg?v=$vTag)"
  $md += ""
  $md += "![Control Objectives Matrix]($baseUrl/board-matrix.svg?v=$vTag)"
  $md += ""
  $md += "![Pipeline Timing]($baseUrl/board-timeline.svg?v=$vTag)"
} else {
  $md += "SVG boards saved to ``$outDir``."
}
$mdText = ($md -join "`n") + "`n"
[System.IO.File]::AppendAllText($env:GITHUB_STEP_SUMMARY, $mdText, [System.Text.UTF8Encoding]::new($false))
Write-Host "Audit boards published for $WorkflowKey ($verdict)"

