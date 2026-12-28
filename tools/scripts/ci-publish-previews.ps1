param(
  [System.Diagnostics.Process]$PrefetchProc = $null
)

$ErrorActionPreference = 'Stop'

$shotDir = Join-Path $env:RUN_DIR "reports\screenshots"
$dashDir = Join-Path $env:RUN_DIR "reports\dashboard"
$pngs = @(Get-ChildItem $shotDir -Filter "form-*.png" -ErrorAction SilentlyContinue)
$svgs = @(Get-ChildItem $dashDir -Filter "board-*.svg" -ErrorAction SilentlyContinue)
if ($pngs.Count -eq 0 -and $svgs.Count -eq 0) {
  if ($PrefetchProc -and -not $PrefetchProc.HasExited) {
    try { $PrefetchProc.Kill() } catch {}
  }
  Write-Host "No form-*.png or board-*.svg assets to publish."
  return
}

$prevDir = "C:\ci-cache\ci-previews-1c"
$subDir = if ($env:PR_NUM) { "pr-$($env:PR_NUM)" } elseif ($env:GITHUB_EVENT_NAME -eq 'workflow_dispatch') { "dispatch" } else { "main" }
$remote = "https://x-access-token:$($env:GH_TOKEN)@github.com/$($env:GITHUB_REPOSITORY).git"
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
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
  if ($PrefetchProc) {
    $PrefetchProc.WaitForExit()
    $fetchRc = $PrefetchProc.ExitCode
  } else {
    git fetch --quiet --depth=1 origin ci-previews-1c *>$null
    $fetchRc = $LASTEXITCODE
  }
  $global:LASTEXITCODE = 0
  if ($fetchRc -eq 0) {
    git checkout -q -f -B ci-previews-1c FETCH_HEAD
  } else {
    $global:LASTEXITCODE = 0
    git checkout -q --orphan ci-previews-1c
  }
  $dst = Join-Path $prevDir $subDir
  if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
  New-Item -ItemType Directory -Force -Path $dst | Out-Null
  foreach ($f in ($pngs + $svgs)) {
    Copy-Item $f.FullName (Join-Path $dst $f.Name) -Force
  }
  git add -A $subDir
  $dirty = (git status --porcelain -- $subDir)
  if ($dirty) {
    git commit -q -m "ci(previews): update audit boards & screenshots for $subDir" 2>$null
    if ($LASTEXITCODE -eq 0) {
      git push --quiet -f origin ci-previews-1c
    }
  }
  if ($LASTEXITCODE -eq 0) {
    $previewSha = (git rev-parse HEAD).Trim()
    $baseUrl = "https://raw.githubusercontent.com/$($env:GITHUB_REPOSITORY)/$previewSha/$subDir"
    $env:PREVIEW_BASE_URL = $baseUrl
    "PREVIEW_BASE_URL=$baseUrl" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
    Write-Host "Published $($pngs.Count) PNGs + $($svgs.Count) SVG boards: $baseUrl"
  } else {
    Write-Host "Could not push ci-previews branch (non-fatal)"
  }
} finally {
  Pop-Location
  $ErrorActionPreference = $prevEAP
  $global:LASTEXITCODE = 0
}
