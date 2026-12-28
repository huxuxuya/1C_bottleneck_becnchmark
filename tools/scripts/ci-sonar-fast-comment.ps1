param(
  [string]$PrNumber = ""
)

$ErrorActionPreference = 'Stop'

$prevDir = "C:\ci-cache\ci-previews-sonar"
$subDir = "sonar-pr-$PrNumber"
$remote = "https://x-access-token:$($env:GH_TOKEN)@github.com/$($env:GITHUB_REPOSITORY).git"
$prefetchProc = $null
$prefetchErr = Join-Path $env:RUNNER_TEMP "sonar-prefetch-$PrNumber.err"
if ($env:GH_TOKEN -and $PrNumber) {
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
  Push-Location $prevDir
  try {
    git remote set-url origin $remote
    $prefetchProc = Start-Process -FilePath "git" -ArgumentList @("fetch", "--quiet", "--depth=1", "origin", "ci-previews-sonar") -WorkingDirectory $prevDir -NoNewWindow -PassThru -RedirectStandardError $prefetchErr
  } catch {
    $prefetchProc = $null
  } finally { Pop-Location }
}

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
& $py.Source "tools/scripts/sonar_pr_fast_comment.py" `
  --bsl-json "build/sonar/bsl-json.json" `
  --changed-files "build/sonar/changed-bsl.txt" `
  --out-md "build/sonar/pr-comment.md" `
  --extra-json "build/sonar/diff-board-extra.json" `
  --boards-out-dir "build/sonar/boards" `
  --repo "$($env:GITHUB_REPOSITORY)" `
  --sha "$($env:GITHUB_SHA)" `
  --pr-number "$PrNumber"

$svgs = @(Get-ChildItem "build\sonar\boards" -Filter "board-*.svg" -ErrorAction SilentlyContinue)
if ($svgs.Count -gt 0 -and $env:GH_TOKEN -and $PrNumber) {
  $prevEAP = $ErrorActionPreference
  Push-Location $prevDir
  try {
    $ErrorActionPreference = 'Continue'
    if ($prefetchProc) {
      $prefetchProc.WaitForExit()
      $fetchRc = $prefetchProc.ExitCode
    } else {
      git fetch --quiet --depth=1 origin ci-previews-sonar 2>$null
      $fetchRc = $LASTEXITCODE
    }
    $global:LASTEXITCODE = 0
    if ($fetchRc -eq 0) { git checkout -q -f -B ci-previews-sonar FETCH_HEAD } else { $global:LASTEXITCODE = 0; git checkout -q --orphan ci-previews-sonar }
    $dst = Join-Path $prevDir $subDir
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    foreach ($f in $svgs) { Copy-Item $f.FullName (Join-Path $dst $f.Name) -Force }
    git add -A $subDir
    $dirty = (git status --porcelain -- $subDir)
    if ($dirty) {
      git commit -q -m "ci(previews): update PR diff sonar boards ($subDir)" 2>$null
      if ($LASTEXITCODE -eq 0) { git push --quiet -f origin ci-previews-sonar 2>$null }
    }
    $sha = (git rev-parse --verify HEAD 2>$null).Trim()
    if ($LASTEXITCODE -eq 0 -and $sha) {
      $baseUrl = "https://raw.githubusercontent.com/$($env:GITHUB_REPOSITORY)/$sha/$subDir"
      $vTag = "$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
      $prMd = @(
        "<!-- sonar-bsl-report -->",
        "## BSL Fast PR Audit - PR #$PrNumber",
        "",
        "![Executive Board]($baseUrl/board-scorecard.svg?v=$vTag)",
        "",
        "![Control Objectives Matrix]($baseUrl/board-matrix.svg?v=$vTag)",
        "",
        "![Issue Hotspots by Module]($baseUrl/board-sonar-modules.svg?v=$vTag)",
        "",
        "![Issue Types and Rules]($baseUrl/board-sonar-rules.svg?v=$vTag)",
        "",
        "![Top Errors and Findings]($baseUrl/board-sonar-top-issues.svg?v=$vTag)"
      ) -join "`n"
      ($prMd + "`n") | Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Append -Encoding utf8
      Write-Host "Published PR diff sonar boards: $baseUrl"
      try {
        $api = "https://api.github.com/repos/$($env:GITHUB_REPOSITORY)/issues/$PrNumber/comments"
        $ghHeaders = @{ Authorization = "Bearer $($env:GH_TOKEN)"; Accept = "application/vnd.github+json"; "User-Agent" = "sonar-fast-pr" }
        $rawComments = Invoke-RestMethod -Uri "${api}?per_page=100" -Headers $ghHeaders -TimeoutSec 15
        $existing = @($rawComments) | ForEach-Object { $_ } | Where-Object { $_.body -like "*<!-- sonar-bsl-report -->*" } | Select-Object -First 1
        $payload = @{ body = $prMd } | ConvertTo-Json -Depth 3
        if ($existing) {
          $patchUrl = "https://api.github.com/repos/$($env:GITHUB_REPOSITORY)/issues/comments/$($existing.id)"
          Invoke-RestMethod -Method Patch -Uri $patchUrl -Headers $ghHeaders -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 15 | Out-Null
          Write-Host "Updated PR #$PrNumber sonar board comment #$($existing.id)"
        } else {
          Invoke-RestMethod -Method Post -Uri $api -Headers $ghHeaders -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 15 | Out-Null
          Write-Host "Posted PR #$PrNumber sonar board comment"
        }
      } catch {
        Write-Host "::warning::Could not update PR sonar board comment: $_"
      }
    }
  } finally {
    $ErrorActionPreference = $prevEAP
    Pop-Location
    $global:LASTEXITCODE = 0
  }
} elseif ($prefetchProc -and -not $prefetchProc.HasExited) {
  try { $prefetchProc.Kill() } catch {}
}
