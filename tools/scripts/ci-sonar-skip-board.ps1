param(
  [string]$Branch = ""
)

$ErrorActionPreference = 'Stop'

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) { return }
$outDir = Join-Path $PWD "build\sonar\boards"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$svg = Join-Path $outDir "board-skipped.svg"
& $py.Source "tools/scripts/render_skip_board.py" `
  --out $svg `
  --preset "sonar-no-bsl" `
  --subtitle "Event: $($env:GITHUB_EVENT_NAME) | Branch: $Branch | SHA: $($env:GITHUB_SHA)"
if (-not (Test-Path -LiteralPath $svg)) {
  Write-Host "::warning::Skip board was not generated: $svg"
  return
}
$prevDir = "C:\ci-cache\ci-previews-sonar"
$subDir = if ($env:PR_NUM) { "sonar-pr-$($env:PR_NUM)" } else { "sonar-main" }
$remote = "https://x-access-token:$($env:GH_TOKEN)@github.com/$($env:GITHUB_REPOSITORY).git"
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
$prevEAP = $ErrorActionPreference
try {
  $ErrorActionPreference = 'Continue'
  git remote set-url origin $remote
  git fetch --quiet --depth=1 origin ci-previews-sonar 2>$null
  if ($LASTEXITCODE -eq 0) { git checkout -q -f -B ci-previews-sonar FETCH_HEAD } else { $global:LASTEXITCODE = 0; git checkout -q --orphan ci-previews-sonar }
  $dst = Join-Path $prevDir $subDir
  New-Item -ItemType Directory -Force -Path $dst | Out-Null
  Copy-Item $svg (Join-Path $dst "board-skipped.svg") -Force
  git add -A $subDir
  $dirty = (git status --porcelain -- $subDir)
  if ($dirty) {
    git commit -q -m "ci(previews): publish skip explanation board ($subDir)" 2>$null
    if ($LASTEXITCODE -eq 0) { git push --quiet -f origin ci-previews-sonar 2>$null }
  }
  if ($LASTEXITCODE -eq 0) {
    $sha = (git rev-parse --verify HEAD 2>$null).Trim()
    if ($LASTEXITCODE -eq 0 -and $sha) {
      $url = "https://raw.githubusercontent.com/$($env:GITHUB_REPOSITORY)/$sha/$subDir/board-skipped.svg"
      "![SonarQube Fast Skip]($url)" | Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Append -Encoding utf8
      Write-Host "Published skip board: $url"
    } else {
      Write-Host "::warning::No commit HEAD on ci-previews-sonar after publish"
    }
  } else {
    Write-Host "::warning::Failed to push skip board to ci-previews-sonar (exit=$LASTEXITCODE)"
  }
} finally {
  $ErrorActionPreference = $prevEAP
  Pop-Location
  $global:LASTEXITCODE = 0
}
