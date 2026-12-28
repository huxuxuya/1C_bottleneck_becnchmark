param(
  [string]$InputTestScope = "",
  [string]$EventName = $env:GITHUB_EVENT_NAME,
  [string]$BaseRef = $env:GITHUB_BASE_REF,
  [string]$PrNum = $env:PR_NUM,
  [string]$GhToken = $env:GH_TOKEN
)

$ErrorActionPreference = 'Stop'

$ib = "$($env:RUN_DIR)\ib"
$reports = "$($env:RUN_DIR)\reports"
$junit = Join-Path $reports "junit-windows.xml"
$exitFile = Join-Path $reports "yaxunit-exit.txt"
$yaxLog = Join-Path $reports "yaxunit.log"
$platformLog = Join-Path $reports "platform.log"

$scope = if ($InputTestScope) { $InputTestScope } else { 'all' }
if ($EventName -eq "pull_request") {
  $changed = @()
  $apiUsed = $false
  if ($PrNum -and $GhToken -and $env:GITHUB_REPOSITORY) {
    try {
      $headers = @{
        Authorization = "Bearer $GhToken"
        "User-Agent"  = "ci-1c"
        Accept        = "application/vnd.github+json"
      }
      for ($page = 1; $page -le 3; $page++) {
        $uri = "https://api.github.com/repos/$($env:GITHUB_REPOSITORY)/pulls/$PrNum/files?per_page=100&page=$page"
        $resp = Invoke-RestMethod -Headers $headers -Uri $uri -Method Get
        $items = @($resp)
        if ($items.Count -eq 1 -and $items[0] -is [System.Array]) { $items = $items[0] }
        if ($items.Count -eq 0) { break }
        foreach ($item in $items) {
          if ($item -and $item.filename) {
            $changed += [string]$item.filename
          }
        }
        if ($items.Count -lt 100) { break }
      }
      $apiUsed = $true
      Write-Host "Fetched $($changed.Count) changed files from GitHub API for PR #$PrNum"
    } catch {
      Write-Host "GitHub API PR files lookup failed (falling back to git diff): $_"
      $changed = @()
    }
  }
  if (-not $apiUsed) {
    $baseRefSpec = "origin/$BaseRef"
    $prevEAP = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    git fetch --quiet --depth=50 origin "$BaseRef" *>$null
    $changed = @(git -c core.quotepath=false diff --name-only "$baseRefSpec...HEAD" 2>$null)
    if ($changed.Count -eq 0) {
      $changed = @(git -c core.quotepath=false diff --name-only $baseRefSpec HEAD 2>$null)
    }
    $ErrorActionPreference = $prevEAP
    $global:LASTEXITCODE = 0
  }
  $changedFileOut = Join-Path $reports "changed-files.txt"
  [System.IO.File]::WriteAllLines($changedFileOut, [string[]]$changed, [System.Text.UTF8Encoding]::new($false))
  Write-Host "Scope check changed files ($($changed.Count)): $($changed -join ', ')"
  if (-not $InputTestScope -and $changed.Count -gt 0) {
    $ignorePattern = '(^edt/.*/Forms/.*/Form\.form$|^docs/|\.md$|\.png$|^\.github/workflows/|^tools/scripts/(ci_report\.py|capture-form-windows\.ps1)$|^tools/tests/test_ci_report\.py$)'
    $formsPattern  = '(^edt/benchmark/src/.*/Forms/|^docs/|\.md$|\.png$|^\.github/workflows/|^tools/scripts/(ci_report\.py|capture-form-windows\.ps1)$|^tools/tests/test_ci_report\.py$)'
    $onlyLayout = ($changed | Where-Object { $_ -notmatch $ignorePattern }).Count -eq 0
    $onlyForms  = ($changed | Where-Object { $_ -notmatch $formsPattern }).Count -eq 0
    if ($onlyLayout) {
      $scope = 'skip'
    } elseif ($onlyForms) {
      $scope = 'smoke'
    } elseif ($env:ENABLE_YAXUNIT_AFFECTED -eq 'true' -and (Test-Path "tools\scripts\ci_yaxunit_impact.py")) {
      $pyImpact = Get-Command python -ErrorAction SilentlyContinue
      if (-not $pyImpact) { $pyImpact = Get-Command python3 -ErrorAction SilentlyContinue }
      if ($pyImpact) {
        $affectedCfgPath = Join-Path $reports "yaxunit-affected.json"
        $impactRaw = & $pyImpact.Source "tools\scripts\ci_yaxunit_impact.py" --changed-files $changedFileOut --out-config $affectedCfgPath
        if ($LASTEXITCODE -eq 0 -and $impactRaw) {
          $impactObj = $impactRaw | ConvertFrom-Json
          if ($impactObj.scope -eq 'affected' -and (Test-Path $affectedCfgPath)) {
            $scope = 'affected'
            Write-Host "PR affected test selection ($($impactObj.modules.Count) module(s)): $($impactObj.modules -join ', ')"
          } else {
            Write-Host "PR impact analysis kept scope='$($impactObj.scope)' ($($impactObj.reason))"
          }
        }
      }
    }
    if ($scope -eq 'all') {
      $heavyCorePattern = '(Configuration\.mdo$|БенчмаркЗапуск|БенчмаркЯдро|БенчмаркХранилищеПрогонов|БенчмаркИсторияНагрузки|БенчмаркГенераторДанных|Проба078|Гость13|Тест_Раннер_ПолныйПрогонСЗаписьюВРегистр|tools/config/yaxunit\.json$)'
      $needsAll = ($changed | Where-Object { $_ -match $heavyCorePattern }).Count -gt 0
      if (-not $needsAll -and (Test-Path "tools\config\yaxunit-fast.json")) {
        $scope = 'fast'
        Write-Host "PR fast gate selected (47/50 modules; 3 heavy e2e modules deferred to main)"
      }
    }
  }
}
"EFFECTIVE_SCOPE=$scope" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
if ($scope -eq 'skip') {
  Write-Host "Test scope: skip (layout/docs-only change or manual skip)"
  exit 0
}

$cfgFile = if ($scope -eq 'all') { "yaxunit.json" } elseif ($scope -eq 'fast') { "yaxunit-fast.json" } else { "yaxunit-smoke.json" }
$cfgSourcePath = if ($scope -eq 'affected' -and (Test-Path (Join-Path $reports "yaxunit-affected.json"))) {
  Join-Path $reports "yaxunit-affected.json"
} else {
  Join-Path $PWD "tools\config\$cfgFile"
}
$shards = [int]$env:YAXUNIT_SHARDS
if (($scope -ne 'all' -and $scope -ne 'fast') -or $shards -le 1) { $shards = 1 }
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py -or -not (Test-Path "tools\scripts\yaxunit_shards.py")) { $shards = 1 }

function Start-OverlappedScreenshots {
  $shotOut = Join-Path $reports "screenshots"
  $shotLog = Join-Path $reports "shot-bg.log"
  $changedFile = Join-Path $reports "changed-files.txt"
  $needShots = ($env:GITHUB_EVENT_NAME -ne 'pull_request')
  if (-not $needShots -and (Test-Path $changedFile)) {
    $changedList = @(Get-Content $changedFile -Encoding UTF8 | ForEach-Object { $_.TrimStart([char]0xFEFF) } | Where-Object { $_ })
    $uiPattern = '(^edt/.*/Forms/|Form\.form$|capture-form-windows\.ps1$|^docs/images/)'
    $needShots = ($changedList | Where-Object { $_ -cmatch $uiPattern }).Count -gt 0
  }
  if ($needShots -and (Test-Path (Join-Path $ib "1Cv8.1CD") -PathType Leaf)) {
    $shotScript = Join-Path $PWD "tools\scripts\capture-form-windows.ps1"
    $shotCmd = "& '$($shotScript -replace "'","''")' -V8Exe '$($env:V8_EXE -replace "'","''")' -IbPath '$($ib -replace "'","''")' -OutDir '$($shotOut -replace "'","''")' -Sizes @('1280x720','1440x900') -CaptureTabs"
    $encodedShot = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($shotCmd))
    $sp = Start-Process -FilePath "powershell.exe" `
      -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $encodedShot) `
      -RedirectStandardOutput $shotLog -RedirectStandardError (Join-Path $reports "shot-bg.err.log") `
      -PassThru -WindowStyle Hidden
    $null = $sp.Handle
    Write-Host "Started overlapped form screenshot capture (pid=$($sp.Id))"
    return $sp
  }
  return $null
}

function Wait-OverlappedScreenshots($ShotProc) {
  if (-not $ShotProc) { return }
  $shotLog = Join-Path $reports "shot-bg.log"
  $shotErr = Join-Path $reports "shot-bg.err.log"
  if (-not $ShotProc.WaitForExit(60000)) {
    Stop-Process -Id $ShotProc.Id -Force -ErrorAction SilentlyContinue
    Write-Host "WARNING: overlapped screenshot capture timed out after 60s"
  } else {
    Write-Host "Overlapped screenshot capture exited with code=$($ShotProc.ExitCode)"
    if ($ShotProc.ExitCode -eq 0) {
      "SHOTS_OVERLAPPED=true" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
    }
  }
  if (Test-Path $shotLog) { Get-Content $shotLog -ErrorAction SilentlyContinue | Write-Host }
  if (Test-Path $shotErr) { Get-Content $shotErr -ErrorAction SilentlyContinue | Write-Host }
}

function Get-TempIbRoot([int]$NeededCopies = 1) {
  if ($env:CI_RAMDISK -and (Test-Path $env:CI_RAMDISK)) {
    try {
      $cdPath = Join-Path $ib "1Cv8.1CD"
      $ibBytes = if (Test-Path $cdPath -PathType Leaf) { (Get-Item $cdPath).Length } else { 150MB }
      $needBytes = [math]::Max(512MB, [int64]($ibBytes * $NeededCopies * 2))
      $driveLetter = (Split-Path $env:CI_RAMDISK -Qualifier).TrimEnd(':')
      $drv = Get-PSDrive -Name $driveLetter -ErrorAction Stop
      if ($drv.Free -ge $needBytes) {
        $ramRun = Join-Path $env:CI_RAMDISK "ci-ib-$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
        New-Item -ItemType Directory -Force -Path $ramRun | Out-Null
        Write-Host ("[ramdisk] Using {0} (free={1:N0} MB, need~{2:N0} MB)" -f $ramRun, ($drv.Free / 1MB), ($needBytes / 1MB))
        return $ramRun
      }
      Write-Host ("[ramdisk] Insufficient free space on {0} ({1:N0} MB < {2:N0} MB); falling back to RUN_DIR" -f $env:CI_RAMDISK, ($drv.Free / 1MB), ($needBytes / 1MB))
    } catch {
      Write-Host "[ramdisk] Unavailable ($_), falling back to RUN_DIR"
    }
  }
  return $env:RUN_DIR
}

$tempIbRoot = Get-TempIbRoot -NeededCopies ([math]::Max(1, $shards + 1))

$yaxClientExe = $env:V8_EXE
if ($env:YAXUNIT_CLIENT -eq '1cv8c') {
  $cand = if ($env:V8C_EXE) { $env:V8C_EXE } else { Join-Path (Split-Path $env:V8_EXE) "1cv8c.exe" }
  if (Test-Path $cand -PathType Leaf) {
    $yaxClientExe = $cand
    Write-Host "YAxUnit client: 1cv8c.exe ($yaxClientExe)"
  } else {
    Write-Host "YAxUnit client: 1cv8c.exe requested but not found; falling back to 1cv8.exe"
  }
}

function Start-OverlappedCompile {
  if ($env:IB_CACHE_HIT -eq 'true' -and (Test-Path (Join-Path $env:IB_CACHE ".compile-ok"))) {
    "0" | Out-File (Join-Path $reports "designer-check-exit.txt") -Encoding ascii -NoNewline
    "COMPILE_OVERLAPPED=true" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
    Write-Host "Skipping 1C Designer compilation (warm IB cache has .compile-ok marker)"
    return $null
  }
  if (-not (Test-Path (Join-Path $ib "1Cv8.1CD") -PathType Leaf)) { return $null }
  $ibCompile = Join-Path $tempIbRoot "ib-compile"
  robocopy "$ib" "$ibCompile" /E /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy ib-compile failed ($LASTEXITCODE)" }
  $global:LASTEXITCODE = 0
  $log = Join-Path $reports "designer-check.log"
  $result = Join-Path $reports "designer-check-exit.txt"
  $args1c = @("DESIGNER", "/F", "`"$ibCompile`"", "/DisableStartupDialogs", "/DisableStartupMessages",
    "/CheckConfig", "-ThickClientManagedApplication", "-ThinClient", "-Server",
    "/Out", "`"$log`"", "/DumpResult", "`"$result`"")
  $designer = Start-Process -FilePath $env:V8_EXE -ArgumentList $args1c -PassThru
  $null = $designer.Handle
  Write-Host "Started overlapped 1C Designer /CheckConfig (pid=$($designer.Id))"
  return [PSCustomObject]@{ Proc = $designer; Ib = $ibCompile; Log = $log; Result = $result }
}

function Wait-OverlappedCompile($CompileCtx) {
  if (-not $CompileCtx) { return }
  try {
    $finished = $CompileCtx.Proc.WaitForExit(180000)
    if (-not $finished) { Stop-Process -Id $CompileCtx.Proc.Id -Force -ErrorAction SilentlyContinue }
    if (Test-Path $CompileCtx.Log) { Get-Content -LiteralPath $CompileCtx.Log -Encoding UTF8 | Write-Host }
    if (-not $finished) { throw "1C Designer compilation did not finish within 180 seconds" }
    if (-not (Test-Path $CompileCtx.Result)) { throw "1C Designer did not write the compilation result (process exit=$($CompileCtx.Proc.ExitCode))" }
    $batchResult = (Get-Content -LiteralPath $CompileCtx.Result -Raw).Trim()
    "COMPILE_OVERLAPPED=true" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
    if ($CompileCtx.Proc.ExitCode -ne 0 -or $batchResult -ne '0') {
      throw "1C Designer compilation failed (process exit=$($CompileCtx.Proc.ExitCode), batch result=$batchResult). See module diagnostics above and designer-check.log in the CI artifact."
    }
    if ($env:IB_CACHE -and (Test-Path $env:IB_CACHE)) {
      "ok" | Out-File (Join-Path $env:IB_CACHE ".compile-ok") -Encoding ascii
    }
    Write-Host "Overlapped 1C Designer /CheckConfig passed"
  } finally {
    Remove-Item -LiteralPath $CompileCtx.Ib -Recurse -Force -ErrorAction SilentlyContinue
  }
}

if ($shards -gt 1) {
  Write-Host "Test scope: $scope ($cfgFile) - running $shards parallel LPT-balanced shards"
  $shardDir = Join-Path $reports "shards"
  New-Item -ItemType Directory -Force -Path $shardDir | Out-Null
  $weightsFile = Join-Path $env:CI_CACHE "yaxunit-weights.json"
  & $py.Source "tools\scripts\yaxunit_shards.py" plan `
    --config (Join-Path $PWD "tools\config\$cfgFile") `
    --out-dir $shardDir `
    --shards $shards `
    --weights-json $weightsFile `
    --log-level INFO
  if ($LASTEXITCODE -ne 0) { throw "yaxunit_shards.py plan failed ($LASTEXITCODE)" }

  $manifest = Get-Content (Join-Path $shardDir "yaxunit-shards-manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
  $swTotal = [Diagnostics.Stopwatch]::StartNew()
  $procs = @()
  $shardIbs = @()
  try {
    foreach ($s in $manifest) {
      $n = $s.index
      $ibShard = Join-Path $tempIbRoot "ib-shard-$n"
      robocopy "$ib" "$ibShard" /E /NFL /NDL /NJH /NJS /NP | Out-Null
      if ($LASTEXITCODE -ge 8) { throw "robocopy ib-shard-$n failed ($LASTEXITCODE)" }
      $global:LASTEXITCODE = 0
      $shardIbs += $ibShard
      $platLog = Join-Path $shardDir "platform-shard-$n.log"
      $p = Start-Process -FilePath $yaxClientExe -ArgumentList @("ENTERPRISE", "/F", "`"$ibShard`"", "/DisableStartupDialogs", "/DisableStartupMessages", "/CRunUnitTests=$($s.config)", "/Out", "`"$platLog`"") -PassThru -NoNewWindow
      $null = $p.Handle
      $procs += [PSCustomObject]@{ Index = $n; Proc = $p; Log = $s.log; ExitFile = $s.exitFile; Junit = $s.junit; PlatLog = $platLog; Done = $false; Elapsed = 0 }
    }
    Write-Host ("Cloned $shards File IBs and launched all shards in {0:N1}s" -f $swTotal.Elapsed.TotalSeconds)

    # Overlap read-only form screenshot capture and /CheckConfig with YAxUnit shards (shards use ib-shard-1..N, leaving $ib untouched)
    $compileCtx = Start-OverlappedCompile
    $shotProc = Start-OverlappedScreenshots

    $shot = $false
    while ($true) {
      $running = 0
      $anyStarted = $false
      foreach ($item in $procs) {
        if (Test-Path $item.Log) { $anyStarted = $true }
        if (-not $item.Done) {
          if ($item.Proc.HasExited) {
            $item.Done = $true
            $item.Elapsed = [math]::Round($swTotal.Elapsed.TotalSeconds, 1)
            Write-Host "Shard $($item.Index)/$shards exited (code=$($item.Proc.ExitCode)) at $($item.Elapsed)s"
          } else {
            $running++
          }
        }
      }
      if ($running -eq 0) { break }
      if (-not $anyStarted -and -not $shot -and $swTotal.Elapsed.TotalSeconds -ge 45) {
        $shot = $true
        Write-Host "No YAxUnit shard started after 45s - capturing diagnostics"
        Get-Process | Where-Object { $_.Name -like "1cv8*" } | ForEach-Object { Write-Host ("proc {0} pid={1} window='{2}'" -f $_.Name, $_.Id, $_.MainWindowTitle) }
        try {
          Add-Type -AssemblyName System.Windows.Forms, System.Drawing
          $vs = [System.Windows.Forms.SystemInformation]::VirtualScreen
          $bmp = New-Object System.Drawing.Bitmap $vs.Width, $vs.Height
          $g = [System.Drawing.Graphics]::FromImage($bmp)
          $g.CopyFromScreen($vs.Left, $vs.Top, 0, 0, $bmp.Size)
          $bmp.Save((Join-Path $reports "screen-1c-hang.png"), [System.Drawing.Imaging.ImageFormat]::Png)
          $g.Dispose(); $bmp.Dispose()
        } catch { Write-Host "screenshot failed: $_" }
      }
      if (-not $anyStarted -and $swTotal.Elapsed.TotalSeconds -ge 180) {
        foreach ($item in $procs) { if (-not $item.Done) { Stop-Process -Id $item.Proc.Id -Force -ErrorAction SilentlyContinue } }
        throw "No YAxUnit shard started within 180s; killed all shards"
      }
      if ($swTotal.Elapsed.TotalSeconds -ge 900) {
        foreach ($item in $procs) { if (-not $item.Done) { Stop-Process -Id $item.Proc.Id -Force -ErrorAction SilentlyContinue } }
        throw "YAxUnit shards did not finish within 15 min; killed all shards"
      }
      Start-Sleep -Milliseconds 500
    }
  } finally {
    foreach ($ibShard in $shardIbs) {
      Remove-Item -LiteralPath $ibShard -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($tempIbRoot -ne $env:RUN_DIR -and (Test-Path $tempIbRoot) -and -not (Get-ChildItem $tempIbRoot -Force -ErrorAction SilentlyContinue)) {
      Remove-Item -LiteralPath $tempIbRoot -Force -ErrorAction SilentlyContinue
    }
  }
  Write-Host ("All $shards YAxUnit shards finished in {0:N1}s wall-clock" -f $swTotal.Elapsed.TotalSeconds)

  Wait-OverlappedScreenshots $shotProc
  Wait-OverlappedCompile $compileCtx

  $failedShard = $null
  foreach ($item in $procs) {
    if (-not (Test-Path $item.ExitFile)) {
      Get-Content $item.Log -ErrorAction SilentlyContinue | Write-Host
      Get-Content $item.PlatLog -ErrorAction SilentlyContinue | Write-Host
      throw "Shard $($item.Index) did not create $($item.ExitFile) (1cv8 exit=$($item.Proc.ExitCode))"
    }
    $rc = (Get-Content $item.ExitFile -Raw).Trim()
    Write-Host "Shard $($item.Index) YAxUnit exit code: $rc"
    if ($rc -ne "0" -and -not $failedShard) { $failedShard = $rc }
  }

  & $py.Source "tools\scripts\yaxunit_shards.py" merge `
    --in-dir $shardDir `
    --out-junit $junit `
    --out-log $yaxLog `
    --out-weights $weightsFile
  if ($LASTEXITCODE -ne 0) { throw "yaxunit_shards.py merge failed ($LASTEXITCODE)" }

  $finalExit = if ($failedShard) { $failedShard } else { "0" }
  $finalExit | Out-File -FilePath $exitFile -Encoding ascii -NoNewline
  if ($finalExit -ne "0") { throw "YAxUnit tests failed (exit=$finalExit)" }
  return
}

Write-Host "Test scope: $scope ($cfgSourcePath) - single process"
$cfgObj = Get-Content $cfgSourcePath -Raw -Encoding UTF8 | ConvertFrom-Json
$cfgObj.reportPath = $junit
$cfgObj.exitCode = $exitFile
$cfgObj.logging.file = $yaxLog
$cfg = $cfgObj | ConvertTo-Json -Depth 6
$cfgPath = Join-Path $reports "yaxunit-ci.json"
[System.IO.File]::WriteAllText($cfgPath, $cfg, [System.Text.UTF8Encoding]::new($false))

$compileCtx = Start-OverlappedCompile
$shotProc = Start-OverlappedScreenshots
$ibRun = $ib
$ibSmoke = $null
if ($shotProc) {
  $ibSmoke = Join-Path $tempIbRoot "ib-smoke"
  robocopy "$ib" "$ibSmoke" /E /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy ib-smoke failed ($LASTEXITCODE)" }
  $global:LASTEXITCODE = 0
  $ibRun = $ibSmoke
}

try {
  $p = Start-Process -FilePath $yaxClientExe -ArgumentList @("ENTERPRISE", "/F", "`"$ibRun`"", "/DisableStartupDialogs", "/DisableStartupMessages", "/CRunUnitTests=$cfgPath", "/Out", "`"$platformLog`"") -PassThru -NoNewWindow
  $null = $p.Handle
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $shot = $false
  while (-not $p.WaitForExit(1000)) {
    $started = Test-Path $yaxLog
    if (-not $started -and -not $shot -and $sw.Elapsed.TotalSeconds -ge 45) {
      $shot = $true
      Write-Host "YAxUnit has not started after 45s - capturing diagnostics"
      Get-Process | Where-Object { $_.Name -like "1cv8*" } | ForEach-Object { Write-Host ("proc {0} pid={1} window='{2}'" -f $_.Name, $_.Id, $_.MainWindowTitle) }
      try {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $vs = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $bmp = New-Object System.Drawing.Bitmap $vs.Width, $vs.Height
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.CopyFromScreen($vs.Left, $vs.Top, 0, 0, $bmp.Size)
        $bmp.Save((Join-Path $reports "screen-1c-hang.png"), [System.Drawing.Imaging.ImageFormat]::Png)
        $g.Dispose(); $bmp.Dispose()
      } catch { Write-Host "screenshot failed: $_" }
    }
    if (-not $started -and $sw.Elapsed.TotalSeconds -ge 180) {
      Stop-Process -Id $p.Id -Force
      throw "YAxUnit did not start within 180s (no yaxunit.log); 1cv8 killed. See screen-1c-hang.png in artifact"
    }
    if ($sw.Elapsed.TotalSeconds -ge 900) {
      Stop-Process -Id $p.Id -Force
      Get-Content $yaxLog -ErrorAction SilentlyContinue | Select-Object -Last 30 | Write-Host
      throw "1cv8 ENTERPRISE did not finish in 15 min (killed)"
    }
  }
  Write-Host ("1cv8 ENTERPRISE ran {0:N0}s" -f $sw.Elapsed.TotalSeconds)
} finally {
  if ($ibSmoke) {
    Remove-Item -LiteralPath $ibSmoke -Recurse -Force -ErrorAction SilentlyContinue
  }
  if ($tempIbRoot -ne $env:RUN_DIR -and (Test-Path $tempIbRoot) -and -not (Get-ChildItem $tempIbRoot -Force -ErrorAction SilentlyContinue)) {
    Remove-Item -LiteralPath $tempIbRoot -Force -ErrorAction SilentlyContinue
  }
}
Wait-OverlappedScreenshots $shotProc
Wait-OverlappedCompile $compileCtx
$v8Exit = $p.ExitCode
Write-Host "1cv8 ENTERPRISE exit code: $v8Exit"
if (-not (Test-Path $exitFile)) {
  Get-Content $yaxLog -ErrorAction SilentlyContinue | Write-Host
  Get-Content $platformLog -ErrorAction SilentlyContinue | Write-Host
  throw "yaxunit-exit.txt was not created (1cv8 exit=$v8Exit) - YAxUnit did not run"
}
$yaxExit = (Get-Content $exitFile -Raw).Trim()
Write-Host "YAxUnit exit code: $yaxExit"
if ($yaxExit -ne "0") { throw "YAxUnit tests failed (exit=$yaxExit)" }
