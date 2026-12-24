param(
  [Parameter(Mandatory=$true)][string]$WorkflowKey,
  [Parameter(Mandatory=$true)][string]$Kicker,
  [Parameter(Mandatory=$true)][string]$Title,
  [string]$TimelineBadge = "GITHUB ACTIONS",
  [string]$ExtraJsonPath = ""
)

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$outDir = Join-Path $env:RUNNER_TEMP "audit-boards-$WorkflowKey-$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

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

# 2. Build honest control objectives directly from step results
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
    reason = if ($st -eq "PASS") { "Выполнен успешно" } elseif ($st -eq "FAIL") { "Шаг завершился с ошибкой" } elseif ($st -eq "SKIP") { "Пропущен по условию" } else { "Статус: $($t.conclusion)" }
  }
  $idx++
}
if ($controls.Count -eq 0) {
  $controls += @{
    id = "CO-01"; domain = "Выполнение workflow"; source = "GitHub Actions"
    status = "NOT VERIFIED"; metric = "нет данных"; reason = "API шагов недоступен"
  }
}

$pillars = @(
  @{ label = "СТАТУС ПРОГОНА"; status = $verdict; metric = $verdict; note = if ($failCount -gt 0) { "Сбойных шагов: $failCount" } else { "Все активные шаги успешны" } },
  @{ label = "ШАГИ ВЫПОЛНЕНИЯ"; status = $(if ($failCount -gt 0) { "FAIL" } else { "PASS" }); metric = "$passedCount / $($timings.Count)"; note = "Пропущено: $skippedCount" },
  @{ label = "ОБЩЕЕ ВРЕМЯ"; status = "PASS"; metric = ("{0:N0}s" -f $totalSec); note = "Суммарно по шагам job" },
  @{ label = "ИСТОЧНИК"; status = "PASS"; metric = ($env:GITHUB_SHA.Substring(0, [Math]::Min(8, $env:GITHUB_SHA.Length))); note = "Ветка: $($env:GITHUB_REF_NAME)" }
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

$sha8 = if ($env:GITHUB_SHA) { $env:GITHUB_SHA.Substring(0, [Math]::Min(8, $env:GITHUB_SHA.Length)) } else { "local" }
$metaLine = "WORKFLOW: $($WorkflowKey.ToUpper())   ·   REF: $($env:GITHUB_REF_NAME)   ·   SHA: $sha8   ·   RUN: $($env:GITHUB_RUN_ID)"
$execNote = if ($failCount -gt 0) { "Блокирующий сбой в шаге: $($failedSteps[0])" } else { "Конвейер завершён штатно. Подробные артефакты и логи доступны в разделе Artifacts." }

$env:PYTHONUTF8 = '1'
& $py.Source "tools/scripts/ci_audit_boards.py" `
  --kicker $Kicker `
  --title $Title `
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
  $prevDir = Join-Path $outDir "ci-previews-work"
  New-Item -ItemType Directory -Force -Path $prevDir | Out-Null
  $remote = "https://x-access-token:$($env:GH_TOKEN)@github.com/$($env:GITHUB_REPOSITORY).git"
  Push-Location $prevDir
  try {
    git init -q
    git config user.name "github-actions[bot]"
    git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
    git remote add origin $remote
    git fetch --quiet --depth=1 origin ci-previews *>$null
    if ($LASTEXITCODE -eq 0) {
      git checkout -q -b ci-previews FETCH_HEAD
    } else {
      $global:LASTEXITCODE = 0
      git checkout -q --orphan ci-previews
    }
    $dst = Join-Path $prevDir $subDir
    if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    foreach ($f in $svgs) { Copy-Item $f.FullName (Join-Path $dst $f.Name) -Force }
    git add -A $subDir
    git commit -q -m "ci(previews): update $WorkflowKey audit boards ($subDir)" 2>$null
    if ($LASTEXITCODE -eq 0) { git push --quiet -f origin ci-previews }
    if ($LASTEXITCODE -eq 0) {
      $previewSha = (git rev-parse HEAD).Trim()
      $baseUrl = "https://raw.githubusercontent.com/$($env:GITHUB_REPOSITORY)/$previewSha/$subDir"
    }
  } finally {
    Pop-Location
    $global:LASTEXITCODE = 0
  }
}

# 4. Write clean board-only summary into GITHUB_STEP_SUMMARY
$vTag = "$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
$md = @()
$md += "## $Title — **$verdict**"
$md += ""
if ($baseUrl) {
  $md += "![Executive Board]($baseUrl/board-scorecard.svg?v=$vTag)"
  $md += ""
  $md += "![Control Objectives Matrix]($baseUrl/board-matrix.svg?v=$vTag)"
  $md += ""
  $md += "![Pipeline Timing]($baseUrl/board-timeline.svg?v=$vTag)"
} else {
  $md += "SVG-борды сохранены в каталоге ``$outDir`` (публикация в ``ci-previews`` пропущена)."
}
$md -join "`n" | Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Append -Encoding utf8
Write-Host "Audit boards published for $WorkflowKey ($verdict)"
