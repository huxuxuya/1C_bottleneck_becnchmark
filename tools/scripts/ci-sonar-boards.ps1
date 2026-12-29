param(
  [ValidateSet("FastComment", "SkipBoard")]
  [string]$Mode = "FastComment",
  [string]$PrNumber = "",
  [string]$Branch = ""
)

$ErrorActionPreference = 'Stop'
$prevDir = "C:\ci-cache\ci-previews-sonar"
$remote = "https://x-access-token:$($env:GH_TOKEN)@github.com/$($env:GITHUB_REPOSITORY).git"

function Ensure-PreviewRepo {
  if (-not (Test-Path (Join-Path $prevDir ".git"))) {
    New-Item -ItemType Directory -Force -Path $prevDir | Out-Null
    Push-Location $prevDir
    try {
      git init -q
      git config user.name "github-actions[bot]"
      git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
      git remote add origin $remote
    } finally { Pop-Location }
  }
}

function Publish-PreviewSvgs {
  param([string]$SubDir, [array]$Files, [string]$CommitMsg, $PrefetchProc = $null)
  Ensure-PreviewRepo
  $prevEAP = $ErrorActionPreference
  Push-Location $prevDir
  try {
    $ErrorActionPreference = 'Continue'
    git remote set-url origin $remote
    if ($PrefetchProc) {
      $PrefetchProc.WaitForExit()
      $fetchRc = $PrefetchProc.ExitCode
    } else {
      git fetch --quiet --depth=1 origin ci-previews-sonar 2>$null
      $fetchRc = $LASTEXITCODE
    }
    $global:LASTEXITCODE = 0
    if ($fetchRc -eq 0) { git checkout -q -f -B ci-previews-sonar FETCH_HEAD } else { $global:LASTEXITCODE = 0; git checkout -q --orphan ci-previews-sonar }
    $dst = Join-Path $prevDir $SubDir
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    foreach ($f in $Files) { Copy-Item $f.FullName (Join-Path $dst $f.Name) -Force }
    git add -A $SubDir
    if (git status --porcelain -- $SubDir) {
      git commit -q -m $CommitMsg 2>$null
      if ($LASTEXITCODE -eq 0) { git push --quiet -f origin ci-previews-sonar 2>$null }
    }
    if ($LASTEXITCODE -eq 0) {
      $sha = (git rev-parse --verify HEAD 2>$null).Trim()
      if ($LASTEXITCODE -eq 0 -and $sha) { return $sha }
    }
    return ""
  } finally {
    $ErrorActionPreference = $prevEAP
    Pop-Location
    $global:LASTEXITCODE = 0
  }
}

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) { return }

if ($Mode -eq "SkipBoard") {
  $outDir = Join-Path $PWD "build\sonar\boards"
  New-Item -ItemType Directory -Force -Path $outDir | Out-Null
  $svg = Join-Path $outDir "board-skipped.svg"
  & $py.Source "tools/scripts/render_skip_board.py" `
    --out $svg --preset "sonar-no-bsl" `
    --subtitle "Event: $($env:GITHUB_EVENT_NAME) | Branch: $Branch | SHA: $($env:GITHUB_SHA)"
  if (-not (Test-Path -LiteralPath $svg)) { Write-Host "::warning::Skip board was not generated: $svg"; return }
  $subDir = if ($env:PR_NUM) { "sonar-pr-$($env:PR_NUM)" } else { "sonar-main" }
  $sha = Publish-PreviewSvgs -SubDir $subDir -Files @(Get-Item $svg) -CommitMsg "ci(previews): publish skip explanation board ($subDir)"
  if ($sha) {
    $url = "https://raw.githubusercontent.com/$($env:GITHUB_REPOSITORY)/$sha/$subDir/board-skipped.svg"
    "![SonarQube Fast Skip]($url)" | Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Append -Encoding utf8
    Write-Host "Published skip board: $url"
  }
  return
}

# Mode: FastComment
$subDir = "sonar-pr-$PrNumber"
$prefetchProc = $null
if ($env:GH_TOKEN -and $PrNumber) {
  Ensure-PreviewRepo
  Push-Location $prevDir
  try {
    git remote set-url origin $remote
    $prefetchErr = Join-Path $env:RUNNER_TEMP "sonar-prefetch-$PrNumber.err"
    $prefetchProc = Start-Process -FilePath "git" -ArgumentList @("fetch", "--quiet", "--depth=1", "origin", "ci-previews-sonar") -WorkingDirectory $prevDir -NoNewWindow -PassThru -RedirectStandardError $prefetchErr
  } catch { $prefetchProc = $null } finally { Pop-Location }
}

& $py.Source "tools/scripts/sonar_pr_fast_comment.py" `
  --bsl-json "build/sonar/bsl-json.json" --changed-files "build/sonar/changed-bsl.txt" `
  --out-md "build/sonar/pr-comment.md" --extra-json "build/sonar/diff-board-extra.json" `
  --boards-out-dir "build/sonar/boards" --repo "$($env:GITHUB_REPOSITORY)" `
  --sha "$($env:GITHUB_SHA)" --pr-number "$PrNumber"

$svgs = @(Get-ChildItem "build\sonar\boards" -Filter "board-*.svg" -ErrorAction SilentlyContinue)
if ($svgs.Count -gt 0 -and $env:GH_TOKEN -and $PrNumber) {
  $sha = Publish-PreviewSvgs -SubDir $subDir -Files $svgs -CommitMsg "ci(previews): update PR diff sonar boards ($subDir)" -PrefetchProc $prefetchProc
  if ($sha) {
    $baseUrl = "https://raw.githubusercontent.com/$($env:GITHUB_REPOSITORY)/$sha/$subDir"
    $vTag = "$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
    $prMd = @(
      "<!-- sonar-bsl-report -->",
      "## BSL Fast PR Audit - PR #$PrNumber", "",
      "![Executive Board]($baseUrl/board-scorecard.svg?v=$vTag)", "",
      "![Control Objectives Matrix]($baseUrl/board-matrix.svg?v=$vTag)", "",
      "![Issue Hotspots by Module]($baseUrl/board-sonar-modules.svg?v=$vTag)", "",
      "![Issue Types and Rules]($baseUrl/board-sonar-rules.svg?v=$vTag)", "",
      "![Top Errors and Findings]($baseUrl/board-sonar-top-issues.svg?v=$vTag)"
    ) -join "`n"
    ($prMd + "`n") | Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Append -Encoding utf8
    Write-Host "Published PR diff sonar boards: $baseUrl"
    try {
      $api = "https://api.github.com/repos/$($env:GITHUB_REPOSITORY)/issues/$PrNumber/comments"
      $ghHeaders = @{ Authorization = "Bearer $($env:GH_TOKEN)"; Accept = "application/vnd.github+json"; "User-Agent" = "sonar-fast-pr" }
      $existing = @(Invoke-RestMethod -Uri "${api}?per_page=100" -Headers $ghHeaders -TimeoutSec 15) | Where-Object { $_.body -like "*<!-- sonar-bsl-report -->*" } | Select-Object -First 1
      $bodyBytes = [Text.Encoding]::UTF8.GetBytes((@{ body = $prMd } | ConvertTo-Json -Depth 3))
      if ($existing) {
        Invoke-RestMethod -Method Patch -Uri "https://api.github.com/repos/$($env:GITHUB_REPOSITORY)/issues/comments/$($existing.id)" -Headers $ghHeaders -ContentType "application/json; charset=utf-8" -Body $bodyBytes -TimeoutSec 15 | Out-Null
        Write-Host "Updated PR #$PrNumber sonar board comment #$($existing.id)"
      } else {
        Invoke-RestMethod -Method Post -Uri $api -Headers $ghHeaders -ContentType "application/json; charset=utf-8" -Body $bodyBytes -TimeoutSec 15 | Out-Null
        Write-Host "Posted PR #$PrNumber sonar board comment"
      }
    } catch { Write-Host "::warning::Could not update PR sonar board comment: $_" }
  }
} elseif ($prefetchProc -and -not $prefetchProc.HasExited) {
  try { $prefetchProc.Kill() } catch {}
}
